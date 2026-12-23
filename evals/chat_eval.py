"""
Chatbot test set: ask fixed questions with known answers and score the chatbot.

    python -m evals.chat_eval                  # all questions
    python -m evals.chat_eval --limit 3        # the first 3 (quick try)
    python -m evals.chat_eval --run-name "shorter prompt"

Each question goes through the real chatbot (Groq) on the video's SAVED transcript
(load the video in the app once first), then:
  answer_correct   1/0  the answer contains the known answer (word groups in
                        chat_questions.json), or, for a question the video doesn't
                        answer, it says so and cites no lines
  answer_supported 1/0.5/0  the same check the app runs: are the cited lines enough
                        to back the answer? (none for "not in the video" answers)
and prints the share of correct answers and the average support.

With Langfuse keys in backend/.env the questions are stored as the Langfuse dataset
"youtube-chatbot-questions" and every run is a Langfuse EXPERIMENT, so runs can be
compared side by side (e.g. before/after a prompt change). Without keys it runs
locally and prints the same report. A full run makes about 2 Groq requests per
question (~30) — about a third of Groq's free daily limit — and takes a few minutes,
because it waits out Groq's per-minute limit. Results are also saved in data/evals/.
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if sys.stdout.encoding != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv  # noqa: E402

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_ROOT, "backend", ".env"))

from backend.services import groq_service as gs, storage, tracing  # noqa: E402

QUESTIONS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chat_questions.json")
DATASET_NAME = "youtube-chatbot-questions"
EXPERIMENT_NAME = "chatbot-answers"
RESULTS_DIR = os.path.join(_ROOT, "data", "evals")
MAX_WAITS = 4                       # Groq per-minute limits to wait out per request

# Words a "the video doesn't say" answer uses (the chatbot answers in English).
_REFUSAL = re.compile(r"\b(not|no|doesn['’]t|does not|isn['’]t|cannot|can['’]t|sorry|unable|"
                      r"nothing|n't mention)\b", re.I)


# ── the questions ────────────────────────────────────────────────────────────

def load_questions(path: str = QUESTIONS_FILE) -> list[dict]:
    """The questions as experiment items: {"id", "input", "expected_output", "metadata"}."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = []
    for q in data["questions"]:
        video = data["videos"][q["video"]]
        items.append({
            "id": q["id"],
            "input": {"video_id": q["video"], "question": q["question"],
                      "pause_time": q.get("pause_time", video["pause_time"])},
            "expected_output": {"answer": q["expected"], "expect": q.get("expect", "answer"),
                                "must_mention": q.get("must_mention", [])},
            "metadata": {"video_title": video["title"], "url": video["url"]},
        })
    return items


def _field(item, name):
    return item[name] if isinstance(item, dict) else getattr(item, name)


# ── one question ─────────────────────────────────────────────────────────────

def _with_waits(call):
    """Run a Groq call, waiting out per-minute rate limits (a test run sends many)."""
    for attempt in range(MAX_WAITS + 1):
        try:
            return call()
        except Exception as e:  # noqa: BLE001
            wait = gs._rate_limit_wait(e)
            if wait is None or attempt == MAX_WAITS:
                raise
            print(f"   … Groq per-minute limit, waiting {wait:.0f}s")
            gs._sleep(wait)


def make_task(transcripts: dict):
    def task(*, item, **_kwargs) -> dict:
        inp = _field(item, "input")
        video = transcripts.get(inp["video_id"])
        if video is None:
            return {"error": "no saved transcript — load this video in the app once", "answer": "",
                    "sources": [], "support": None}
        res = _with_waits(lambda: gs.chat_with_sources(
            inp["question"], video["segments"], inp["pause_time"], [], video["visuals"]))
        support = None
        if res["sources"]:
            support = _with_waits(lambda: gs.check_answer_support(
                inp["question"], res["answer"], res["sources"], video["segments"],
                inp["pause_time"], video["visuals"]))
            support = {k: support[k] for k in ("status", "score", "unsupported", "reason")}
        return {"answer": res["answer"], "sources": res["sources"], "support": support,
                "tokens": res["prompt_tokens"] + res["completion_tokens"]}
    return task


# ── scoring ──────────────────────────────────────────────────────────────────

_ODD_SPACES = re.compile(r"[\u00a0\u2007\u2009\u202f\u200a]")


def _normalise(text: str) -> str:
    """Lower case, odd spaces (no-break, narrow) made normal, "5 %" made "5%"."""
    text = _ODD_SPACES.sub(" ", text.lower())
    return re.sub(r"(\d)\s+%", r"\1%", text)


def is_correct(output: dict, expected: dict) -> tuple[bool, str]:
    """(correct?, why) for one answer."""
    if output.get("error"):
        return False, output["error"]
    answer = _normalise(output.get("answer") or "")
    if expected.get("expect") == "not_in_video":
        if output.get("sources"):
            return False, "answered from the video, but the video doesn't say this"
        if not _REFUSAL.search(answer):
            return False, "gave an answer instead of saying the video doesn't cover it"
        return True, "said the video doesn't cover it"
    missing = [group for group in expected.get("must_mention") or []
               if not any(_normalise(word) in answer for word in group)]
    if missing:
        return False, "missing: " + "; ".join(" / ".join(g) for g in missing)
    return True, "contains the expected answer"


def _evaluation(name, value, comment):
    from langfuse import Evaluation
    return Evaluation(name=name, value=value, comment=comment)


def correct_evaluator(*, input, output, expected_output, metadata=None, **_kwargs):
    ok, why = is_correct(output, expected_output)
    return _evaluation("answer_correct", 1.0 if ok else 0.0, why)


def supported_evaluator(*, input, output, expected_output, metadata=None, **_kwargs):
    support = (output or {}).get("support")
    if not support or support.get("score") is None:
        return []
    return _evaluation("answer_supported", support["score"],
                       f"{support['status']}: {support.get('reason', '')}")


def summarise(rows: list[dict]) -> dict:
    """Totals for a run: rows are {"id", "correct", "why", "support"}."""
    n = len(rows)
    correct = sum(1 for r in rows if r["correct"])
    scores = [r["support"] for r in rows if r["support"] is not None]
    return {"questions": n, "correct": correct,
            "accuracy": round(correct / n, 3) if n else 0.0,
            "checked": len(scores),
            "avg_support": round(sum(scores) / len(scores), 3) if scores else None}


def accuracy_run_evaluator(*, item_results, **_kwargs):
    rows = [{"correct": any(e.name == "answer_correct" and e.value == 1.0 for e in r.evaluations),
             "support": next((e.value for e in r.evaluations if e.name == "answer_supported"), None)}
            for r in item_results]
    s = summarise(rows)
    out = [_evaluation("accuracy", s["accuracy"], f"{s['correct']} of {s['questions']} correct")]
    if s["avg_support"] is not None:
        out.append(_evaluation("avg_support", s["avg_support"], f"over {s['checked']} checked answers"))
    return out


# ── running ──────────────────────────────────────────────────────────────────

def _load_transcripts(items) -> dict:
    out = {}
    for vid in {i["input"]["video_id"] for i in items}:
        v = storage.get_video(vid, 0)
        if v and v["segments"]:
            out[vid] = v
        else:
            print(f"⚠️  No saved transcript for {vid} — load it in the app once; its questions will fail.")
    return out


def _ensure_dataset(lf, items) -> None:
    """Create the Langfuse dataset (once) and add/update every question in it."""
    try:
        lf.get_dataset(DATASET_NAME)
    except Exception:  # noqa: BLE001 - not there yet
        lf.create_dataset(name=DATASET_NAME,
                          description="Questions about saved YouTube videos with known answers")
    for i in items:
        lf.create_dataset_item(dataset_name=DATASET_NAME, id=i["id"], input=i["input"],
                               expected_output=i["expected_output"], metadata=i["metadata"])


def run_local(items, task) -> list[dict]:
    rows = []
    for n, item in enumerate(items, 1):
        print(f"[{n}/{len(items)}] {item['input']['question']}")
        out = task(item=item)
        ok, why = is_correct(out, item["expected_output"])
        support = (out.get("support") or {}).get("score")
        rows.append({"id": item["id"], "question": item["input"]["question"], "answer": out.get("answer"),
                     "correct": ok, "why": why, "support": support,
                     "support_status": (out.get("support") or {}).get("status")})
        print(f"   {'✅' if ok else '❌'} {why}" + (f" · support {support}" if support is not None else ""))
    return rows


def run_langfuse(lf, items, task, run_name: str) -> list[dict]:
    _ensure_dataset(lf, items)
    wanted = {i["id"] for i in items}
    dataset = lf.get_dataset(DATASET_NAME)
    data = [d for d in dataset.items if d.id in wanted]
    print(f"Running {len(data)} questions as Langfuse experiment '{EXPERIMENT_NAME}' / run '{run_name}' …")
    result = dataset.run_experiment(
        name=EXPERIMENT_NAME, run_name=run_name, task=task,
        evaluators=[correct_evaluator, supported_evaluator],
        run_evaluators=[accuracy_run_evaluator], max_concurrency=1,   # one at a time: Groq limits
    )
    rows = []
    for r in result.item_results:
        ev = {e.name: e for e in r.evaluations}
        inp = _field(r.item, "input")
        rows.append({"id": _field(r.item, "id"), "question": inp["question"],
                     "answer": (r.output or {}).get("answer"),
                     "correct": ev.get("answer_correct") is not None and ev["answer_correct"].value == 1.0,
                     "why": ev["answer_correct"].comment if "answer_correct" in ev else "the task failed",
                     "support": ev["answer_supported"].value if "answer_supported" in ev else None,
                     "trace_id": getattr(r, "trace_id", None)})
    url = getattr(result, "experiment_url", None) or getattr(result, "dataset_run_url", None)
    if url:
        print(f"Langfuse: {url}")
    return rows


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--limit", type=int, help="only the first N questions")
    ap.add_argument("--run-name", help="name of this run in Langfuse (default: date and time)")
    ap.add_argument("--local", action="store_true", help="don't use Langfuse even if keys are set")
    args = ap.parse_args(argv)

    items = load_questions()[: args.limit] if args.limit else load_questions()
    task = make_task(_load_transcripts(items))
    run_name = args.run_name or datetime.now().strftime("run %Y-%m-%d %H:%M")
    started = time.perf_counter()

    lf = None if args.local else tracing._get()
    rows = run_langfuse(lf, items, task, run_name) if lf is not None else run_local(items, task)
    summary = {**summarise(rows), "run_name": run_name, "langfuse": lf is not None,
               "seconds": round(time.perf_counter() - started)}

    print("\n" + "─" * 60)
    for r in rows:
        print(f"{'✅' if r['correct'] else '❌'} {r['id']:22} {r['why']}"
              + (f" · support {r['support']}" if r["support"] is not None else ""))
    print("─" * 60)
    print(f"Correct: {summary['correct']} of {summary['questions']} ({summary['accuracy']:.0%})"
          + (f" · average support {summary['avg_support']} over {summary['checked']} checked answers"
             if summary["avg_support"] is not None else "")
          + f" · {summary['seconds']}s")

    os.makedirs(RESULTS_DIR, exist_ok=True)
    path = os.path.join(RESULTS_DIR, datetime.now().strftime("chat-eval-%Y%m%d-%H%M%S.json"))
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "results": rows}, f, ensure_ascii=False, indent=1)
    print(f"Saved: {path}")
    if lf is not None:
        tracing.flush()
    return summary


if __name__ == "__main__":
    main()

"""The chatbot test set (evals/chat_eval.py) and the 👍/👎 feedback endpoint."""
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend import main
from backend.services import groq_service as gs
from backend.services import storage, tracing
from evals import chat_eval as ev

api = TestClient(main.app)


# ── the questions file ───────────────────────────────────────────────────────

def test_every_question_is_well_formed():
    data = json.load(open(ev.QUESTIONS_FILE, encoding="utf-8"))
    ids = [q["id"] for q in data["questions"]]
    assert len(ids) == len(set(ids)) == 15
    for q in data["questions"]:
        assert q["video"] in data["videos"] and q["question"].strip() and q["expected"].strip()
        if q.get("expect") == "not_in_video":
            assert not q.get("must_mention")
        else:
            assert q["must_mention"] and all(group for group in q["must_mention"])
    assert sum(q.get("expect") == "not_in_video" for q in data["questions"]) == 3
    items = ev.load_questions()
    assert items[0]["input"]["pause_time"] == 480 and items[-1]["input"]["pause_time"] == 11


# ── scoring ──────────────────────────────────────────────────────────────────

def test_an_answer_is_correct_when_it_contains_every_word_group():
    exp = {"expect": "answer", "must_mention": [["crore", " cr"], ["2%", "two per"]]}
    assert ev.is_correct({"answer": "They ask for ₹1 crore for 2% equity.", "sources": [1]}, exp)[0]
    ok, why = ev.is_correct({"answer": "They ask for 1 crore.", "sources": [1]}, exp)
    assert not ok and "2%" in why
    assert not ev.is_correct({"error": "no saved transcript", "answer": ""}, exp)[0]


def test_a_question_the_video_does_not_answer():
    exp = {"expect": "not_in_video"}
    assert ev.is_correct({"answer": "Sorry, the transcript doesn't mention that.", "sources": []}, exp)[0]
    # answering from its own knowledge is wrong, even without sources
    assert not ev.is_correct({"answer": "Canberra.", "sources": []}, exp)[0]
    # citing video lines for something the video never says is wrong too
    assert not ev.is_correct({"answer": "It is not Sydney, it is Canberra.", "sources": [{"start": 1}]}, exp)[0]


def test_odd_spaces_the_model_writes_still_match():
    # gpt-oss writes "5 %" and "2 percent" with a narrow no-break space (U+202F)
    exp = {"expect": "answer", "must_mention": [["crore"], ["5%", "5 per"]]}
    assert ev.is_correct({"answer": "₹1\u202fcrore for a 5\u202f% stake", "sources": [1]}, exp)[0]
    assert ev.is_correct({"answer": "1 crore for 5\u00a0percent", "sources": [1]}, exp)[0]


def test_an_answer_that_is_only_the_sources_marker_becomes_a_plain_sentence(monkeypatch):
    client, _ = _groq(lambda kw: "SOURCES: none")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    out = gs.chat_with_sources("What is the capital of Australia?",
                               [{"text": "We sell pizza", "start": 1.0, "end": 2.0}], 60)
    assert out["answer"] == gs.NO_ANSWER_TEXT and out["sources"] == []
    assert ev.is_correct(out, {"expect": "not_in_video"})[0]


def test_run_totals():
    rows = [{"correct": True, "support": 1.0}, {"correct": False, "support": 0.5},
            {"correct": True, "support": None}]
    assert ev.summarise(rows) == {"questions": 3, "correct": 2, "accuracy": 0.667,
                                  "checked": 2, "avg_support": 0.75}
    assert ev.summarise([])["accuracy"] == 0.0


def test_the_langfuse_evaluators():
    good = ev.correct_evaluator(input={}, output={"answer": "December 2015", "sources": [1]},
                                expected_output={"must_mention": [["2015"]]})
    assert (good.name, good.value) == ("answer_correct", 1.0)
    sup = ev.supported_evaluator(input={}, output={"support": {"status": "partly", "score": 0.5, "reason": "r"}},
                                 expected_output={})
    assert (sup.name, sup.value) == ("answer_supported", 0.5)
    assert ev.supported_evaluator(input={}, output={"support": None}, expected_output={}) == []

    def result(correct, support=None):
        evals = [SimpleNamespace(name="answer_correct", value=1.0 if correct else 0.0)]
        if support is not None:
            evals.append(SimpleNamespace(name="answer_supported", value=support))
        return SimpleNamespace(evaluations=evals)
    run = ev.accuracy_run_evaluator(item_results=[result(True, 1.0), result(False, 0.0), result(True)])
    assert [(e.name, e.value) for e in run] == [("accuracy", 0.667), ("avg_support", 0.5)]


# ── a whole local run (Groq mocked) ─────────────────────────────────────────

def _groq(reply_for):
    calls = []

    def create(**kw):
        calls.append(kw)
        text = reply_for(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
                               usage=SimpleNamespace(prompt_tokens=100, completion_tokens=10))
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    client.with_options = lambda **kw: client
    return client, calls


def test_a_local_run_scores_every_question_and_saves_the_result(monkeypatch, tmp_path):
    storage.save_video("LA8As1dKjTw", title="Pizza", duration=600, thumbnail="", language="hi",
                       full_text="x", segments=[{"text": "Pizza Galleria started in December 2015", "start": 149.0, "end": 151.0}],
                       words=[], visuals=[])

    def reply(kw):
        if kw.get("response_format"):                      # the support check
            return json.dumps({"verdict": "supported", "unsupported": [], "reason": "line says 2015"})
        question = kw["messages"][-1]["content"]
        if "launched" in question:
            return "It was launched in December 2015.\nSOURCES: 1"
        return "It has 12 outlets.\nSOURCES: 1"               # wrong on purpose
    client, calls = _groq(reply)
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    monkeypatch.setattr(ev, "RESULTS_DIR", str(tmp_path))
    tracing.use_client(None)

    summary = ev.main(["--local", "--limit", "2", "--run-name", "test"])
    assert summary["questions"] == 2 and summary["correct"] == 1 and summary["accuracy"] == 0.5
    assert summary["avg_support"] == 1.0 and summary["checked"] == 2 and not summary["langfuse"]
    assert len(calls) == 4                                    # answer + check for each question
    saved = json.load(open(next(tmp_path.glob("chat-eval-*.json")), encoding="utf-8"))
    assert [r["correct"] for r in saved["results"]] == [True, False]
    assert "30" in saved["results"][1]["why"]


def test_a_video_without_a_saved_transcript_fails_its_questions_without_crashing(monkeypatch, tmp_path):
    monkeypatch.setattr(gs, "_get_client", lambda: (_ for _ in ()).throw(AssertionError("no AI call")))
    monkeypatch.setattr(ev, "RESULTS_DIR", str(tmp_path))
    summary = ev.main(["--local", "--limit", "1"])
    assert summary["correct"] == 0 and summary["questions"] == 1


def test_waits_out_a_rate_limit(monkeypatch):
    class _RateLimit(Exception):
        status_code = 429
    slept, state = [], {"n": 0}
    monkeypatch.setattr(gs, "_sleep", slept.append)

    def flaky():
        state["n"] += 1
        if state["n"] == 1:
            raise _RateLimit("try again in 3s")
        return "ok"
    assert ev._with_waits(flaky) == "ok" and slept == [4.0]


def test_the_dataset_is_created_once_and_items_are_upserted():
    made, items_added = [], []

    class FakeLF:
        def get_dataset(self, name):
            if not made:
                raise RuntimeError("404")
            return object()

        def create_dataset(self, **kw):
            made.append(kw["name"])

        def create_dataset_item(self, **kw):
            items_added.append(kw["id"])
    items = ev.load_questions()[:2]
    ev._ensure_dataset(FakeLF(), items)
    ev._ensure_dataset(FakeLF(), items)
    assert made == [ev.DATASET_NAME] and items_added == ["pizza-launch", "pizza-outlets"] * 2


# ── 👍 / 👎 ───────────────────────────────────────────────────────────────────

class _ScoreRecorder:
    def __init__(self):
        self.scores, self.deleted = [], []
        self.api = SimpleNamespace(scores=SimpleNamespace(delete=self.deleted.append))

    def create_score(self, **kw):
        self.scores.append(kw)


def test_feedback_is_saved_on_the_audit_row_and_in_langfuse():
    rec = _ScoreRecorder()
    tracing.use_client(rec)
    event_id = storage.log_event("chat", question="q", answer="a")
    r = api.post("/api/chat/feedback", json={"value": 1, "event_id": event_id, "trace_id": "t" * 32})
    assert r.status_code == 200 and r.json()["feedback"] == "up"
    assert storage.query_events(kind="chat")[0]["extra"]["feedback"] == "up"
    assert rec.scores[-1]["name"] == "user_feedback" and rec.scores[-1]["value"] == 1.0
    sid = rec.scores[-1]["score_id"]

    # changing the vote replaces it (same score id) …
    api.post("/api/chat/feedback", json={"value": 0, "event_id": event_id, "trace_id": "t" * 32})
    assert rec.scores[-1]["value"] == 0.0 and rec.scores[-1]["score_id"] == sid
    assert storage.query_events(kind="chat")[0]["extra"]["feedback"] == "down"
    # … and taking it back removes it
    api.post("/api/chat/feedback", json={"value": None, "event_id": event_id, "trace_id": "t" * 32})
    assert rec.deleted == [sid] and storage.query_events(kind="chat")[0]["extra"]["feedback"] is None
    tracing.use_client(None)


def test_feedback_rejects_other_values_and_works_without_langfuse():
    assert api.post("/api/chat/feedback", json={"value": 5}).status_code == 400
    event_id = storage.log_event("chat", question="q", answer="a")
    assert api.post("/api/chat/feedback", json={"value": 1, "event_id": event_id}).status_code == 200

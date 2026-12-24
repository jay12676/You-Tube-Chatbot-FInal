"""
Groq LLM service: summarization and RAG-based Q&A for YouTube transcripts.
Uses Groq's ultra-fast inference (default model: openai/gpt-oss-120b).
"""

import json
import os
import re
import time
from groq import Groq
from dotenv import load_dotenv

from backend.services import tracing

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))

# Model — override via GROQ_MODEL env var
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# How hard the fact-checker "thinks" (low | medium | high). Higher catches more guesses
# but is slower and uses more tokens.
FACT_CHECK_EFFORT = os.getenv("FACT_CHECK_EFFORT", "low")

# Cap for the summary. The model is a reasoning model: part of this budget goes on its
# private "thinking", so 1024 sometimes cut the summary off mid-sentence.
SUMMARY_MAX_TOKENS = 2048

# Groq's free tier allows about 8,000 tokens per MINUTE, and a summary of a few minutes of
# video uses most of that — so the fact-check right after it is often told "rate limit,
# try again in N seconds". The check then waits that long and tries again (at most
# RATE_LIMIT_MAX_WAITS times, never longer than RATE_LIMIT_MAX_WAIT_S at once). A DAILY
# limit is not waited for: it only resets hours later.
RATE_LIMIT_MAX_WAITS = 3
RATE_LIMIT_MAX_WAIT_S = 65.0
_sleep = time.sleep          # tests replace this so they don't really wait


def _get_client() -> Groq:
    """Create and return a Groq client."""
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY not found in environment variables")
    return Groq(api_key=api_key)


def _format_timestamp(seconds: float) -> str:
    """Format seconds to MM:SS or HH:MM:SS."""
    h = int(seconds) // 3600
    m = (int(seconds) % 3600) // 60
    s = int(seconds) % 60
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _build_context(
    segments: list[dict],
    visual_segments: list[dict] | None,
    pause_time: float,
) -> str:
    """
    Build a chronological transcript that interleaves spoken lines with
    on-screen visual descriptions, filtered to content up to pause_time.

    Spoken line:  "[MM:SS] text"
    Visual line:  "[VISUAL MM:SS] label: description"
    """
    rows: list[tuple[float, int, str]] = []
    for s in segments:
        if s["start"] <= pause_time:
            rows.append((s["start"], 0, f"[{_format_timestamp(s['start'])}] {s['text']}"))
    for v in (visual_segments or []):
        if v["start"] <= pause_time:
            ts = _format_timestamp(v["start"])
            rows.append((v["start"], 1, f"[VISUAL {ts}] {v['label']}: {v['description']}"))
    # sort by time; on tie, visual (1) after spoken (0)
    rows.sort(key=lambda r: (r[0], r[1]))
    return "\n".join(r[2] for r in rows)


def _usage(response) -> tuple[int, int]:
    """(prompt_tokens, completion_tokens) from a Groq response; zeros if absent."""
    u = getattr(response, "usage", None)
    return int(getattr(u, "prompt_tokens", 0) or 0), int(getattr(u, "completion_tokens", 0) or 0)


def _groq_cost(prompt_tokens: int, completion_tokens: int) -> float:
    from backend.services.storage import usage_cost
    return usage_cost("groq", prompt_tokens, completion_tokens, model=MODEL)


def _model_params(kwargs: dict) -> dict:
    """The request settings worth showing in Langfuse (temperature, max_tokens, …)."""
    out = {k: kwargs[k] for k in ("temperature", "max_tokens") if k in kwargs}
    if "response_format" in kwargs:
        out["response_format"] = str(kwargs["response_format"].get("type"))
    effort = (kwargs.get("extra_body") or {}).get("reasoning_effort")
    if effort:
        out["reasoning_effort"] = effort
    return out


def _complete(messages: list[dict], *, step: str = "groq", max_retries: int | None = None,
              **kwargs) -> dict:
    """One Groq call, returning the text plus what the audit trail needs.

    step names the call in Langfuse (chat-answer, summary, fact-check, …).
    max_retries=0 turns off the Groq library's own quiet retries, for callers that
    handle rate limits themselves (the fact-check).
    """
    with tracing.observe(step, as_type="generation", model=MODEL, input=messages,
                         model_parameters=_model_params(kwargs)) as gen:
        client = _get_client()
        if max_retries is not None and hasattr(client, "with_options"):
            client = client.with_options(max_retries=max_retries)
        t0 = time.perf_counter()
        response = client.chat.completions.create(model=MODEL, messages=messages, **kwargs)
        pt, ct = _usage(response)
        text = response.choices[0].message.content or ""
        gen.update(output=text, usage_details={"input": pt, "output": ct},
                   cost_details={"total": _groq_cost(pt, ct)})
        return {
            "text": text,
            "prompt_tokens": pt,
            "completion_tokens": ct,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "model": MODEL,
            "requests": 1,
        }


# What every Groq-calling function reports for the audit trail. "requests" counts the
# calls actually sent to Groq (a fact-checked summary makes 2, or 3 if the check is retried).
USAGE_KEYS = ("prompt_tokens", "completion_tokens", "latency_ms", "model", "requests")


def _no_usage() -> dict:
    return {"prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0, "model": MODEL, "requests": 0}


def _add_usage(a: dict, b: dict) -> dict:
    return {
        "prompt_tokens": a["prompt_tokens"] + b["prompt_tokens"],
        "completion_tokens": a["completion_tokens"] + b["completion_tokens"],
        "latency_ms": a["latency_ms"] + b["latency_ms"],
        "model": a.get("model") or b.get("model"),
        "requests": a.get("requests", 0) + b.get("requests", 0),
    }


EMPTY_SUMMARY = "No transcript content found up to this point."


def _summarize_raw(
    segments: list[dict],
    pause_time: float,
    visual_segments: list[dict] | None = None,
) -> dict:
    """Summary text + usage + the context it was written from (used by the fact-check)."""
    # Consider both spoken and on-screen visual content up to the pause point,
    # so visuals-only videos (no speech) still get summarised.
    watched_segments = [s for s in segments if s["start"] <= pause_time]
    watched_visuals = [v for v in (visual_segments or []) if v["start"] <= pause_time]

    if not watched_segments and not watched_visuals:
        return {"text": EMPTY_SUMMARY, "empty": True, "context": "", **_no_usage()}

    # Build chronological transcript (spoken + on-screen visuals)
    transcript_text = _build_context(segments, visual_segments, pause_time)
    time_str = _format_timestamp(pause_time)

    system_prompt = (
        "You are an AI assistant helping a student understand a YouTube video. "
        "Your job is to provide clear, well-organized summaries that capture the "
        "key points and main ideas from the video content."
    )

    user_prompt = f"""The student has watched a YouTube video from the beginning up to {time_str}.

Here is the transcript of what they've watched so far:

{transcript_text}

Please provide a clear, concise summary of the key points covered so far:
- Use bullet points for main ideas
- Group related concepts together
- Highlight any important terms, definitions, or key takeaways
- Keep it educational and easy to understand
- Be concise but don't miss important points"""

    res = _complete(
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
        step="summary",
        temperature=0.3,
        max_tokens=SUMMARY_MAX_TOKENS,
    )
    res["empty"] = False
    res["context"] = transcript_text
    return res


def summarize_transcript(
    segments: list[dict],
    pause_time: float,
    visual_segments: list[dict] | None = None,
) -> str:
    """
    Generate a concise summary of transcript segments up to the pause point.

    Args:
        segments: List of {"text": str, "start": float, "end": float}
        pause_time: The time (in seconds) where the user paused

    Returns:
        Summary string
    """
    return _summarize_raw(segments, pause_time, visual_segments)["text"]


def _parse_json_object(text: str) -> dict | None:
    """Parse a JSON object from model output, tolerating ``` fences and stray prose."""
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.I).strip()
    try:
        data = json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, re.S)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
        except ValueError:
            return None
    return data if isinstance(data, dict) else None


# ── removing unsupported statements from a summary ───────────────────────────
# The checker only REPORTS exact quotes; plain code does the deleting, so the model can
# never rewrite or damage the rest of the summary.

_MD_CHARS = set("*_`#")
_TYPO = {"\u2011": "-", "\u2013": "-", "\u2014": "-", "\u2019": "'", "\u2018": "'",
         "\u201c": '"', "\u201d": '"', "\u00a0": " "}
_MIN_QUOTE_CHARS = 12          # shorter quotes are too ambiguous to delete safely


def _norm_with_map(text: str) -> tuple[str, list[int]]:
    """Lower-cased text with markdown marks and fancy punctuation flattened, plus a list
    mapping each kept character back to its index in the original text."""
    out: list[str] = []
    idx: list[int] = []
    prev_space = True
    for i, ch in enumerate(text):
        if ch in _MD_CHARS:
            continue
        ch = _TYPO.get(ch, ch)
        if ch.isspace():
            if prev_space:
                continue
            ch, prev_space = " ", True
        else:
            prev_space = False
        out.append(ch.lower())
        idx.append(i)
    return "".join(out), idx


def _strip_quote_from_line(line: str, quote: str) -> str | None:
    """Remove `quote` from one line. Returns the new line ('' = drop the whole line),
    or None if the quote is not in this line."""
    nl, idx = _norm_with_map(line)
    nq, _ = _norm_with_map(quote)
    nq = nq.strip().rstrip(".…").strip()
    if len(nq) < _MIN_QUOTE_CHARS:
        return None
    pos = nl.find(nq)
    if pos < 0:
        return None
    # Most of the line is the unsupported claim -> drop the whole bullet.
    if len(nq) >= 0.5 * len(nl.strip(" -•*.0123456789")):
        return ""
    new = line[:idx[pos]] + line[idx[pos + len(nq) - 1] + 1:]
    new = re.sub(r"\(\s*\)|\[\s*\]", "", new)            # brackets left empty
    new = re.sub(r"\s*[,;:\u2013\u2014-]\s*$", "", new)      # dangling separator
    new = re.sub(r"[ \t]{2,}", " ", new).rstrip()
    return new


_BULLET = re.compile(r"^([-*•+]|\d+[.)])\s+")

# Shown when the fact-check removed every line of a summary.
NOTHING_BACKED_TEXT = ("Nothing in this summary could be backed by the transcript of the part you "
                       "watched (common for songs and clips with little speech). See the removed "
                       "statements below.")


def _line_depth(line: str) -> int:
    """How deep a summary line sits: '#' headings at the top, then a bold title line,
    then bullets and text by their indent (a larger number sits under a smaller one)."""
    stripped = line.expandtabs(4).lstrip()
    hashes = re.match(r"^(#{1,6})\s", stripped)
    if hashes:
        return len(hashes.group(1)) - 10
    indent = len(line.expandtabs(4)) - len(stripped)
    if not _BULLET.match(stripped) and _is_heading(line):
        return indent - 1                      # a bold title line holds the text under it
    return indent


def _is_heading(line: str) -> bool:
    """A line that only titles what comes under it: '## Lyrics', '**Key takeaways**',
    '- **Lyrics (first few lines)**' or 'Recurrent motifs:'."""
    s = line.strip()
    if re.match(r"^#{1,6}\s", s):
        return True
    s = _BULLET.sub("", s)
    return bool(re.fullmatch(r"(\*\*|__)[^*_]+(\*\*|__):?", s) or (s.endswith(":") and len(s) < 80))


def _drop_emptied_headings(original: list[str], current: list[str]) -> list[str]:
    """Blank out headings whose lines were ALL removed by the fact-check.

    Only a heading that had lines under it before the check and has none left is
    dropped, so a bold line that never had sub-points is never touched. Works from
    the bottom up, so a heading left empty by an emptied sub-heading goes too.
    """
    cur = list(current)
    depth = [_line_depth(ln) if ln.strip() else None for ln in original]
    for i in range(len(original) - 1, -1, -1):
        if not cur[i].strip() or not _is_heading(original[i]):
            continue
        block = []                             # the lines under this heading
        for j in range(i + 1, len(original)):
            if depth[j] is None:
                continue
            if depth[j] <= depth[i]:
                break
            block.append(j)
        if block and not any(cur[j].strip() for j in block):
            cur[i] = ""
    return cur


def _remove_quotes(summary: str, quotes: list[str]) -> tuple[str, list[bool]]:
    """Delete each quoted statement from `summary`. Returns (new_summary, found_flags)."""
    lines = summary.split("\n")
    found: list[bool] = []
    for q in quotes:
        hit = False
        for i, line in enumerate(lines):
            new = _strip_quote_from_line(line, q)
            if new is not None:
                lines[i] = new
                hit = True
                break
        found.append(hit)
    if any(found):
        lines = _drop_emptied_headings(summary.split("\n"), lines)
    kept = [ln for ln, orig in zip(lines, summary.split("\n")) if ln.strip() or not orig.strip()]
    text = "\n".join(kept)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text, found


def _is_rate_limit(e: Exception) -> bool:
    return getattr(e, "status_code", None) == 429 or type(e).__name__ == "RateLimitError"


def _is_daily_limit(e: Exception) -> bool:
    msg = str(e)
    return any(k in msg for k in ("per day", "(RPD)", "(TPD)"))


def _rate_limit_wait(e: Exception) -> float | None:
    """
    Seconds Groq asks us to wait before trying again, or None when waiting won't help
    (not a rate limit, a daily limit, or a wait longer than RATE_LIMIT_MAX_WAIT_S).
    """
    if not _is_rate_limit(e) or _is_daily_limit(e):
        return None
    secs = None
    headers = getattr(getattr(e, "response", None), "headers", None) or {}
    try:
        secs = float(headers.get("retry-after"))
    except (TypeError, ValueError):
        m = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", str(e))
        if m:
            secs = int(m.group(1) or 0) * 60 + float(m.group(2))
    if secs is None:
        secs = 10.0                       # a rate limit without a hint: a short pause
    secs += 1.0                           # a little margin past the reset
    return secs if secs <= RATE_LIMIT_MAX_WAIT_S else None


def _skip_reason(e: Exception) -> str:
    """Plain-words reason for a skipped fact-check."""
    if _is_rate_limit(e):
        if _is_daily_limit(e):
            return "Groq's free daily limit is used up; it resets within a day"
        return "Groq's free per-minute limit was still busy after waiting; try again in a minute"
    from backend.services.friendly_errors import friendly_error
    return friendly_error(e) or type(e).__name__


def fact_check_summary(summary: str, context: str) -> dict:
    """
    Check every claim in `summary` against the transcript `context` it was written
    from, and delete anything the video never actually says.

    Returns {"summary": str, "status": "clean"|"revised"|"flagged"|"skipped",
             "checked": int, "removed": [{"claim", "reason"}], "kept": [{"claim", "reason"}],
             "reason": str, **usage}.
      removed - unsupported statements that were deleted from the summary
      kept    - unsupported statements the checker found but that could not be located
                in the text to delete, so they are still in the summary (shown as a warning)
    Never raises: on any failure the original summary is returned with status "skipped".
    """
    def _result(text: str, status: str, usage: dict, **kw) -> dict:
        return {"summary": text, "status": status, "checked": kw.get("checked", 0),
                "removed": kw.get("removed", []), "kept": kw.get("kept", []),
                "reason": kw.get("reason", ""), **usage}

    system_prompt = (
        "You are a strict fact-checker. You are given a transcript of a video (spoken lines "
        "plus [VISUAL ...] lines describing the screen) and a summary written from it. "
        "Find statements in the summary that the transcript does not support. Respond with JSON only."
    )
    user_prompt = f"""TRANSCRIPT:
{context}

SUMMARY TO CHECK:
{summary}

Go through the factual statements in the summary. A statement is SUPPORTED only if the transcript says it
or it is a plain restatement of what was said. It is UNSUPPORTED if it is a guess (words like "likely",
"probably", "implying", "implies"), a calculation or conclusion the speakers never stated, or outside
knowledge that is not in the transcript.

Return STRICT JSON with exactly this shape:
{{"claims_checked": <int>,
  "unsupported": [{{"quote": "...", "reason": "..."}}]}}

For each unsupported statement, "quote" must be copied EXACTLY, character for character, from the summary
above: the whole bullet if the whole bullet is unsupported, or only the unsupported clause if just part of
a bullet is. "reason" is one short sentence. If every statement is supported, "unsupported" is an empty list.
Output JSON only — no prose, no markdown fences."""

    usage = _no_usage()

    def ask() -> dict:
        """One check request, waiting out per-minute rate limits (the wait counts as time taken)."""
        nonlocal usage
        waits = 0
        while True:
            try:
                return _complete(
                    [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
                    step="fact-check",
                    max_retries=0,
                    temperature=0.0,
                    max_tokens=4000,
                    response_format={"type": "json_object"},
                    # A fact-check needs little "thinking"; low effort is faster and leaves token
                    # budget for the answer instead of exhausting it on reasoning.
                    extra_body={"reasoning_effort": FACT_CHECK_EFFORT},
                )
            except Exception as e:  # noqa: BLE001
                wait = _rate_limit_wait(e)
                if wait is None or waits >= RATE_LIMIT_MAX_WAITS:
                    raise
                waits += 1
                print(f"[FactCheck] Groq rate limit — waiting {wait:.0f}s, then trying again ({waits}/{RATE_LIMIT_MAX_WAITS})")
                _sleep(wait)
                usage = _add_usage(usage, {**_no_usage(), "latency_ms": int(wait * 1000)})

    try:
        data = None
        for attempt in (1, 2):
            try:
                res = ask()
            except Exception as e:  # noqa: BLE001
                # A refused (rate-limited) request was never processed; anything else was.
                if not _is_rate_limit(e):
                    usage = _add_usage(usage, {**_no_usage(), "requests": 1})
                # Sometimes the model spends its whole budget thinking and writes no JSON at all
                # (Groq answers 400 json_validate_failed). That is random, so try once more.
                if attempt == 1 and "json_validate_failed" in str(e):
                    continue
                raise
            usage = _add_usage(usage, {k: res[k] for k in USAGE_KEYS})
            data = _parse_json_object(res["text"])
            if data is not None:
                break
        if data is None:
            return _result(summary, "skipped", usage, reason="the checker's answer could not be read")

        try:
            checked = max(0, int(data.get("claims_checked") or 0))
        except (TypeError, ValueError):
            checked = 0
        items = []
        for item in data.get("unsupported") or []:
            if isinstance(item, dict):
                quote = str(item.get("quote") or item.get("claim") or "").strip()
                why = str(item.get("reason", "")).strip()
            else:
                quote, why = str(item).strip(), ""
            if quote:
                items.append({"claim": quote, "reason": why})

        if not items:
            return _result(summary, "clean", usage, checked=checked)

        new_summary, found = _remove_quotes(summary, [i["claim"] for i in items])
        if not new_summary.strip():
            new_summary = NOTHING_BACKED_TEXT
        removed = [i for i, ok in zip(items, found) if ok]
        kept = [i for i, ok in zip(items, found) if not ok]
        if removed:
            return _result(new_summary, "revised", usage, checked=checked, removed=removed, kept=kept)
        return _result(summary, "flagged", usage, checked=checked, kept=kept)

    except Exception as e:  # noqa: BLE001 - the fact-check must never break the summary
        print(f"[FactCheck] skipped ({type(e).__name__}: {e})")
        return _result(summary, "skipped", usage, reason=_skip_reason(e))


def fact_check_for(summary: str, segments: list[dict], pause_time: float,
                   visual_segments: list[dict] | None = None) -> dict:
    """Fact-check a summary that was written earlier, rebuilding the same context it came from."""
    context = _build_context(segments, visual_segments, pause_time)
    return fact_check_summary(summary, context)


def summarize_with_check(
    segments: list[dict],
    pause_time: float,
    visual_segments: list[dict] | None = None,
    fact_check: bool = True,
) -> dict:
    """
    Summary plus (optionally) a second AI pass that removes unsupported claims.

    Returns {"summary", "fact_check": dict|None, "prompt_tokens", "completion_tokens",
             "latency_ms", "model", "empty"}.
    """
    raw = _summarize_raw(segments, pause_time, visual_segments)
    usage = {k: raw[k] for k in USAGE_KEYS}
    if raw["empty"] or not fact_check:
        return {"summary": raw["text"], "fact_check": None, "empty": raw["empty"], **usage}

    fc = fact_check_summary(raw["text"], raw["context"])
    usage = _add_usage(usage, {k: fc.pop(k) for k in USAGE_KEYS})
    summary = fc.pop("summary")
    return {"summary": summary, "fact_check": fc, "empty": False, **usage}


def _build_indexed_context(
    segments: list[dict],
    visual_segments: list[dict] | None,
    pause_time: float,
) -> tuple[str, dict[int, dict]]:
    """
    Like _build_context, but every line is numbered ("[L12 03:27] text") so the model
    can say which lines an answer came from. Returns (text, {line_number: line_info}).
    """
    rows: list[tuple[float, int, str, str]] = []
    for s in segments:
        if s["start"] <= pause_time:
            rows.append((s["start"], 0, "spoken", s["text"]))
    for v in (visual_segments or []):
        if v["start"] <= pause_time:
            rows.append((v["start"], 1, "visual", f"{v['label']}: {v['description']}"))
    rows.sort(key=lambda r: (r[0], r[1]))

    out: list[str] = []
    index: dict[int, dict] = {}
    for n, (start, _o, kind, text) in enumerate(rows, 1):
        ts = _format_timestamp(start)
        tag = f"VISUAL {ts}" if kind == "visual" else ts
        out.append(f"[L{n} {tag}] {text}")
        index[n] = {"start": float(start), "time": ts, "text": text, "kind": kind}
    return "\n".join(out), index


# The model is asked to end with "SOURCES: 12, 15" on its own line, but in practice it often
# puts it at the end of the answer's last line instead — so match it anywhere on a line, and
# accept it only if what follows really is just line numbers (or "none").
_SOURCES_TAIL = re.compile(r"(?im)[ \t>*_-]*\bsources?\s*:[ \t]*([^\n]*)$")
_ONLY_REFS = re.compile(r"(?i)\s*(?:none|n/?a|(?:\[?\s*L?\d+\s*\]?[\s,;&]*(?:and\b)?\s*)+)\s*[.*_]*\s*")
_INLINE_REF = re.compile(r"\s*\[L\d+[^\]]*\]")
MAX_SOURCES = 5


def _split_answer_and_sources(raw: str, index: dict[int, dict]) -> tuple[str, list[dict]]:
    """Separate the answer from its trailing 'SOURCES: 12, 15' marker and look the lines up."""
    answer = raw or ""
    numbers: list[int] = []
    # Walk the candidates from the end; the last one that is purely line numbers is the marker.
    for m in reversed(list(_SOURCES_TAIL.finditer(answer))):
        starts_a_line = m.start() == 0 or answer[m.start() - 1] == "\n"
        # On its own line the marker is trusted as-is; mid-sentence it must be just numbers/"none".
        if starts_a_line or _ONLY_REFS.fullmatch(m.group(1)):
            numbers = [int(x) for x in re.findall(r"\d+", m.group(1))]
            answer = answer[:m.start()] + answer[m.end():]
            break
    answer = _INLINE_REF.sub("", answer).strip()

    sources: list[dict] = []
    seen: set[int] = set()
    for n in numbers:
        if n in index and n not in seen:
            seen.add(n)
            line = index[n]
            sources.append({
                "start": line["start"], "time": line["time"], "kind": line["kind"],
                "text": line["text"][:220],
            })
        if len(sources) >= MAX_SOURCES:
            break
    sources.sort(key=lambda x: x["start"])
    return answer, sources


NO_ANSWER_TEXT = "The video doesn't mention this, so I can't answer it from the video."


def chat_with_sources(
    question: str,
    segments: list[dict],
    pause_time: float,
    chat_history: list[dict] | None = None,
    visual_segments: list[dict] | None = None,
) -> dict:
    """
    Answer a question from the transcript and report which transcript lines the answer used.

    Returns {"answer": str, "sources": [{"start","time","kind","text"}], "prompt_tokens",
             "completion_tokens", "latency_ms", "model"}.
    """
    # Consider both spoken and on-screen visual content up to the pause point.
    watched_segments = [s for s in segments if s["start"] <= pause_time]
    watched_visuals = [v for v in (visual_segments or []) if v["start"] <= pause_time]

    if not watched_segments and not watched_visuals:
        return {"answer": "There's no transcript content available up to this point to answer your question.",
                "sources": [], **_no_usage()}

    # Numbered chronological transcript (spoken + on-screen visuals)
    transcript_text, index = _build_indexed_context(segments, visual_segments, pause_time)
    time_str = _format_timestamp(pause_time)

    system_prompt = (
        "You are an AI tutor helping a student understand a YouTube video. "
        "The transcript contains spoken lines plus lines marked VISUAL that "
        "describe what is shown on screen (slides, diagrams, on-screen text). "
        "Every line starts with a tag like [L12 03:27]; L12 is the line number. "
        "Answer the student's question based ONLY on this transcript content, using "
        "both spoken and visual information. If the answer is not clearly found, say so honestly. "
        "A question about this conversation itself (for example, what the student asked or what "
        "you answered earlier) is answered from the earlier messages; facts about the video still "
        "come only from the transcript. "
        "Write in plain, simple text like a helpful friend explaining something. "
        "Do NOT use markdown, asterisks, hashes, bullet dashes, or HTML tags. "
        "Use short paragraphs. If listing points, write them as: 1. First point. 2. Second point. "
        "Never mention line numbers or tags inside the answer itself. "
        "After the answer, add ONE final line in exactly this form: SOURCES: 12, 15 "
        "listing the numbers of the transcript lines your answer is based on (at most 5, the most "
        "relevant ones). If the answer is not in the transcript, write: SOURCES: none"
    )

    # Build messages
    messages = [{"role": "system", "content": system_prompt}]

    # Add context as the first user message
    context_msg = f"""Here is the transcript of the video the student has watched (from start to {time_str}):

{transcript_text}

Please answer questions based on this transcript content."""

    messages.append({"role": "user", "content": context_msg})
    messages.append({
        "role": "assistant",
        "content": "I've read through the transcript. I'm ready to answer your questions about the video content. Go ahead!",
    })

    # Add chat history
    if chat_history:
        for msg in chat_history:
            messages.append({
                "role": msg["role"],
                "content": msg["content"],
            })

    # Add the current question
    messages.append({"role": "user", "content": question})

    res = _complete(messages, step="chat-answer", temperature=0.4, max_tokens=1024)
    answer, sources = _split_answer_and_sources(res["text"], index)
    if not answer.strip():
        # The model sometimes writes only "SOURCES: none" for an off-topic question.
        # Don't show that marker (or a blank bubble): say it in words.
        answer = (NO_ANSWER_TEXT if not sources
                  else "Here is the part of the video that covers this; see the sources below.")
    return {
        "answer": answer,
        "sources": sources,
        "prompt_tokens": res["prompt_tokens"],
        "completion_tokens": res["completion_tokens"],
        "latency_ms": res["latency_ms"],
        "model": res["model"],
        "requests": res["requests"],
    }


def chat_with_context(
    question: str,
    segments: list[dict],
    pause_time: float,
    chat_history: list[dict] | None = None,
    visual_segments: list[dict] | None = None,
) -> str:
    """Answer text only (see chat_with_sources for the version that also returns sources)."""
    return chat_with_sources(question, segments, pause_time, chat_history, visual_segments)["answer"]


# ── checking a chat answer against the lines it cites ────────────────────────
# A second, small AI request after the answer is on screen. The checker sees only the
# cited lines (plus the line before and after each, for context), not the whole
# transcript, so it stays cheap and inside Groq's per-minute token limit.

SUPPORT_SCORES = {"supported": 1.0, "partly": 0.5, "unsupported": 0.0}
SUPPORT_MAX_WAITS = 1          # wait out at most one per-minute rate limit (≤ 65 s)


def _cited_lines(sources: list[dict], segments: list[dict], pause_time: float,
                 visual_segments: list[dict] | None) -> str:
    """The cited transcript lines, each with its neighbours; cited ones are marked '*'."""
    _text, index = _build_indexed_context(segments, visual_segments, pause_time)
    wanted = {(round(float(s.get("start", -1)), 3), s.get("kind")) for s in sources or []}
    cited = [n for n, line in index.items() if (round(line["start"], 3), line["kind"]) in wanted]
    show = sorted({m for n in cited for m in (n - 1, n, n + 1) if m in index})
    out, prev = [], None
    for n in show:
        if prev is not None and n != prev + 1:
            out.append("…")
        line = index[n]
        tag = f"VISUAL {line['time']}" if line["kind"] == "visual" else line["time"]
        out.append(f"{'*' if n in cited else ' '} [{tag}] {line['text']}")
        prev = n
    return "\n".join(out)


def check_answer_support(question: str, answer: str, sources: list[dict], segments: list[dict],
                         pause_time: float, visual_segments: list[dict] | None = None) -> dict:
    """
    Is a chat answer backed by the transcript lines it cites?

    Returns {"status": "supported"|"partly"|"unsupported"|"no_sources"|"skipped",
             "score": 1.0|0.5|0.0|None, "unsupported": [str], "reason": str, **usage}.
    "no_sources" = the answer cites no lines (usually "the video doesn't say"), so there
    is nothing to check and no request is made. Never raises.
    """
    usage = _no_usage()

    def result(status: str, **kw) -> dict:
        return {"status": status, "score": SUPPORT_SCORES.get(status),
                "unsupported": kw.get("unsupported", []), "reason": kw.get("reason", ""), **usage}

    lines = _cited_lines(sources, segments, pause_time, visual_segments) if sources else ""
    if not lines:
        return result("no_sources", reason="the answer cites no transcript lines")

    system_prompt = (
        "You check whether an answer about a video is backed by the transcript lines it cites. "
        "Judge only against the lines given, never outside knowledge. Respond with JSON only."
    )
    user_prompt = f"""QUESTION:
{question}

ANSWER:
{answer}

TRANSCRIPT LINES THE ANSWER CITES (lines marked * are cited; the others are the lines just
before and after, for context; VISUAL lines describe what is on screen):
{lines}

Decide:
- "supported": every factual statement in the answer is said in these lines, or is a plain restatement of them.
- "partly": the main point is backed by these lines, but some statements are not.
- "unsupported": the main point is not in these lines.

Return STRICT JSON with exactly this shape:
{{"verdict": "supported" or "partly" or "unsupported",
  "unsupported": ["short quote from the answer that the lines do not back", ...],
  "reason": "one short sentence"}}
"unsupported" is an empty list when the verdict is "supported". Output JSON only."""

    messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]
    try:
        data = None
        for attempt in (1, 2):
            waits = 0
            while True:
                try:
                    res = _complete(messages, step="support-check", max_retries=0, temperature=0.0,
                                    max_tokens=1500, response_format={"type": "json_object"},
                                    extra_body={"reasoning_effort": FACT_CHECK_EFFORT})
                    break
                except Exception as e:  # noqa: BLE001
                    wait = _rate_limit_wait(e)
                    if wait is not None and waits < SUPPORT_MAX_WAITS:
                        waits += 1
                        print(f"[SupportCheck] Groq rate limit — waiting {wait:.0f}s, then trying again")
                        _sleep(wait)
                        usage = _add_usage(usage, {**_no_usage(), "latency_ms": int(wait * 1000)})
                        continue
                    if not _is_rate_limit(e):
                        usage = _add_usage(usage, {**_no_usage(), "requests": 1})
                    if attempt == 1 and "json_validate_failed" in str(e):
                        res = None
                        break
                    raise
            if res is None:
                continue
            usage = _add_usage(usage, {k: res[k] for k in USAGE_KEYS})
            data = _parse_json_object(res["text"])
            if data is not None:
                break
        if data is None:
            return result("skipped", reason="the checker's answer could not be read")

        verdict = str(data.get("verdict") or "").strip().lower()
        if verdict not in SUPPORT_SCORES:
            return result("skipped", reason="the checker gave no clear verdict")
        quotes = [str(q).strip() for q in (data.get("unsupported") or []) if str(q).strip()]
        return result(verdict, unsupported=quotes[:5] if verdict != "supported" else [],
                      reason=str(data.get("reason") or "").strip())

    except Exception as e:  # noqa: BLE001 - the check must never break the chat
        print(f"[SupportCheck] skipped ({type(e).__name__}: {e})")
        return result("skipped", reason=_skip_reason(e))


def generate_study_notes(
    segments: list[dict],
    visual_segments: list[dict] | None = None,
    pause_time: float | None = None,
    video_title: str = "",
) -> dict:
    """
    Produce a study-notes structure for the PDF export.

    Scope: if pause_time is set (>0), only content up to that point is used;
    otherwise the whole video is used.

    Returns:
        {
          "title": str,
          "key_takeaways": [str, ...],
          "sections": [{"timestamp": float, "heading": str, "note": str}, ...],
        }
    Sections correspond one-to-one to the (scoped) visual moments so each maps
    to an extracted screenshot. Falls back to a valid structure on any failure.
    """
    visual_segments = visual_segments or []
    segs = segments or []

    if pause_time and pause_time > 0:
        segs = [s for s in segs if s["start"] <= pause_time]
        scope_visuals = [v for v in visual_segments if v["start"] <= pause_time]
    else:
        scope_visuals = list(visual_segments)

    scope_visuals = sorted(scope_visuals, key=lambda v: float(v.get("start", 0)))
    segs_sorted = sorted(segs, key=lambda s: float(s.get("start", 0)))

    # Build "units" — the timeline points each section is anchored to.
    # Prefer the real visual moments (so sections match extracted frames); when a
    # video has no visuals but does have speech, chunk the transcript into topic
    # windows so we still produce proper text notes.
    units: list[dict] = []
    if scope_visuals:
        for i, v in enumerate(scope_visuals):
            w_start = float(v["start"])
            w_end = float(scope_visuals[i + 1]["start"]) if i + 1 < len(scope_visuals) else float("inf")
            spoken = " ".join(
                s.get("text", "") for s in segs_sorted
                if (w_start - 0.5) <= float(s.get("start", 0)) < w_end
            ).strip()
            units.append({
                "start": w_start,
                "heading": str(v.get("label", "scene")).title(),
                "shown_on_screen": v.get("description", ""),
                "narration": spoken,
            })
    elif segs_sorted:
        n_chunks = min(14, max(4, len(segs_sorted) // 8))
        size = max(1, len(segs_sorted) // n_chunks)
        for c in range(0, len(segs_sorted), size):
            chunk = segs_sorted[c:c + size]
            units.append({
                "start": float(chunk[0].get("start", 0)),
                "heading": "Topic",
                "shown_on_screen": "",
                "narration": " ".join(s.get("text", "") for s in chunk).strip(),
            })

    if not units:
        return {"title": "Study Notes", "key_takeaways": [], "sections": []}

    def _fallback() -> dict:
        return {
            "title": "Study Notes",
            "key_takeaways": [],
            "sections": [
                {
                    "timestamp": float(u["start"]),
                    "heading": u["heading"],
                    "note": (u["narration"][:500] or u["shown_on_screen"]),
                }
                for u in units
            ],
        }

    # Numbered list for the model. Keep narration compact — Groq's free tier allows
    # 8,000 tokens a minute including the reserved answer, so the request must fit.
    def _moments(narration_cap: int) -> list[dict]:
        return [
            {
                "index": i,
                "timestamp": round(float(u["start"]), 1),
                "shown_on_screen": u["shown_on_screen"],
                "narration": u["narration"][:narration_cap],
            }
            for i, u in enumerate(units)
        ]

    def _section_for(i: int, enrich: dict) -> dict:
        u = units[i]
        e = enrich.get(i, {})
        fallback_note = (u["narration"][:500] if u["narration"] else "") or u["shown_on_screen"]
        return {
            "timestamp": float(u["start"]),
            "heading": e.get("heading") or u["heading"],
            "note": e.get("note") or fallback_note,
        }

    # A film scene turned into "study notes" got invented lessons ("Long-Term Family
    # Planning…"). So the model first decides what kind of video it is and, for a story,
    # writes plain scene notes instead.
    system_prompt = (
        "You write notes from a video. For each on-screen moment you are given the narration "
        "spoken during it and a description of what is shown. First decide what KIND of video "
        "it is: a LESSON (lecture, tutorial, explainer, course, talk, how-to, review, news "
        "analysis — something meant to teach or inform) or a STORY (film or TV scenes, drama, "
        "comedy, music video, vlog, gameplay — entertainment). For a lesson, write study notes "
        "that TEACH the concept and explain what each visual shows. For a story, write plain "
        "scene notes: what happens, who is involved, what they say or decide — NEVER invent "
        "lessons, morals or concepts the video does not teach. Respond with JSON only."
    )
    title_line = f"Video title: {video_title}\n\n" if video_title else ""

    def _user_prompt(moments: list[dict]) -> str:
        return f"""{title_line}The video's moments (each with its timestamp, what is shown on screen, and the narration spoken at that point):

{json.dumps(moments, ensure_ascii=False)}

Produce notes as STRICT JSON with exactly this shape:
{{"kind": "lesson" or "story", "title": "concise descriptive title", "key_takeaways": ["bullet", ...], "notes": [{{"index": <int>, "heading": "short heading", "note": "2-4 sentence note"}}]}}

If kind is "lesson", for each note:
- Explain the CONCEPT being taught at that moment, using the narration (the actual lesson — definitions, reasoning, formulas, steps).
- Then explain what the on-screen visual/diagram shows and what it indicates or demonstrates.
- Make it substantive and self-contained, like real revision notes — do NOT just say what appears on screen.
- key_takeaways: 4-6 crisp bullets capturing the most important points of the whole video.

If kind is "story", for each note:
- Say plainly what happens in that part: who is there, what they say or do, and how it moves the story on. A short quote from the narration is fine.
- Mention what is on screen only as part of the scene. No lessons, morals, "concepts" or analysis.
- heading: what happens (e.g. "Ravi leaves for college"), not a topic or theme.
- key_takeaways: 4-6 bullets with the main events in order.
- title: what the video is about (e.g. "Vettaikaaran — first 7 minutes, scene by scene"), not a theme.

Rules:
- Provide EXACTLY ONE notes entry for EACH index above, reusing the same index integers. Do not merge or skip indices.
- Output JSON only — no prose, no markdown fences."""

    def _ask(narration_cap: int):
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": _user_prompt(_moments(narration_cap))},
        ]
        settings = {"temperature": 0.3, "max_tokens": 3500, "response_format": {"type": "json_object"}}
        with tracing.observe("study-notes", as_type="generation", model=MODEL, input=messages,
                             model_parameters=_model_params(settings),
                             metadata={"narration_cap": narration_cap}) as gen:
            response = _get_client().chat.completions.create(model=MODEL, messages=messages, **settings)
            pt, ct = _usage(response)
            gen.update(output=response.choices[0].message.content,
                       usage_details={"input": pt, "output": ct},
                       cost_details={"total": _groq_cost(pt, ct)})
            return response

    try:
        try:
            response = _ask(500)
        except Exception as e:  # noqa: BLE001
            # Too big for the per-minute token limit (some scripts, e.g. Tamil, use many
            # tokens per character): retry once with shorter narration extracts.
            if "413" not in str(e) and "too large" not in str(e).lower():
                raise
            print("[Notes] Request too large for Groq; retrying with shorter narration")
            response = _ask(200)
        data = json.loads(response.choices[0].message.content)

        # Map the model's per-index enrichment back onto the real moments.
        enrich: dict[int, dict] = {}
        for n in data.get("notes", []) or []:
            try:
                idx = int(n.get("index"))
            except (TypeError, ValueError):
                continue
            enrich[idx] = {
                # the model sometimes numbers headings ("Scene 0 – …"); keep only the topic
                "heading": re.sub(r"^(?:scene|moment|section|index)\s*\d+\s*[–—:.-]\s*", "",
                                  str(n.get("heading", "")).strip(), flags=re.IGNORECASE),
                "note": str(n.get("note", "")).strip(),
            }

        sections = [_section_for(i, enrich) for i in range(len(units))]

        return {
            "title": str(data.get("title") or "Study Notes").strip() or "Study Notes",
            "kind": "story" if str(data.get("kind", "")).strip().lower() == "story" else "lesson",
            "key_takeaways": [str(k).strip() for k in (data.get("key_takeaways") or []) if str(k).strip()],
            "sections": sections,
        }

    except Exception as e:  # noqa: BLE001 - notes generation must not hard-fail
        print(f"[Notes] Groq notes generation failed ({type(e).__name__}: {e}); using fallback")
        from backend.services.friendly_errors import friendly_error
        why = friendly_error(e) or f"the AI could not write the notes ({type(e).__name__})"
        return {**_fallback(), "problem": why}

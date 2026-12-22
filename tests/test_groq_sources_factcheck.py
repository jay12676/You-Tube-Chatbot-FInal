"""Chat sources + summary fact-check (Groq mocked)."""
import json
from types import SimpleNamespace

from backend.services import groq_service as gs

SEGS = [
    {"text": "We have 30 outlets in Haryana", "start": 10.0, "end": 12.0},
    {"text": "Launched in December 2015", "start": 20.0, "end": 22.0},
    {"text": "Later we expand", "start": 300.0, "end": 302.0},   # after the pause point
]
VIS = [{"start": 15.0, "end": 16.0, "label": "text", "description": "Outlets: 30"}]


def _client(*replies, usage=(1000, 100)):
    """Fake Groq client that returns the given texts one after another and records prompts."""
    calls = []

    class _C:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    calls.append(kw)
                    text = replies[min(len(calls) - 1, len(replies) - 1)]
                    return SimpleNamespace(
                        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
                        usage=SimpleNamespace(prompt_tokens=usage[0], completion_tokens=usage[1]),
                    )
    return _C, calls


# ── sources ──────────────────────────────────────────────────────────────────

def test_indexed_context_numbers_lines_and_respects_pause():
    text, index = gs._build_indexed_context(SEGS, VIS, pause_time=60)
    assert "[L1 00:10] We have 30 outlets" in text
    assert "[L2 VISUAL 00:15] text: Outlets: 30" in text
    assert len(index) == 3 and "expand" not in text            # nothing after the pause point
    assert index[3]["time"] == "00:20" and index[2]["kind"] == "visual"


def test_chat_returns_answer_and_sources_and_usage(monkeypatch):
    client, calls = _client("They have 30 outlets.\nSOURCES: 1, 2")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.chat_with_sources("How many outlets?", SEGS, 60, [], VIS)
    assert r["answer"] == "They have 30 outlets."                # the SOURCES line is stripped
    assert [s["time"] for s in r["sources"]] == ["00:10", "00:15"]
    assert r["sources"][0]["text"].startswith("We have 30")
    assert (r["prompt_tokens"], r["completion_tokens"]) == (1000, 100) and r["model"]
    prompt = json.dumps(calls[0]["messages"])
    assert "[L1 00:10]" in prompt and "SOURCES:" in prompt


def test_chat_sources_ignore_unknown_lines_and_none(monkeypatch):
    client, _ = _client("Answer here [L2] ok.\nSources: 99, 2, 2, abc")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.chat_with_sources("q", SEGS, 60, [], VIS)
    assert r["answer"] == "Answer here ok."                      # inline [L2] reference removed
    assert [s["time"] for s in r["sources"]] == ["00:15"]        # 99 invalid, 2 de-duplicated

    client, _ = _client("It is not in the video.\nSOURCES: none")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    assert gs.chat_with_sources("q", SEGS, 60, [], VIS)["sources"] == []

    client, _ = _client("No sources line at all.")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.chat_with_sources("q", SEGS, 60, [], VIS)
    assert r["answer"] == "No sources line at all." and r["sources"] == []


def test_sources_marker_at_the_end_of_the_same_line(monkeypatch):
    """Seen with the real model: 'answer text. SOURCES: 1, 2' on ONE line."""
    cases = {
        "They have 30 outlets. SOURCES: 1, 2": "They have 30 outlets.",
        "They have 30 outlets. Sources: L1 and L2": "They have 30 outlets.",
        "They have 30 outlets.  **SOURCES: 1, 2**": "They have 30 outlets.",
        "They have 30 outlets.\n\nSOURCES: [L1], [L2].": "They have 30 outlets.",
    }
    for raw, want in cases.items():
        client, _ = _client(raw)
        monkeypatch.setattr(gs, "_get_client", lambda c=client: c)
        r = gs.chat_with_sources("q", SEGS, 60, [], VIS)
        assert r["answer"].rstrip("*").strip() == want, raw
        assert [s["time"] for s in r["sources"]] == ["00:10", "00:15"], raw


def test_the_word_sources_inside_a_real_sentence_is_not_cut(monkeypatch):
    client, _ = _client("Their sources: milk and flour from local farms.\nSOURCES: 1")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.chat_with_sources("q", SEGS, 60, [], VIS)
    assert r["answer"] == "Their sources: milk and flour from local farms."
    assert [s["time"] for s in r["sources"]] == ["00:10"]

    client, _ = _client("It is not in the video. SOURCES: none")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.chat_with_sources("q", SEGS, 60, [], VIS)
    assert r["answer"] == "It is not in the video." and r["sources"] == []


def test_chat_with_context_still_returns_plain_text(monkeypatch):
    client, _ = _client("Plain answer.\nSOURCES: 1")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    assert gs.chat_with_context("q", SEGS, 60) == "Plain answer."


def test_chat_with_nothing_watched_makes_no_ai_call(monkeypatch):
    client, calls = _client("x")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.chat_with_sources("q", SEGS, pause_time=1.0, visual_segments=[])
    assert "no transcript content" in r["answer"].lower() and r["sources"] == [] and calls == []


# ── fact-check ───────────────────────────────────────────────────────────────

SUMMARY = (
    "**Summary (0:00 – 3:52)**\n\n"
    "- **30 outlets** across Haryana, Punjab, Delhi and NCR.\n"
    "- Mention of sales split: **28 % online** (implies a growing e‑commerce channel).\n"
    "- 100 % vegetarian positioning taps a large, underserved market in India’s pizza segment.\n"
    "- Launched in December 2015."
)


def _fc(payload):
    return payload if isinstance(payload, str) else json.dumps(payload)


def test_fact_check_deletes_the_unsupported_bullet_and_clause(monkeypatch):
    client, calls = _client(_fc({"claims_checked": 5, "unsupported": [
        # whole bullet, quoted with different markdown / dash / apostrophe than the summary
        {"quote": "100 % vegetarian positioning taps a large, underserved market in India's pizza segment.",
         "reason": "never said"},
        # only a clause inside a bullet
        {"quote": "implies a growing e-commerce channel", "reason": "an inference"},
    ]}))
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.fact_check_summary(SUMMARY, "[00:10] We have 30 outlets")
    assert r["status"] == "revised" and r["checked"] == 5 and r["kept"] == []
    assert "underserved" not in r["summary"]                              # bullet gone
    assert "implies" not in r["summary"] and "()" not in r["summary"]     # clause gone, no empty brackets
    assert "Mention of sales split: **28 % online**" in r["summary"]      # the supported part stays
    assert "30 outlets" in r["summary"] and "December 2015" in r["summary"]
    assert [x["reason"] for x in r["removed"]] == ["never said", "an inference"]
    kw = calls[0]
    assert kw["response_format"] == {"type": "json_object"} and kw["temperature"] == 0.0
    assert kw["extra_body"] == {"reasoning_effort": gs.FACT_CHECK_EFFORT}


def test_fact_check_clean_returns_the_original_text_untouched(monkeypatch):
    client, _ = _client(_fc({"claims_checked": 4, "unsupported": []}))
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.fact_check_summary(SUMMARY, "ctx")
    assert r["status"] == "clean" and r["summary"] == SUMMARY and r["checked"] == 4


def test_fact_check_flags_quotes_it_cannot_find_and_changes_nothing(monkeypatch):
    client, _ = _client(_fc({"claims_checked": 4, "unsupported": [
        {"quote": "a sentence that is nowhere in the summary at all", "reason": "r1"},
        {"quote": "short", "reason": "too short to delete safely"}]}))
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.fact_check_summary(SUMMARY, "ctx")
    assert r["status"] == "flagged" and r["summary"] == SUMMARY and r["removed"] == []
    assert [k["reason"] for k in r["kept"]] == ["r1", "too short to delete safely"]


def test_fact_check_partial_success_keeps_the_rest_listed(monkeypatch):
    client, _ = _client(_fc({"claims_checked": 4, "unsupported": [
        {"quote": "Launched in December 2015.", "reason": "pretend"},
        {"quote": "something that is not in the text anywhere", "reason": "r"}]}))
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.fact_check_summary(SUMMARY, "ctx")
    assert r["status"] == "revised" and len(r["removed"]) == 1 and len(r["kept"]) == 1
    assert "December 2015" not in r["summary"]


def test_fact_check_never_breaks_the_summary(monkeypatch):
    client, _ = _client("this is not json at all")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.fact_check_summary(SUMMARY, "ctx")
    assert r["status"] == "skipped" and r["summary"] == SUMMARY

    def boom():
        raise RuntimeError("rate limited")
    monkeypatch.setattr(gs, "_get_client", boom)
    r = gs.fact_check_summary(SUMMARY, "ctx")
    assert r["status"] == "skipped" and r["summary"] == SUMMARY and r["reason"] == "RuntimeError"


def test_fact_check_retries_once_when_the_model_writes_no_json(monkeypatch):
    """Seen live: Groq sometimes answers 400 json_validate_failed (empty output). Retry once."""
    state = {"n": 0}

    class _C:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    state["n"] += 1
                    if state["n"] == 1:
                        raise RuntimeError("Error code: 400 - json_validate_failed, failed_generation: ''")
                    return SimpleNamespace(
                        choices=[SimpleNamespace(message=SimpleNamespace(
                            content=json.dumps({"claims_checked": 2, "unsupported": []})))],
                        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5))
    monkeypatch.setattr(gs, "_get_client", lambda: _C)
    r = gs.fact_check_summary(SUMMARY, "ctx")
    assert r["status"] == "clean" and state["n"] == 2 and r["checked"] == 2

    state["n"] = 0
    def always_fail(**kw):
        state["n"] += 1
        raise RuntimeError("json_validate_failed")
    _C.chat.completions.create = staticmethod(always_fail)
    r = gs.fact_check_summary(SUMMARY, "ctx")
    assert r["status"] == "skipped" and r["summary"] == SUMMARY and state["n"] == 2   # one retry, then give up


def test_unreadable_json_is_retried_once_and_usage_is_added_up(monkeypatch):
    client, calls = _client("not json", _fc({"claims_checked": 1, "unsupported": []}))
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.fact_check_summary(SUMMARY, "ctx")
    assert r["status"] == "clean" and len(calls) == 2 and r["prompt_tokens"] == 2000


def test_fenced_json_is_accepted(monkeypatch):
    client, _ = _client("```json\n" + _fc({"claims_checked": 1, "unsupported": []}) + "\n```")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    assert gs.fact_check_summary(SUMMARY, "ctx")["status"] == "clean"


def test_summarize_with_check_adds_up_usage_and_can_be_turned_off(monkeypatch):
    client, calls = _client("- 30 outlets in Haryana.\n- Prices will probably rise next year, analysts say.",
                            _fc({"claims_checked": 2, "unsupported": [
                                {"quote": "Prices will probably rise next year, analysts say.", "reason": "guess"}]}))
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.summarize_with_check(SEGS, 60, VIS, fact_check=True)
    assert r["summary"] == "- 30 outlets in Haryana." and r["fact_check"]["status"] == "revised"
    assert r["prompt_tokens"] == 2000 and r["completion_tokens"] == 200 and len(calls) == 2

    client, calls = _client("RAW " + SUMMARY)
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.summarize_with_check(SEGS, 60, VIS, fact_check=False)
    assert r["summary"].startswith("RAW") and r["fact_check"] is None and len(calls) == 1

    r = gs.summarize_with_check(SEGS, 1.0, [], fact_check=True)          # nothing watched yet
    assert r["summary"] == gs.EMPTY_SUMMARY and r["fact_check"] is None and len(calls) == 1


def test_groq_requests_are_counted(monkeypatch):
    # chat: one request
    client, _ = _client("Answer.\nSOURCES: 1")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    assert gs.chat_with_sources("Q?", SEGS, 60, [], VIS)["requests"] == 1

    # fact-checked summary: the summary + the check = 2, and the count stays out of fact_check
    client, calls = _client("- 30 outlets.", _fc({"claims_checked": 1, "unsupported": []}))
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.summarize_with_check(SEGS, 60, VIS, fact_check=True)
    assert r["requests"] == 2 == len(calls) and "requests" not in r["fact_check"]

    # unreadable check retried once: 3
    client, calls = _client("- 30 outlets.", "not json", _fc({"claims_checked": 1, "unsupported": []}))
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    assert gs.summarize_with_check(SEGS, 60, VIS)["requests"] == 3 == len(calls)

    # fact-check off: 1
    client, _ = _client("- 30 outlets.")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    assert gs.summarize_with_check(SEGS, 60, VIS, fact_check=False)["requests"] == 1


def test_a_failed_check_request_is_still_counted(monkeypatch):
    def create(**kw):
        raise RuntimeError("json_validate_failed")
    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(gs, "_get_client", lambda: fake)
    r = gs.fact_check_summary(SUMMARY, "ctx")
    assert r["status"] == "skipped" and r["requests"] == 2           # both attempts were sent


class _RateLimit(Exception):
    status_code = 429


def _flaky_client(errors, reply):
    """Raises each error in turn, then answers with `reply`."""
    state = {"n": 0}

    def create(**kw):
        state["n"] += 1
        if state["n"] <= len(errors):
            raise errors[state["n"] - 1]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))],
                               usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5))
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    client.with_options = lambda **kw: client
    return client, state


def test_rate_limit_wait_reads_groqs_hint():
    assert gs._rate_limit_wait(_RateLimit("Rate limit reached ... Please try again in 7.5s.")) == 8.5
    assert gs._rate_limit_wait(_RateLimit("Please try again in 1m30s")) is None         # 91s > cap
    assert gs._rate_limit_wait(_RateLimit("Please try again in 1m2s")) == 63.0
    assert gs._rate_limit_wait(_RateLimit("Limit on tokens per day (TPD) ... try again in 3s")) is None
    assert gs._rate_limit_wait(RuntimeError("something else")) is None
    assert gs._rate_limit_wait(_RateLimit("busy")) == 11.0                              # no hint


def test_fact_check_waits_out_a_rate_limit_then_succeeds(monkeypatch):
    slept = []
    monkeypatch.setattr(gs, "_sleep", slept.append)
    client, state = _flaky_client([_RateLimit("try again in 20s"), _RateLimit("try again in 4s")],
                                  _fc({"claims_checked": 3, "unsupported": []}))
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.fact_check_summary(SUMMARY, "ctx")
    assert r["status"] == "clean" and slept == [21.0, 5.0] and state["n"] == 3
    assert r["requests"] == 1                       # refused requests were never processed
    assert r["latency_ms"] >= 26000                 # the waiting is part of the time taken


def test_fact_check_gives_up_on_a_daily_limit_without_waiting(monkeypatch):
    slept = []
    monkeypatch.setattr(gs, "_sleep", slept.append)
    client, _ = _flaky_client([_RateLimit("Limit on requests per day (RPD): try again in 9h")], "{}")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.fact_check_summary(SUMMARY, "ctx")
    assert r["status"] == "skipped" and slept == [] and "daily" in r["reason"]


def test_fact_check_stops_waiting_after_the_limit(monkeypatch):
    slept = []
    monkeypatch.setattr(gs, "_sleep", slept.append)
    client, state = _flaky_client([_RateLimit("try again in 2s")] * 10, "{}")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.fact_check_summary(SUMMARY, "ctx")
    assert r["status"] == "skipped" and "per-minute" in r["reason"]
    assert len(slept) == gs.RATE_LIMIT_MAX_WAITS and r["summary"] == SUMMARY


def test_fact_check_for_rebuilds_the_summary_context(monkeypatch):
    client, calls = _client(_fc({"claims_checked": 1, "unsupported": []}))
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.fact_check_for("- 30 outlets.", SEGS, 60, VIS)
    prompt = json.dumps(calls[0]["messages"], ensure_ascii=False)
    assert r["status"] == "clean" and "30 outlets in Haryana" in prompt and "expand" not in prompt

"""Checking a chat answer against the transcript lines it cites (Groq mocked)."""
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend import main
from backend.services import groq_service as gs
from backend.services import storage

SEGS = [
    {"text": "Welcome to the class", "start": 0.0, "end": 2.0},
    {"text": "We have 30 outlets in Haryana", "start": 10.0, "end": 12.0},
    {"text": "Launched in December 2015", "start": 20.0, "end": 22.0},
    {"text": "Next we talk about pricing", "start": 40.0, "end": 42.0},
    {"text": "Prices start at 99 rupees", "start": 50.0, "end": 52.0},
    {"text": "Later we expand", "start": 300.0, "end": 302.0},   # after the pause point
]
VIS = [{"start": 15.0, "end": 16.0, "label": "text", "description": "Outlets: 30"}]
SOURCE_OUTLETS = {"start": 10.0, "time": "00:10", "kind": "spoken", "text": "We have 30 outlets in Haryana"}


class _RateLimit(Exception):
    status_code = 429


def _client(*replies, errors=()):
    """Fake Groq client: raises each error in turn, then answers with the replies in order."""
    calls = []

    def create(**kw):
        calls.append(kw)
        if len(calls) <= len(errors):
            raise errors[len(calls) - 1]
        text = replies[min(len(calls) - len(errors) - 1, len(replies) - 1)]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
                               usage=SimpleNamespace(prompt_tokens=300, completion_tokens=40))
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    client.with_options = lambda **kw: client
    return client, calls


def _verdict(verdict, unsupported=(), reason="ok"):
    return json.dumps({"verdict": verdict, "unsupported": list(unsupported), "reason": reason})


def test_cited_lines_come_with_their_neighbours_and_are_marked():
    text = gs._cited_lines([SOURCE_OUTLETS], SEGS, 60, VIS)
    lines = text.split("\n")
    assert lines == ["  [00:00] Welcome to the class",
                     "* [00:10] We have 30 outlets in Haryana",
                     "  [VISUAL 00:15] text: Outlets: 30"]
    # two cited lines far apart: a gap marker between them, nothing after the pause point
    far = gs._cited_lines([SOURCE_OUTLETS, {"start": 50.0, "kind": "spoken"}], SEGS, 60, VIS)
    assert "…" in far and "* [00:50] Prices start at 99 rupees" in far and "expand" not in far


def test_an_answer_without_sources_is_not_sent_to_the_ai(monkeypatch):
    def boom():
        raise AssertionError("no AI request expected")
    monkeypatch.setattr(gs, "_get_client", boom)
    r = gs.check_answer_support("q", "The video doesn't say.", [], SEGS, 60, VIS)
    assert r["status"] == "no_sources" and r["score"] is None and r["requests"] == 0
    # sources that point at nothing in the transcript count as none
    r = gs.check_answer_support("q", "a", [{"start": 999.0, "kind": "spoken"}], SEGS, 60, VIS)
    assert r["status"] == "no_sources"


def test_verdicts_become_scores(monkeypatch):
    for verdict, score in (("supported", 1.0), ("partly", 0.5), ("unsupported", 0.0)):
        client, calls = _client(_verdict(verdict, ["in 2016"], reason="why"))
        monkeypatch.setattr(gs, "_get_client", lambda c=client: c)
        r = gs.check_answer_support("How many outlets?", "30 outlets, opened in 2016.",
                                    [SOURCE_OUTLETS], SEGS, 60, VIS)
        assert (r["status"], r["score"], r["reason"]) == (verdict, score, "why")
        # a "supported" answer never lists unsupported quotes
        assert r["unsupported"] == ([] if verdict == "supported" else ["in 2016"])
        assert (r["prompt_tokens"], r["completion_tokens"], r["requests"]) == (300, 40, 1)
    prompt = calls[0]["messages"][1]["content"]
    assert "* [00:10] We have 30 outlets" in prompt and "30 outlets, opened in 2016." in prompt
    assert "Prices" not in prompt                       # only the cited lines and neighbours
    assert calls[0]["response_format"] == {"type": "json_object"} and calls[0]["temperature"] == 0.0


def test_unreadable_or_unclear_checker_answers_are_skipped(monkeypatch):
    client, calls = _client("not json", "still not json")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.check_answer_support("q", "a", [SOURCE_OUTLETS], SEGS, 60, VIS)
    assert r["status"] == "skipped" and r["score"] is None and len(calls) == 2 and r["requests"] == 2

    client, _ = _client(_verdict("maybe"))
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    assert gs.check_answer_support("q", "a", [SOURCE_OUTLETS], SEGS, 60, VIS)["status"] == "skipped"


def test_waits_out_one_rate_limit_then_succeeds(monkeypatch):
    slept = []
    monkeypatch.setattr(gs, "_sleep", slept.append)
    client, calls = _client(_verdict("supported"), errors=[_RateLimit("try again in 20s")])
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.check_answer_support("q", "a", [SOURCE_OUTLETS], SEGS, 60, VIS)
    assert r["status"] == "supported" and slept == [21.0] and len(calls) == 2
    assert r["requests"] == 1 and r["latency_ms"] >= 21000     # the refused request isn't counted


def test_gives_up_on_a_second_rate_limit_or_a_daily_limit(monkeypatch):
    slept = []
    monkeypatch.setattr(gs, "_sleep", slept.append)
    client, _ = _client("{}", errors=[_RateLimit("try again in 2s")] * 5)
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.check_answer_support("q", "a", [SOURCE_OUTLETS], SEGS, 60, VIS)
    assert r["status"] == "skipped" and len(slept) == 1 and "per-minute" in r["reason"]

    slept.clear()
    client, _ = _client("{}", errors=[_RateLimit("Limit on requests per day (RPD): try again in 9h")])
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.check_answer_support("q", "a", [SOURCE_OUTLETS], SEGS, 60, VIS)
    assert r["status"] == "skipped" and slept == [] and "daily" in r["reason"]


def test_a_crashing_checker_never_raises(monkeypatch):
    client, _ = _client("{}", errors=[RuntimeError("network down")])
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = gs.check_answer_support("q", "a", [SOURCE_OUTLETS], SEGS, 60, VIS)
    assert r["status"] == "skipped" and r["requests"] == 1


# ── the API ──────────────────────────────────────────────────────────────────

api = TestClient(main.app)


def test_chat_returns_its_audit_row_and_the_check_is_added_to_it(monkeypatch):
    monkeypatch.setattr(main, "chat_with_sources", lambda **kw: {
        "answer": "30 outlets.", "sources": [SOURCE_OUTLETS], "prompt_tokens": 1000,
        "completion_tokens": 50, "latency_ms": 900, "model": "m", "requests": 1})
    chat = api.post("/api/chat", json={"question": "How many outlets?", "segments": SEGS,
                                       "pause_time": 60, "video_id": "vid1"}).json()
    assert chat["event_id"] and chat["trace_id"] is None        # tracing is off in tests

    monkeypatch.setattr(main, "check_answer_support", lambda *a: {
        "status": "partly", "score": 0.5, "unsupported": ["in 2016"], "reason": "date not said",
        "prompt_tokens": 300, "completion_tokens": 40, "latency_ms": 700, "model": "m", "requests": 1})
    r = api.post("/api/chat/check", json={
        "question": "How many outlets?", "answer": "30 outlets.", "sources": [SOURCE_OUTLETS],
        "segments": SEGS, "pause_time": 60, "event_id": chat["event_id"]})
    assert r.status_code == 200
    assert r.json()["support"] == {"status": "partly", "score": 0.5, "unsupported": ["in 2016"],
                                   "reason": "date not said"}

    row = storage.query_events(kind="chat")[0]
    assert row["extra"]["support"]["status"] == "partly"
    assert (row["prompt_tokens"], row["completion_tokens"]) == (1300, 90)   # the check's tokens added
    assert row["latency_ms"] == 900                                         # …but not its time


def test_check_without_sources_adds_no_usage(monkeypatch):
    event_id = storage.log_event("chat", question="q", answer="Not in the video.", prompt_tokens=10,
                                 completion_tokens=5, model="m", requests=1)
    r = api.post("/api/chat/check", json={"question": "q", "answer": "Not in the video.",
                                          "sources": [], "segments": SEGS, "pause_time": 60,
                                          "event_id": event_id})
    assert r.json()["support"]["status"] == "no_sources"
    row = storage.query_events(kind="chat")[0]
    assert row["extra"]["support"]["status"] == "no_sources" and row["prompt_tokens"] == 10

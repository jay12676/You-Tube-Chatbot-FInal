"""Langfuse tracing: off without keys, never breaks the app, and records the right steps.

The recording tests use the real Langfuse library with an in-memory exporter, so
nothing is sent over the network."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.services import groq_service as gs
from backend.services import tracing

api = TestClient(main.app)
SEGS = [{"text": "We have 30 outlets in Haryana", "start": 10.0, "end": 12.0}]
SOURCE = {"start": 10.0, "time": "00:10", "kind": "spoken", "text": "We have 30 outlets in Haryana"}


def _groq(*replies):
    calls = []

    def create(**kw):
        calls.append(kw)
        text = replies[min(len(calls) - 1, len(replies) - 1)]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
                               usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=100))
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    client.with_options = lambda **kw: client
    return client, calls


# ── off / safe ───────────────────────────────────────────────────────────────

def test_without_keys_tracing_is_off(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    monkeypatch.setattr(tracing, "_ready", False)
    assert not tracing.enabled()
    with tracing.observe("x", new_trace=True, input={"a": 1}) as t:
        t.update(output="fine")                     # no-op, no error
    assert t.trace_id is None
    tracing.score(None, "s", 1.0)                   # no-op
    tracing.flush()


def test_the_switch_turns_tracing_off_even_with_keys(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-x")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-x")
    monkeypatch.setenv("LANGFUSE_TRACING", "off")
    monkeypatch.setattr(tracing, "_ready", False)
    assert not tracing.enabled()


def test_errors_in_the_app_still_reach_the_caller():
    with pytest.raises(ValueError):
        with tracing.observe("x"):
            raise ValueError("real problem")


class _BrokenLangfuse:
    def start_as_current_observation(self, **kw):
        raise RuntimeError("langfuse is down")

    def create_score(self, **kw):
        raise RuntimeError("langfuse is down")


def test_a_broken_langfuse_never_breaks_a_request(monkeypatch):
    tracing.use_client(_BrokenLangfuse())
    client, _ = _groq("They have 30 outlets.\nSOURCES: 1")
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    r = api.post("/api/chat", json={"question": "How many?", "segments": SEGS, "pause_time": 60})
    assert r.status_code == 200 and r.json()["answer"] == "They have 30 outlets."
    tracing.score("abc", "s", 1.0)                  # swallowed too


# ── recording, with the real library ─────────────────────────────────────────

@pytest.fixture(scope="module")
def _recorder():
    # Langfuse keeps one set-up per key for the whole process, so the client and its
    # in-memory exporter are made once and cleared between tests.
    from langfuse import Langfuse
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    lf = Langfuse(public_key="pk-lf-test", secret_key="sk-lf-test", base_url="http://127.0.0.1:9",
                  span_exporter=exporter)
    return lf, exporter


@pytest.fixture
def recorded(_recorder):
    lf, exporter = _recorder
    lf.flush()
    exporter.clear()
    scores = []
    lf.create_score = lambda **kw: scores.append(kw)          # keep scores off the network
    tracing.use_client(lf)

    def spans():
        lf.flush()
        return {s.name: s for s in exporter.get_finished_spans()}
    yield SimpleNamespace(spans=spans, scores=scores, exporter=exporter)
    tracing.use_client(None)
    exporter.clear()


def _attr(span, key):
    return dict(span.attributes).get(key)


def test_a_question_and_its_check_form_one_trace_with_a_score(monkeypatch, recorded):
    client, _ = _groq("They have 30 outlets.\nSOURCES: 1",
                      json.dumps({"verdict": "supported", "unsupported": [], "reason": "line 1 says 30"}))
    monkeypatch.setattr(gs, "_get_client", lambda: client)

    chat = api.post("/api/chat", json={"question": "How many outlets?", "segments": SEGS,
                                       "pause_time": 60, "sid": "browser-1", "video_id": "vid1"}).json()
    trace_id = chat["trace_id"]
    assert trace_id and len(trace_id) == 32

    check = api.post("/api/chat/check", json={
        "question": "How many outlets?", "answer": chat["answer"], "sources": chat["sources"],
        "segments": SEGS, "pause_time": 60, "event_id": chat["event_id"], "trace_id": trace_id,
        "trace_span_id": chat["trace_span_id"]}).json()
    assert check["support"]["status"] == "supported"

    spans = recorded.spans()
    assert {"chat", "chat-answer", "support-check"} <= set(spans)
    root, answer, checker = spans["chat"], spans["chat-answer"], spans["support-check"]
    # all three steps belong to the same trace
    assert {format(s.context.trace_id, "032x") for s in (root, answer, checker)} == {trace_id}
    assert answer.parent.span_id == root.context.span_id
    # the check is nested INSIDE the 'chat' step (not a second top-level step), and keeps
    # the trace's name, so Langfuse shows one row per question
    assert chat["trace_span_id"] == format(root.context.span_id, "016x")
    assert checker.parent.span_id == root.context.span_id
    assert _attr(checker, "langfuse.trace.name") == "chat"
    assert not _attr(checker, "langfuse.internal.as_root")         # not flagged as a new top-level step
    assert not _attr(checker, "langfuse.internal.is_app_root")
    assert _attr(root, "langfuse.internal.is_app_root")            # …while 'chat' still is the root
    # the trace is grouped by browser session and tagged with the video
    assert _attr(root, "session.id") == "browser-1"
    assert _attr(root, "langfuse.trace.name") == "chat"
    assert json.loads(_attr(root, "langfuse.trace.metadata.video_id")) == "vid1"
    # the AI step records model, tokens and cost
    assert _attr(answer, "langfuse.observation.type") == "generation"
    assert json.loads(_attr(answer, "langfuse.observation.usage_details")) == {"input": 1000, "output": 100}
    assert json.loads(_attr(answer, "langfuse.observation.cost_details"))["total"] > 0
    assert _attr(checker, "langfuse.observation.type") == "evaluator"
    # and the verdict is saved as a score on the trace
    assert recorded.scores == [{"trace_id": trace_id, "name": "answer_supported", "value": 1.0,
                                "comment": "supported: line 1 says 30", "data_type": "NUMERIC"}]


def test_a_failed_step_is_marked_as_an_error(recorded):
    with pytest.raises(RuntimeError):
        with tracing.observe("load-video", new_trace=True):
            raise RuntimeError("YouTube said no")
    span = recorded.spans()["load-video"]
    assert _attr(span, "langfuse.observation.level") == "ERROR"
    assert "YouTube said no" in _attr(span, "langfuse.observation.status_message")


def test_summary_fact_check_score_is_the_share_of_backed_claims(recorded):
    main._score_fact_check("t1", {"status": "revised", "checked": 8, "removed": [{"claim": "x"}],
                                  "kept": [{"claim": "y"}]})
    main._score_fact_check("t2", {"status": "clean", "checked": 5})
    main._score_fact_check("t3", {"status": "skipped", "reason": "limit"})      # no score
    assert [(s["trace_id"], s["name"], s["value"]) for s in recorded.scores] == [
        ("t1", "summary_supported", 0.75), ("t2", "summary_supported", 1.0)]


def test_the_summary_fact_check_is_nested_inside_the_summary(monkeypatch, recorded):
    client, _ = _groq("- They have 30 outlets.", json.dumps({"claims_checked": 1, "unsupported": []}))
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    summ = api.post("/api/summarize", json={"segments": SEGS, "pause_time": 60, "fact_check": False,
                                            "video_id": "vid1", "sid": "browser-1"}).json()
    api.post("/api/fact_check", json={"summary": summ["summary"], "segments": SEGS, "pause_time": 60,
                                      "event_id": summ["event_id"], "trace_id": summ["trace_id"],
                                      "trace_span_id": summ["trace_span_id"]})
    spans = recorded.spans()
    root, check = spans["summary"], spans["fact-check"]
    assert check.parent.span_id == root.context.span_id
    assert format(check.context.trace_id, "032x") == summ["trace_id"]
    assert _attr(check, "langfuse.trace.name") == "summary"
    assert [(s["name"], s["value"]) for s in recorded.scores] == [("summary_supported", 1.0)]

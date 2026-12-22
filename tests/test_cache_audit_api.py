"""Saved-copy cache, sources, fact-check and the audit trail, through the HTTP API."""
import time

from fastapi.testclient import TestClient

import backend.main as main
from backend.services import storage

client = TestClient(main.app)
VID = "dQw4w9WgXcQ"
URL = f"https://www.youtube.com/watch?v={VID}"
VISUAL = {"start": 2.0, "end": 4.0, "label": "slide", "description": "Intro"}


def _fake_pipeline(monkeypatch, visuals=(VISUAL,)):
    """Fake the slow network parts and count how often they are really called."""
    calls = {"info": 0, "captions": 0, "vision": 0}

    def info(url):
        calls["info"] += 1
        return {"id": VID, "title": "Never Gonna", "duration": 100, "thumbnail": "th"}

    def captions(vid):
        calls["captions"] += 1
        return {"segments": [{"text": "नमस्ते", "start": 0.0, "end": 1.0}], "words": [],
                "full_text": "नमस्ते", "detected_language": "hi"}

    async def vision(url, duration):
        calls["vision"] += 1
        return {"segments": list(visuals), "latency_ms": 5,
                "usage": {"provider": "gemini", "model": "gemini-x", "input_tokens": 9000, "output_tokens": 500}}

    monkeypatch.setattr(main, "extract_video_info", info)
    monkeypatch.setattr(main, "get_youtube_captions", captions)
    monkeypatch.setattr(main, "analyze_video_visuals_detailed", vision)
    return calls


def test_second_transcribe_is_served_from_the_saved_copy(monkeypatch):
    calls = _fake_pipeline(monkeypatch)
    first = client.post("/api/transcribe", json={"url": URL}).json()
    assert first["from_cache"] is False and calls == {"info": 1, "captions": 1, "vision": 1}

    second = client.post("/api/transcribe", json={"url": URL}).json()
    assert second["from_cache"] is True and second["cached_at"]
    assert calls == {"info": 1, "captions": 1, "vision": 1}          # nothing was fetched again
    assert second["segments"] == first["segments"] and second["visual_segments"] == first["visual_segments"]
    assert second["title"] == "Never Gonna" and second["detected_language"] == "hi"
    assert second["segments"][0]["text"] == "नमस्ते"
    kinds = [e["kind"] for e in storage.query_events()]
    assert "transcribe" in kinds and "cache_hit" in kinds


def test_refresh_ignores_the_saved_copy(monkeypatch):
    calls = _fake_pipeline(monkeypatch)
    client.post("/api/transcribe", json={"url": URL})
    r = client.post("/api/transcribe", json={"url": URL, "refresh": True}).json()
    assert r["from_cache"] is False and calls["info"] == 2 and calls["vision"] == 2


def test_expired_copy_is_transcribed_again(monkeypatch):
    calls = _fake_pipeline(monkeypatch)
    client.post("/api/transcribe", json={"url": URL})
    real = time.time
    monkeypatch.setattr(storage.time, "time", lambda: real() + 31 * 86400)
    r = client.post("/api/transcribe", json={"url": URL}).json()
    assert r["from_cache"] is False and calls["info"] == 2


def test_missing_visuals_are_retried_but_not_every_time(monkeypatch):
    calls = _fake_pipeline(monkeypatch, visuals=())                  # Gemini found nothing
    client.post("/api/transcribe", json={"url": URL})
    assert calls["vision"] == 1

    client.post("/api/transcribe", json={"url": URL})                # within the hour: no retry
    assert calls["vision"] == 1

    real = time.time
    monkeypatch.setattr(storage.time, "time", lambda: real() + 2 * 3600)
    again = client.post("/api/transcribe", json={"url": URL}).json() # an hour later: retry once
    assert again["from_cache"] is True and calls["vision"] == 2 and calls["info"] == 1


def test_a_broken_database_never_breaks_transcription(monkeypatch):
    calls = _fake_pipeline(monkeypatch)
    monkeypatch.setattr(storage, "DB_PATH", "Z:/definitely/not/a/folder/app.db")
    r = client.post("/api/transcribe", json={"url": URL})
    assert r.status_code == 200 and r.json()["from_cache"] is False and calls["info"] == 1


def test_chat_and_summary_are_logged_with_sources_and_cost(monkeypatch):
    monkeypatch.setattr(main, "chat_with_sources", lambda **kw: {
        "answer": "About 30.", "sources": [{"start": 207.0, "time": "03:27", "kind": "spoken", "text": "30 outlets"}],
        "prompt_tokens": 2000, "completion_tokens": 100, "latency_ms": 900, "model": "gpt-oss"})
    monkeypatch.setattr(main, "summarize_with_check", lambda *a, **k: {
        "summary": "S", "empty": False, "prompt_tokens": 3000, "completion_tokens": 200, "latency_ms": 2500,
        "model": "gpt-oss", "fact_check": {"status": "revised", "checked": 4, "removed": [{"claim": "c", "reason": "r"}]}})
    ctx = {"sid": "abc", "video_id": VID, "video_title": "Never Gonna"}
    seg = [{"text": "a", "start": 0.0, "end": 1.0}]
    r = client.post("/api/chat", json={"question": "How many outlets?", "segments": seg, "pause_time": 5.0, **ctx})
    assert r.json()["sources"][0]["time"] == "03:27"
    r = client.post("/api/summarize", json={"segments": seg, "pause_time": 5.0, **ctx})
    assert r.json()["fact_check"]["status"] == "revised"

    rows = client.get("/api/audit").json()["events"]
    chat = next(e for e in rows if e["kind"] == "chat")
    assert chat["question"] == "How many outlets?" and chat["sources"][0]["text"] == "30 outlets"
    assert chat["video_title"] == "Never Gonna" and chat["latency_ms"] == 900 and chat["cost_usd"] > 0
    summ = next(e for e in rows if e["kind"] == "summary")
    assert summ["extra"]["fact_check"]["checked"] == 4 and summ["prompt_tokens"] == 3000


def test_audit_endpoints_filter_stats_and_clear(monkeypatch):
    storage.log_event("chat", video_id="v1", video_title="Pizza", question="Outlets?", answer="30",
                      latency_ms=500, prompt_tokens=100, completion_tokens=10)
    storage.log_event("summary", video_id="v2", video_title="Other", answer="x", latency_ms=1500)
    assert len(client.get("/api/audit").json()["events"]) == 2
    assert [e["kind"] for e in client.get("/api/audit", params={"kind": "chat"}).json()["events"]] == ["chat"]
    assert len(client.get("/api/audit", params={"q": "pizza"}).json()["events"]) == 1
    stats = client.get("/api/audit/stats").json()
    assert stats["total"] == 2 and stats["avg_latency_ms"] == 1000 and stats["retention_days"] > 0
    assert client.delete("/api/audit").json() == {"deleted": 2}
    assert client.get("/api/audit").json()["events"] == []


def test_cache_endpoints_list_and_forget(monkeypatch):
    _fake_pipeline(monkeypatch)
    client.post("/api/transcribe", json={"url": URL})
    listed = client.get("/api/cache").json()
    assert [v["video_id"] for v in listed["videos"]] == [VID] and listed["ttl_days"] > 0
    assert client.delete(f"/api/cache/{VID}").json() == {"deleted": True}
    assert client.get("/api/cache").json()["videos"] == []
    assert client.delete(f"/api/cache/{VID}").json() == {"deleted": False}


def test_transcribe_logs_gemini_tokens_and_captions_are_free(monkeypatch):
    _fake_pipeline(monkeypatch)
    client.post("/api/transcribe", json={"url": URL})
    ev = storage.query_events(kind="transcribe")[0]
    assert [u["provider"] for u in ev["usage"]] == ["gemini"]          # captions: no Deepgram row
    assert ev["prompt_tokens"] == 9000 and ev["completion_tokens"] == 500
    assert ev["cost_usd"] == storage.usage_cost("gemini", 9000, 500, model="gemini-x") and ev["latency_ms"] is not None
    assert ev["extra"]["transcript_source"] == "captions"

    client.post("/api/transcribe", json={"url": URL})                # saved copy: nothing used
    hit = storage.query_events(kind="cache_hit")[0]
    assert hit["usage"] == [] and hit["cost_usd"] is None


def test_deepgram_minutes_are_logged_when_there_are_no_captions(monkeypatch):
    _fake_pipeline(monkeypatch)
    monkeypatch.setattr(main, "get_youtube_captions", lambda vid: None)
    monkeypatch.setattr(main, "download_audio", lambda url, vid: "missing-audio.m4a")

    async def deepgram(path):
        return {"segments": [{"text": "hello", "start": 0.0, "end": 1.0}], "words": [],
                "full_text": "hello", "detected_language": "en", "audio_seconds": 600.0}

    monkeypatch.setattr(main, "transcribe_audio", deepgram)
    assert client.post("/api/transcribe", json={"url": URL}).status_code == 200
    ev = storage.query_events(kind="transcribe")[0]
    dg = next(u for u in ev["usage"] if u["provider"] == "deepgram")
    expected = storage.usage_cost("deepgram", audio_seconds=600.0, model=main.DEEPGRAM_MODEL)
    assert dg["audio_seconds"] == 600.0 and abs(dg["cost_usd"] - expected) < 1e-9
    stats = storage.event_stats()["by_provider"]
    assert stats["deepgram"]["audio_seconds"] == 600.0 and stats["gemini"]["input_tokens"] == 9000


def test_summary_then_separate_fact_check_updates_the_same_audit_row(monkeypatch):
    monkeypatch.setattr(main, "summarize_with_check", lambda *a, **k: {
        "summary": "- A\n- B made up", "fact_check": None, "empty": False, "prompt_tokens": 3000,
        "completion_tokens": 200, "latency_ms": 2000, "model": "m", "requests": 1})
    monkeypatch.setattr(main, "fact_check_for", lambda summary, segs, pause, vis: {
        "summary": "- A", "status": "revised", "checked": 2, "removed": [{"claim": "B made up", "reason": "x"}],
        "kept": [], "reason": "", "prompt_tokens": 3500, "completion_tokens": 100, "latency_ms": 9000,
        "model": "m", "requests": 1})
    seg = [{"text": "A", "start": 0.0, "end": 1.0}]
    s = client.post("/api/summarize", json={"segments": seg, "pause_time": 5, "fact_check": False,
                                            "video_id": VID, "video_title": "T"}).json()
    assert s["event_id"] and s["fact_check"] is None

    r = client.post("/api/fact_check", json={"summary": s["summary"], "segments": seg, "pause_time": 5,
                                             "event_id": s["event_id"]}).json()
    assert r["summary"] == "- A" and r["fact_check"]["status"] == "revised"
    assert "prompt_tokens" not in r["fact_check"]

    ev = storage.query_events(kind="summary")[0]
    assert ev["answer"] == "- A" and ev["extra"]["fact_check"]["status"] == "revised"
    assert ev["prompt_tokens"] == 6500 and ev["latency_ms"] == 11000
    assert sum(u["requests"] for u in ev["usage"]) == 2


def test_fact_check_without_an_audit_row_still_works(monkeypatch):
    monkeypatch.setattr(main, "fact_check_for", lambda *a: {
        "summary": "S", "status": "skipped", "checked": 0, "removed": [], "kept": [], "reason": "busy",
        "prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0, "model": "m", "requests": 0})
    r = client.post("/api/fact_check", json={"summary": "S", "segments": [], "pause_time": 1})
    assert r.status_code == 200 and r.json()["fact_check"]["status"] == "skipped"

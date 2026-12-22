"""Rate limits and other service errors become one plain sentence (and HTTP 429)."""
import json
import urllib.parse

from fastapi.testclient import TestClient

import backend.main as main
from backend.services.friendly_errors import friendly_error, is_limit


def _err(module, name, msg, status=None, url=None):
    cls = type(name, (Exception,), {"__module__": module})
    e = cls(msg)
    if status is not None:
        e.status_code = status
    if url:
        e.request = type("Req", (), {"url": url})()
        e.response = type("Resp", (), {"status_code": status})()
        del e.status_code
    return e


def test_groq_minute_and_daily_limits():
    minute = _err("groq._exceptions", "RateLimitError", "Rate limit reached ... tokens per minute (TPM)", 429)
    daily = _err("groq._exceptions", "RateLimitError", "Rate limit reached ... requests per day (RPD)", 429)
    assert "per-minute limit" in friendly_error(minute) and is_limit(minute)
    assert "daily limit is used up" in friendly_error(daily) and is_limit(daily)
    big = _err("groq._exceptions", "APIStatusError", "Request too large ... (TPM)", 413)
    assert "too big" in friendly_error(big) and is_limit(big)
    key = _err("groq._exceptions", "AuthenticationError", "Invalid API Key", 401)
    assert "GROQ_API_KEY" in friendly_error(key) and not is_limit(key)


def test_deepgram_youtube_and_gemini_limits():
    dg = _err("httpx", "HTTPStatusError", "Client error '402 Payment Required'", 402,
              url="https://api.deepgram.com/v1/listen")
    assert "run out of credit" in friendly_error(dg) and is_limit(dg)
    yt = _err("yt_dlp.utils", "DownloadError", "ERROR: Sign in to confirm you're not a bot")
    assert "YouTube is temporarily limiting" in friendly_error(yt) and is_limit(yt)
    gm = _err("google.genai.errors", "ClientError", "429 RESOURCE_EXHAUSTED quota exceeded", 429)
    assert "daily Gemini limit" in friendly_error(gm) and is_limit(gm)


def test_unknown_errors_are_left_alone():
    assert friendly_error(ValueError("boom")) is None and not is_limit(ValueError("boom"))


client = TestClient(main.app)


def test_summary_rate_limit_comes_back_as_429_with_plain_words(monkeypatch):
    def boom(*a, **k):
        raise _err("groq._exceptions", "RateLimitError", "Rate limit reached ... (TPM)", 429)
    monkeypatch.setattr(main, "summarize_with_check", boom)
    r = client.post("/api/summarize", json={"segments": [{"text": "a", "start": 0.0, "end": 1.0}],
                                            "pause_time": 5.0})
    assert r.status_code == 429
    assert r.json()["detail"].startswith("Groq's free per-minute limit is busy")


def test_chat_unknown_error_keeps_the_technical_message(monkeypatch):
    def boom(**k):
        raise RuntimeError("weird")
    monkeypatch.setattr(main, "chat_with_sources", boom)
    r = client.post("/api/chat", json={"question": "q", "segments": [], "pause_time": 1.0,
                                       "chat_history": []})
    assert r.status_code == 500 and r.json()["detail"] == "Chat failed: weird"


def test_export_says_why_notes_and_screenshots_are_missing(monkeypatch):
    monkeypatch.setattr(main, "extract_video_info", lambda url: {
        "id": "vid123", "title": "T", "duration": 100, "thumbnail": "x"})

    def blocked(vid):
        raise _err("yt_dlp.utils", "DownloadError", "HTTP Error 429: Too Many Requests")
    monkeypatch.setattr(main, "get_frame_stream_url", lambda vid: None)
    monkeypatch.setattr(main, "download_video", lambda url, vid: blocked(vid))
    monkeypatch.setattr(main, "generate_study_notes", lambda s, v, p=None, **k: {
        "title": "Study Notes", "key_takeaways": [], "sections": [],
        "problem": "Groq's free per-minute limit is busy (8,000 tokens a minute). Wait about a minute and try again."})
    monkeypatch.setattr(main, "build_study_notes_pdf", lambda n, f, m, s: b"%PDF-1.4 fake")
    r = client.post("/api/export_notes", json={
        "url": "https://youtu.be/vid123", "segments": [],
        "visual_segments": [{"start": 2.0, "end": 4.0, "label": "slide", "description": "d"}],
        "scope": "full", "pause_time": 0.0})
    assert r.status_code == 200
    notes = json.loads(urllib.parse.unquote(r.headers["X-Notices"]))
    assert "plain notes" in notes[0] and "per-minute limit" in notes[0]
    assert "no screenshots" in notes[1] and "YouTube is temporarily limiting" in notes[1]


def test_export_without_problems_sends_no_notices(monkeypatch):
    monkeypatch.setattr(main, "extract_video_info", lambda url: {
        "id": "vid123", "title": "T", "duration": 100, "thumbnail": "x"})
    monkeypatch.setattr(main, "get_frame_stream_url", lambda vid: "https://s/x.m3u8")
    monkeypatch.setattr(main, "extract_frames", lambda v, ts, d, max_frames=40, seek_at=None: {t: "f" for t in ts})
    monkeypatch.setattr(main, "generate_study_notes", lambda s, v, p=None, **k: {
        "title": "N", "key_takeaways": [], "sections": []})
    monkeypatch.setattr(main, "build_study_notes_pdf", lambda n, f, m, s: b"%PDF-1.4 fake")
    r = client.post("/api/export_notes", json={
        "url": "https://youtu.be/vid123", "segments": [],
        "visual_segments": [{"start": 2.0, "end": 4.0, "label": "slide", "description": "d"}],
        "scope": "full", "pause_time": 0.0})
    assert r.status_code == 200 and "X-Notices" not in r.headers

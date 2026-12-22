from fastapi.testclient import TestClient
import backend.main as main

client = TestClient(main.app)


def test_transcribe_includes_visual_segments(monkeypatch):
    monkeypatch.setattr(main, "extract_video_info", lambda url: {
        "id": "vid123", "title": "T", "duration": 100, "thumbnail": "x",
    })
    monkeypatch.setattr(main, "get_youtube_captions", lambda vid: {
        "segments": [{"text": "hi", "start": 0.0, "end": 1.0}],
        "words": [], "full_text": "hi", "detected_language": "en",
    })

    async def fake_vision(url, duration):
        return {"segments": [{"start": 2.0, "end": 4.0, "label": "slide", "description": "Intro"}],
                "usage": None, "latency_ms": 1}

    monkeypatch.setattr(main, "analyze_video_visuals_detailed", fake_vision)

    r = client.post("/api/transcribe", json={"url": "https://youtu.be/vid123"})
    assert r.status_code == 200
    body = r.json()
    assert body["visual_segments"] == [
        {"start": 2.0, "end": 4.0, "label": "slide", "description": "Intro", "frame": None}
    ]


def test_summarize_accepts_visual_segments(monkeypatch):
    monkeypatch.setattr(main, "summarize_with_check",
                        lambda segments, pause_time, visual_segments=None, fact_check=True:
                        {"summary": "SUMMARY", "fact_check": None, "empty": False,
                         "prompt_tokens": 10, "completion_tokens": 5, "latency_ms": 7, "model": "m"})
    r = client.post("/api/summarize", json={
        "segments": [{"text": "a", "start": 0.0, "end": 1.0}],
        "pause_time": 5.0,
        "visual_segments": [{"start": 1.0, "end": 2.0, "label": "slide", "description": "d"}],
    })
    assert r.status_code == 200
    assert r.json()["summary"] == "SUMMARY"


def test_chat_accepts_visual_segments(monkeypatch):
    monkeypatch.setattr(main, "chat_with_sources", lambda **kwargs: {
        "answer": "ANSWER", "sources": [{"start": 1.0, "time": "00:01", "kind": "spoken", "text": "a"}],
        "prompt_tokens": 10, "completion_tokens": 5, "latency_ms": 7, "model": "m"})
    r = client.post("/api/chat", json={
        "question": "what?",
        "segments": [{"text": "a", "start": 0.0, "end": 1.0}],
        "pause_time": 5.0,
        "chat_history": [],
        "visual_segments": [{"start": 1.0, "end": 2.0, "label": "slide", "description": "d"}],
    })
    assert r.status_code == 200
    assert r.json()["answer"] == "ANSWER"
    assert r.json()["sources"][0]["time"] == "00:01"

from fastapi.testclient import TestClient
import backend.main as main

client = TestClient(main.app)


def test_export_notes_returns_pdf(monkeypatch):
    monkeypatch.setattr(main, "extract_video_info", lambda url: {
        "id": "vid123", "title": "T", "duration": 100, "thumbnail": "x",
    })
    monkeypatch.setattr(main, "get_frame_stream_url", lambda vid: None)
    monkeypatch.setattr(main, "download_video", lambda url, vid: "fake.mp4")
    monkeypatch.setattr(main, "extract_frames", lambda video, ts, out_dir, max_frames=40, seek_at=None: {})
    monkeypatch.setattr(main, "generate_study_notes", lambda segments, visual_segments, pause_time=None, **k: {
        "title": "Notes", "key_takeaways": ["k"], "sections": [],
    })
    monkeypatch.setattr(main, "build_study_notes_pdf",
                        lambda notes, frames, meta, scope: b"%PDF-1.4 fake")

    r = client.post("/api/export_notes", json={
        "url": "https://youtu.be/vid123",
        "segments": [{"text": "a", "start": 0.0, "end": 1.0}],
        "visual_segments": [{"start": 2.0, "end": 4.0, "label": "slide", "description": "d"}],
        "scope": "full",
        "pause_time": 0.0,
    })
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")


def test_export_notes_degrades_when_video_download_fails(monkeypatch):
    monkeypatch.setattr(main, "extract_video_info", lambda url: {
        "id": "vid123", "title": "T", "duration": 100, "thumbnail": "x",
    })

    def boom(url, vid):
        raise RuntimeError("download blocked")

    monkeypatch.setattr(main, "get_frame_stream_url", lambda vid: None)
    monkeypatch.setattr(main, "download_video", boom)
    monkeypatch.setattr(main, "generate_study_notes", lambda segments, visual_segments, pause_time=None, **k: {
        "title": "Notes", "key_takeaways": [], "sections": [],
    })
    monkeypatch.setattr(main, "build_study_notes_pdf",
                        lambda notes, frames, meta, scope: b"%PDF-1.4 fake")

    r = client.post("/api/export_notes", json={
        "url": "https://youtu.be/vid123",
        "segments": [],
        "visual_segments": [{"start": 2.0, "end": 4.0, "label": "slide", "description": "d"}],
        "scope": "full",
        "pause_time": 0.0,
    })
    # screenshots are best-effort → still returns a PDF
    assert r.status_code == 200
    assert r.content.startswith(b"%PDF")


# ── screenshots: chunked stream first, full download only as a fallback ──────

def _export(monkeypatch, frames_for, stream="https://stream/x.m3u8", visuals=None,
            scope="full", pause=0.0):
    calls = {"download": 0, "sources": [], "seek_at": None}
    monkeypatch.setattr(main, "extract_video_info", lambda url: {
        "id": "vid123", "title": "T", "duration": 600, "thumbnail": "x",
    })
    monkeypatch.setattr(main, "get_frame_stream_url", lambda vid: stream)

    def download(url, vid):
        calls["download"] += 1
        return "fake.mp4"

    def extract(video, ts, out_dir, max_frames=40, seek_at=None):
        calls["sources"].append(video)
        calls["seek_at"] = seek_at
        return frames_for(video, ts)

    monkeypatch.setattr(main, "download_video", download)
    monkeypatch.setattr(main, "extract_frames", extract)
    monkeypatch.setattr(main, "generate_study_notes", lambda segments, visual_segments, pause_time=None, **k: {
        "title": "Notes", "key_takeaways": [], "sections": [],
    })
    monkeypatch.setattr(main, "build_study_notes_pdf",
                        lambda notes, frames, meta, scope: b"%PDF-1.4 fake")
    visuals = visuals or [
        {"start": 10.0, "end": 60.0, "label": "scene", "description": "a"},
        {"start": 100.0, "end": 160.0, "label": "scene", "description": "b"},
    ]
    r = client.post("/api/export_notes", json={
        "url": "https://youtu.be/vid123", "segments": [], "visual_segments": visuals,
        "scope": scope, "pause_time": pause,
    })
    assert r.status_code == 200
    return calls


def test_export_takes_screenshots_from_the_stream_without_downloading(monkeypatch):
    calls = _export(monkeypatch, lambda video, ts: {t: "f.jpg" for t in ts})
    assert calls["sources"] == ["https://stream/x.m3u8"]
    assert calls["download"] == 0


def test_export_downloads_the_video_when_the_stream_gives_too_few(monkeypatch):
    calls = _export(monkeypatch, lambda video, ts: {} if video.startswith("http") else {t: "f" for t in ts})
    assert calls["sources"] == ["https://stream/x.m3u8", "fake.mp4"]
    assert calls["download"] == 1


def test_export_downloads_the_video_when_there_is_no_stream(monkeypatch):
    calls = _export(monkeypatch, lambda video, ts: {t: "f" for t in ts}, stream=None)
    assert calls["sources"] == ["fake.mp4"]


def test_screenshot_uses_best_frame_but_never_past_the_pause(monkeypatch):
    visuals = [
        {"start": 10.0, "end": 60.0, "label": "scene", "description": "a", "frame": 42.0},
        {"start": 100.0, "end": 160.0, "label": "scene", "description": "b", "frame": 150.0},
        {"start": 170.0, "end": 200.0, "label": "scene", "description": "c"},
    ]
    calls = _export(monkeypatch, lambda video, ts: {t: "f" for t in ts},
                    visuals=visuals, scope="pause", pause=120.0)
    # 42 s is used; 150 s is after the 2:00 pause, so that moment keeps its start time
    assert calls["seek_at"] == {10.0: 42.0}

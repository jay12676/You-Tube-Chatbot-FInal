"""Regression tests for: per-session pause store, 1:1 notes/screenshot thinning,
Gemini 503 retry, yt-dlp JS-runtime detection, and Deepgram temp-dir cleanup."""

import asyncio
import os

import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.services import vision_service, youtube_service, deepgram_service

client = TestClient(main.app)


# ── per-session pause store ──────────────────────────────────────────────────

def test_pause_is_stored_per_session():
    client.post("/api/set_pause", json={"time": 10.0, "sid": "alice"})
    client.post("/api/set_pause", json={"time": 99.0, "sid": "bob"})
    assert client.get("/api/get_pause", params={"sid": "alice"}).json() == {"time": 10.0}
    assert client.get("/api/get_pause", params={"sid": "bob"}).json() == {"time": 99.0}


def test_pause_clear_and_default_session():
    client.post("/api/set_pause", json={"time": 5.0, "sid": "carol"})
    client.post("/api/set_pause", json={"time": None, "sid": "carol"})
    assert client.get("/api/get_pause", params={"sid": "carol"}).json() == {"time": None}
    # legacy callers without a sid still work
    client.post("/api/set_pause", json={"time": 7.0})
    assert client.get("/api/get_pause").json() == {"time": 7.0}


def test_pause_store_is_bounded():
    main._pause_store.clear()
    for i in range(main._MAX_SESSIONS + 25):
        client.post("/api/set_pause", json={"time": float(i), "sid": f"s{i}"})
    assert len(main._pause_store) == main._MAX_SESSIONS
    assert "s0" not in main._pause_store           # oldest evicted
    main._pause_store.clear()


# ── thinning keeps notes and screenshots 1:1 ─────────────────────────────────

def test_thin_moments_caps_and_dedupes():
    visuals = [{"start": float(t), "label": "scene", "description": "x"} for t in range(0, 200)]
    out = main._thin_moments(visuals, limit=40)
    assert len(out) == 40
    starts = [v["start"] for v in out]
    assert starts == sorted(starts)

    close = [{"start": 1.0}, {"start": 1.4}, {"start": 3.0}]
    assert [v["start"] for v in main._thin_moments(close)] == [1.0, 3.0]


def test_thin_moments_leaves_short_lists_alone():
    visuals = [{"start": 0.0}, {"start": 5.0}, {"start": 12.0}]
    assert main._thin_moments(visuals) == visuals


# ── Gemini retry ─────────────────────────────────────────────────────────────

def test_vision_retries_transient_503(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(vision_service, "_RETRY_DELAYS", (0, 0))
    calls = {"n": 0}

    def fake(_url, *_):
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("503 UNAVAILABLE. high demand")
        return '[{"timestamp": "00:05", "end": "00:09", "label": "slide", "description": "d"}]'

    monkeypatch.setattr(vision_service, "_call_gemini", fake)
    out = asyncio.run(vision_service.analyze_video_visuals("https://youtu.be/dQw4w9WgXcQ", 0))
    assert calls["n"] == 3 and len(out) == 1 and out[0]["start"] == 5.0


def test_vision_does_not_retry_quota_errors(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(vision_service, "_RETRY_DELAYS", (0, 0))
    calls = {"n": 0}

    def fake(_url, *_):
        calls["n"] += 1
        raise RuntimeError("429 RESOURCE_EXHAUSTED quota")

    monkeypatch.setattr(vision_service, "_call_gemini", fake)
    assert asyncio.run(vision_service.analyze_video_visuals("https://youtu.be/dQw4w9WgXcQ", 0)) == []
    assert calls["n"] == 1


# ── yt-dlp JS runtime (the cause of the 403 on media downloads) ──────────────

def test_ytdlp_enables_available_js_runtime(monkeypatch):
    monkeypatch.setattr(youtube_service.shutil, "which",
                        lambda name: "/usr/bin/node" if name == "node" else None)
    assert youtube_service._get_ydl_auth_opts()["js_runtimes"] == {"node": {}}


def test_ytdlp_no_runtime_means_no_option(monkeypatch):
    monkeypatch.setattr(youtube_service.shutil, "which", lambda name: None)
    assert "js_runtimes" not in youtube_service._get_ydl_auth_opts()


# ── Deepgram temp-dir cleanup on failure ─────────────────────────────────────

def test_deepgram_cleans_chunks_when_a_chunk_fails(monkeypatch, tmp_path):
    monkeypatch.setenv("DEEPGRAM_API_KEY", "k")
    audio = tmp_path / "a.m4a"
    audio.write_bytes(b"x" * 2048)
    chunk_dir = tmp_path / "chunks"
    chunk_dir.mkdir()
    (chunk_dir / "c0.m4a").write_bytes(b"x" * 2048)
    (chunk_dir / "c1.m4a").write_bytes(b"x" * 2048)

    monkeypatch.setattr(deepgram_service, "_split_audio",
                        lambda p, s: ([(str(chunk_dir / "c0.m4a"), 0.0),
                                       (str(chunk_dir / "c1.m4a"), 300.0)], str(chunk_dir)))

    async def boom(*a, **k):
        raise RuntimeError("deepgram down")

    monkeypatch.setattr(deepgram_service, "_transcribe_single_file", boom)
    with pytest.raises(RuntimeError):
        asyncio.run(deepgram_service.transcribe_audio(str(audio)))
    assert not os.path.exists(chunk_dir)

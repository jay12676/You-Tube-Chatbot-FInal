"""What the user is told when YouTube blocks captions, speech-to-text fails, or Gemini
is out of quota — and that a good saved transcript is never replaced by a worse one."""
from fastapi.testclient import TestClient

import backend.main as main
from backend.services import storage
from backend.services.caption_service import CaptionsBlocked

client = TestClient(main.app)

GOOD = {"segments": [{"text": f"line {i} " * 5, "start": float(i), "end": i + 1.0} for i in range(50)],
        "words": [], "detected_language": "ta"}
GOOD["full_text"] = " ".join(s["text"] for s in GOOD["segments"])
JUNK = {"segments": [{"text": "Halo,", "start": 900.0, "end": 900.5}],
        "words": [{"word": "Halo", "start": 900.0, "end": 900.5}],
        "full_text": "Halo,", "detected_language": "id", "audio_seconds": 1192.0}


def _setup(monkeypatch, *, captions, deepgram=JUNK, vision=None, duration=1192):
    seen = {}
    monkeypatch.setattr(main, "extract_video_info", lambda url: {
        "id": "vidTamil001", "title": "Film", "duration": duration, "thumbnail": "x"})

    def caps(vid):
        if isinstance(captions, Exception):
            raise captions
        return captions
    monkeypatch.setattr(main, "get_youtube_captions", caps)
    monkeypatch.setattr(main, "download_audio", lambda url, vid: "nonexistent.m4a")

    async def fake_deepgram(path):
        return dict(deepgram)
    monkeypatch.setattr(main, "transcribe_audio", fake_deepgram)

    async def fake_vision(url, d):
        seen["duration"] = d
        return vision or {"segments": [{"start": 0.0, "end": 30.0, "label": "scene", "description": "d"}],
                          "usage": None, "latency_ms": 1, "problem": None}
    monkeypatch.setattr(main, "analyze_video_visuals_detailed", fake_vision)
    return seen


def _load(refresh=True):
    r = client.post("/api/transcribe", json={"url": "https://youtu.be/vidTamil001", "refresh": refresh})
    assert r.status_code == 200
    return r.json()


def _save_good():
    storage.save_video("vidTamil001", title="Film", duration=1192, thumbnail="x", language="ta",
                       full_text=GOOD["full_text"], segments=GOOD["segments"], words=[],
                       visuals=[{"start": 0.0, "end": 30.0, "label": "scene", "description": "old"}])


def test_gemini_is_given_the_video_length(monkeypatch):
    seen = _setup(monkeypatch, captions=dict(GOOD))
    _load()
    assert seen["duration"] == 1192      # not 0, so the fixed-window prompt is used


def test_blocked_captions_keep_the_good_saved_transcript(monkeypatch):
    _save_good()
    _setup(monkeypatch, captions=CaptionsBlocked("blocking requests from your IP"))
    body = _load()
    assert len(body["segments"]) == 50 and body["detected_language"] == "ta"
    assert len(body["notices"]) == 1
    note = body["notices"][0]
    assert "YouTube is temporarily blocking" in note and "almost no words (1 in 19:52)" in note
    assert "saved transcript from" in note and "was kept" in note
    # the saved copy still has the good transcript
    assert len(storage.get_video("vidTamil001")["segments"]) == 50


def test_blocked_and_junk_without_saved_copy_warns_and_is_not_saved(monkeypatch):
    _setup(monkeypatch, captions=CaptionsBlocked("Too Many Requests"))
    body = _load()
    text = " ".join(body["notices"])
    assert "YouTube is temporarily blocking" in text
    assert "almost no words (1 in 19:52)" in text and "Indonesian" in text
    assert storage.get_video("vidTamil001") is None   # retried next time, not cached for 30 days


def test_no_captions_and_good_speech_to_text_has_no_warning(monkeypatch):
    words = [{"word": "w", "start": float(i), "end": i + 0.5} for i in range(2000)]
    _setup(monkeypatch, captions=None, deepgram={**JUNK, "words": words, "full_text": "w " * 2000,
                                                 "segments": [{"text": "w", "start": 0.0, "end": 1.0}]})
    assert _load()["notices"] == []


def test_short_video_with_few_words_is_not_flagged():
    assert main._too_few_words(3, 90) is False        # under two minutes: can't judge
    assert main._too_few_words(11, 1192) is True
    assert main._too_few_words(500, 1192) is False


def test_gemini_daily_limit_is_explained_and_old_timeline_kept(monkeypatch):
    _save_good()
    _setup(monkeypatch, captions=dict(GOOD),
           vision={"segments": [], "usage": None, "latency_ms": 1, "problem": "quota"})
    body = _load()
    assert body["visual_segments"][0]["description"] == "old"
    assert any("daily Gemini limit" in n and "was kept" in n for n in body["notices"])


def test_gemini_daily_limit_without_saved_copy(monkeypatch):
    _setup(monkeypatch, captions=dict(GOOD),
           vision={"segments": [], "usage": None, "latency_ms": 1, "problem": "quota"})
    notes = _load()["notices"]
    assert notes == ["ℹ️ The visual timeline isn't available right now: the daily Gemini "
                     "limit is reached. It works again tomorrow."]


def test_all_good_has_no_notices(monkeypatch):
    _setup(monkeypatch, captions=dict(GOOD))
    assert _load()["notices"] == []


def test_mislabelled_captions_get_the_language_of_their_text(monkeypatch):
    tamil = "சாமி ஒரு கேள்வி எல்லா பொருளோட விலையும்"
    _setup(monkeypatch, captions={"segments": [{"text": tamil, "start": 0.0, "end": 2.0}],
                                  "words": [], "full_text": tamil, "detected_language": "ko"})
    assert _load()["detected_language"] == "ta"


def test_old_saved_copy_with_a_wrong_label_is_shown_corrected(monkeypatch):
    tamil = "சாமி ஒரு கேள்வி எல்லா பொருளோட விலையும்"
    storage.save_video("vidTamil001", title="Short", duration=10, thumbnail="x", language="ko",
                       full_text=tamil, segments=[{"text": tamil, "start": 0.0, "end": 2.0}],
                       words=[], visuals=[])
    _setup(monkeypatch, captions=None)
    assert _load(refresh=False)["detected_language"] == "ta"

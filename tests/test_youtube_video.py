import backend.services.youtube_service as ys


def test_download_video_uses_clean_url_and_noplaylist(monkeypatch, tmp_path):
    captured = {}

    class FakeYDL:
        def __init__(self, opts):
            captured["opts"] = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download):
            captured["url"] = url
            # simulate yt-dlp writing the file
            p = tmp_path / "vid123.mp4"
            p.write_bytes(b"fakevideo")
            return {"ext": "mp4"}

    monkeypatch.setattr(ys, "DOWNLOADS_DIR", str(tmp_path))
    monkeypatch.setattr(ys.yt_dlp, "YoutubeDL", FakeYDL)

    path = ys.download_video(
        "https://www.youtube.com/watch?v=vid123&list=RDvid123&start_radio=1", "vid123"
    )

    assert captured["url"] == "https://www.youtube.com/watch?v=vid123"
    assert captured["opts"]["noplaylist"] is True
    assert path.endswith("vid123.mp4")


# ── playlist loading ─────────────────────────────────────────────────────────

def _fake_ydl(info):
    class FakeYDL:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download):
            return info
    return FakeYDL


def test_playlist_skips_unavailable_entries_instead_of_failing(monkeypatch):
    info = {"title": "Mix", "entries": [
        {"id": "aaaaaaaaaaa", "title": "Good one", "duration": 120},
        {"id": "bbbbbbbbbbb", "title": None, "duration": None},          # unavailable
        {"id": "ccccccccccc", "title": "[Private video]", "duration": None},
        {"id": "ddddddddddd", "title": "[Deleted video]"},
        None,
        {"id": "eeeeeeeeeee", "title": None, "duration": 90},             # keep, untitled
    ]}
    monkeypatch.setattr(ys.yt_dlp, "YoutubeDL", _fake_ydl(info))
    out = ys.extract_playlist_info("https://www.youtube.com/playlist?list=PLabc")
    assert [v["id"] for v in out["videos"]] == ["aaaaaaaaaaa", "eeeeeeeeeee"]
    assert out["videos"][1]["title"] == "Untitled video"
    assert out["total"] == 2 and out["skipped"] == 4


def test_playlist_with_no_playable_videos_raises_clear_error(monkeypatch):
    import pytest
    info = {"title": "Dead", "entries": [{"id": "bbbbbbbbbbb", "title": None, "duration": None}]}
    monkeypatch.setattr(ys.yt_dlp, "YoutubeDL", _fake_ydl(info))
    with pytest.raises(ValueError, match="no playable videos"):
        ys.extract_playlist_info("https://www.youtube.com/playlist?list=PLabc")


def test_unloadable_playlist_error_is_accurate(monkeypatch):
    import pytest
    monkeypatch.setattr(ys.yt_dlp, "YoutubeDL", _fake_ydl(None))
    with pytest.raises(ValueError) as normal:
        ys.extract_playlist_info("https://www.youtube.com/playlist?list=PLnotreal")
    assert "radio" not in str(normal.value).lower() and "public" in str(normal.value)
    with pytest.raises(ValueError, match="auto-mix/radio"):
        ys.extract_playlist_info("https://www.youtube.com/watch?v=aaaaaaaaaaa&list=RDaaaaaaaaaaa")


# ── chunked stream for study-notes screenshots ───────────────────────────────

def test_frame_stream_url_returns_the_hls_address(monkeypatch):
    monkeypatch.setattr(ys.yt_dlp, "YoutubeDL", _fake_ydl(
        {"url": "https://manifest/x.m3u8", "protocol": "m3u8_native"}))
    assert ys.get_frame_stream_url("vid123") == "https://manifest/x.m3u8"


def test_frame_stream_url_is_none_for_a_plain_file_or_an_error(monkeypatch):
    monkeypatch.setattr(ys.yt_dlp, "YoutubeDL", _fake_ydl(
        {"url": "https://x/v.mp4", "protocol": "https"}))
    assert ys.get_frame_stream_url("vid123") is None

    class Boom:
        def __init__(self, opts):
            raise RuntimeError("blocked")
    monkeypatch.setattr(ys.yt_dlp, "YoutubeDL", Boom)
    assert ys.get_frame_stream_url("vid123") is None

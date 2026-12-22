from backend.services import vision_service as vs


def test_normalize_youtube_url_strips_extra_params():
    url = "https://www.youtube.com/watch?v=OikOgyDeOQw&list=RDOikOgyDeOQw&start_radio=1"
    assert vs._normalize_youtube_url(url) == "https://www.youtube.com/watch?v=OikOgyDeOQw"


def test_normalize_youtube_url_short_link():
    assert vs._normalize_youtube_url("https://youtu.be/dQw4w9WgXcQ?t=42") == \
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_ts_to_seconds_mm_ss():
    assert vs._ts_to_seconds("02:30") == 150.0


def test_ts_to_seconds_hh_mm_ss():
    assert vs._ts_to_seconds("1:02:03") == 3723.0


def test_ts_to_seconds_invalid_returns_none():
    assert vs._ts_to_seconds("banana") is None
    assert vs._ts_to_seconds("") is None


def test_parse_visual_response_plain_json():
    raw = '''[
      {"timestamp": "00:10", "end": "00:20", "label": "slide", "description": "Title slide"},
      {"timestamp": "00:05", "end": "00:09", "label": "text", "description": "Intro text"}
    ]'''
    out = vs._parse_visual_response(raw)
    assert len(out) == 2
    # sorted by start
    assert out[0]["start"] == 5.0
    assert out[1]["start"] == 10.0
    assert out[1]["end"] == 20.0
    assert out[0]["label"] == "text"
    assert out[0]["description"] == "Intro text"


def test_parse_visual_response_strips_markdown_fence():
    raw = '```json\n[{"timestamp":"00:01","end":"00:02","label":"diagram","description":"A flowchart"}]\n```'
    out = vs._parse_visual_response(raw)
    assert len(out) == 1
    assert out[0]["label"] == "diagram"


def test_parse_visual_response_drops_malformed_rows():
    raw = '''[
      {"timestamp": "00:10", "label": "slide", "description": "Good row"},
      {"label": "slide", "description": "No timestamp - dropped"},
      "not an object"
    ]'''
    out = vs._parse_visual_response(raw)
    assert len(out) == 1
    assert out[0]["description"] == "Good row"
    # missing end defaults to start
    assert out[0]["end"] == out[0]["start"]


def test_parse_visual_response_garbage_returns_empty():
    assert vs._parse_visual_response("I could not analyze this video.") == []


import asyncio


def test_analyze_returns_empty_when_no_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    out = asyncio.run(vs.analyze_video_visuals("https://youtu.be/abc", 120))
    assert out == []


def test_analyze_returns_empty_on_api_error(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")

    def boom(*args, **kwargs):
        raise RuntimeError("network down")

    monkeypatch.setattr(vs, "_call_gemini", boom)
    out = asyncio.run(vs.analyze_video_visuals("https://youtu.be/abc", 120))
    assert out == []


def test_analyze_parses_successful_call(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")

    def fake_call(url, *_):
        return '[{"timestamp":"00:03","end":"00:08","label":"slide","description":"Agenda"}]'

    monkeypatch.setattr(vs, "_call_gemini", fake_call)
    out = asyncio.run(vs.analyze_video_visuals("https://youtu.be/abc", 120))
    assert len(out) == 1
    assert out[0]["label"] == "slide"
    assert out[0]["start"] == 3.0


def test_gemini_token_usage_is_reported(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    resp = SimpleNamespace(usage_metadata=SimpleNamespace(
        prompt_token_count=9000, candidates_token_count=400, thoughts_token_count=100))
    usage = vs._gemini_usage(resp)
    assert (usage["provider"], usage["input_tokens"], usage["output_tokens"]) == ("gemini", 9000, 500)
    assert vs._gemini_usage(SimpleNamespace())["input_tokens"] == 0          # no usage reported

    monkeypatch.setattr(vs, "_call_gemini", lambda url, *_: ('[{"timestamp": "00:05", "label": "slide", '
                                                          '"description": "d"}]', usage))
    out = asyncio.run(vs.analyze_video_visuals_detailed("https://youtu.be/abc", 0))
    assert len(out["segments"]) == 1 and out["usage"]["input_tokens"] == 9000
    assert asyncio.run(vs.analyze_video_visuals("https://youtu.be/abc", 0)) == out["segments"]


def test_deepgram_reports_audio_seconds():
    from backend.services.deepgram_service import _parse_deepgram_result
    res = _parse_deepgram_result({"metadata": {"duration": 312.5}, "results": {"channels": [
        {"alternatives": [{"transcript": "hi", "words": [{"word": "hi", "start": 0.1, "end": 0.4}]}]}]}})
    assert res["audio_seconds"] == 312.5


def test_parse_keeps_the_best_frame_only_inside_the_moment():
    raw = ('[{"timestamp": "01:00", "end": "02:00", "frame": "01:30", "label": "scene", "description": "a"},'
           ' {"timestamp": "03:00", "end": "03:20", "frame": "05:00", "label": "scene", "description": "b"},'
           ' {"timestamp": "04:00", "end": "04:10", "label": "slide", "description": "c"}]')
    out = vs._parse_visual_response(raw)
    assert out[0]["frame"] == 90.0
    assert "frame" not in out[1]        # outside its own moment → ignored
    assert "frame" not in out[2]        # not given (e.g. older saved analyses)


def test_moments_are_capped_at_30_to_60_seconds_by_video_length():
    assert vs._moment_gap(300) == 30          # 5 min
    assert vs._moment_gap(1192) == 30         # 20 min
    assert vs._moment_gap(1800) == 45         # 30 min
    assert vs._moment_gap(7200) == 60         # 2 h → capped
    assert vs._moment_gap(None) == 30
    p = vs._prompt(1192)
    assert "{coverage}" not in p
    assert "these 40 consecutive windows of 30 seconds" in p
    assert "00:00-00:30, 00:30-01:00" in p and "19:30-19:52" in p   # last window ends at the end
    assert '"frame"' in p and '"timestamp"' in p   # JSON shape still described
    # over an hour → HH:MM:SS windows; unknown length → no window list
    assert "01:59:00-02:00:00" in vs._prompt(7200)
    assert "windows" not in vs._prompt(None) and "{coverage}" not in vs._prompt(None)


def test_gemini_is_told_the_gap_for_this_video(monkeypatch):
    import asyncio
    seen = {}

    def fake_call(url, prompt=""):
        seen["prompt"] = prompt
        return "[]"

    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(vs, "_call_gemini", fake_call)
    asyncio.run(vs.analyze_video_visuals_detailed("https://youtu.be/abc", 3600))
    assert "these 60 consecutive windows of 60 seconds" in seen["prompt"]


def test_gemini_problem_says_quota_or_failed(monkeypatch):
    import asyncio
    monkeypatch.setenv("GEMINI_API_KEY", "test")

    def quota(url, *_):
        raise RuntimeError("429 RESOURCE_EXHAUSTED: You exceeded your current quota")
    monkeypatch.setattr(vs, "_call_gemini", quota)
    out = asyncio.run(vs.analyze_video_visuals_detailed("https://youtu.be/abc", 600))
    assert out["segments"] == [] and out["problem"] == "quota"

    def other(url, *_):
        raise RuntimeError("400 INVALID_ARGUMENT")
    monkeypatch.setattr(vs, "_call_gemini", other)
    assert asyncio.run(vs.analyze_video_visuals_detailed("https://youtu.be/abc", 600))["problem"] == "failed"

    monkeypatch.delenv("GEMINI_API_KEY")
    assert asyncio.run(vs.analyze_video_visuals_detailed("https://youtu.be/abc", 600))["problem"] == "no_key"

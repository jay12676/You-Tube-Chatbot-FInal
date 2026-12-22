import json

from backend.services import groq_service as gs


class _FakeResp:
    def __init__(self, content):
        self.choices = [type("C", (), {"message": type("M", (), {"content": content})})]


def _fake_client(content):
    class _Completions:
        def create(self, **kwargs):
            return _FakeResp(content)

    class _Chat:
        completions = _Completions()

    class _Client:
        chat = _Chat()

    return _Client()


def test_generate_study_notes_parses_json(monkeypatch):
    payload = json.dumps({
        "title": "Neural Networks",
        "key_takeaways": ["Neurons hold activations", "Layers transform inputs"],
        "notes": [
            {"index": 0, "heading": "What is a neuron", "note": "A thing holding a number."},
        ],
    })
    monkeypatch.setattr(gs, "_get_client", lambda: _fake_client(payload))

    segs = [{"text": "a neuron", "start": 10.0, "end": 14.0}]
    vis = [{"start": 12.0, "end": 16.0, "label": "diagram", "description": "neuron grid"}]
    out = gs.generate_study_notes(segs, vis, pause_time=None)

    assert out["title"] == "Neural Networks"
    assert len(out["key_takeaways"]) == 2
    # one section per visual moment, anchored to the REAL timestamp (not model-invented)
    assert len(out["sections"]) == 1
    assert out["sections"][0]["heading"] == "What is a neuron"
    assert out["sections"][0]["timestamp"] == 12.0


def test_generate_study_notes_anchors_all_moments_even_if_model_skips(monkeypatch):
    # model only enriches index 0; section for index 1 must still exist (from visual)
    payload = json.dumps({
        "title": "T",
        "key_takeaways": [],
        "notes": [{"index": 0, "heading": "First", "note": "n0"}],
    })
    monkeypatch.setattr(gs, "_get_client", lambda: _fake_client(payload))
    vis = [
        {"start": 5.0, "end": 6.0, "label": "slide", "description": "Slide A"},
        {"start": 30.0, "end": 31.0, "label": "diagram", "description": "Diagram B"},
    ]
    out = gs.generate_study_notes([], vis, pause_time=None)
    assert [s["timestamp"] for s in out["sections"]] == [5.0, 30.0]
    assert out["sections"][0]["heading"] == "First"
    # index 1 not enriched → falls back to the visual's label/description
    assert out["sections"][1]["heading"] == "Diagram"
    assert out["sections"][1]["note"] == "Diagram B"


def test_generate_study_notes_malformed_falls_back(monkeypatch):
    monkeypatch.setattr(gs, "_get_client", lambda: _fake_client("not json at all"))

    segs = [{"text": "hello", "start": 1.0, "end": 2.0}]
    vis = [{"start": 3.0, "end": 5.0, "label": "slide", "description": "Title slide"}]
    out = gs.generate_study_notes(segs, vis, pause_time=None)

    # graceful fallback: valid structure, sections derived from visuals
    assert isinstance(out["title"], str) and out["title"]
    assert isinstance(out["key_takeaways"], list)
    assert out["sections"][0]["timestamp"] == 3.0
    assert "Title slide" in out["sections"][0]["note"]


def test_study_notes_retry_with_shorter_narration_when_too_large(monkeypatch):
    payload = json.dumps({"title": "T", "key_takeaways": ["k"],
                          "notes": [{"index": 0, "heading": "H", "note": "N"}]})
    sent = []

    class _Completions:
        def create(self, **kwargs):
            sent.append(kwargs["messages"][1]["content"])
            if len(sent) == 1:
                raise RuntimeError("Error code: 413 - Request too large ... tokens per minute")
            return _FakeResp(payload)

    class _Client:
        chat = type("Chat", (), {"completions": _Completions()})()

    monkeypatch.setattr(gs, "_get_client", lambda: _Client())
    segs = [{"text": "x" * 900, "start": 1.0, "end": 2.0}]
    vis = [{"start": 0.0, "end": 30.0, "label": "scene", "description": "d"}]
    out = gs.generate_study_notes(segs, vis, pause_time=None)

    assert len(sent) == 2 and "x" * 500 in sent[0]
    assert "x" * 200 in sent[1] and "x" * 201 not in sent[1]
    assert out["title"] == "T" and out["sections"][0]["heading"] == "H"


def test_study_notes_other_errors_are_not_retried(monkeypatch):
    calls = []

    class _Completions:
        def create(self, **kwargs):
            calls.append(1)
            raise RuntimeError("connection reset")

    class _Client:
        chat = type("Chat", (), {"completions": _Completions()})()

    monkeypatch.setattr(gs, "_get_client", lambda: _Client())
    out = gs.generate_study_notes([{"text": "a", "start": 1.0, "end": 2.0}],
                                  [{"start": 0.0, "end": 5.0, "label": "scene", "description": "d"}])
    assert calls == [1] and out["title"] == "Study Notes"     # fallback, one try only


def test_numbered_scene_prefix_is_removed_from_headings(monkeypatch):
    payload = json.dumps({"title": "T", "key_takeaways": [], "notes": [
        {"index": 0, "heading": "Scene\u202f0 – Request and Promise", "note": "N"},
        {"index": 1, "heading": "Moment 12: Gift-Giving", "note": "N"},
        {"index": 2, "heading": "Scenes of Travel", "note": "N"},
    ]})
    monkeypatch.setattr(gs, "_get_client", lambda: _fake_client(payload))
    vis = [{"start": float(i * 30), "end": float(i * 30 + 30), "label": "scene", "description": "d"}
           for i in range(3)]
    out = gs.generate_study_notes([{"text": "a", "start": 1.0, "end": 2.0}], vis)
    assert [s["heading"] for s in out["sections"]] == [
        "Request and Promise", "Gift-Giving", "Scenes of Travel"]


def test_notes_fallback_says_why(monkeypatch):
    class RateLimitError(Exception):
        __module__ = "groq._exceptions"
        status_code = 429

    class _Completions:
        def create(self, **kwargs):
            raise RateLimitError("Rate limit reached ... requests per day (RPD)")

    class _Client:
        chat = type("Chat", (), {"completions": _Completions()})()

    monkeypatch.setattr(gs, "_get_client", lambda: _Client())
    out = gs.generate_study_notes([{"text": "a", "start": 1.0, "end": 2.0}],
                                  [{"start": 0.0, "end": 5.0, "label": "scene", "description": "d"}])
    assert out["title"] == "Study Notes" and "daily limit is used up" in out["problem"]


def test_story_videos_get_scene_notes_and_lessons_stay_lessons(monkeypatch):
    sent = []

    def client(kind):
        payload = json.dumps({"kind": kind, "title": "T", "key_takeaways": ["k"],
                              "notes": [{"index": 0, "heading": "H", "note": "N"}]})

        class _Completions:
            def create(self, **kwargs):
                sent.append(kwargs["messages"])
                return _FakeResp(payload)

        class _Client:
            chat = type("Chat", (), {"completions": _Completions()})()
        return _Client()

    segs = [{"text": "a", "start": 1.0, "end": 2.0}]
    vis = [{"start": 0.0, "end": 30.0, "label": "scene", "description": "d"}]
    monkeypatch.setattr(gs, "_get_client", lambda: client("story"))
    out = gs.generate_study_notes(segs, vis, video_title="Vettaikaaran Back to Back Scenes | Tamil")
    assert out["kind"] == "story"
    system, user = sent[-1][0]["content"], sent[-1][1]["content"]
    assert "NEVER invent" in system and "Video title: Vettaikaaran" in user
    monkeypatch.setattr(gs, "_get_client", lambda: client("anything else"))
    assert gs.generate_study_notes(segs, vis)["kind"] == "lesson"     # unknown → lesson

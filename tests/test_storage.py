"""Transcript cache + audit trail (SQLite)."""
import time

from backend.services import storage as st


def _save(vid="abc12345678", **over):
    kw = dict(title="T", duration=100, thumbnail="th", language="hi", full_text="नमस्ते world",
              segments=[{"text": "नमस्ते", "start": 0.0, "end": 1.0}], words=[],
              visuals=[{"start": 1.0, "end": 2.0, "label": "slide", "description": "d"}])
    kw.update(over)
    st.save_video(vid, **kw)


def test_cache_roundtrip_keeps_hindi_and_structure():
    assert st.get_video("abc12345678") is None
    _save()
    v = st.get_video("abc12345678")
    assert v["title"] == "T" and v["language"] == "hi" and v["duration"] == 100
    assert v["segments"][0]["text"] == "नमस्ते"
    assert v["visuals"][0]["label"] == "slide"


def test_cache_expires_after_ttl(monkeypatch):
    _save()
    assert st.get_video("abc12345678") is not None
    real = time.time
    monkeypatch.setattr(st.time, "time", lambda: real() + 31 * 86400)
    assert st.get_video("abc12345678") is None            # older than 30 days
    assert st.get_video("abc12345678", max_age_days=60) is not None


def test_save_overwrites_and_update_visuals():
    _save(title="old")
    _save(title="new", visuals=[])
    v = st.get_video("abc12345678")
    assert v["title"] == "new" and v["visuals"] == []
    st.update_visuals("abc12345678", [{"start": 3.0, "end": 4.0, "label": "x", "description": "y"}])
    assert len(st.get_video("abc12345678")["visuals"]) == 1


def test_list_and_delete_videos():
    _save("aaaaaaaaaaa")
    _save("bbbbbbbbbbb")
    assert {v["video_id"] for v in st.list_videos()} == {"aaaaaaaaaaa", "bbbbbbbbbbb"}
    assert st.delete_video("aaaaaaaaaaa") is True
    assert st.delete_video("aaaaaaaaaaa") is False
    assert [v["video_id"] for v in st.list_videos()] == ["bbbbbbbbbbb"]


def test_log_and_query_events_with_filters():
    st.log_event("chat", sid="s1", video_id="v1", video_title="Pizza", question="How many outlets?",
                 answer="About 30", sources=[{"start": 207.0, "time": "03:27", "text": "30 outlets"}],
                 model="m", latency_ms=800, prompt_tokens=1000, completion_tokens=100)
    st.log_event("summary", sid="s1", video_id="v2", video_title="Other", answer="A summary",
                 latency_ms=2000, prompt_tokens=2000, completion_tokens=300)
    assert len(st.query_events()) == 2
    assert [e["kind"] for e in st.query_events(kind="summary")] == ["summary"]
    assert len(st.query_events(video_id="v1")) == 1
    hit = st.query_events(q="outlets")
    assert len(hit) == 1 and hit[0]["sources"][0]["time"] == "03:27"
    assert st.query_events(q="zzz") == []
    assert st.query_events(q="%") == []                  # wildcard characters are escaped, not special


def test_cost_and_stats():
    st.log_event("chat", latency_ms=1000, prompt_tokens=1_000_000, completion_tokens=1_000_000)
    st.log_event("chat", latency_ms=3000, prompt_tokens=0, completion_tokens=0)
    st.log_event("cache_hit", video_id="v1")
    s = st.event_stats()
    assert s["total"] == 3 and s["by_kind"] == {"chat": 2, "cache_hit": 1}
    assert s["avg_latency_ms"] == 2000
    assert s["prompt_tokens"] == 1_000_000
    assert abs(s["cost_usd"] - (st.PRICE_IN_PER_M + st.PRICE_OUT_PER_M)) < 1e-6
    assert s["per_day"] and s["per_day"][0]["count"] >= 1


def test_retention_purges_old_rows_and_clear(monkeypatch):
    st.log_event("chat", question="old")
    real = time.time
    monkeypatch.setattr(st.time, "time", lambda: real() - 100 * 86400)   # an old row
    st.log_event("chat", question="ancient")
    monkeypatch.setattr(st.time, "time", real)
    assert st.purge_old_events(90) == 1
    assert [e["question"] for e in st.query_events()] == ["old"]
    assert st.clear_events() == 1 and st.query_events() == []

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


def test_usage_is_kept_per_service_and_totalled_on_the_event():
    eid = st.log_event("transcribe", video_id="v1", usage=[
        {"provider": "gemini", "model": "g", "input_tokens": 10_000, "output_tokens": 1_000},
        {"provider": "deepgram", "model": "nova-3", "audio_seconds": 120},
        {"provider": "gemini", "input_tokens": 0, "output_tokens": 0},       # nothing used: dropped
    ])
    ev = st.query_events()[0]
    assert ev["id"] == eid and [u["provider"] for u in ev["usage"]] == ["gemini", "deepgram"]
    assert ev["prompt_tokens"] == 10_000 and ev["completion_tokens"] == 1_000
    expected = st.usage_cost("gemini", 10_000, 1_000) + 2 * st.DEEPGRAM_PRICE_PER_MIN
    assert abs(ev["cost_usd"] - expected) < 1e-9

    st.log_event("chat", prompt_tokens=100, completion_tokens=10, model="m")   # no usage: Groq
    by = st.event_stats()["by_provider"]
    assert by["groq"]["input_tokens"] == 100 and by["gemini"]["calls"] == 1
    assert by["deepgram"]["audio_seconds"] == 120.0

    st.clear_events()
    assert st.event_stats()["by_provider"]["gemini"]["calls"] == 0


def test_answer_time_ignores_video_loads():
    st.log_event("chat", latency_ms=2000)
    st.log_event("transcribe", latency_ms=60_000)
    assert st.event_stats()["avg_latency_ms"] == 2000


def test_old_events_get_their_groq_usage_backfilled(tmp_path, monkeypatch):
    import sqlite3
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.executescript("""CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT,
        sid TEXT, video_id TEXT, video_title TEXT, question TEXT, answer TEXT, sources TEXT, model TEXT,
        latency_ms INTEGER, prompt_tokens INTEGER, completion_tokens INTEGER, cost_usd REAL, extra TEXT);
        INSERT INTO events (ts, kind, model, prompt_tokens, completion_tokens, cost_usd)
        VALUES (1e10, 'chat', 'm', 500, 50, 0.001);""")
    conn.commit(); conn.close()
    monkeypatch.setattr(st, "DB_PATH", path)
    st._ready_paths.discard(path)
    assert st.event_stats()["by_provider"]["groq"]["input_tokens"] == 500
    st._ready_paths.discard(path)                                   # running the schema again: no duplicate
    assert st.event_stats()["by_provider"]["groq"]["calls"] == 1


def test_gemini_lite_models_are_priced_lower():
    full = st.usage_cost("gemini", 1_000_000, 0, model="gemini-flash-latest")
    lite = st.usage_cost("gemini", 1_000_000, 0, model="gemini-flash-lite-latest")
    assert full == st.GEMINI_PRICE_IN_PER_M and lite == st.GEMINI_LITE_PRICE_IN_PER_M and lite < full


def test_requests_are_stored_and_totalled():
    st.log_event("summary", model="m", prompt_tokens=100, completion_tokens=10, requests=2)
    st.log_event("chat", model="m", prompt_tokens=50, completion_tokens=5, requests=1)
    st.log_event("chat", model="m", prompt_tokens=50, completion_tokens=5)          # unknown → 1
    g = st.event_stats()["by_provider"]["groq"]
    assert g["calls"] == 3 and g["requests"] == 4
    assert st.query_events(kind="summary")[0]["usage"][0]["requests"] == 2


def test_upgrade_counts_old_fact_checked_summaries_as_two_requests(tmp_path, monkeypatch):
    import json, sqlite3
    path = str(tmp_path / "v1.db")
    conn = sqlite3.connect(path)
    conn.executescript("""CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT,
        sid TEXT, video_id TEXT, video_title TEXT, question TEXT, answer TEXT, sources TEXT, model TEXT,
        latency_ms INTEGER, prompt_tokens INTEGER, completion_tokens INTEGER, cost_usd REAL, extra TEXT);
        CREATE TABLE usage (id INTEGER PRIMARY KEY AUTOINCREMENT, event_id INTEGER, provider TEXT, model TEXT,
        input_tokens INTEGER, output_tokens INTEGER, audio_seconds REAL, cost_usd REAL);""")
    rows = [("summary", {"fact_check": {"status": "revised"}}), ("summary", {"fact_check": {"status": "skipped"}}),
            ("summary", {"fact_check": None}), ("chat", {"pause_time": 3})]
    for kind, extra in rows:
        conn.execute("INSERT INTO events (ts, kind, model, prompt_tokens, completion_tokens, extra) "
                     "VALUES (1e10, ?, 'm', 100, 10, ?)", (kind, json.dumps(extra, ensure_ascii=False)))
    conn.commit(); conn.close()
    monkeypatch.setattr(st, "DB_PATH", path)
    st._ready_paths.discard(path)
    by_id = {e["id"]: e["usage"][0]["requests"] for e in st.query_events()}
    assert [by_id[i] for i in (1, 2, 3, 4)] == [2, 2, 1, 1]     # a skipped check was still sent
    assert st.event_stats()["by_provider"]["groq"]["requests"] == 6
    st._ready_paths.discard(path)                                    # running the upgrade again changes nothing
    assert st.event_stats()["by_provider"]["groq"]["requests"] == 6


def test_deepgram_price_follows_the_model():
    assert st.usage_cost("deepgram", audio_seconds=600, model="nova-3") == round(10 * st.DEEPGRAM_PRICE_PER_MIN, 6)
    assert st.usage_cost("deepgram", audio_seconds=600, model="nova-2") == round(10 * st.DEEPGRAM_NOVA2_PRICE_PER_MIN, 6)

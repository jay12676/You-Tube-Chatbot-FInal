"""
SQLite storage for the app: a transcript cache and an audit trail.

* Cache  - once a video has been transcribed (captions/Deepgram + the Gemini visual
           timeline) it is saved, so pasting the same URL again loads instantly and
           spends no AI quota.
* Audit  - every chat answer, summary, transcription and cache hit is logged with
           its sources, model, latency, token counts and an estimated cost. What each
           outside service used is kept per service in the `usage` table: Groq and
           Gemini tokens, Deepgram audio seconds (Deepgram bills by audio time, not tokens).

One local file (data/app.db by default, git-ignored). Everything here is best-effort
from the caller's side: main.py wraps these calls so a storage problem can never
break transcription, chat or summaries.
"""

import json
import os
import sqlite3
import time
from contextlib import contextmanager

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Where the database lives. Tests point this at a temp file.
DB_PATH = os.getenv("APP_DB_PATH") or os.path.join(_ROOT, "data", "app.db")

CACHE_TTL_DAYS = float(os.getenv("CACHE_TTL_DAYS", "30"))            # saved transcripts expire after this
AUDIT_RETENTION_DAYS = float(os.getenv("AUDIT_RETENTION_DAYS", "90"))  # audit rows older than this are purged
VISUAL_RETRY_SECONDS = 3600   # if a saved video has NO visuals, retry Gemini at most once an hour

# Rough paid-plan list prices, used only for the "estimated cost" figures (free tiers
# cost nothing). Override them in backend/.env to match your plan.
PRICE_IN_PER_M = float(os.getenv("GROQ_PRICE_IN_PER_M", "0.15"))      # Groq, USD per million tokens
PRICE_OUT_PER_M = float(os.getenv("GROQ_PRICE_OUT_PER_M", "0.75"))
GEMINI_PRICE_IN_PER_M = float(os.getenv("GEMINI_PRICE_IN_PER_M", "0.30"))    # Gemini Flash, incl. video input
GEMINI_PRICE_OUT_PER_M = float(os.getenv("GEMINI_PRICE_OUT_PER_M", "2.50"))  # output incl. thinking tokens
GEMINI_LITE_PRICE_IN_PER_M = float(os.getenv("GEMINI_LITE_PRICE_IN_PER_M", "0.10"))   # Flash-Lite models
GEMINI_LITE_PRICE_OUT_PER_M = float(os.getenv("GEMINI_LITE_PRICE_OUT_PER_M", "0.40"))
# Per audio minute, pre-recorded: Nova-3 multilingual about $0.0052, Nova-2 $0.0043.
# DEEPGRAM_PRICE_PER_MIN overrides both.
_DEEPGRAM_PRICE_ENV = os.getenv("DEEPGRAM_PRICE_PER_MIN")
DEEPGRAM_PRICE_PER_MIN = float(_DEEPGRAM_PRICE_ENV or "0.0052")
DEEPGRAM_NOVA2_PRICE_PER_MIN = float(_DEEPGRAM_PRICE_ENV or "0.0043")

PROVIDERS = ("groq", "gemini", "deepgram")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    video_id         TEXT PRIMARY KEY,
    title            TEXT,
    duration         INTEGER,
    thumbnail        TEXT,
    language         TEXT,
    full_text        TEXT,
    segments         TEXT,
    words            TEXT,
    visuals          TEXT,
    visuals_tried_at REAL,
    created_at       REAL,
    updated_at       REAL
);
CREATE TABLE IF NOT EXISTS events (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    ts                REAL,
    kind              TEXT,
    sid               TEXT,
    video_id          TEXT,
    video_title       TEXT,
    question          TEXT,
    answer            TEXT,
    sources           TEXT,
    model             TEXT,
    latency_ms        INTEGER,
    prompt_tokens     INTEGER,
    completion_tokens INTEGER,
    cost_usd          REAL,
    extra             TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS idx_events_video ON events(video_id);
CREATE TABLE IF NOT EXISTS usage (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id      INTEGER,
    provider      TEXT,
    model         TEXT,
    input_tokens  INTEGER,
    output_tokens INTEGER,
    audio_seconds REAL,
    cost_usd      REAL,
    requests      INTEGER
);
CREATE INDEX IF NOT EXISTS idx_usage_event ON usage(event_id);
-- Events logged before the usage table existed: their tokens were all Groq's.
INSERT INTO usage (event_id, provider, model, input_tokens, output_tokens, cost_usd)
    SELECT id, 'groq', model, prompt_tokens, completion_tokens, cost_usd FROM events
    WHERE (COALESCE(prompt_tokens, 0) > 0 OR COALESCE(completion_tokens, 0) > 0)
      AND id NOT IN (SELECT event_id FROM usage);
"""

_ready_paths: set[str] = set()


@contextmanager
def _connect():
    """Open a short-lived connection, creating the file/tables on first use."""
    path = DB_PATH
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        if path not in _ready_paths:
            conn.executescript(_SCHEMA)
            _upgrade(conn)
            _ready_paths.add(path)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _upgrade(conn) -> None:
    """Bring a database made by an older version up to date (safe to run every start)."""
    if "chat_id" not in {r[1] for r in conn.execute("PRAGMA table_info(events)")}:
        conn.execute("ALTER TABLE events ADD COLUMN chat_id TEXT")   # which conversation a question is in
    cols = {r[1] for r in conn.execute("PRAGMA table_info(usage)")}
    if "requests" not in cols:
        conn.execute("ALTER TABLE usage ADD COLUMN requests INTEGER")
    # Rows logged before requests were counted: a summary with a fact-check result was 2 Groq
    # requests (at least — a retried check was 3, which can't be known now). That includes a
    # "skipped" check: it is only skipped after a check request was sent (e.g. rate-limited).
    # Everything else was 1.
    old_fact_checked = """EXISTS (
        SELECT 1 FROM events e WHERE e.id = usage.event_id AND e.kind = 'summary'
          AND e.extra LIKE '%"fact_check": {%')"""
    conn.execute(f"""UPDATE usage SET requests = CASE
                         WHEN provider = 'groq' AND {old_fact_checked} THEN 2 ELSE 1 END
                     WHERE requests IS NULL""")
    # An earlier version of this upgrade counted skipped checks as 1; new code never logs that.
    conn.execute(f"""UPDATE usage SET requests = 2
                     WHERE provider = 'groq' AND requests = 1 AND {old_fact_checked}""")
    conn.commit()


def _loads(raw, default):
    try:
        return json.loads(raw) if raw else default
    except (TypeError, ValueError):
        return default


# ───────────────────────── transcript cache ─────────────────────────

def get_video(video_id: str, max_age_days: float | None = None) -> dict | None:
    """Return the saved copy of a video, or None if absent or older than the TTL."""
    ttl = CACHE_TTL_DAYS if max_age_days is None else max_age_days
    with _connect() as conn:
        row = conn.execute("SELECT * FROM videos WHERE video_id = ?", (video_id,)).fetchone()
    if not row:
        return None
    if ttl and (time.time() - (row["updated_at"] or 0)) > ttl * 86400:
        return None   # expired — the caller re-transcribes and save_video() overwrites it
    return {
        "video_id": row["video_id"],
        "title": row["title"] or "",
        "duration": int(row["duration"] or 0),
        "thumbnail": row["thumbnail"] or "",
        "language": row["language"] or "",
        "full_text": row["full_text"] or "",
        "segments": _loads(row["segments"], []),
        "words": _loads(row["words"], []),
        "visuals": _loads(row["visuals"], []),
        "visuals_tried_at": row["visuals_tried_at"] or 0.0,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def save_video(video_id: str, *, title: str, duration: int, thumbnail: str, language: str,
               full_text: str, segments: list, words: list, visuals: list) -> None:
    """Insert or overwrite the saved copy of a video."""
    now = time.time()
    with _connect() as conn:
        conn.execute(
            """INSERT INTO videos (video_id, title, duration, thumbnail, language, full_text,
                                   segments, words, visuals, visuals_tried_at, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(video_id) DO UPDATE SET
                   title=excluded.title, duration=excluded.duration, thumbnail=excluded.thumbnail,
                   language=excluded.language, full_text=excluded.full_text,
                   segments=excluded.segments, words=excluded.words, visuals=excluded.visuals,
                   visuals_tried_at=excluded.visuals_tried_at, updated_at=excluded.updated_at""",
            (video_id, title, int(duration or 0), thumbnail, language, full_text,
             json.dumps(segments, ensure_ascii=False), json.dumps(words, ensure_ascii=False),
             json.dumps(visuals, ensure_ascii=False), now, now, now),
        )


def update_visuals(video_id: str, visuals: list) -> None:
    """Store a fresh Gemini result for an already-saved video."""
    with _connect() as conn:
        conn.execute(
            "UPDATE videos SET visuals = ?, visuals_tried_at = ? WHERE video_id = ?",
            (json.dumps(visuals, ensure_ascii=False), time.time(), video_id),
        )


def list_videos() -> list[dict]:
    """Saved videos, newest first, without the heavy transcript bodies."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT video_id, title, duration, language, segments, visuals, updated_at "
            "FROM videos ORDER BY updated_at DESC"
        ).fetchall()
    return [{
        "video_id": r["video_id"], "title": r["title"] or "", "duration": int(r["duration"] or 0),
        "language": r["language"] or "", "segments": len(_loads(r["segments"], [])),
        "visuals": len(_loads(r["visuals"], [])), "saved_at": r["updated_at"],
    } for r in rows]


def delete_video(video_id: str) -> bool:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM videos WHERE video_id = ?", (video_id,))
        return cur.rowcount > 0


# ───────────────────────── audit trail ─────────────────────────

def estimate_cost(prompt_tokens: int | None, completion_tokens: int | None) -> float:
    """Estimated Groq USD cost from token counts (see PRICE_* above)."""
    return round(((prompt_tokens or 0) * PRICE_IN_PER_M + (completion_tokens or 0) * PRICE_OUT_PER_M) / 1_000_000, 6)


def usage_cost(provider: str, input_tokens: int | None = None, output_tokens: int | None = None,
               audio_seconds: float | None = None, model: str | None = None) -> float:
    """Estimated USD cost of one service's usage (tokens for Groq/Gemini, audio time for Deepgram)."""
    if provider == "deepgram":
        price = DEEPGRAM_NOVA2_PRICE_PER_MIN if (model or "").startswith("nova-2") else DEEPGRAM_PRICE_PER_MIN
        return round((audio_seconds or 0) / 60 * price, 6)
    if provider == "gemini":
        lite = "lite" in (model or "").lower()
        p_in = GEMINI_LITE_PRICE_IN_PER_M if lite else GEMINI_PRICE_IN_PER_M
        p_out = GEMINI_LITE_PRICE_OUT_PER_M if lite else GEMINI_PRICE_OUT_PER_M
        return round(((input_tokens or 0) * p_in + (output_tokens or 0) * p_out) / 1_000_000, 6)
    return estimate_cost(input_tokens, output_tokens)


def _clean_usage(items: list | None) -> list[dict]:
    """Keep only usage entries that actually used something."""
    out = []
    for u in items or []:
        if not u or u.get("provider") not in PROVIDERS:
            continue
        i, o = int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0)
        secs = float(u.get("audio_seconds") or 0)
        if not (i or o or secs):
            continue
        out.append({"provider": u["provider"], "model": u.get("model"), "input_tokens": i or None,
                    "output_tokens": o or None, "audio_seconds": secs or None,
                    "requests": max(1, int(u.get("requests") or 1)),
                    "cost_usd": usage_cost(u["provider"], i, o, secs, u.get("model"))})
    return out


def log_event(kind: str, *, sid: str | None = None, video_id: str | None = None,
              video_title: str | None = None, question: str | None = None,
              answer: str | None = None, sources: list | None = None, model: str | None = None,
              latency_ms: int | None = None, prompt_tokens: int | None = None,
              completion_tokens: int | None = None, extra: dict | None = None,
              usage: list[dict] | None = None, requests: int | None = None,
              chat_id: str | None = None) -> int:
    """
    Record one thing the AI/app did. Returns the new row id.

    `usage` lists what each outside service used, e.g.
    [{"provider": "gemini", "model": "...", "input_tokens": 9000, "output_tokens": 800},
     {"provider": "deepgram", "model": "nova-2", "audio_seconds": 312.5}].
    Without it, prompt/completion tokens are taken to be Groq's (chat and summary).
    The event's own token and cost columns hold the totals across services.
    """
    if usage is None and (prompt_tokens or completion_tokens):
        usage = [{"provider": "groq", "model": model, "requests": requests,
                  "input_tokens": prompt_tokens, "output_tokens": completion_tokens}]
    items = _clean_usage(usage)
    if items:
        prompt_tokens = sum(u["input_tokens"] or 0 for u in items) or None
        completion_tokens = sum(u["output_tokens"] or 0 for u in items) or None
        cost = round(sum(u["cost_usd"] for u in items), 6)
    else:
        cost = None
    with _connect() as conn:
        cur = conn.execute(
            """INSERT INTO events (ts, kind, sid, video_id, video_title, question, answer, sources,
                                   model, latency_ms, prompt_tokens, completion_tokens, cost_usd, extra,
                                   chat_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (time.time(), kind, (sid or "")[:64] or None, video_id, video_title, question, answer,
             json.dumps(sources, ensure_ascii=False) if sources is not None else None,
             model, latency_ms, prompt_tokens, completion_tokens, cost,
             json.dumps(extra, ensure_ascii=False) if extra is not None else None,
             (chat_id or "")[:64] or None),
        )
        event_id = int(cur.lastrowid)
        conn.executemany(
            "INSERT INTO usage (event_id, provider, model, input_tokens, output_tokens, audio_seconds, "
            "cost_usd, requests) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(event_id, u["provider"], u["model"], u["input_tokens"], u["output_tokens"],
              u["audio_seconds"], u["cost_usd"], u["requests"]) for u in items],
        )
        return event_id


def add_to_event(event_id: int, *, usage: list[dict] | None = None, answer: str | None = None,
                 extra: dict | None = None, latency_ms: int | None = None) -> bool:
    """
    Add a later step to an event already logged — e.g. a summary's fact-check, which now
    runs after the summary is shown. Usage rows and totals are added, `extra` keys are
    merged in, `answer` replaces the stored answer, latency is added. False if no such event.
    """
    items = _clean_usage(usage)
    with _connect() as conn:
        row = conn.execute("SELECT extra FROM events WHERE id = ?", (event_id,)).fetchone()
        if not row:
            return False
        merged = {**_loads(row["extra"], {}), **(extra or {})}
        conn.execute(
            """UPDATE events SET
                   prompt_tokens     = NULLIF(COALESCE(prompt_tokens, 0) + ?, 0),
                   completion_tokens = NULLIF(COALESCE(completion_tokens, 0) + ?, 0),
                   cost_usd          = CASE WHEN ? THEN ROUND(COALESCE(cost_usd, 0) + ?, 6) ELSE cost_usd END,
                   latency_ms        = CASE WHEN ? IS NULL THEN latency_ms ELSE COALESCE(latency_ms, 0) + ? END,
                   answer            = COALESCE(?, answer),
                   extra             = ?
               WHERE id = ?""",
            (sum(u["input_tokens"] or 0 for u in items), sum(u["output_tokens"] or 0 for u in items),
             bool(items), sum(u["cost_usd"] for u in items), latency_ms, latency_ms or 0, answer,
             json.dumps(merged, ensure_ascii=False), event_id),
        )
        conn.executemany(
            "INSERT INTO usage (event_id, provider, model, input_tokens, output_tokens, audio_seconds, "
            "cost_usd, requests) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(event_id, u["provider"], u["model"], u["input_tokens"], u["output_tokens"],
              u["audio_seconds"], u["cost_usd"], u["requests"]) for u in items],
        )
    return True


def _event_row(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["sources"] = _loads(d.get("sources"), None)
    d["extra"] = _loads(d.get("extra"), None)
    d["usage"] = []
    return d


def _attach_usage(conn, events: list[dict]) -> list[dict]:
    """Fill each event's `usage` list (one entry per outside service it used)."""
    if not events:
        return events
    by_id = {e["id"]: e for e in events}
    ids = list(by_id)
    for start in range(0, len(ids), 500):            # stay under SQLite's variable limit
        chunk = ids[start:start + 500]
        rows = conn.execute(
            f"SELECT event_id, provider, model, input_tokens, output_tokens, audio_seconds, cost_usd, requests "
            f"FROM usage WHERE event_id IN ({','.join('?' * len(chunk))}) ORDER BY id", chunk).fetchall()
        for r in rows:
            u = dict(r)
            by_id[u.pop("event_id")]["usage"].append(u)
    return events


def query_events(q: str | None = None, kind: str | None = None, video_id: str | None = None,
                 limit: int = 200, offset: int = 0) -> list[dict]:
    """Newest-first audit rows, optionally filtered by text, kind or video."""
    where, params = [], []
    if q and q.strip():
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(question LIKE ? ESCAPE '\\' OR answer LIKE ? ESCAPE '\\' OR video_title LIKE ? ESCAPE '\\')")
        params += [like, like, like]
    if kind:
        where.append("kind = ?")
        params.append(kind)
    if video_id:
        where.append("video_id = ?")
        params.append(video_id)
    sql = "SELECT * FROM events"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?"
    params += [max(1, min(int(limit), 1000)), max(0, int(offset))]
    with _connect() as conn:
        return _attach_usage(conn, [_event_row(r) for r in conn.execute(sql, params).fetchall()])


# ───────────────────────── saved chats ─────────────────────────
# A chat is the questions asked about one video in one conversation. Each question's
# audit row carries its chat_id. Rows saved before chats had ids are grouped by the
# browser session they were asked in ("s-<sid>"), so older conversations show up too.

_CHAT_KEY = "COALESCE(chat_id, 's-' || COALESCE(sid, ''))"


def list_chats(video_id: str, limit: int = 30) -> list[dict]:
    """Saved chats about one video, most recently used first."""
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT {_CHAT_KEY} AS cid, ts, question FROM events "
            "WHERE kind = 'chat' AND video_id = ? ORDER BY ts, id", (video_id,)).fetchall()
    chats: dict[str, dict] = {}
    for r in rows:
        c = chats.setdefault(r["cid"], {"chat_id": r["cid"], "started_at": r["ts"],
                                        "first_question": r["question"] or "", "questions": 0})
        c["questions"] += 1
        c["last_at"] = r["ts"]
    return sorted(chats.values(), key=lambda c: c["last_at"], reverse=True)[:max(1, int(limit))]


def chat_messages(video_id: str, chat_id: str) -> list[dict]:
    """The questions and answers of one saved chat, oldest first."""
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT id, ts, question, answer, sources, extra FROM events "
            f"WHERE kind = 'chat' AND video_id = ? AND {_CHAT_KEY} = ? ORDER BY ts, id",
            (video_id, chat_id)).fetchall()
    out = []
    for r in rows:
        extra = _loads(r["extra"], {}) or {}
        out.append({"event_id": r["id"], "ts": r["ts"], "question": r["question"] or "",
                    "answer": r["answer"] or "", "sources": _loads(r["sources"], []) or [],
                    "pause_time": extra.get("pause_time"), "support": extra.get("support"),
                    "feedback": extra.get("feedback"), "trace_id": extra.get("trace_id")})
    return out


def event_stats(days: int = 30) -> dict:
    """Totals and per-day numbers for the audit page's metrics and charts."""
    since = time.time() - days * 86400
    with _connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        by_kind = {r["kind"]: r["n"] for r in conn.execute(
            "SELECT kind, COUNT(*) AS n FROM events GROUP BY kind").fetchall()}
        agg = conn.execute(
            "SELECT COALESCE(SUM(prompt_tokens),0) AS pt, "
            "COALESCE(SUM(completion_tokens),0) AS ct, COALESCE(SUM(cost_usd),0) AS cost FROM events"
        ).fetchone()
        # "Answer time" means chat answers and summaries — not video loads.
        lat = conn.execute(
            "SELECT AVG(latency_ms) FROM events WHERE kind IN ('chat', 'summary')").fetchone()[0]
        # calls = events that used the service; requests = calls actually sent to it.
        by_provider = {p: {"calls": 0, "requests": 0, "input_tokens": 0, "output_tokens": 0,
                           "audio_seconds": 0.0, "cost_usd": 0.0} for p in PROVIDERS}
        for r in conn.execute(
                "SELECT provider, COUNT(*) AS calls, COALESCE(SUM(COALESCE(requests, 1)),0) AS reqs, "
                "COALESCE(SUM(input_tokens),0) AS i, "
                "COALESCE(SUM(output_tokens),0) AS o, COALESCE(SUM(audio_seconds),0) AS secs, "
                "COALESCE(SUM(cost_usd),0) AS cost FROM usage "
                "WHERE event_id IN (SELECT id FROM events) GROUP BY provider").fetchall():
            if r["provider"] in by_provider:
                by_provider[r["provider"]] = {
                    "calls": r["calls"], "requests": int(r["reqs"]),
                    "input_tokens": int(r["i"]), "output_tokens": int(r["o"]),
                    "audio_seconds": round(float(r["secs"]), 1), "cost_usd": round(float(r["cost"]), 4)}
        per_day = [dict(r) for r in conn.execute(
            "SELECT date(ts, 'unixepoch', 'localtime') AS day, kind, COUNT(*) AS count, "
            "AVG(latency_ms) AS avg_latency_ms FROM events WHERE ts >= ? "
            "GROUP BY day, kind ORDER BY day", (since,)).fetchall()]
    return {
        "total": total,
        "by_kind": by_kind,
        "avg_latency_ms": round(lat) if lat is not None else None,
        "prompt_tokens": int(agg["pt"]),
        "completion_tokens": int(agg["ct"]),
        "cost_usd": round(float(agg["cost"]), 4),
        "by_provider": by_provider,
        "per_day": per_day,
        "retention_days": AUDIT_RETENTION_DAYS,
        "cache_ttl_days": CACHE_TTL_DAYS,
    }


def clear_events() -> int:
    with _connect() as conn:
        conn.execute("DELETE FROM usage")
        return conn.execute("DELETE FROM events").rowcount


def purge_old_events(days: float | None = None) -> int:
    """Delete audit rows older than the retention window."""
    keep = AUDIT_RETENTION_DAYS if days is None else days
    if not keep:
        return 0
    with _connect() as conn:
        cutoff = time.time() - keep * 86400
        conn.execute("DELETE FROM usage WHERE event_id IN (SELECT id FROM events WHERE ts < ?)", (cutoff,))
        return conn.execute("DELETE FROM events WHERE ts < ?", (cutoff,)).rowcount

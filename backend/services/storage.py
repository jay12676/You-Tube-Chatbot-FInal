"""
SQLite storage for the app: a transcript cache and an audit trail.

* Cache  - once a video has been transcribed (captions/Deepgram + the Gemini visual
           timeline) it is saved, so pasting the same URL again loads instantly and
           spends no AI quota.
* Audit  - every chat answer, summary, transcription and cache hit is logged with
           its sources, model, latency, token counts and an estimated cost.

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

# Rough Groq prices in USD per million tokens, used only for the "estimated cost"
# column. Override with GROQ_PRICE_IN_PER_M / GROQ_PRICE_OUT_PER_M to match your plan.
PRICE_IN_PER_M = float(os.getenv("GROQ_PRICE_IN_PER_M", "0.15"))
PRICE_OUT_PER_M = float(os.getenv("GROQ_PRICE_OUT_PER_M", "0.75"))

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
            _ready_paths.add(path)
        yield conn
        conn.commit()
    finally:
        conn.close()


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
    """Estimated USD cost from token counts (see PRICE_* above)."""
    return round(((prompt_tokens or 0) * PRICE_IN_PER_M + (completion_tokens or 0) * PRICE_OUT_PER_M) / 1_000_000, 6)


def log_event(kind: str, *, sid: str | None = None, video_id: str | None = None,
              video_title: str | None = None, question: str | None = None,
              answer: str | None = None, sources: list | None = None, model: str | None = None,
              latency_ms: int | None = None, prompt_tokens: int | None = None,
              completion_tokens: int | None = None, extra: dict | None = None) -> int:
    """Record one thing the AI/app did. Returns the new row id."""
    cost = estimate_cost(prompt_tokens, completion_tokens) if (prompt_tokens or completion_tokens) else None
    with _connect() as conn:
        cur = conn.execute(
            """INSERT INTO events (ts, kind, sid, video_id, video_title, question, answer, sources,
                                   model, latency_ms, prompt_tokens, completion_tokens, cost_usd, extra)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (time.time(), kind, (sid or "")[:64] or None, video_id, video_title, question, answer,
             json.dumps(sources, ensure_ascii=False) if sources is not None else None,
             model, latency_ms, prompt_tokens, completion_tokens, cost,
             json.dumps(extra, ensure_ascii=False) if extra is not None else None),
        )
        return int(cur.lastrowid)


def _event_row(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["sources"] = _loads(d.get("sources"), None)
    d["extra"] = _loads(d.get("extra"), None)
    return d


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
        return [_event_row(r) for r in conn.execute(sql, params).fetchall()]


def event_stats(days: int = 30) -> dict:
    """Totals and per-day numbers for the audit page's metrics and charts."""
    since = time.time() - days * 86400
    with _connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        by_kind = {r["kind"]: r["n"] for r in conn.execute(
            "SELECT kind, COUNT(*) AS n FROM events GROUP BY kind").fetchall()}
        agg = conn.execute(
            "SELECT AVG(latency_ms) AS lat, COALESCE(SUM(prompt_tokens),0) AS pt, "
            "COALESCE(SUM(completion_tokens),0) AS ct, COALESCE(SUM(cost_usd),0) AS cost FROM events"
        ).fetchone()
        per_day = [dict(r) for r in conn.execute(
            "SELECT date(ts, 'unixepoch', 'localtime') AS day, kind, COUNT(*) AS count, "
            "AVG(latency_ms) AS avg_latency_ms FROM events WHERE ts >= ? "
            "GROUP BY day, kind ORDER BY day", (since,)).fetchall()]
    return {
        "total": total,
        "by_kind": by_kind,
        "avg_latency_ms": round(agg["lat"]) if agg["lat"] is not None else None,
        "prompt_tokens": int(agg["pt"]),
        "completion_tokens": int(agg["ct"]),
        "cost_usd": round(float(agg["cost"]), 4),
        "per_day": per_day,
        "retention_days": AUDIT_RETENTION_DAYS,
        "cache_ttl_days": CACHE_TTL_DAYS,
    }


def clear_events() -> int:
    with _connect() as conn:
        return conn.execute("DELETE FROM events").rowcount


def purge_old_events(days: float | None = None) -> int:
    """Delete audit rows older than the retention window."""
    keep = AUDIT_RETENTION_DAYS if days is None else days
    if not keep:
        return 0
    with _connect() as conn:
        return conn.execute("DELETE FROM events WHERE ts < ?", (time.time() - keep * 86400,)).rowcount

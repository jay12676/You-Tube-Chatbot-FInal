"""
Audit trail & saved videos — a record of everything the AI did, and the videos that
have a saved copy (so opening them again is instant).
"""

import os
import sys
import time
from datetime import datetime

import pandas as pd
import requests
import streamlit as st
from dotenv import load_dotenv

_FRONTEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _FRONTEND)
load_dotenv(os.path.join(_FRONTEND, ".env"))
from view_helpers import clock, prefer_ipv4, saved_ago  # noqa: E402

BACKEND_URL = prefer_ipv4(os.getenv("BACKEND_URL", "http://localhost:8011"))

st.set_page_config(page_title="Audit Trail", page_icon="📜", layout="wide")

KIND_LABELS = {
    "chat": "💬 Question",
    "summary": "📋 Summary",
    "transcribe": "🎬 Transcribed",
    "cache_hit": "⚡ Saved copy used",
}


def api(method: str, path: str, **kwargs):
    try:
        r = requests.request(method, f"{BACKEND_URL}{path}", timeout=15, **kwargs)
        r.raise_for_status()
        return r.json()
    except Exception as e:  # noqa: BLE001
        st.error(f"❌ Could not reach the backend at {BACKEND_URL} ({type(e).__name__}). Is it running?")
        st.stop()


def when(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d %b %Y, %H:%M")


st.title("📜 Audit trail & saved videos")
st.page_link("app.py", label="← Back to the chatbot")

stats = api("GET", "/api/audit/stats")
cache = api("GET", "/api/cache")
tab_audit, tab_saved = st.tabs(["📜 Audit trail", f"💾 Saved videos ({len(cache['videos'])})"])

# ───────────────────────────── audit trail ─────────────────────────────
with tab_audit:
    by_kind = stats.get("by_kind", {})
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Total events", stats.get("total", 0))
    c2.metric("Questions", by_kind.get("chat", 0))
    c3.metric("Summaries", by_kind.get("summary", 0))
    c4.metric("Saved copy used", by_kind.get("cache_hit", 0),
              help="Times a video loaded instantly from its saved copy instead of being transcribed again.")
    c5.metric("Avg answer time", f"{stats['avg_latency_ms'] / 1000:.1f}s" if stats.get("avg_latency_ms") else "—")
    c6.metric("Est. AI cost", f"${stats.get('cost_usd', 0):.4f}",
              help="Estimated from token counts. Set GROQ_PRICE_IN_PER_M / GROQ_PRICE_OUT_PER_M in backend/.env "
                   "to match your plan's real prices.")
    st.caption(
        f"{stats.get('prompt_tokens', 0):,} tokens sent · {stats.get('completion_tokens', 0):,} tokens received · "
        f"history older than {int(stats.get('retention_days', 0))} days is deleted automatically."
    )

    per_day = pd.DataFrame(stats.get("per_day", []))
    if not per_day.empty:
        left, right = st.columns(2)
        with left:
            st.markdown("**Events per day**")
            counts = per_day.pivot_table(index="day", columns="kind", values="count", aggfunc="sum").fillna(0)
            counts.columns = [KIND_LABELS.get(k, k) for k in counts.columns]
            st.bar_chart(counts)
        with right:
            st.markdown("**Average answer time per day (seconds)**")
            lat = per_day[per_day["kind"].isin(["chat", "summary"])].dropna(subset=["avg_latency_ms"])
            if lat.empty:
                st.caption("No timed answers yet.")
            else:
                lat = lat.pivot_table(index="day", columns="kind", values="avg_latency_ms", aggfunc="mean") / 1000
                lat.columns = [KIND_LABELS.get(k, k) for k in lat.columns]
                st.line_chart(lat)

    st.divider()
    f1, f2, f3 = st.columns([3, 2, 3])
    q = f1.text_input("Search questions, answers and video titles", placeholder="e.g. outlets")
    kind_choice = f2.selectbox("Type", ["All"] + list(KIND_LABELS), format_func=lambda k: KIND_LABELS.get(k, k))
    video_titles = {v["video_id"]: v["title"] for v in cache["videos"]}
    vid_choice = f3.selectbox("Video", ["All"] + list(video_titles), format_func=lambda v: video_titles.get(v, v))

    params = {"limit": 500}
    if q.strip():
        params["q"] = q.strip()
    if kind_choice != "All":
        params["kind"] = kind_choice
    if vid_choice != "All":
        params["video_id"] = vid_choice
    events = api("GET", "/api/audit", params=params)["events"]

    if not events:
        st.info("Nothing here yet. Ask a question or get a summary and it will show up.")
    else:
        rows = [{
            "When": when(e["ts"]),
            "Type": KIND_LABELS.get(e["kind"], e["kind"]),
            "Video": e.get("video_title") or "",
            "Question": e.get("question") or "",
            "Answer": (e.get("answer") or "")[:140],
            "Sources": len(e["sources"]) if e.get("sources") else 0,
            "Time (s)": round(e["latency_ms"] / 1000, 1) if e.get("latency_ms") else None,
            "Tokens": (e.get("prompt_tokens") or 0) + (e.get("completion_tokens") or 0) or None,
            "Est. cost ($)": e.get("cost_usd"),
        } for e in events]
        st.caption(f"Showing {len(events)} most recent events.")
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        full = pd.DataFrame([{
            "id": e["id"], "when": when(e["ts"]), "type": e["kind"], "video": e.get("video_title"),
            "video_id": e.get("video_id"), "question": e.get("question"), "answer": e.get("answer"),
            "sources": "; ".join(f"{s.get('time')} {s.get('text')}" for s in (e.get("sources") or [])),
            "model": e.get("model"), "latency_ms": e.get("latency_ms"),
            "prompt_tokens": e.get("prompt_tokens"), "completion_tokens": e.get("completion_tokens"),
            "est_cost_usd": e.get("cost_usd"),
        } for e in events])
        st.download_button("⬇️ Download this view (.csv)", full.to_csv(index=False).encode("utf-8-sig"),
                           file_name="audit-trail.csv", mime="text/csv")

        st.markdown("#### Look at one event in full")
        pick = st.selectbox(
            "Event", events, label_visibility="collapsed",
            format_func=lambda e: f"{when(e['ts'])} · {KIND_LABELS.get(e['kind'], e['kind'])} · "
                                  f"{(e.get('question') or e.get('video_title') or '')[:70]}",
        )
        if pick:
            st.markdown(f"**Video:** {pick.get('video_title') or '—'}")
            if pick.get("question"):
                st.markdown(f"**Question:** {pick['question']}")
            if pick.get("answer"):
                st.markdown("**Answer:**")
                st.write(pick["answer"])
            if pick.get("sources"):
                st.markdown("**Transcript lines it was based on:**")
                for s in pick["sources"]:
                    st.markdown(f"- `{s.get('time') or clock(s.get('start', 0))}` {s.get('text', '')}")
            fc = (pick.get("extra") or {}).get("fact_check")
            if fc:
                st.markdown(f"**Fact-check:** {fc.get('status')} — {fc.get('checked', 0)} claims checked, "
                            f"{len(fc.get('removed') or [])} unsupported")
                for r in fc.get("removed") or []:
                    st.markdown(f"- ~~{r.get('claim', '')}~~ — {r.get('reason', '')}")
            st.caption(
                f"Model: {pick.get('model') or '—'} · answer time: "
                f"{(pick.get('latency_ms') or 0) / 1000:.1f}s · tokens: {pick.get('prompt_tokens') or 0:,} in / "
                f"{pick.get('completion_tokens') or 0:,} out · est. cost: ${pick.get('cost_usd') or 0:.5f}"
            )

    with st.expander("🗑️ Delete the whole history"):
        st.caption("This removes the audit trail only. Saved videos are kept.")
        sure = st.checkbox("Yes, delete all audit history", key="confirm_clear_audit")
        if st.button("Delete history", disabled=not sure):
            gone = api("DELETE", "/api/audit")["deleted"]
            st.success(f"Deleted {gone} events.")
            time.sleep(0.8)
            st.rerun()

# ───────────────────────────── saved videos ─────────────────────────────
with tab_saved:
    st.caption(
        f"Videos you have already transcribed are saved, so opening them again is instant and uses no AI quota. "
        f"A saved copy is replaced automatically after {int(cache.get('ttl_days', 30))} days, or any time you "
        "press “Re-transcribe” on the video."
    )
    if not cache["videos"]:
        st.info("No saved videos yet. Transcribe a video and it will appear here.")
    for v in cache["videos"]:
        a, b, c, d = st.columns([6, 3, 2, 1])
        a.markdown(f"**{v['title'] or v['video_id']}**  \n`{v['video_id']}`")
        b.caption(f"{clock(v['duration'])} · {v['language'].upper() or '—'} · {v['segments']} lines · "
                  f"{v['visuals']} visual moments")
        c.caption(f"saved {saved_ago(v['saved_at'])}")
        if d.button("🗑️", key=f"del_{v['video_id']}", help="Forget this saved copy"):
            api("DELETE", f"/api/cache/{v['video_id']}")
            st.rerun()

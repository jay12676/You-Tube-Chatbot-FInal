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
from view_helpers import clock, prefer_ipv4, saved_ago, support_note  # noqa: E402

BACKEND_URL = prefer_ipv4(os.getenv("BACKEND_URL", "http://localhost:8011"))

st.set_page_config(page_title="Audit Trail", page_icon="📜", layout="wide")

KIND_LABELS = {
    "chat": "💬 Question",
    "summary": "📋 Summary",
    "transcribe": "🎬 Transcribed",
    "cache_hit": "⚡ Saved copy used",
}

SERVICE_NAMES = {"groq": "Groq", "gemini": "Gemini", "deepgram": "Deepgram"}
DASH = "—"

# Short labels for the answer check (chat) and the fact-check (summary) in the table.
CHECK_LABELS = {"supported": "✅ backed", "partly": "🟡 partly", "unsupported": "⚠️ not backed",
                "no_sources": "ℹ️ no lines cited", "skipped": "skipped",
                "clean": "✅ all backed", "revised": "✂️ fixed", "flagged": "⚠️ flagged"}


FEEDBACK_LABELS = {"up": "👍", "down": "👎"}


def check_label(e: dict) -> str:
    extra = e.get("extra") or {}
    result = extra.get("support") if e["kind"] == "chat" else extra.get("fact_check")
    return CHECK_LABELS.get((result or {}).get("status"), DASH)


def services_used(e: dict) -> str | None:
    """Which outside services an event used, in plain words."""
    names = [SERVICE_NAMES[u["provider"]] for u in e.get("usage") or [] if u.get("provider") in SERVICE_NAMES]
    if names:
        return " + ".join(dict.fromkeys(names))
    if e["kind"] == "cache_hit":
        return "none (saved copy)"
    if e["kind"] == "transcribe" and (e.get("extra") or {}).get("transcript_source") == "captions":
        return "YouTube captions (free)"
    return None


def audio_minutes(e: dict) -> float | None:
    secs = sum(u.get("audio_seconds") or 0 for u in e.get("usage") or [])
    return round(secs / 60, 1) if secs else None


def plural(n: int, word: str) -> str:
    if n == 1:
        return f"{n} {word}"
    return f"{n} {word[:-1]}ies" if word.endswith("y") else f"{n} {word}s"


def usage_line(u: dict) -> str:
    """One service's usage, e.g. 'Gemini (gemini-flash-latest): 9,120 tokens in / 812 out · $0.00477'."""
    name = SERVICE_NAMES.get(u.get("provider"), u.get("provider"))
    model = f" ({u['model']})" if u.get("model") else ""
    if u.get("provider") == "deepgram":
        amount = f"{(u.get('audio_seconds') or 0) / 60:.1f} min of audio"
    else:
        amount = f"{u.get('input_tokens') or 0:,} tokens in / {u.get('output_tokens') or 0:,} out"
    if (u.get("requests") or 1) > 1:
        amount += f" over {u['requests']} requests"
    return f"{name}{model}: {amount} · est. ${u.get('cost_usd') or 0:.5f}"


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
    c1, c2, c3, c4, c4b, c5, c6 = st.columns(7)
    c1.metric("Total events", stats.get("total", 0),
              help="Questions + Summaries + Transcribed + Saved copy used.")
    c2.metric("Questions", by_kind.get("chat", 0))
    c3.metric("Summaries", by_kind.get("summary", 0))
    c4.metric("Transcribed", by_kind.get("transcribe", 0),
              help="Times a video was processed from scratch (captions or Deepgram, plus Gemini) and "
                   "saved — the first time it was opened, or when Re-transcribe was pressed.")
    c4b.metric("Saved copy used", by_kind.get("cache_hit", 0),
               help="Times a video loaded instantly from its saved copy instead of being transcribed again.")
    c5.metric("Avg answer time", f"{stats['avg_latency_ms'] / 1000:.1f}s" if stats.get("avg_latency_ms") else "—")
    c6.metric("Est. AI cost", f"${stats.get('cost_usd', 0):.4f}",
              help="Groq + Gemini + Deepgram, priced at their paid-plan list prices. On free tiers you pay "
                   "nothing. YouTube captions and saved copies are always free. Prices can be changed in "
                   "backend/.env (GROQ_PRICE_*, GEMINI_PRICE_*, DEEPGRAM_PRICE_PER_MIN).")

    st.markdown("**What each AI service used**")
    prov = stats.get("by_provider") or {}
    g, m, d = (prov.get(k) or {} for k in ("groq", "gemini", "deepgram"))
    p1, p2, p3 = st.columns(3)
    p1.metric("Groq — summaries & chat", f"{g.get('input_tokens', 0) + g.get('output_tokens', 0):,} tokens",
              help="Groq writes the summaries, fact-checks and chat answers. A fact-checked summary is 2 "
                   "requests (the summary, then the check), or 3 if the check had to be retried.")
    p1.caption(f"{g.get('input_tokens', 0):,} in / {g.get('output_tokens', 0):,} out · "
               f"{plural(g.get('requests', g.get('calls', 0)), 'request')} "
               f"({plural(by_kind.get('chat', 0), 'question')} + {plural(by_kind.get('summary', 0), 'summary')}) · "
               f"est. ${g.get('cost_usd', 0):.4f}")
    p2.metric("Gemini — visual timeline", f"{m.get('input_tokens', 0) + m.get('output_tokens', 0):,} tokens",
              help="Gemini watches the video to build the visual timeline. Most of its tokens are the video itself.")
    p2.caption(f"{m.get('input_tokens', 0):,} in / {m.get('output_tokens', 0):,} out · "
               f"{plural(m.get('requests', m.get('calls', 0)), 'request')} · est. ${m.get('cost_usd', 0):.4f}")
    p3.metric("Deepgram — speech to text", f"{d.get('audio_seconds', 0) / 60:.1f} min of audio",
              help="Deepgram is only used for videos without YouTube captions. It charges per minute of "
                   "audio, not per token.")
    p3.caption(f"{plural(d.get('calls', 0), 'video')} · est. ${d.get('cost_usd', 0):.4f}")
    st.caption(
        "Videos with YouTube captions and videos loaded from a saved copy use no AI for the transcript. "
        "Usage from before this was tracked shows Groq only. "
        f"History older than {int(stats.get('retention_days', 0))} days is deleted automatically."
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
                if len(lat) < 2:
                    # A line needs two days to draw; with one day, show bars instead.
                    st.bar_chart(lat, stack=False)
                else:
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
        def cell(value, fmt: str) -> str:
            """A number as text, or a dash when there is nothing to show (instead of 'None')."""
            return DASH if value is None else fmt.format(value)

        rows = [{
            "When": when(e["ts"]),
            "Type": KIND_LABELS.get(e["kind"], e["kind"]),
            "Video": e.get("video_title") or "",
            "Question": e.get("question") or "",
            "Answer": (e.get("answer") or "")[:140],
            # Only chat answers have sources; other rows show a dash, not 0.
            "Sources": cell(len(e.get("sources") or []) if e["kind"] == "chat" else None, "{}"),
            "Check": check_label(e),
            "Feedback": FEEDBACK_LABELS.get((e.get("extra") or {}).get("feedback"), DASH),
            "AI used": services_used(e) or DASH,
            "Time (s)": cell(e["latency_ms"] / 1000 if e.get("latency_ms") is not None else None, "{:.1f}"),
            "Tokens": cell((e.get("prompt_tokens") or 0) + (e.get("completion_tokens") or 0) or None, "{:,}"),
            "Audio (min)": cell(audio_minutes(e), "{:.1f}"),
            "Est. cost ($)": cell(e.get("cost_usd"), "{:.4f}"),
        } for e in events]
        st.caption(f"Showing {len(events)} most recent events.")
        right = st.column_config.TextColumn(alignment="right")
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True,
                     column_config={c: right for c in ("Sources", "Time (s)", "Tokens", "Audio (min)",
                                                       "Est. cost ($)")})

        full = pd.DataFrame([{
            "id": e["id"], "when": when(e["ts"]), "type": e["kind"], "video": e.get("video_title"),
            "video_id": e.get("video_id"), "question": e.get("question"), "answer": e.get("answer"),
            "sources": "; ".join(f"{s.get('time')} {s.get('text')}" for s in (e.get("sources") or [])),
            "model": e.get("model"), "latency_ms": e.get("latency_ms"),
            "prompt_tokens": e.get("prompt_tokens"), "completion_tokens": e.get("completion_tokens"),
            "check": (e.get("extra") or {}).get("support", {}).get("status")
                     or ((e.get("extra") or {}).get("fact_check") or {}).get("status"),
            "feedback": (e.get("extra") or {}).get("feedback"),
            "langfuse_trace_id": (e.get("extra") or {}).get("trace_id"),
            "ai_used": services_used(e), "audio_minutes": audio_minutes(e),
            "usage_detail": "; ".join(usage_line(u) for u in e.get("usage") or []),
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
            sup = (pick.get("extra") or {}).get("support")
            if sup:
                st.markdown(f"**Answer check:** {support_note(sup)}"
                            + (f" _({sup['reason']})_" if sup.get("reason") and sup.get("status") != "skipped" else ""))
                for q in sup.get("unsupported") or []:
                    st.markdown(f"- {q}")
            took = f"{pick['latency_ms'] / 1000:.1f}s" if pick.get("latency_ms") is not None else DASH
            st.markdown(f"**AI used:** {services_used(pick) or DASH} · **time:** {took} · "
                        f"**est. cost:** ${pick.get('cost_usd') or 0:.5f}")
            for u in pick.get("usage") or []:
                st.caption("• " + usage_line(u))
            fb = (pick.get("extra") or {}).get("feedback")
            if fb:
                st.markdown(f"**Viewer feedback:** {FEEDBACK_LABELS[fb]} "
                            + ("helpful" if fb == "up" else "not helpful"))
            tid = (pick.get("extra") or {}).get("trace_id")
            if tid:
                st.caption(f"🔎 Langfuse trace id: `{tid}` (paste it into Langfuse's search to see every step)")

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

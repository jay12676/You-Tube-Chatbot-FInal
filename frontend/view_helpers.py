"""Pure helpers for the transcript / visual-timeline panels (no Streamlit here,
so they can be unit-tested directly)."""

from html import escape as html_escape

# How much speech goes into one readable paragraph of the full transcript.
BLOCK_SECONDS = 30


def clock(seconds: float) -> str:
    """Format seconds as M:SS or H:MM:SS."""
    s = max(0, int(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def moments_up_to(visual_segments: list, pause_time: float | None, show_all: bool) -> list:
    """Visual moments the viewer may see.

    Hides moments that start after the pause point (spoilers) unless
    ``show_all`` is set. With no pause point and ``show_all`` off, nothing is
    shown yet.
    """
    if show_all:
        return list(visual_segments)
    if not pause_time or pause_time <= 0:
        return []
    return [v for v in visual_segments if float(v.get("start", 0)) <= pause_time]


def transcript_blocks(segments: list, pause_time: float | None = None,
                      show_all: bool = True, window: int = BLOCK_SECONDS) -> list[tuple[float, str]]:
    """Group caption/ASR segments into ``(start_seconds, paragraph)`` blocks.

    Tiny one-word segments are merged so the text reads as sentences. Segments
    starting after ``pause_time`` are dropped unless ``show_all`` is set; with
    no pause point and ``show_all`` off the result is empty.
    """
    if not show_all:
        if not pause_time or pause_time <= 0:
            return []
        segments = [s for s in segments if float(s.get("start", 0)) <= pause_time]

    blocks: list[tuple[float, list[str]]] = []
    for seg in sorted(segments, key=lambda s: float(s.get("start", 0))):
        text = " ".join(str(seg.get("text", "")).split())
        if not text:
            continue
        start = float(seg.get("start", 0))
        if not blocks or start - blocks[-1][0] >= window:
            blocks.append((start, [text]))
        else:
            blocks[-1][1].append(text)
    return [(start, " ".join(parts)) for start, parts in blocks]


def _time_chip(start: float, label: str | None = None) -> str:
    """A ▶ M:SS button that jumps the video to ``start`` (see _clickable_frame)."""
    return (f"<button class='t' data-t='{float(start):.2f}' title='Jump the video here'>"
            f"▶ {html_escape(label if label is not None else clock(start))}</button>")


def _clickable_frame(body: str, css: str = "") -> str:
    """Wrap ``body`` as a page for its own iframe whose ▶ time chips seek the video.

    Clicking a chip posts a ``yt_seek`` message to every frame on the page; only
    the video player listens and jumps to that moment. The frame also reports its
    real height, because Streamlit sizes it from max(content, its starting height),
    which left an empty gap under short content (if Streamlit ever changes that
    message, the gap returns, nothing breaks).
    """
    return (
        "<style>"
        "body{margin:0;font-family:'Source Sans Pro',system-ui,sans-serif;color:#cbd5e1}"
        ".t{flex:0 0 auto;cursor:pointer;border:1px solid #4c1d95;background:#1e1b4b;color:#c4b5fd;"
        "border-radius:6px;padding:1px 8px;font:600 12px monospace}"
        ".t:hover{background:#4c1d95;color:#fff}"
        f"{css}"
        "</style>"
        f"<div id='w' style='padding:1px 0'>{body}</div>"
        "<script>document.querySelectorAll('.t').forEach(function(b){b.onclick=function(){"
        "var m={type:'yt_seek',time:parseFloat(b.dataset.t)};var f=window.parent.frames;"
        "for(var i=0;i<f.length;i++){try{f[i].postMessage(m,'*')}catch(e){}}}});"
        "(function(){var w=document.getElementById('w');function fit(){"
        "window.parent.postMessage({type:'streamlit:iframe:setSize',"
        "width:Math.ceil(document.body.getBoundingClientRect().width),"
        "height:Math.ceil(w.getBoundingClientRect().height)+4},'*')}"
        "window.addEventListener('load',function(){setTimeout(fit,0)});"
        "if(window.ResizeObserver){new ResizeObserver(fit).observe(w)}})();"
        "</script>"
    )


def transcript_html(blocks: list[tuple[float, str]]) -> str:
    """Readable, HTML-escaped paragraphs in a scroll box, each with a ▶ time that
    jumps the video there. For its own iframe (st.iframe)."""
    rows = "".join(
        f"<div class='p'>{_time_chip(start)}<span class='x'>{html_escape(text)}</span></div>"
        for start, text in blocks
    )
    return _clickable_frame(
        f"<div class='box'>{rows}</div>",
        ".box{max-height:480px;overflow-y:auto;padding:4px 12px;background:#0f172a;"
        "border:1px solid #1e293b;border-radius:10px}"
        ".p{display:flex;gap:14px;align-items:baseline;padding:7px 0;border-bottom:1px solid #1e293b}"
        ".p:last-child{border-bottom:0}"
        ".x{color:#e2e8f0;font-size:16px;line-height:1.7}",
    )


def timeline_html(moments: list) -> str:
    """Visual-timeline rows (▶ time, kind, description), HTML-escaped, each time
    jumping the video there. For its own iframe (st.iframe)."""
    rows = "".join(
        "<div class='r'>"
        f"<div>{_time_chip(float(v.get('start', 0)))}"
        f"<span class='k'>{html_escape(str(v.get('label', 'scene')))}</span></div>"
        f"<div class='d'>{html_escape(str(v.get('description', '')))}</div>"
        "</div>"
        for v in moments
    )
    return _clickable_frame(
        rows,
        ".r{padding:6px 0;border-bottom:1px solid #1e293b}.r:last-child{border-bottom:0}"
        ".k{color:#38bdf8;font-size:12.5px;text-transform:uppercase;margin-left:8px}"
        ".d{color:#cbd5e1;font-size:14.5px;margin-top:3px}",
    )


def transcript_text(blocks: list[tuple[float, str]]) -> str:
    """Plain-text version for the download button (one timestamped paragraph each)."""
    return "\n\n".join(f"[{clock(start)}] {text}" for start, text in blocks) + ("\n" if blocks else "")


# ── saved-copy badge, clickable sources, fact-check note ─────────────────────

def saved_ago(saved_at: float | None, now: float | None = None) -> str:
    """'just now', '5 minutes ago', '3 hours ago', '2 days ago' for the saved-copy badge."""
    import time as _time
    if not saved_at:
        return "earlier"
    secs = max(0, int((now if now is not None else _time.time()) - float(saved_at)))
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if secs >= size:
            n = secs // size
            return f"{n} {unit}{'s' if n != 1 else ''} ago"
    return "just now"


def sources_html(sources: list[dict]) -> str:
    """Small clickable list of the transcript lines an answer used.

    Rendered in its own iframe. Clicking a time chip posts a ``yt_seek`` message to
    every frame on the page; only the video player listens and jumps to that moment.
    """
    rows = "".join(
        "<div class='row'>"
        f"{_time_chip(float(s.get('start', 0)), str(s.get('time', clock(s.get('start', 0)))))}"
        f"<span class='x{' v' if s.get('kind') == 'visual' else ''}'>"
        f"{'🖼 ' if s.get('kind') == 'visual' else ''}{html_escape(str(s.get('text', '')))}</span>"
        "</div>"
        for s in sources
    )
    return _clickable_frame(
        "<div class='h'>📎 Sources — click a time to jump the video there</div>" + rows,
        ".h{font-size:12px;color:#94a3b8;margin:2px 0 4px}"
        ".row{display:flex;gap:10px;align-items:baseline;padding:3px 0}"
        ".x{font-size:13px;line-height:1.45;color:#cbd5e1}.v{color:#7dd3fc}",
    )


# ── answer feedback ──────────────────────────────────────────────────────────

def feedback_toast(value, ok: bool) -> str:
    """The pop-up shown after a 👍/👎 click. value: 1 = 👍, 0 = 👎, None = vote taken back."""
    if not ok:
        return "⚠️ Couldn't save your vote. Check that the backend is running, then try again."
    if value is None:
        return "↩️ Vote removed."
    if value == 1:
        return "👍 Thanks, your vote is saved."
    return "👎 Thanks, your vote is saved. It helps find weak answers."


# ── saved chats ──────────────────────────────────────────────────────────────

def chat_label(chat: dict) -> str:
    """Sidebar row for a saved chat: its first question, then when it was started.

    Both stay the same as the chat grows, so the list never shows a stale count.
    """
    import time as _time
    when = _time.strftime("%d %b, %H:%M", _time.localtime(float(chat.get("started_at") or 0)))
    q = " ".join(str(chat.get("first_question") or "").split()) or "(no question)"
    q = q if len(q) <= 34 else q[:33].rstrip() + "…"
    return f"{q}  \n:gray[{when}]"


def history_from_saved(messages: list[dict]) -> list[dict]:
    """Turn a saved chat (one row per question) back into the chat's message list.

    Each answer gets a stable 'mid' from its audit row, so its 👍/👎 widget keeps the
    same key every time the chat is opened, and 'feedback' as the widget value
    (1 = 👍, 0 = 👎, None = no vote).
    """
    out: list[dict] = []
    for m in messages:
        out.append({"role": "user", "content": m.get("question", "")})
        out.append({
            "role": "assistant", "content": m.get("answer", ""), "sources": m.get("sources") or [],
            "pause": m.get("pause_time"), "support": m.get("support"), "check_pending": False,
            "question": m.get("question", ""), "event_id": m.get("event_id"),
            "trace_id": m.get("trace_id"), "mid": f"e{m.get('event_id')}",
            "feedback": {"up": 1, "down": 0}.get(m.get("feedback")),
        })
    return out


def fact_check_note(fc: dict | None) -> tuple[str, str] | None:
    """(level, message) describing a fact-check result for the summary card, or None."""
    if not fc:
        return None
    status, checked = fc.get("status"), int(fc.get("checked") or 0)
    removed, kept = len(fc.get("removed") or []), len(fc.get("kept") or [])

    def plural(n: int) -> str:
        return "" if n == 1 else "s"

    if status == "clean":
        return "success", f"✅ Fact-checked against the transcript: {checked} claims checked, all supported."
    if status == "revised":
        msg = (f"✅ Fact-checked: {checked} claims checked, {removed} unsupported "
               f"statement{plural(removed)} removed from the summary.")
        if kept:
            msg += f" {kept} more could not be removed automatically — see below."
        if checked and removed >= 3 and removed >= 0.75 * checked:
            msg += (" Most of the summary couldn't be backed by the transcript, which is common "
                    "for songs and clips with little speech.")
        return ("warning" if kept else "success"), msg
    if status == "flagged":
        return "warning", (f"⚠️ Fact-check found {kept} statement{plural(kept)} the video does not clearly "
                           "support, but could not remove them automatically — see below.")
    return "info", "ℹ️ Fact-check was skipped" + (f" ({fc['reason']})." if fc.get("reason") else ".")


def support_note(support: dict | None) -> str | None:
    """One line under a chat answer saying whether the cited transcript lines back it."""
    if not support:
        return None
    status, reason = support.get("status"), (support.get("reason") or "").strip()
    if status == "supported":
        return "✅ Checked: this answer is backed by the transcript lines below."
    if status == "partly":
        return "🟡 Partly backed: some of this answer isn't in the transcript lines below."
    if status == "unsupported":
        return "⚠️ Not backed: the transcript lines below don't say this — treat this answer with care."
    if status == "no_sources":
        return "ℹ️ This answer cites no transcript lines, so there was nothing to check."
    return "ℹ️ Answer check skipped" + (f" ({reason})." if reason else ".")


def prefer_ipv4(url: str) -> str:
    """Use 127.0.0.1 instead of 'localhost' for the backend address.

    On Windows, 'localhost' resolves to IPv6 (::1) first, and when nothing listens
    there every single request waits ~2 seconds before falling back to IPv4.
    Any other host (a real server name, an IP) is left untouched.
    """
    from urllib.parse import urlsplit, urlunsplit
    parts = urlsplit(url)
    if (parts.hostname or "").lower() != "localhost":
        return url
    netloc = "127.0.0.1" + (f":{parts.port}" if parts.port else "")
    return urlunsplit(parts._replace(netloc=netloc))

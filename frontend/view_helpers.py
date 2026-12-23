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


def transcript_html(blocks: list[tuple[float, str]]) -> str:
    """Readable, HTML-escaped paragraphs with a timestamp each, in a scroll box.

    Built without blank lines or leading spaces so Markdown leaves it alone.
    """
    rows = "".join(
        "<div style='display:flex;gap:14px;padding:7px 0;border-bottom:1px solid #1e293b;'>"
        f"<span style='flex:0 0 auto;color:#a78bfa;font-family:monospace;font-size:0.8rem;"
        f"padding-top:3px;min-width:52px;'>{clock(start)}</span>"
        f"<span style='color:#e2e8f0;font-size:1rem;line-height:1.7;'>{html_escape(text)}</span>"
        "</div>"
        for start, text in blocks
    )
    return (
        "<div style='max-height:480px;overflow-y:auto;padding:4px 12px;"
        "background:#0f172a;border:1px solid #1e293b;border-radius:10px;'>"
        f"{rows}</div>"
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
        f"<button class='t' data-t='{float(s.get('start', 0)):.2f}' title='Jump the video here'>"
        f"▶ {html_escape(str(s.get('time', clock(s.get('start', 0)))))}</button>"
        f"<span class='x{' v' if s.get('kind') == 'visual' else ''}'>"
        f"{'🖼 ' if s.get('kind') == 'visual' else ''}{html_escape(str(s.get('text', '')))}</span>"
        "</div>"
        for s in sources
    )
    return (
        "<style>"
        "body{margin:0;font-family:'Source Sans Pro',system-ui,sans-serif;color:#cbd5e1}"
        ".h{font-size:12px;color:#94a3b8;margin:2px 0 4px}"
        ".row{display:flex;gap:10px;align-items:baseline;padding:3px 0}"
        ".t{flex:0 0 auto;cursor:pointer;border:1px solid #4c1d95;background:#1e1b4b;color:#c4b5fd;"
        "border-radius:6px;padding:1px 8px;font:600 12px monospace}"
        ".t:hover{background:#4c1d95;color:#fff}"
        ".x{font-size:13px;line-height:1.45;color:#cbd5e1}.v{color:#7dd3fc}"
        "</style>"
        "<div id='w' style='padding:1px 0'>"
        "<div class='h'>📎 Sources — click a time to jump the video there</div>"
        f"{rows}"
        "</div>"
        "<script>document.querySelectorAll('.t').forEach(function(b){b.onclick=function(){"
        "var m={type:'yt_seek',time:parseFloat(b.dataset.t)};var f=window.parent.frames;"
        "for(var i=0;i<f.length;i++){try{f[i].postMessage(m,'*')}catch(e){}}}});"
        # Streamlit sizes this frame from max(content, the frame's own starting height), so a
        # short list kept an empty gap under it. Report the list's real height instead, using
        # the message Streamlit's own size script sends (if that ever changes, the gap returns,
        # nothing breaks).
        "(function(){var w=document.getElementById('w');function fit(){"
        "window.parent.postMessage({type:'streamlit:iframe:setSize',"
        "width:Math.ceil(document.body.getBoundingClientRect().width),"
        "height:Math.ceil(w.getBoundingClientRect().height)+4},'*')}"
        "window.addEventListener('load',function(){setTimeout(fit,0)});"
        "if(window.ResizeObserver){new ResizeObserver(fit).observe(w)}})();"
        "</script>"
    )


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

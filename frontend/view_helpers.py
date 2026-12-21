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

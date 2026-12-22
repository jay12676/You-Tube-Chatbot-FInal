"""
Notes service: turn a video's transcript + on-screen visuals into a downloadable
PDF study pack — screenshots of the slides/diagrams paired with distilled notes.

Frame extraction (ffmpeg) and screenshots are best-effort: if anything fails the
PDF is still produced as text-only.
"""

import os
import subprocess
import tempfile
import urllib.request

# Bundled Unicode font so non-latin transcripts don't crash the PDF.
# backend/services/notes_service.py → project root is three dirs up.
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_FONT_PATH = os.path.join(_ROOT, "assets", "fonts", "DejaVuSans.ttf")
# DejaVu has no Devanagari (Hindi/Marathi), so Noto Sans Devanagari (SIL OFL, see
# assets/fonts/NotoSansDevanagari-OFL.txt) is used as a fallback for those characters.
_DEVA_FONT_PATH = os.path.join(_ROOT, "assets", "fonts", "NotoSansDevanagari-Regular.ttf")

# DejaVu covers Latin, Greek and Cyrillic. Every other script needs its own fallback font,
# or its characters silently vanish from the PDF. (start, end) Unicode ranges → font.
# The small fonts are bundled (assets/fonts, SIL OFL — see NotoSans-OFL.txt).
_FONTS_DIR = os.path.join(_ROOT, "assets", "fonts")
_SCRIPT_FONTS: list[tuple[str, str, list[tuple[int, int]]]] = [
    ("Devanagari", "NotoSansDevanagari-Regular.ttf", [(0x0900, 0x097F), (0xA8E0, 0xA8FF)]),
    ("Bengali", "NotoSansBengali-Regular.ttf", [(0x0980, 0x09FF)]),
    ("Gurmukhi", "NotoSansGurmukhi-Regular.ttf", [(0x0A00, 0x0A7F)]),
    ("Gujarati", "NotoSansGujarati-Regular.ttf", [(0x0A80, 0x0AFF)]),
    ("Oriya", "NotoSansOriya-Regular.ttf", [(0x0B00, 0x0B7F)]),
    ("Tamil", "NotoSansTamil-Regular.ttf", [(0x0B80, 0x0BFF)]),
    ("Telugu", "NotoSansTelugu-Regular.ttf", [(0x0C00, 0x0C7F)]),
    ("Kannada", "NotoSansKannada-Regular.ttf", [(0x0C80, 0x0CFF)]),
    ("Malayalam", "NotoSansMalayalam-Regular.ttf", [(0x0D00, 0x0D7F)]),
    ("Sinhala", "NotoSansSinhala-Regular.ttf", [(0x0D80, 0x0DFF)]),
    ("Thai", "NotoSansThai-Regular.ttf", [(0x0E00, 0x0E7F)]),
    ("Hebrew", "NotoSansHebrew-Regular.ttf", [(0x0590, 0x05FF), (0xFB1D, 0xFB4F)]),
    ("Arabic", "NotoSansArabic-Regular.ttf",            # Arabic, Urdu, Persian
     [(0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF)]),
]

# Chinese/Japanese and Korean fonts are 5-8 MB each — too big to keep in the repo — so
# they are downloaded once, the first time a PDF needs them, into data/fonts/ (git-ignored).
# The Simplified Chinese font also covers Traditional characters and Japanese kana.
FONT_CACHE_DIR = os.getenv("FONT_CACHE_DIR") or os.path.join(_ROOT, "data", "fonts")
_CJK_BASE = "https://github.com/notofonts/noto-cjk/raw/main/Sans/SubsetOTF"
_CJK_FONTS: list[tuple[str, str, str, list[tuple[int, int]]]] = [
    ("Korean", "NotoSansKR-Regular.otf", f"{_CJK_BASE}/KR/NotoSansKR-Regular.otf",
     [(0x1100, 0x11FF), (0x3130, 0x318F), (0xAC00, 0xD7AF)]),
    ("CJK", "NotoSansSC-Regular.otf", f"{_CJK_BASE}/SC/NotoSansSC-Regular.otf",
     [(0x2E80, 0x2FDF), (0x3000, 0x30FF), (0x31F0, 0x31FF), (0x3400, 0x4DBF), (0x4E00, 0x9FFF),
      (0xF900, 0xFAFF), (0xFF00, 0xFFEF)]),
]
_DOWNLOAD_TIMEOUT = 120

_PURPLE = (124, 58, 237)
_DARK = (30, 30, 30)
_GREY = (90, 90, 90)


def _fmt_ts(seconds: float) -> str:
    """Format seconds as MM:SS or H:MM:SS."""
    s = int(seconds)
    h, m, sec = s // 3600, (s % 3600) // 60, s % 60
    return f"{h}:{m:02d}:{sec:02d}" if h > 0 else f"{m:02d}:{sec:02d}"


# If a grabbed frame is blank, try again this many seconds later (in order).
_BLANK_RETRY_OFFSETS = (1.0, 2.0, 3.0)


def _is_blank(path: str) -> bool:
    """True if an image is essentially one flat colour (solid black/white fade)."""
    try:
        from PIL import Image, ImageStat
        with Image.open(path) as im:
            stat = ImageStat.Stat(im.convert("L").resize((64, 64)))
        mean, spread = stat.mean[0], stat.stddev[0]
        return spread < 6 and (mean < 20 or mean > 235)
    except Exception:  # noqa: BLE001 - unreadable → treat as usable, don't loop
        return False


def _image_height_mm(path: str, width_mm: float) -> float:
    """Height an image will occupy when drawn `width_mm` wide (0 if unreadable)."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
        return width_mm * h / w if w else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def _dedupe_and_cap(timestamps: list, max_frames: int = 40) -> list:
    """
    Sort timestamps, collapse any within 1.0s of the previously kept one, then
    evenly sample down to max_frames if needed.
    """
    kept: list[float] = []
    last = None
    for t in sorted(float(x) for x in timestamps):
        if last is None or t - last >= 1.0:
            kept.append(t)
            last = t
    if len(kept) > max_frames:
        step = len(kept) / max_frames
        kept = [kept[int(i * step)] for i in range(max_frames)]
    return kept


_FRAME_WORKERS = 4         # screenshots grabbed at the same time
_GRAB_TIMEOUT_S = 45      # per screenshot; a stream chunk is sometimes slow to arrive


def extract_frames(video_path: str, timestamps: list, out_dir: str, max_frames: int = 40,
                   seek_at: dict | None = None) -> dict:
    """
    Grab one JPG per (deduped/capped) timestamp via ffmpeg. `video_path` may be a
    local file or a stream URL (ffmpeg then fetches only the chunks it needs).

    seek_at maps a moment's timestamp to the second to actually photograph (the
    point that best shows what the moment describes); otherwise the timestamp
    itself is used. Returns {timestamp: jpg_path}. Failures are skipped silently.
    """
    os.makedirs(out_dir, exist_ok=True)
    seek_at = seek_at or {}
    wanted = _dedupe_and_cap(timestamps, max_frames)
    if len(timestamps) > len(wanted):
        print(f"[Notes] {len(timestamps)} visual moments → {len(wanted)} frames (deduped/capped)")

    def grab(seek: float, path: str) -> bool:
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-ss", str(seek), "-i", video_path,
             "-frames:v", "1", "-q:v", "3", path],
            capture_output=True, timeout=_GRAB_TIMEOUT_S,
        )
        return os.path.exists(path) and os.path.getsize(path) > 0

    def one(i: int, t: float) -> str | None:
        try:
            # A frame can be solid black/white (a fade-in at 0:00, a cut). If so,
            # look a little later for a real picture; if none is found, keep the
            # first frame we got rather than leave the section without an image.
            base = float(seek_at.get(t, t))
            chosen = None
            first_ok = None
            for k, offset in enumerate((0.0,) + _BLANK_RETRY_OFFSETS):
                path = os.path.join(out_dir, f"frame_{i:03d}_{k}.jpg")
                try:
                    ok = grab(base + offset, path)
                except subprocess.TimeoutExpired:
                    # The stream is stalling — more tries would only wait longer.
                    print(f"[Notes] screenshot at {base + offset:.1f}s timed out")
                    break
                if not ok:
                    continue
                if first_ok is None:
                    first_ok = path
                if not _is_blank(path):
                    chosen = path
                    break
            return chosen or first_ok
        except Exception as e:  # noqa: BLE001 - screenshots are best-effort
            print(f"[Notes] frame at {t}s failed: {e}")
            return None

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=_FRAME_WORKERS) as pool:
        paths = list(pool.map(one, range(len(wanted)), wanted))
    return {t: p for t, p in zip(wanted, paths) if p}


def _nearest_frame(frames: dict, ts: float, tol: float = 2.5) -> str | None:
    """Return the frame path whose timestamp is closest to ts within tol seconds."""
    if not frames:
        return None
    best_t = min(frames.keys(), key=lambda k: abs(k - ts))
    if abs(best_t - ts) <= tol:
        return frames[best_t]
    return None


def _uses(text: str, ranges: list[tuple[int, int]]) -> bool:
    return any(lo <= ord(c) <= hi for c in text for lo, hi in ranges)


def _cached_font(filename: str, url: str) -> str | None:
    """Path of a downloaded font, fetching it on first use. None if it can't be had."""
    path = os.path.join(FONT_CACHE_DIR, filename)
    if os.path.exists(path) and os.path.getsize(path) > 100_000:
        return path
    try:
        os.makedirs(FONT_CACHE_DIR, exist_ok=True)
        print(f"[Notes] Downloading {filename} (one time only) …")
        fd, tmp = tempfile.mkstemp(dir=FONT_CACHE_DIR, suffix=".part")
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(url, timeout=_DOWNLOAD_TIMEOUT) as r:
            while chunk := r.read(1 << 16):
                out.write(chunk)
        if os.path.getsize(tmp) < 100_000:
            raise ValueError("download too small — not a font")
        os.replace(tmp, path)          # atomic: a half-written file is never used
        return path
    except Exception as e:  # noqa: BLE001 - a missing font must never break the PDF
        print(f"[Notes] Could not get {filename} ({type(e).__name__}: {e}) — those characters will be blank")
        try:
            if "tmp" in locals() and os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return None


def _fonts_for(text: str) -> list[tuple[str, str]]:
    """(name, path) of the fallback fonts this text needs, in the order to try them."""
    fonts = [(name, os.path.join(_FONTS_DIR, f)) for name, f, ranges in _SCRIPT_FONTS if _uses(text, ranges)]
    for name, f, url, ranges in _CJK_FONTS:
        if _uses(text, ranges):
            path = _cached_font(f, url)
            if path:
                fonts.append((name, path))
    return fonts


def _enable_script_fonts(pdf, text: str) -> list[str]:
    """
    Make every script in `text` render: add a fallback font for each script it uses
    (Indic, Arabic/Urdu, Hebrew, Thai, Chinese/Japanese, Korean) and turn on text
    shaping, which joins letters and vowel signs and lays Arabic/Hebrew out right to left.

    Only the fonts the text needs are loaded, so an English-only PDF is unchanged.
    Best effort: a font that is missing or fails to load just leaves its characters
    blank, and without uharfbuzz the PDF still builds. Returns the fonts added.
    """
    added = []
    for name, path in _fonts_for(text):
        try:
            pdf.add_font(name, "", path)
            added.append(name)
        except Exception as e:  # noqa: BLE001
            print(f"[Notes] Font {name} could not be loaded ({type(e).__name__}: {e})")
    try:
        if added:
            pdf.set_fallback_fonts(added)
        pdf.set_text_shaping(True)       # on for every PDF, as before; needs uharfbuzz
    except Exception as e:  # noqa: BLE001
        print(f"[Notes] Text shaping unavailable ({type(e).__name__}: {e})")
    return added


def _all_text(notes: dict, video_meta: dict, scope_label: str) -> str:
    """Every piece of text the PDF will draw, to see which scripts it needs."""
    parts = [notes.get("title") or "", video_meta.get("title") or "", scope_label or ""]
    parts += [str(k) for k in notes.get("key_takeaways") or []]
    for sec in notes.get("sections") or []:
        parts += [str(sec.get("heading") or ""), str(sec.get("note") or "")]
    return "\n".join(parts)


def build_study_notes_pdf(notes: dict, frames: dict, video_meta: dict, scope_label: str) -> bytes:
    """
    Build the study-pack PDF and return its bytes.

    notes: {"title": str, "key_takeaways": [str], "sections": [{"timestamp","heading","note"}]}
    frames: {timestamp: jpg_path}
    video_meta: {"title": str, "video_id": str, ...}
    """
    from fpdf import FPDF
    from fpdf.enums import XPos, YPos

    def line(pdf, h, txt):
        # multi_cell that returns the cursor to the left margin on the next line.
        # Left-aligned: fpdf2 justifies by default, which stretches short lines
        # (titles, bullets) into big word gaps.
        pdf.multi_cell(0, h, txt, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf = FPDF()
    pdf.add_font("DejaVu", "", _FONT_PATH)
    _enable_script_fonts(pdf, _all_text(notes, video_meta, scope_label))
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # ── Cover ──────────────────────────────────────────────────────────────
    pdf.set_font("DejaVu", size=22)
    pdf.set_text_color(*_PURPLE)
    line(pdf, 11, notes.get("title") or video_meta.get("title") or "Study Notes")
    pdf.ln(1)
    pdf.set_font("DejaVu", size=10)
    pdf.set_text_color(*_GREY)
    line(pdf, 6, f"Video: {video_meta.get('title', '')}")
    line(pdf, 6, f"Scope: {scope_label}")
    story = notes.get("kind") == "story"
    if story:
        line(pdf, 6, "Type: Scene notes — this looks like a film or entertainment video, "
                     "so the notes describe what happens instead of lessons.")
    pdf.ln(4)

    # ── Key Takeaways ──────────────────────────────────────────────────────
    takeaways = notes.get("key_takeaways") or []
    if takeaways:
        pdf.set_font("DejaVu", size=14)
        pdf.set_text_color(*_DARK)
        line(pdf, 9, "Main Events" if story else "Key Takeaways")
        pdf.set_font("DejaVu", size=11)
        pdf.set_text_color(50, 50, 50)
        for k in takeaways:
            line(pdf, 7, f"•  {k}")
        pdf.ln(3)

    # ── Sections (one per visual moment) ───────────────────────────────────
    for sec in notes.get("sections") or []:
        ts = float(sec.get("timestamp", 0.0))
        img = _nearest_frame(frames, ts)
        has_img = bool(img and os.path.exists(img))

        # Keep heading + screenshot + the start of the note on ONE page: if they
        # won't fit in the space left, begin a new page first (otherwise the
        # heading gets stranded at the bottom, away from its screenshot).
        needed = 8 + 20                      # heading + ~3 lines of note
        if has_img:
            needed += _image_height_mm(img, 130) + 2
        if pdf.will_page_break(needed):
            pdf.add_page()

        pdf.set_font("DejaVu", size=13)
        pdf.set_text_color(*_PURPLE)
        line(pdf, 8, f"[{_fmt_ts(ts)}]  {sec.get('heading', '')}")

        if has_img:
            try:
                pdf.image(img, w=130)
                pdf.ln(2)
            except Exception as e:  # noqa: BLE001 - image embedding is best-effort
                print(f"[Notes] could not embed image {img}: {e}")

        note = sec.get("note") or ""
        if note:
            pdf.set_font("DejaVu", size=11)
            pdf.set_text_color(40, 40, 40)
            line(pdf, 7, note)
        pdf.ln(4)

    return bytes(pdf.output())

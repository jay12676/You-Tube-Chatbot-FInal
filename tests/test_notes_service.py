import base64
import os

import pytest

from backend.services import notes_service as ns

# 1x1 px PNG
_PNG_1x1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def test_dedupe_and_cap_collapses_close_timestamps():
    out = ns._dedupe_and_cap([0.0, 0.5, 1.2, 1.4, 3.0], max_frames=40)
    # 0.5 collapsed into 0.0; 1.4 collapsed into 1.2
    assert out == [0.0, 1.2, 3.0]


def test_dedupe_and_cap_caps_count():
    out = ns._dedupe_and_cap([float(i) for i in range(100)], max_frames=10)
    assert len(out) == 10
    assert out[0] == 0.0


def test_build_pdf_text_only_returns_pdf_bytes():
    notes = {
        "title": "Sample Notes",
        "key_takeaways": ["First point", "Second point — café"],
        "sections": [{"timestamp": 12.0, "heading": "Intro", "note": "An overview."}],
    }
    out = ns.build_study_notes_pdf(notes, {}, {"title": "Vid", "video_id": "x"}, "Whole video")
    assert isinstance(out, (bytes, bytearray))
    assert bytes(out[:4]) == b"%PDF"


def test_build_pdf_embeds_nearest_frame(tmp_path):
    img = tmp_path / "f.png"
    img.write_bytes(_PNG_1x1)
    notes = {
        "title": "With Image",
        "key_takeaways": [],
        "sections": [{"timestamp": 10.0, "heading": "Slide", "note": "A slide."}],
    }
    # frame keyed slightly off the section timestamp — nearest match should still embed it
    frames = {10.3: str(img)}
    out = ns.build_study_notes_pdf(notes, frames, {"title": "Vid", "video_id": "x"}, "Up to 0:30")
    assert bytes(out[:4]) == b"%PDF"


def test_extract_frames_keys_by_timestamp(monkeypatch, tmp_path):
    def fake_run(cmd, **kwargs):
        # cmd[-1] is the output path; create a dummy file
        out_path = cmd[-1]
        with open(out_path, "wb") as f:
            f.write(_PNG_1x1)
        class R: pass
        return R()

    monkeypatch.setattr(ns.subprocess, "run", fake_run)
    frames = ns.extract_frames("fake.mp4", [5.0, 5.3, 20.0], str(tmp_path), max_frames=40)
    # 5.3 collapses into 5.0 → two distinct frames
    assert sorted(frames.keys()) == [5.0, 20.0]
    for p in frames.values():
        assert os.path.exists(p)


# ── blank-frame retry + heading/screenshot kept together ─────────────────────

def _make_png(path, color=None, gradient=False, size=(320, 180)):
    from PIL import Image
    if gradient:
        im = Image.new("RGB", size)
        px = im.load()
        for x in range(size[0]):
            for y in range(size[1]):
                px[x, y] = (x * 255 // size[0], y * 255 // size[1], 120)
    else:
        im = Image.new("RGB", size, color)
    im.save(path)


def test_is_blank_detects_flat_black_but_not_real_pictures(tmp_path):
    black, real = tmp_path / "b.png", tmp_path / "r.png"
    _make_png(black, color=(0, 0, 0))
    _make_png(real, gradient=True)
    assert ns._is_blank(str(black)) is True
    assert ns._is_blank(str(real)) is False


def test_extract_frames_retries_a_black_frame_later(monkeypatch, tmp_path):
    seeks = []

    def fake_run(cmd, **kwargs):
        seek = float(cmd[cmd.index("-ss") + 1])
        seeks.append(seek)
        # the video fades in from black: blank until 2s, a real picture after
        if seek < 2.0:
            _make_png(cmd[-1], color=(0, 0, 0))
        else:
            _make_png(cmd[-1], gradient=True)

        class R: pass
        return R()

    monkeypatch.setattr(ns.subprocess, "run", fake_run)
    frames = ns.extract_frames("fake.mp4", [0.0], str(tmp_path))
    assert seeks == [0.0, 1.0, 2.0]                 # kept looking until a real frame
    assert list(frames.keys()) == [0.0]             # still keyed by the moment's own time
    assert ns._is_blank(frames[0.0]) is False


def test_extract_frames_photographs_the_best_second_but_keys_by_moment(monkeypatch, tmp_path):
    seeks = []

    def fake_run(cmd, **kwargs):
        seeks.append(float(cmd[cmd.index("-ss") + 1]))
        _make_png(cmd[-1], gradient=True)

        class R: pass
        return R()

    monkeypatch.setattr(ns.subprocess, "run", fake_run)
    frames = ns.extract_frames("https://stream/x.m3u8", [10.0, 100.0], str(tmp_path),
                               seek_at={10.0: 42.0})
    assert sorted(seeks) == [42.0, 100.0]
    assert sorted(frames) == [10.0, 100.0]


def test_a_stalled_stream_does_not_lose_the_frame_already_grabbed(monkeypatch, tmp_path):
    def fake_run(cmd, **kwargs):
        seek = float(cmd[cmd.index("-ss") + 1])
        if seek >= 6.0:
            raise ns.subprocess.TimeoutExpired(cmd, 45)
        _make_png(cmd[-1], color=(0, 0, 0))     # blank → it would retry later

        class R: pass
        return R()

    monkeypatch.setattr(ns.subprocess, "run", fake_run)
    frames = ns.extract_frames("https://stream/x.m3u8", [5.0], str(tmp_path))
    assert 5.0 in frames and os.path.exists(frames[5.0])


def test_extract_frames_keeps_original_when_every_try_is_blank(monkeypatch, tmp_path):
    def fake_run(cmd, **kwargs):
        _make_png(cmd[-1], color=(0, 0, 0))

        class R: pass
        return R()

    monkeypatch.setattr(ns.subprocess, "run", fake_run)
    frames = ns.extract_frames("fake.mp4", [10.0], str(tmp_path))
    assert 10.0 in frames and os.path.exists(frames[10.0])   # section still gets an image


def test_heading_stays_on_same_page_as_its_screenshot(monkeypatch, tmp_path):
    import fpdf
    img = tmp_path / "slide.png"
    _make_png(img, gradient=True)

    pages = {"heading": {}, "image": {}}
    orig_cell, orig_image = fpdf.FPDF.multi_cell, fpdf.FPDF.image

    def spy_cell(self, w, h=None, text="", *a, **k):
        t = k.get("txt", text) if isinstance(text, str) else text
        if isinstance(t, str) and t.startswith("[") and "]" in t[:8]:
            pages["heading"][t.split("]")[0]] = self.page_no()
        return orig_cell(self, w, h, text, *a, **k)

    def spy_image(self, name, *a, **k):
        pages["image"][len(pages["image"])] = self.page_no()
        return orig_image(self, name, *a, **k)

    monkeypatch.setattr(fpdf.FPDF, "multi_cell", spy_cell)
    monkeypatch.setattr(fpdf.FPDF, "image", spy_image)

    n = 14                                   # enough tall sections to cross several pages
    sections = [{"timestamp": float(i * 10), "heading": f"H{i}", "note": "A note. " * 12} for i in range(n)]
    frames = {float(i * 10): str(img) for i in range(n)}
    out = ns.build_study_notes_pdf({"title": "T", "key_takeaways": [], "sections": sections},
                                   frames, {"title": "V", "video_id": "x"}, "Whole video")
    assert bytes(out[:4]) == b"%PDF"
    heading_pages = [pages["heading"][f"[{ns._fmt_ts(i * 10.0)}"] for i in range(n)]
    image_pages = [pages["image"][i] for i in range(n)]
    assert heading_pages == image_pages       # no heading stranded away from its screenshot
    assert max(image_pages) > 2               # and the document really did span pages


# ── Hindi / Devanagari rendering ─────────────────────────────────────────────

def test_devanagari_font_is_bundled_and_covers_the_block():
    from fontTools.ttLib import TTFont
    from backend.services import notes_service as ns
    assert os.path.exists(ns._DEVA_FONT_PATH)
    cmap = TTFont(ns._DEVA_FONT_PATH).getBestCmap()
    assert sum(1 for cp in range(0x0900, 0x0980) if cp in cmap) >= 100


def test_hindi_text_survives_in_pdf(tmp_path):
    """Hindi words in the title / notes must reach the PDF (they used to vanish)."""
    fitz = pytest.importorskip("fitz")   # PyMuPDF is a dev-only tool; skip if absent
    from backend.services.notes_service import build_study_notes_pdf
    notes = {"title": "Study Notes", "key_takeaways": ["Hindi: गोहाना पिज़्ज़ा"],
             "sections": [{"timestamp": 5.0, "heading": "हरियाणा", "note": "Gohana. दिल्ली"}]}
    pdf = build_study_notes_pdf(notes, {}, {"title": "Pizza के मुँह | Pitches", "video_id": "x"}, "Whole video")
    p = tmp_path / "h.pdf"
    p.write_bytes(pdf)
    text = fitz.open(str(p)).load_page(0).get_text()
    assert "Pitches" in text and "Gohana" in text           # Latin still fine
    deva = [c for c in text if "\u0900" <= c <= "\u097f"]
    assert len(deva) >= 15, f"Hindi text was dropped: {text!r}"


# ── Other scripts: Indic, Arabic/Urdu, Hebrew, Thai, Chinese/Japanese, Korean ──────────

SCRIPT_SAMPLES = {
    "Tamil": "வணக்கம் உலகம்", "Telugu": "నమస్కారం", "Kannada": "ನಮಸ್ಕಾರ", "Malayalam": "നമസ്കാരം",
    "Bengali": "নমস্কার", "Gujarati": "નમસ્તે", "Gurmukhi": "ਸਤ ਸ੍ਰੀ ਅਕਾਲ", "Oriya": "ନମସ୍କାର",
    "Sinhala": "ආයුබෝවන්", "Thai": "สวัสดีชาวโลก", "Hebrew": "שלום עולם", "Arabic": "مرحبا بالعالم اردو",
}


def test_every_bundled_script_font_exists_and_covers_its_script():
    from fontTools.ttLib import TTFont
    from backend.services import notes_service as ns
    for name, filename, ranges in ns._SCRIPT_FONTS:
        path = os.path.join(ns._FONTS_DIR, filename)
        assert os.path.exists(path), filename
        cmap = TTFont(path).getBestCmap()
        sample = SCRIPT_SAMPLES.get(name, "")
        assert all(ord(c) in cmap for c in sample if c != " "), name
    assert os.path.exists(os.path.join(ns._FONTS_DIR, "NotoSans-OFL.txt"))


def test_only_the_fonts_the_text_needs_are_picked(monkeypatch, tmp_path):
    from backend.services import notes_service as ns
    monkeypatch.setattr(ns, "FONT_CACHE_DIR", str(tmp_path))
    assert ns._fonts_for("Plain English — Ελληνικά, Русский") == []        # DejaVu has these
    names = [n for n, _ in ns._fonts_for("தமிழ் and مرحبا and हिंदी")]
    assert names == ["Devanagari", "Tamil", "Arabic"]


def _fake_download(monkeypatch, ns, payload_path, calls):
    import io as _io

    class _Resp(_io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): self.close()

    def urlopen(url, timeout=None):
        calls.append(url)
        return _Resp(open(payload_path, "rb").read())
    monkeypatch.setattr(ns.urllib.request, "urlopen", urlopen)


def test_cjk_font_is_downloaded_once_then_reused(monkeypatch, tmp_path):
    from backend.services import notes_service as ns
    monkeypatch.setattr(ns, "FONT_CACHE_DIR", str(tmp_path))
    calls = []
    # stand-in payload: any real font file over 100 KB
    _fake_download(monkeypatch, ns, os.path.join(ns._FONTS_DIR, "NotoSansArabic-Regular.ttf"), calls)
    assert [n for n, _ in ns._fonts_for("你好，世界")] == ["CJK"]
    assert [n for n, _ in ns._fonts_for("中文 日本語 こんにちは")] == ["CJK"]
    assert len(calls) == 1 and "NotoSansSC" in calls[0]                    # second time: from the cache
    assert [n for n, _ in ns._fonts_for("안녕하세요")] == ["Korean"] and len(calls) == 2
    assert not [f for f in os.listdir(tmp_path) if f.endswith(".part")]    # no half-written files left


def test_a_failed_font_download_never_breaks_the_pdf(monkeypatch, tmp_path):
    from backend.services import notes_service as ns
    monkeypatch.setattr(ns, "FONT_CACHE_DIR", str(tmp_path))

    def boom(url, timeout=None):
        raise OSError("no internet")
    monkeypatch.setattr(ns.urllib.request, "urlopen", boom)
    pdf = ns.build_study_notes_pdf({"title": "Notes 你好", "key_takeaways": ["English stays"], "sections": []},
                                   {}, {"title": "T", "video_id": "x"}, "Whole video")
    assert pdf[:4] == b"%PDF" and not os.listdir(tmp_path)


def test_every_script_survives_in_the_pdf(tmp_path):
    fitz = pytest.importorskip("fitz")   # PyMuPDF is a dev-only tool; skip if absent
    from backend.services.notes_service import build_study_notes_pdf
    notes = {"title": "Study Notes", "key_takeaways": [f"{k}: {v}" for k, v in SCRIPT_SAMPLES.items()],
             "sections": []}
    pdf = build_study_notes_pdf(notes, {}, {"title": "Many scripts", "video_id": "x"}, "Whole video")
    p = tmp_path / "s.pdf"
    p.write_bytes(pdf)
    text = fitz.open(str(p)).load_page(0).get_text()
    from backend.services import notes_service as ns
    for name, _, ranges in ns._SCRIPT_FONTS:
        if name in SCRIPT_SAMPLES:
            # Arabic comes back as its joined (presentation) forms, which live in FB50-FEFF
            ok = ns._uses(text, ranges)
            assert ok, f"{name} text was dropped"


def test_scene_notes_are_labelled_in_the_pdf():
    import pytest
    fitz = pytest.importorskip("fitz")
    notes = {"kind": "story", "title": "Film — scene by scene", "key_takeaways": ["Ravi leaves"],
             "sections": [{"timestamp": 0.0, "heading": "Ravi leaves", "note": "He boards the train."}]}
    pdf = ns.build_study_notes_pdf(notes, {}, {"title": "Film", "video_id": "x"}, "Whole video")
    text = "".join(p.get_text() for p in fitz.open(stream=pdf, filetype="pdf"))
    assert "Scene notes" in text and "Main Events" in text and "Key Takeaways" not in text

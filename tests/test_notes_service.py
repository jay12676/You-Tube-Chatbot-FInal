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

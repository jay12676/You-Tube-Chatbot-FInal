"""Tests for the transcript / visual-timeline view helpers (spoiler limits + readability)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "frontend"))

from view_helpers import clock, moments_up_to, transcript_blocks, transcript_html, transcript_text

VIS = [{"start": 10, "label": "a", "description": "x"},
       {"start": 100, "label": "b", "description": "y"},
       {"start": 500, "label": "c", "description": "z"}]
SEGS = [{"start": float(i * 2), "text": f"w{i}"} for i in range(40)]   # 0..78s


def test_moments_hidden_after_pause():
    assert [v["start"] for v in moments_up_to(VIS, 120, False)] == [10, 100]


def test_moments_none_without_pause_unless_show_all():
    assert moments_up_to(VIS, None, False) == []
    assert moments_up_to(VIS, 0, False) == []
    assert len(moments_up_to(VIS, None, True)) == 3


def test_blocks_merge_tiny_segments_into_paragraphs():
    blocks = transcript_blocks(SEGS)             # 40 one-word segments over 78s
    assert len(blocks) == 3                      # 30-second windows
    assert blocks[0][1].startswith("w0 w1 w2")


def test_blocks_stop_at_pause_point():
    blocks = transcript_blocks(SEGS, pause_time=20, show_all=False)
    text = " ".join(t for _, t in blocks)
    assert "w10" in text and "w11" not in text   # start 20s is kept, 22s is not


def test_blocks_empty_without_pause_unless_show_all():
    assert transcript_blocks(SEGS, None, False) == []
    assert transcript_blocks(SEGS, None, True)


def test_html_is_escaped_and_hindi_kept():
    html = transcript_html([(0, "<script>alert(1)</script> नमस्ते")])
    assert "<script>" not in html and "&lt;script&gt;" in html and "नमस्ते" in html
    assert "\n\n" not in html and "\n    " not in html     # Markdown must not mangle it


def test_text_download_has_timestamps_and_hindi():
    out = transcript_text([(0, "नमस्ते"), (65, "दूसरा")])
    assert out == "[0:00] नमस्ते\n\n[1:05] दूसरा\n"
    assert clock(3725) == "1:02:05"

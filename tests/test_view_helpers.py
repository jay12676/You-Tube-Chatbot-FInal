"""Tests for the transcript / visual-timeline view helpers (spoiler limits + readability)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "frontend"))

from view_helpers import (clock, moments_up_to, transcript_blocks, transcript_html, transcript_text,
                          saved_ago, sources_html, fact_check_note, support_note, prefer_ipv4)


def test_support_note_says_how_well_an_answer_is_backed():
    assert support_note(None) is None
    assert support_note({"status": "supported"}).startswith("✅")
    assert support_note({"status": "partly"}).startswith("🟡")
    assert support_note({"status": "unsupported"}).startswith("⚠️")
    assert "nothing to check" in support_note({"status": "no_sources"})
    assert support_note({"status": "skipped", "reason": "Groq's free daily limit is used up"}) == (
        "ℹ️ Answer check skipped (Groq's free daily limit is used up).")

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
    html = transcript_html([(0, "<script>alert(1)</script> नमस्ते"), (65, "दूसरा")])
    assert "<script>alert" not in html and "&lt;script&gt;alert" in html and "नमस्ते" in html
    assert "data-t='0.00'" in html and "data-t='65.00'" in html and "▶ 1:05" in html
    assert "yt_seek" in html                                # the times jump the video


def test_timeline_times_are_clickable_and_text_is_escaped():
    from view_helpers import timeline_html
    html = timeline_html([{"start": 90, "label": "slide", "description": "<b>Newton</b> · न्यूटन"}])
    assert "data-t='90.00'" in html and "▶ 1:30" in html and "yt_seek" in html
    assert "<b>Newton</b>" not in html and "&lt;b&gt;Newton&lt;/b&gt;" in html and "न्यूटन" in html


def test_text_download_has_timestamps_and_hindi():
    out = transcript_text([(0, "नमस्ते"), (65, "दूसरा")])
    assert out == "[0:00] नमस्ते\n\n[1:05] दूसरा\n"
    assert clock(3725) == "1:02:05"


def test_saved_ago_wording():
    assert saved_ago(1000, now=1010) == "just now"
    assert saved_ago(1000, now=1000 + 300) == "5 minutes ago"
    assert saved_ago(1000, now=1000 + 3600) == "1 hour ago"
    assert saved_ago(1000, now=1000 + 2 * 86400 + 5) == "2 days ago"
    assert saved_ago(None) == "earlier"


def test_sources_html_is_escaped_clickable_and_marks_visuals():
    html = sources_html([
        {"start": 207.0, "time": "03:27", "kind": "spoken", "text": "30 <b>outlets</b> | नमस्ते"},
        {"start": 15.0, "time": "00:15", "kind": "visual", "text": "text: Outlets: 30"},
    ])
    assert "<b>outlets</b>" not in html and "&lt;b&gt;outlets&lt;/b&gt;" in html and "नमस्ते" in html
    assert "data-t='207.00'" in html and "data-t='15.00'" in html
    assert "yt_seek" in html and "🖼" in html


def test_fact_check_note_for_each_status():
    assert fact_check_note(None) is None
    lvl, msg = fact_check_note({"status": "clean", "checked": 5, "removed": []})
    assert lvl == "success" and "5 claims" in msg
    lvl, msg = fact_check_note({"status": "revised", "checked": 6, "removed": [{"claim": "a"}], "kept": []})
    assert lvl == "success" and "1 unsupported statement removed" in msg
    lvl, msg = fact_check_note({"status": "revised", "checked": 6, "removed": [{}, {}], "kept": [{}]})
    assert lvl == "warning" and "2 unsupported statements removed" in msg and "1 more" in msg
    lvl, msg = fact_check_note({"status": "flagged", "checked": 6, "removed": [], "kept": [{}, {}]})
    assert lvl == "warning" and "2 statements" in msg
    lvl, msg = fact_check_note({"status": "skipped", "reason": "RateLimitError"})
    assert lvl == "info" and "RateLimitError" in msg


def test_prefer_ipv4_only_rewrites_localhost():
    assert prefer_ipv4("http://localhost:8011") == "http://127.0.0.1:8011"
    assert prefer_ipv4("http://LOCALHOST:8011/api") == "http://127.0.0.1:8011/api"
    assert prefer_ipv4("http://localhost") == "http://127.0.0.1"
    assert prefer_ipv4("http://127.0.0.1:8011") == "http://127.0.0.1:8011"
    assert prefer_ipv4("https://my-backend.example.com") == "https://my-backend.example.com"
    assert prefer_ipv4("http://localhost.example.com:8011") == "http://localhost.example.com:8011"


def test_feedback_toast_says_what_happened():
    from view_helpers import feedback_toast
    assert "saved" in feedback_toast(1, True) and "👍" in feedback_toast(1, True)
    assert "saved" in feedback_toast(0, True) and "👎" in feedback_toast(0, True)
    assert feedback_toast(None, True) == "↩️ Vote removed."
    # a failed send must not claim the vote was saved
    for value in (1, 0, None):
        msg = feedback_toast(value, False)
        assert "Couldn't save" in msg and "saved." not in msg.replace("Couldn't save", "")

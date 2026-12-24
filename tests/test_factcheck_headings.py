"""After the fact-check removes statements, no heading is left with nothing under it."""
import json
import os
import sys

from backend.services import groq_service as gs

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend"))
from view_helpers import fact_check_note  # noqa: E402

from tests.test_groq_sources_factcheck import _client  # noqa: E402

# The shape of a real summary of an 18-second Hindi dance Short (24 Dec 2026).
SHORT = (
    "**Summary of the video (0:00 – 0:13)**\n"
    "\n"
    "- **Visual introduction**\n"
    "  - The opening scene shows a group of women dancing together.\n"
    "- **Lyrics (first few lines)**\n"
    "  - “हो जरा कमर को ऐसे घुमाना” – an invitation to sway the waist in a playful way.\n"
    "  - “हवा में आँख बनाना रे” – a poetic image of flirtatious glances.\n"
    "- **Key takeaways**\n"
    "  - The segment sets a lively, celebratory atmosphere through dance.\n"
)
REMOVED = [
    "“हो जरा कमर को ऐसे घुमाना” – an invitation to sway the waist in a playful way.",
    "“हवा में आँख बनाना रे” – a poetic image of flirtatious glances.",
    "The segment sets a lively, celebratory atmosphere through dance.",
]


def _check(monkeypatch, summary, quotes, checked=7):
    client, _ = _client(json.dumps({"claims_checked": checked,
                                    "unsupported": [{"quote": q, "reason": "not said"} for q in quotes]}))
    monkeypatch.setattr(gs, "_get_client", lambda: client)
    return gs.fact_check_summary(summary, "[00:02] हो जरा कमर को ऐसे घुमाना")


def test_headings_whose_points_were_all_removed_are_dropped(monkeypatch):
    r = _check(monkeypatch, SHORT, REMOVED)
    assert r["status"] == "revised" and len(r["removed"]) == 3
    assert "Lyrics (first few lines)" not in r["summary"]
    assert "Key takeaways" not in r["summary"]
    # what still has content stays, with its heading
    assert "**Visual introduction**" in r["summary"] and "women dancing" in r["summary"]
    assert "**Summary of the video (0:00 – 0:13)**" in r["summary"]


def test_a_heading_keeps_its_place_while_one_point_under_it_is_left(monkeypatch):
    r = _check(monkeypatch, SHORT, REMOVED[:1])
    assert "**Lyrics (first few lines)**" in r["summary"] and "आँख" in r["summary"]
    assert "**Key takeaways**" in r["summary"]


def test_a_bold_line_that_never_had_points_under_it_is_not_touched(monkeypatch):
    summary = ("- **No pausing the video.**\n"
               "- **No translating.**\n"
               "- Answer in your head; the video is 7 minutes long.")
    r = _check(monkeypatch, summary, ["Answer in your head; the video is 7 minutes long."], checked=3)
    assert "**No pausing the video.**" in r["summary"] and "**No translating.**" in r["summary"]


def test_markdown_headings_and_colon_headings_are_handled(monkeypatch):
    summary = ("## Recurrent motifs:\n"
               "- Distance and waiting.\n"
               "\n"
               "## Takeaways\n"
               "- The song is about longing.\n")
    r = _check(monkeypatch, summary, ["The song is about longing."], checked=2)
    assert "## Takeaways" not in r["summary"]
    assert "## Recurrent motifs:" in r["summary"] and "Distance and waiting." in r["summary"]


def test_a_summary_with_nothing_left_says_so_instead_of_going_blank(monkeypatch):
    r = _check(monkeypatch, SHORT, REMOVED + ["The opening scene shows a group of women dancing together."])
    assert r["summary"] == gs.NOTHING_BACKED_TEXT


def test_the_note_says_when_most_of_the_summary_was_removed():
    _, msg = fact_check_note({"status": "revised", "checked": 7, "removed": [{}] * 6})
    assert "6 unsupported statements removed" in msg and "songs and clips with little speech" in msg
    _, msg = fact_check_note({"status": "revised", "checked": 18, "removed": [{}] * 3})
    assert "little speech" not in msg                    # a few removed out of many: no extra note

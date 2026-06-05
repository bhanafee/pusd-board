import json
from pathlib import Path

from pusd_board import api
from pusd_board.fetch import _clean_download_name

FIXTURE = Path(__file__).parent / "fixtures" / "api_74109.json"
MINUTES_FIXTURE = Path(__file__).parent / "fixtures" / "api_minutes_50236.json"


def _api():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _api_minutes():
    return json.loads(MINUTES_FIXTURE.read_text(encoding="utf-8"))


def test_flatten_items_is_ordered_and_typed():
    items = api.flatten_items(_api())
    assert len(items) > 10
    first = items[0]
    assert set(first) == {"level", "bullet", "title", "agenda_id", "has_attachment"}
    # Top of a PUSD agenda is the opening section.
    assert "OPENING ITEMS" in first["title"].upper()
    assert first["level"] == 0


def test_some_items_flag_attachments():
    items = api.flatten_items(_api())
    assert any(it["has_attachment"] for it in items)


def test_header_html_present():
    header = api.meeting_header_html(_api())
    assert header and "COMMITTEE MEETING PROCEDURES" in header


def test_supporting_docs_returns_attachments_and_links():
    attachments, hyperlinks = api.supporting_docs(_api())
    assert isinstance(attachments, list)
    assert isinstance(hyperlinks, list)


def test_unpublished_minutes_is_empty():
    # MID 74109 is an upcoming meeting: no published minutes.
    assert api.minutes_blocks(_api()) == []
    assert api.has_published_minutes(_api()) is False


def test_published_minutes_parsed_from_meeting_minutes():
    # MID 50236 has published minutes captured from GetMeetingMinutes.
    blocks = api.minutes_blocks(_api_minutes())
    assert api.has_published_minutes(_api_minutes()) is True
    assert len(blocks) > 5
    # Every block carries the rendering fields.
    for b in blocks:
        assert set(b) == {"title", "html", "level"}
        assert b["html"].strip()
    # The attendance roster leads, captured from AttendessHtml.
    assert blocks[0]["title"] == "Attendance"
    assert "Voting Members" in blocks[0]["html"]
    # Per-item minute text is present (roll-call narrative).
    assert any("called the meeting to order" in b["html"] for b in blocks)


def test_clean_download_name_strips_temp_suffix():
    raw = "PUSD BP 1240 Volunteer Assistance DRAFT 6.4.26_156315003yub3rxtkbcrmjakc4fupwt.pdf"
    assert _clean_download_name(raw) == "PUSD BP 1240 Volunteer Assistance DRAFT 6.4.26.pdf"
    # A normal name is left untouched.
    assert _clean_download_name("agenda.pdf") == "agenda.pdf"

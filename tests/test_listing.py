from datetime import datetime
from pathlib import Path

from pusd_board.listing import parse_listing

FIXTURE = Path(__file__).parent / "fixtures" / "listing.html"


def _refs():
    return parse_listing(FIXTURE.read_text(encoding="utf-8", errors="replace"))


def test_parses_all_rows():
    refs = _refs()
    assert len(refs) == 50


def test_first_row_fields():
    first = _refs()[0]
    assert first.mid == "74109"
    assert first.title == "Board POLICY Committee Meeting"
    assert first.meeting_type == "Board Committee Meeting"
    assert first.minutes_published is False
    assert first.start == datetime(2026, 6, 4, 17, 0)


def test_urls_derive_from_mid():
    first = _refs()[0]
    assert first.agenda_url.endswith("ViewMeeting.aspx?S=36030382&MID=74109")
    assert first.slug == "2026-06-04-74109"


def test_some_minutes_are_published():
    refs = _refs()
    assert any(r.minutes_published for r in refs)

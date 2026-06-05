"""Parse the meeting-listing grid into :class:`MeetingRef` records.

The listing page is server-rendered ASP.NET. Each meeting is one ``<tr>`` in
the ``ContentPlaceHolder1_MeetingGrid`` table with four cells:

  0. date-time   ``<span title='06/04/2026 - 05:00 PM'>``
  1. title       ``<a onclick='...ViewMeeting("S","MID","1","0","P",event)'>Title</a>``
  2. minutes     ``<a onclick='...ViewMinutes("S","MID","PUBLISHED",...)'>Published</a>``
  3. type        ``<span title='Board Committee Meeting'>``

The meeting id and minutes-published flag come from the ``onclick`` JavaScript
calls rather than from any ``href`` (the hrefs are ``javascript:void(0)``).
"""

from __future__ import annotations

import re
from datetime import datetime

from bs4 import BeautifulSoup
from dateutil import parser as dateparser

from .models import MeetingRef

_GRID_ID = "ContentPlaceHolder1_MeetingGrid"
# Captures the quoted args of ViewMeeting(...) / ViewMinutes(...).
_ARGS_RE = re.compile(r"""View(?:Meeting|Minutes)\((?P<args>[^)]*)\)""")
_QUOTED_RE = re.compile(r"""["']([^"']*)["']""")


def _onclick_args(onclick: str | None) -> list[str]:
    if not onclick:
        return []
    m = _ARGS_RE.search(onclick)
    if not m:
        return []
    return _QUOTED_RE.findall(m.group("args"))


def _parse_datetime(text: str) -> datetime | None:
    text = (text or "").replace(" - ", " ").strip()
    if not text:
        return None
    try:
        return dateparser.parse(text)
    except (ValueError, OverflowError):
        return None


def parse_listing(html: str) -> list[MeetingRef]:
    """Return every meeting advertised in the listing grid, newest first."""
    soup = BeautifulSoup(html, "lxml")
    grid = soup.find("table", id=_GRID_ID)
    if grid is None:
        return []

    refs: list[MeetingRef] = []
    for row in grid.find_all("tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) < 4:
            continue  # header / spacer rows

        # Cell 1: title link carries S + MID via ViewMeeting(...).
        title_link = cells[1].find("a")
        if title_link is None:
            continue
        meeting_args = _onclick_args(title_link.get("onclick"))
        if len(meeting_args) < 2:
            continue
        mid = meeting_args[1]
        title = title_link.get_text(strip=True)

        # Cell 0: date-time (prefer the title attribute, fall back to text).
        date_span = cells[0].find("span")
        date_text = (date_span.get("title") if date_span else None) or cells[0].get_text()
        start = _parse_datetime(date_text)

        # Cell 2: minutes status from ViewMinutes(...)'s 3rd argument.
        minutes_published = False
        minutes_link = cells[2].find("a")
        if minutes_link is not None:
            minutes_args = _onclick_args(minutes_link.get("onclick"))
            if len(minutes_args) >= 3:
                minutes_published = minutes_args[2].upper() == "PUBLISHED"

        # Cell 3: meeting type.
        type_span = cells[3].find("span")
        meeting_type = (
            (type_span.get("title") if type_span else None) or cells[3].get_text(strip=True)
        ).strip()

        refs.append(
            MeetingRef(
                mid=mid,
                title=title,
                start=start,
                meeting_type=meeting_type,
                minutes_published=minutes_published,
            )
        )
    return refs

"""Data models for scraped meetings."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from . import config


@dataclass(frozen=True)
class MeetingRef:
    """A meeting as advertised on the listing page.

    The lightweight record parsed from the listing grid, before the meeting's
    detail JSON is captured.
    """

    mid: str
    title: str
    start: datetime | None
    meeting_type: str
    minutes_published: bool

    @property
    def agenda_url(self) -> str:
        return config.agenda_url(self.mid)

    @property
    def slug(self) -> str:
        """Filesystem-friendly identifier: ``YYYY-MM-DD-<mid>``."""
        date = self.start.strftime("%Y-%m-%d") if self.start else "undated"
        return f"{date}-{self.mid}"

    def to_dict(self) -> dict:
        return {
            "mid": self.mid,
            "title": self.title,
            "start": self.start.isoformat() if self.start else None,
            "meeting_type": self.meeting_type,
            "minutes_published": self.minutes_published,
            "agenda_url": self.agenda_url,
        }


@dataclass
class Hyperlink:
    """An external link attached to a meeting, agenda item, or minutes."""

    url: str
    title: str

    def to_dict(self) -> dict:
        return {"url": self.url, "title": self.title}


@dataclass
class Attachment:
    """A file attached to a meeting/agenda item.

    ``meta`` keeps the raw Simbli attachment object so nothing is lost even when
    a direct download URL cannot be resolved.
    """

    url: str
    title: str
    local_path: str | None = None
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"url": self.url, "title": self.title, "local_path": self.local_path}


@dataclass
class MeetingRecord:
    """A fully scraped meeting: listing metadata plus parsed detail content."""

    ref: MeetingRef
    header_html: str | None = None
    footer_html: str | None = None
    agenda_items: list[dict] = field(default_factory=list)
    minutes_blocks: list[dict] = field(default_factory=list)
    attachments: list[Attachment] = field(default_factory=list)
    hyperlinks: list[Hyperlink] = field(default_factory=list)

    @property
    def has_minutes(self) -> bool:
        return bool(self.minutes_blocks)

    def to_dict(self) -> dict:
        d = self.ref.to_dict()
        d.update(
            {
                "agenda_items": self.agenda_items,
                "attachments": [a.to_dict() for a in self.attachments],
                "hyperlinks": [h.to_dict() for h in self.hyperlinks],
                "has_minutes": self.has_minutes,
                "minutes_block_count": len(self.minutes_blocks),
            }
        )
        return d

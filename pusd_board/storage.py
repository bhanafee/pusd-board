"""Write scraped meetings to disk.

Layout under the output root (default ``data/meetings``)::

    <YYYY-MM-DD-mid>/
        meeting.json         # structured record
        agenda.md            # rendered agenda (outline + procedures + links)
        minutes.md           # rendered minutes (only if published)
        raw/viewmeeting.html # raw meeting page
        raw/api.json         # captured JSON API payloads
        attachments/<file>   # downloaded attachment files (when any)

A top-level ``index.json`` lists every meeting captured.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .models import MeetingRecord, MeetingRef

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(name: str, fallback: str = "file") -> str:
    name = _SAFE.sub("_", name).strip("._")
    return name[:120] or fallback


class Store:
    def __init__(self, root: str | Path = "data/meetings") -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def meeting_dir(self, ref: MeetingRef) -> Path:
        d = self.root / ref.slug
        d.mkdir(parents=True, exist_ok=True)
        return d

    def write_text(self, ref: MeetingRef, name: str, content: str) -> Path:
        path = self.meeting_dir(ref) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def write_raw(self, ref: MeetingRef, html: str, api: dict) -> None:
        raw = self.meeting_dir(ref) / "raw"
        raw.mkdir(parents=True, exist_ok=True)
        (raw / "viewmeeting.html").write_text(html, encoding="utf-8")
        (raw / "api.json").write_text(json.dumps(api, indent=2), encoding="utf-8")

    def attachment_path(self, ref: MeetingRef, title: str, url: str) -> Path:
        ext = ""
        tail = url.split("?", 1)[0].rsplit(".", 1)
        if len(tail) == 2 and 1 <= len(tail[1]) <= 5:
            ext = "." + tail[1]
        stem = title.rsplit(".", 1)[0] if "." in title else title
        return self.meeting_dir(ref) / "attachments" / f"{safe_filename(stem, 'attachment')}{ext}"

    def write_record(self, record: MeetingRecord) -> Path:
        path = self.meeting_dir(record.ref) / "meeting.json"
        path.write_text(json.dumps(record.to_dict(), indent=2), encoding="utf-8")
        return path

    def write_index(self, records: list[MeetingRecord]) -> Path:
        path = self.root / "index.json"
        payload = [r.to_dict() for r in records]
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return path

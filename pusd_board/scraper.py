"""High-level orchestration: list, filter, capture, parse, render, store."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import api, config, render
from .fetch import BrowserSession, MeetingPayload
from .listing import parse_listing
from .models import Attachment, MeetingRecord, MeetingRef
from .storage import Store


@dataclass
class Window:
    """A rolling date window: every upcoming meeting plus ``lookback`` days."""

    lookback_days: int = config.DEFAULT_LOOKBACK_DAYS
    now: datetime | None = None

    def cutoff(self) -> datetime:
        base = self.now or datetime.now()
        return base - timedelta(days=self.lookback_days)

    def includes(self, ref: MeetingRef) -> bool:
        if ref.start is None:
            return True  # undated: keep rather than silently drop
        return ref.start >= self.cutoff()


def build_record(ref: MeetingRef, payload: MeetingPayload) -> MeetingRecord:
    """Combine listing metadata with captured JSON into a MeetingRecord."""
    attachments, hyperlinks = api.supporting_docs(payload.api)
    return MeetingRecord(
        ref=ref,
        header_html=api.meeting_header_html(payload.api),
        footer_html=api.meeting_footer_html(payload.api),
        agenda_items=api.flatten_items(payload.api),
        minutes_blocks=api.minutes_blocks(payload.api),
        attachments=attachments,
        hyperlinks=hyperlinks,
    )


def select_meetings(sess: BrowserSession, window: Window) -> list[MeetingRef]:
    refs = parse_listing(sess.get_listing())
    return [r for r in refs if window.includes(r)]


def scrape_meeting(
    sess: BrowserSession,
    ref: MeetingRef,
    store: Store,
    *,
    download_files: bool = True,
) -> MeetingRecord:
    payload = sess.capture_meeting(ref.mid, want_minutes=ref.minutes_published)
    record = build_record(ref, payload)
    store.write_raw(ref, payload.html, payload.api)

    if download_files:
        # Meeting-level attachment files (when a direct URL is present).
        for att in record.attachments:
            if not att.url:
                continue
            dest = store.attachment_path(ref, att.title, att.url)
            if sess.download(att.url, dest):
                att.local_path = str(dest.relative_to(store.root))
        # Per-agenda-item backup files (clicked + saved via the browser).
        att_dir = store.meeting_dir(ref) / "attachments"
        for filename, url, local_path in sess.download_item_attachments(att_dir):
            record.attachments.append(
                Attachment(
                    url=url,
                    title=filename,
                    local_path=str(Path(local_path).relative_to(store.root)),
                )
            )

    # Render text after attachments are known so they appear in the agenda.
    store.write_text(ref, "agenda.md", render.agenda_markdown(record))
    minutes_md = render.minutes_markdown(record)
    if minutes_md:
        store.write_text(ref, "minutes.md", minutes_md)

    store.write_record(record)
    return record


def run(
    *,
    lookback_days: int = config.DEFAULT_LOOKBACK_DAYS,
    out_root: str = "data/meetings",
    headless: bool = True,
    limit: int | None = None,
    download_files: bool = True,
    log=print,
) -> list[MeetingRecord]:
    window = Window(lookback_days=lookback_days)
    store = Store(out_root)
    records: list[MeetingRecord] = []
    with BrowserSession(headless=headless) as sess:
        refs = select_meetings(sess, window)
        if limit is not None:
            refs = refs[:limit]
        log(f"{len(refs)} meeting(s) in window (lookback {lookback_days}d).")
        for i, ref in enumerate(refs, 1):
            log(f"[{i}/{len(refs)}] {ref.slug}  {ref.title}")
            try:
                rec = scrape_meeting(sess, ref, store, download_files=download_files)
                records.append(rec)
            except Exception as e:  # keep going; one bad meeting shouldn't abort
                log(f"    ! failed: {type(e).__name__}: {e}")
    store.write_index(records)
    log(f"Done. Wrote {len(records)} meeting(s) to {out_root}/")
    return records

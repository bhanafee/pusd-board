"""Render parsed meeting data to Markdown / plain text."""

from __future__ import annotations

from bs4 import BeautifulSoup
from markdownify import markdownify

from .models import MeetingRecord


def html_to_text(html: str | None) -> str:
    """Convert an HTML fragment to collapsed Markdown text."""
    if not html or not html.strip():
        return ""
    md = markdownify(html, heading_style="ATX")
    lines = [ln.rstrip() for ln in md.splitlines()]
    out: list[str] = []
    blank = 0
    for ln in lines:
        if ln:
            blank = 0
            out.append(ln)
        else:
            blank += 1
            if blank <= 1:
                out.append(ln)
    return "\n".join(out).strip()


def _indent_for(level: int) -> str:
    return "  " * max(0, int(level or 0))


def agenda_markdown(rec: MeetingRecord) -> str:
    parts: list[str] = []
    title = rec.ref.title
    when = rec.ref.start.strftime("%A, %B %d, %Y at %-I:%M %p") if rec.ref.start else ""
    parts.append(f"# {title}".rstrip())
    if when:
        parts.append(f"*{when}*")
    parts.append(f"*{rec.ref.meeting_type}*")
    parts.append("")

    header = html_to_text(rec.header_html)
    if header:
        parts.append(header)
        parts.append("")

    parts.append("## Agenda")
    parts.append("")
    for item in rec.agenda_items:
        # The Title already carries its outline label ("I.", "A.", "1."), so we
        # only add indentation by level -- not the bulletLabel (that doubled it).
        flag = "  📎" if item.get("has_attachment") else ""
        parts.append(f"{_indent_for(item.get('level'))}- {item.get('title','')}{flag}")
    parts.append("")

    if rec.hyperlinks:
        parts.append("## Links")
        parts.append("")
        for h in rec.hyperlinks:
            parts.append(f"- [{h.title}]({h.url})")
        parts.append("")

    if rec.attachments:
        parts.append("## Attachments")
        parts.append("")
        for a in rec.attachments:
            loc = f" (saved: {a.local_path})" if a.local_path else ""
            target = a.url or "(no direct url)"
            parts.append(f"- {a.title} — {target}{loc}")
        parts.append("")

    footer = html_to_text(rec.footer_html)
    if footer:
        parts.append("---")
        parts.append(footer)

    return "\n".join(parts).strip() + "\n"


def minutes_markdown(rec: MeetingRecord) -> str:
    if not rec.minutes_blocks:
        return ""
    parts: list[str] = [f"# Minutes — {rec.ref.title}", ""]
    if rec.ref.start:
        parts.append(f"*{rec.ref.start.strftime('%A, %B %d, %Y')}*")
        parts.append("")
    for block in rec.minutes_blocks:
        title = (block.get("title") or "").strip()
        if title:
            # Mirror the agenda outline depth as heading level (## .. ######).
            depth = min(6, 2 + int(block.get("level") or 0))
            parts.append(f"{'#' * depth} {title}")
            parts.append("")
        text = html_to_text(block.get("html"))
        if text:
            parts.append(text)
            parts.append("")
    return "\n".join(parts).strip() + "\n"

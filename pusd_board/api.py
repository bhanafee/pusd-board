"""Parse the JSON payloads captured from the Simbli meeting-viewer API.

The Angular viewer requests several endpoints; :class:`fetch.MeetingPayload`
collects their responses under these keys:

  ``meeting``  -> meeting metadata, incl. HeaderHTML/FooterHTML (procedures)
  ``items``    -> ``{"Items": [...]}`` nested agenda-item tree
  ``docs``     -> meeting-level ``{"Attachment": [...], "HyperLink": [...]}``
  ``minutes``  -> minutes object (``Minutes`` html + ``ChildMinutesLst``)
  ``tabs``     -> which viewer tabs are populated

Everything here is defensive: any endpoint may be missing or ``null``.
"""

from __future__ import annotations

from typing import Any

from .models import Attachment, Hyperlink


def _as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


# -- meeting metadata ------------------------------------------------------
def meeting_header_html(api: dict) -> str | None:
    return _as_dict(api.get("meeting")).get("HeaderHTML")


def meeting_footer_html(api: dict) -> str | None:
    return _as_dict(api.get("meeting")).get("FooterHTML")


def meeting_address(api: dict) -> str:
    m = _as_dict(api.get("meeting"))
    parts = [m.get("Address1"), m.get("Address2"), m.get("Address3")]
    return " | ".join(p.strip() for p in parts if p and p.strip())


# -- agenda items ----------------------------------------------------------
def flatten_items(api: dict) -> list[dict]:
    """Flatten the nested agenda tree into an ordered list.

    Each entry: ``{level, bullet, title, agenda_id, has_attachment}``.
    """
    out: list[dict] = []

    def walk(nodes: list) -> None:
        for node in nodes:
            node = _as_dict(node)
            out.append(
                {
                    "level": node.get("Level", 0),
                    "bullet": node.get("bulletLabel") or "",
                    "title": (node.get("Title") or "").strip(),
                    "agenda_id": node.get("AgendaID"),
                    "has_attachment": bool(node.get("HasAttachment")),
                }
            )
            walk(_as_list(node.get("Children")))

    walk(_as_list(_as_dict(api.get("items")).get("Items")))
    return out


# -- supporting documents (meeting level) ----------------------------------
def _hyperlinks_from(container: dict) -> list[Hyperlink]:
    out: list[Hyperlink] = []
    for h in _as_list(container.get("HyperLink")) + _as_list(container.get("HyperLinks")):
        h = _as_dict(h)
        url = h.get("Url") or h.get("OrigUrl")
        if not url:
            continue
        out.append(Hyperlink(url=url, title=(h.get("Title") or url).strip()))
    return out


def _attachments_from(container: dict) -> list[Attachment]:
    out: list[Attachment] = []
    for a in _as_list(container.get("Attachment")) + _as_list(container.get("Attachments")):
        a = _as_dict(a)
        # Simbli attachment objects expose a file name and an id used to build a
        # download URL. Field names vary; capture whatever is present so the
        # metadata survives even when a direct URL cannot be resolved.
        name = (
            a.get("OrigFileName")
            or a.get("FileName")
            or a.get("Title")
            or a.get("Name")
            or "attachment"
        )
        url = a.get("Url") or a.get("FileUrl") or a.get("DownloadUrl") or ""
        out.append(Attachment(url=url, title=str(name).strip(), meta=a))
    return out


def supporting_docs(api: dict) -> tuple[list[Attachment], list[Hyperlink]]:
    docs = _as_dict(api.get("docs"))
    return _attachments_from(docs), _hyperlinks_from(docs)


# -- minutes ---------------------------------------------------------------
def minutes_blocks(api: dict) -> list[dict]:
    """Return minutes as a flat list of ``{title, html}`` blocks, or ``[]``.

    The root minutes object carries top-level ``Minutes`` html plus a
    ``ChildMinutesLst`` of per-agenda-item minute entries.
    """
    root = api.get("minutes")
    if not isinstance(root, dict):
        return []

    blocks: list[dict] = []

    def walk(node: dict) -> None:
        node = _as_dict(node)
        html = node.get("Minutes")
        title = (node.get("Title") or "").strip()
        if html and html.strip():
            blocks.append({"title": title, "html": html})
        for child in _as_list(node.get("ChildMinutesLst")):
            walk(child)

    walk(root)
    return blocks


def has_published_minutes(api: dict) -> bool:
    return bool(minutes_blocks(api))

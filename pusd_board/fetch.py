"""Browser-backed fetching that survives Imperva/Incapsula challenges.

The Simbli site fronts pages with an Imperva/Incapsula JS challenge. A plain
HTTP client (or a *persistent* Playwright context, oddly) gets stuck on the
"Request unsuccessful. Incapsula incident ID ..." interstitial. An ordinary
``chromium.launch()`` + fresh context, however, executes the challenge JS and
clears within a second or two. We reuse that context's clearance cookies for
every page and persist them to ``state.json`` between runs.

The meeting viewer is an Angular app whose agenda/minutes/attachment data
arrives as JSON from ``/Services/api/...`` endpoints (keyed by a per-session
``sct`` token we never have to compute -- we just let the page request them and
capture the responses). :meth:`BrowserSession.capture_meeting` therefore loads
ViewMeeting once and returns both the raw HTML and the intercepted JSON.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from playwright.sync_api import Page, Response, sync_playwright

from . import config

# Simbli serves attachments as temp files named "<realname>_<long-id>.ext".
# Strip that trailing id so the saved file keeps its human name.
_TEMP_SUFFIX = re.compile(r"_[0-9a-z]{16,}(\.[^.]+)$")


def _clean_download_name(name: str) -> str:
    return _TEMP_SUFFIX.sub(r"\1", name)

# Text unique to the Incapsula interstitial. Ordinary pages embed
# "_Incapsula_Resource" script tags, so only the incident wording is a signal.
_BLOCK_MARKERS = (
    "Request unsuccessful. Incapsula incident",
    "Incapsula incident ID",
)
_MIN_OK_BYTES = 3000

# JSON API endpoints the Angular viewer loads, mapped to friendly keys.
#
# Note the two distinct minutes endpoints: ``GetMinutes`` fires on the initial
# agenda load but returns an empty stub. The *populated* minutes (attendance +
# per-item notes) come from ``GetMeetingMinutes``, which the app only requests
# once the top-level MINUTES tab is selected -- see ``_capture_minutes``.
_API_ENDPOINTS = {
    "meeting": "/Services/api/GetMeeting/",
    "items": "/Services/api/MeetingView/GetItemsTreeDTO/",
    "docs": "/Services/api/GetSupportingDocuments/",
    "minutes": "/Services/api/GetMinutes/",
    "meeting_minutes": "/Services/api/GetMeetingMinutes/",
    "tabs": "/Services/api/GetVerticalTab/",
}


class BlockedError(RuntimeError):
    """Raised when a page could not get past the bot challenge."""


@dataclass
class MeetingPayload:
    """Raw artifacts captured for a single meeting page load."""

    mid: str
    html: str
    api: dict = field(default_factory=dict)


class BrowserSession:
    def __init__(
        self,
        *,
        headless: bool = True,
        state_path: str | Path = "data/state.json",
        delay: float = config.REQUEST_DELAY_SECONDS,
        clear_attempts: int = 8,
    ) -> None:
        self._headless = headless
        self._state_path = Path(state_path)
        self._delay = delay
        self._clear_attempts = clear_attempts
        self._pw = None
        self._browser = None
        self._ctx = None
        self._page: Page | None = None
        self._last_fetch = 0.0

    # -- lifecycle ---------------------------------------------------------
    def __enter__(self) -> "BrowserSession":
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(
            headless=self._headless,
            args=["--disable-blink-features=AutomationControlled"],
        )
        ctx_kwargs = dict(
            user_agent=config.USER_AGENT,
            viewport={"width": 1366, "height": 900},
            locale="en-US",
        )
        if self._state_path.exists():
            ctx_kwargs["storage_state"] = str(self._state_path)
        self._ctx = self._browser.new_context(**ctx_kwargs)
        self._page = self._ctx.new_page()
        self._navigate(config.LISTING_URL)  # warm up / obtain clearance
        return self

    def __exit__(self, *exc) -> None:
        try:
            if self._ctx is not None:
                self._state_path.parent.mkdir(parents=True, exist_ok=True)
                self._ctx.storage_state(path=str(self._state_path))
        finally:
            if self._browser is not None:
                self._browser.close()
            if self._pw is not None:
                self._pw.stop()

    # -- internals ---------------------------------------------------------
    def _throttle(self) -> None:
        wait = self._delay - (time.monotonic() - self._last_fetch)
        if wait > 0:
            time.sleep(wait)
        self._last_fetch = time.monotonic()

    @staticmethod
    def _cleared(html: str) -> bool:
        return len(html) >= _MIN_OK_BYTES and not any(m in html for m in _BLOCK_MARKERS)

    def _goto(self, url: str) -> None:
        """goto that tolerates ERR_ABORTED from the viewer's JS redirects."""
        assert self._page is not None
        try:
            self._page.goto(url, wait_until="domcontentloaded", timeout=45_000)
        except Exception as e:
            if "ERR_ABORTED" not in str(e):
                raise

    def _content(self) -> str:
        """Read page HTML, tolerating the 'page is navigating' race."""
        assert self._page is not None
        for _ in range(10):
            try:
                return self._page.content()
            except Exception as e:
                if "navigating" not in str(e):
                    raise
                self._page.wait_for_timeout(500)
        return self._page.content()

    def _navigate(self, url: str) -> str:
        assert self._page is not None
        self._throttle()
        self._goto(url)
        html = self._content()
        for i in range(self._clear_attempts):
            if self._cleared(html):
                return html
            time.sleep(1.5)
            if i in (2, 5):
                self._goto(url)
            html = self._content()
        raise BlockedError(f"Incapsula challenge not cleared for {url}")

    # -- public API --------------------------------------------------------
    def get_listing(self) -> str:
        return self._navigate(config.LISTING_URL)

    def capture_meeting(
        self, mid: str, *, settle: float = 5.0, want_minutes: bool = False
    ) -> MeetingPayload:
        """Load a meeting's ViewMeeting page and capture its JSON API payloads.

        The agenda, supporting documents and metadata all arrive as JSON
        requested by the Angular app; we intercept those responses rather than
        scraping the rendered DOM.

        When ``want_minutes`` is set (the listing flagged published minutes), we
        also click the MINUTES tab so the app requests ``GetMeetingMinutes`` and
        capture that, then switch back to the AGENDA tab so the accordion is
        available for the subsequent attachment download.
        """
        assert self._page is not None and self._ctx is not None
        captured: dict[str, object] = {}

        def on_response(resp: Response) -> None:
            url = resp.url
            for key, marker in _API_ENDPOINTS.items():
                if marker in url and key not in captured:
                    try:
                        captured[key] = resp.json()
                    except Exception:
                        pass

        self._page.on("response", on_response)
        try:
            html = self._navigate(config.agenda_url(mid))
            # Wait for the agenda tree to render, then let late calls (minutes,
            # docs) settle.
            try:
                self._page.wait_for_selector("#dvVM .node-item", timeout=25_000)
            except Exception:
                pass
            deadline = time.monotonic() + settle
            while time.monotonic() < deadline:
                if "items" in captured and "meeting" in captured and "docs" in captured:
                    break
                self._page.wait_for_timeout(500)
            self._page.wait_for_timeout(1500)
            if want_minutes:
                self._capture_minutes(captured)
            html = self._content()
        finally:
            self._page.remove_listener("response", on_response)
        return MeetingPayload(mid=mid, html=html, api=captured)

    def _capture_minutes(self, captured: dict[str, object], *, timeout: float = 12.0) -> None:
        """Select the MINUTES tab to trigger ``GetMeetingMinutes``, then restore
        the AGENDA tab.

        The populated minutes payload is only requested when the top-level
        MINUTES tab (``role=tab`` / ``aria-controls=tab2``) is activated. We
        click it, wait for the response to be captured, then re-select the
        AGENDA tab (``tab1``) so the agenda accordion is in place for the
        per-item attachment download that follows.
        """
        page = self._page
        assert page is not None
        try:
            minutes_tab = page.locator("[role=tab][aria-controls='tab2']").first
            if minutes_tab.count() == 0 or not minutes_tab.is_visible():
                return
            minutes_tab.click(timeout=5_000)
        except Exception:
            return
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if "meeting_minutes" in captured:
                break
            page.wait_for_timeout(300)
        # Return to the agenda view for attachment downloads.
        try:
            page.locator("[role=tab][aria-controls='tab1']").first.click(timeout=5_000)
            page.wait_for_selector("#dvVM .node-item", timeout=10_000)
        except Exception:
            pass

    def download_item_attachments(self, dest_dir: str | Path) -> list[tuple[str, str, str]]:
        """Download per-agenda-item attachment files from the current meeting page.

        Items with files show an attachment icon; clicking it expands the item
        and renders ``span.supportingDocTitle`` elements. Clicking one makes the
        server mint a temp file and the browser fires a download event, which we
        save. Returns ``(filename, url, local_path)`` tuples.

        Must be called while the page is still on a meeting (i.e. right after
        :meth:`capture_meeting`).
        """
        assert self._page is not None
        page = self._page
        dest_dir = Path(dest_dir)
        results: list[tuple[str, str, str]] = []
        seen: set[str] = set()

        # The agenda tree is an accordion: expanding one attachment item
        # collapses the previous, so we must download an item's files while it
        # is open. Clicking also re-renders the tree (invalidating element
        # handles), so we re-query the icons by index each iteration.
        icon_count = len(page.query_selector_all("#dvVM img[src*='AttachmentIcon']"))
        for i in range(icon_count):
            icons = page.query_selector_all("#dvVM img[src*='AttachmentIcon']")
            if i >= len(icons):
                break
            try:
                icons[i].scroll_into_view_if_needed(timeout=2000)
                icons[i].click(timeout=2000)
                page.wait_for_timeout(1200)
            except Exception:
                continue
            # Download the file(s) now visible for this item.
            for span in page.query_selector_all("span.supportingDocTitle"):
                name = (span.inner_text() or "").strip()
                if not name or name in seen:
                    continue
                seen.add(name)
                try:
                    span.scroll_into_view_if_needed(timeout=2000)
                    with page.expect_download(timeout=20_000) as dl_info:
                        span.click(timeout=4000)
                    dl = dl_info.value
                    filename = _clean_download_name(dl.suggested_filename or name)
                    dest = dest_dir / filename
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dl.save_as(str(dest))
                    results.append((filename, dl.url, str(dest)))
                except Exception:
                    continue
        return results

    def download(self, url: str, dest: str | Path) -> bool:
        """Download a binary asset reusing the browser's cookies/clearance."""
        assert self._ctx is not None
        self._throttle()
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        resp = self._ctx.request.get(url, timeout=60_000)
        if not resp.ok:
            return False
        body = resp.body()
        if any(m.encode() in body[:4000] for m in _BLOCK_MARKERS):
            return False
        dest.write_bytes(body)
        return True

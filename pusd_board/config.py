"""Static configuration for the Pleasanton USD Simbli site.

All URLs are public. ``SITE_ID`` (the ``S`` query parameter) identifies the
district within the shared eBoardSolutions tenant.
"""

from __future__ import annotations

BASE_URL = "https://simbli.eboardsolutions.com"
SITE_ID = "36030382"  # Pleasanton Unified School District

# Landing + meeting-listing pages.
INDEX_URL = f"{BASE_URL}/Index.aspx?S={SITE_ID}"
LISTING_URL = f"{BASE_URL}/SB_Meetings/SB_MeetingListing.aspx?S={SITE_ID}"


def agenda_url(mid: str) -> str:
    """Public agenda viewer for a meeting id."""
    return f"{BASE_URL}/SB_Meetings/ViewMeeting.aspx?S={SITE_ID}&MID={mid}"


def minutes_url(mid: str) -> str:
    """Public minutes viewer for a meeting id (only meaningful when published)."""
    return f"{BASE_URL}/SB_Meetings/ViewMinutes.aspx?S={SITE_ID}&MID={mid}"


# Browser identity used by the Playwright fetcher. The site sits behind
# Imperva/Incapsula, which challenges non-browser clients, so we drive a real
# Chromium and present a normal desktop UA.
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

# Politeness: minimum delay (seconds) between detail-page fetches.
REQUEST_DELAY_SECONDS = 1.5

# Default rolling window: include every upcoming meeting plus this many days of
# look-back from "today". Overridable on the CLI.
DEFAULT_LOOKBACK_DAYS = 31

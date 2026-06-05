# pusd-board

Scraper for **Pleasanton Unified School District** public board-meeting agendas
and minutes, published on the Simbli / eBoardSolutions platform
(`simbli.eboardsolutions.com`, site `S=36030382`).

For each meeting in a rolling date window it saves:

- **Structured JSON** — `meeting.json` (date, title, type, agenda outline, links, attachments, minutes status)
- **Extracted text** — `agenda.md` and, when published, `minutes.md`
- **Raw archive** — `raw/viewmeeting.html` and `raw/api.json` (the captured API payloads)
- **Attachments** — any linked files downloaded under `attachments/`

## How it works

The site sits behind **Imperva/Incapsula** bot protection, and the meeting
viewer is an Angular app that loads its agenda/minutes/attachment data as JSON
from `/Services/api/...` endpoints. So the scraper:

1. Drives a real **Chromium via Playwright** (a plain HTTP client gets stuck on
   the Incapsula JS challenge; a headless browser clears it and the clearance
   cookies are cached in `data/state.json`).
2. Parses the server-rendered **listing grid** for meeting ids and dates.
3. Loads each meeting's `ViewMeeting.aspx` page once and **intercepts the JSON
   API responses** (`GetMeeting`, `GetItemsTreeDTO`, `GetSupportingDocuments`,
   `GetMinutes`) rather than scraping the rendered DOM.

> 📖 **For the full story** — how each of the site's three layers works
> (Incapsula bot protection, the WebForms listing grid, the Angular JSON API),
> the per-item attachment-download flow, and the design decisions behind the
> scraper — see [`docs/SCRAPING_NOTES.md`](docs/SCRAPING_NOTES.md).

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
python -m playwright install chromium
```

## Usage

```bash
pusd-board                     # default window -> data/meetings/
pusd-board --list-only         # just list meetings in the window
pusd-board --lookback-days 90  # include 90 days of past meetings
pusd-board --limit 3           # cap the number scraped (quick test)
pusd-board --headful           # show the browser window
pusd-board --no-downloads      # skip downloading attachment files
```

The default **rolling window** is every upcoming meeting plus
`--lookback-days` (default 31) of past meetings.

## Layout

```
pusd_board/
  config.py    site URLs, site id, tunables
  listing.py   parse the meeting-listing grid
  fetch.py     Playwright session: Incapsula clearance + API capture
  api.py       parse captured JSON payloads
  render.py    JSON/HTML -> Markdown
  models.py    dataclasses
  storage.py   on-disk layout
  scraper.py   orchestration + rolling-window filter
  cli.py       command-line entry point
```

## Tests

```bash
pip install -e '.[dev]'
pytest
```

## Notes

This scrapes **public** records. It throttles requests
(`config.REQUEST_DELAY_SECONDS`) to stay polite. Meetings expose meeting-level
hyperlinks and, on many agendas, per-item backup PDFs (downloaded from the
viewer's accordion); see [`docs/SCRAPING_NOTES.md`](docs/SCRAPING_NOTES.md) for
how that download flow works.

# Scraping notes & architecture — PUSD board meetings (Simbli / eBoardSolutions)

Field notes from reverse-engineering the Pleasanton Unified School District
board-meeting portal, and the design that falls out of them. Written so a future
maintainer (or a sibling scraper for another Simbli district) doesn't have to
re-discover the hard parts.

- **Site:** `https://simbli.eboardsolutions.com`
- **District / tenant:** Pleasanton USD, identified by the `S=36030382` query
  parameter on every URL (`S` = site id; other districts just change this).
- **Listing:** `…/SB_Meetings/SB_MeetingListing.aspx?S=36030382`
- **Meeting viewer:** `…/SB_Meetings/ViewMeeting.aspx?S=36030382&MID=<id>`

---

## What the site actually is

A hybrid stack with three distinct layers, each needing a different technique:

1. **Classic ASP.NET WebForms shell** — the listing page is server-rendered HTML.
2. **An Angular single-page app** — the meeting *viewer* boots an Angular app
   that fetches all real content as JSON from a REST API.
3. **Imperva / Incapsula** — a bot-protection layer in front of everything.

The scraper is essentially a tour through those three layers.

---

## Layer 1 — Incapsula bot protection (the gatekeeper)

Every page can return an **Incapsula interstitial** instead of real content:

```html
<iframe src="/_Incapsula_Resource?...">Request unsuccessful.
  Incapsula incident ID: 197000181396457134-…</iframe>
```

What we learned, mostly the hard way:

- **A plain HTTP client cannot get past it for detail pages.** `curl`/`requests`
  occasionally get the listing (a "first visit" pass) but the meeting viewer
  reliably returns the "Pardon Our Interruption" JS challenge. There is no static
  bypass — the challenge must execute JavaScript.
- **A real browser clears it.** Driving headless **Chromium via Playwright**, the
  challenge JS runs and the page reloads itself with real content within ~1–2s.
- **Counter-intuitive:** `chromium.launch_persistent_context()` stays *stuck* on
  the challenge, while `chromium.launch()` + a fresh `new_context()` clears it.
  We never fully explained why, but the ephemeral-context path is reliable, so
  that's what we use. Clearance cookies are then exported with
  `context.storage_state()` to `data/state.json` and reloaded on the next run.
- **False-positive trap:** ordinary pages embed `<script src="/_Incapsula_Resource…">`
  tags *even when serving real content*. Detecting blocks on the substring
  `Incapsula` or `_Incapsula_Resource` gives false positives. Only the literal
  **`"Incapsula incident ID"`** (and the title `"Pardon Our Interruption"`) mean
  blocked. A cleared page is also always larger than the ~1 KB challenge shell.
- **Navigation quirks:** the viewer fires a client-side redirect that aborts
  Playwright's initial `goto` with `net::ERR_ABORTED`, and reading `page.content()`
  mid-redirect throws "page is navigating…". Both are swallowed and retried; the
  page still ends up loading.

Net rule: **all fetching goes through one warmed-up Playwright session.** First
navigate the listing to obtain clearance, then reuse the same context for every
meeting and every file download.

## Layer 2 — the listing grid (server-rendered)

The listing is a normal HTML `<table id="ContentPlaceHolder1_MeetingGrid">`. Each
meeting is one `<tr>` with four cells:

| cell | content | how we read it |
|------|---------|----------------|
| 0 | date-time | `<span title='06/04/2026 - 05:00 PM'>` |
| 1 | title link | `onclick="…ViewMeeting('S','MID','1','0','P',…)"` → **MID** |
| 2 | minutes link | `onclick="…ViewMinutes('S','MID','PUBLISHED'…)"` → published? |
| 3 | meeting type | `<span title='Board Committee Meeting'>` |

The hrefs are all `javascript:void(0)`; the **meeting id (MID)** and the
**minutes-published flag** live in the `onclick` JavaScript, not in any href, so
the parser extracts the quoted arguments of those `ViewMeeting(...)` /
`ViewMinutes(...)` calls. (~50 meetings render under the "All" tab.)

## Layer 3 — the meeting viewer (Angular + JSON API)

The viewer page (`ViewMeeting.aspx`) is mostly an empty shell; the Angular app
loads the real content as JSON from `/Services/api/...`. The key endpoints:

| endpoint | payload |
|----------|---------|
| `MeetingView/GetItemsTreeDTO` | nested **agenda item tree** (titles, levels, `bulletLabel`, `HasAttachment`) |
| `GetMeeting` | metadata + `HeaderHTML`/`FooterHTML` (the meeting procedures text) |
| `GetSupportingDocuments` | **meeting-level** attachments + hyperlinks |
| `GetMinutes` | an **empty stub** on agenda load (do not use — see below) |
| `GetMeetingMinutes` | the **real minutes** (attendance + per-item notes), only after the MINUTES tab is selected |
| `GetVerticalTab` | which viewer tabs are populated |

These endpoints are authenticated with a per-session **`sct` token** plus
**encrypted** district/meeting ids (`endid`/`enmid`) that are minted server-side
and embedded in the page. We deliberately **do not** try to compute them.
Instead the scraper **intercepts the JSON responses** (Playwright
`page.on("response")`) while the Angular app makes the calls itself. One page
load yields agenda + minutes + docs + metadata together.

> Design consequence: we parse **captured JSON**, not the rendered DOM. The DOM
> was a dead end anyway — the agenda renders into an Angular CDK tree whose body
> text is ~1 KB while the page HTML is ~400 KB (content lives in JSON, not text
> nodes), and a `loader.gif` shows until the AJAX completes.

### Minutes live behind the MINUTES tab (the two-endpoint trap)

There are **two** minutes endpoints, and the obvious one is a decoy:

- `GetMinutes` fires automatically on agenda load but **always returns an empty
  stub** (`Minutes: ""`, `ChildMinutesLst: null`) — even for meetings whose
  minutes are published. Parsing it makes every meeting look minute-less. (This
  was a real bug: a 150-day backfill of 41 meetings produced **zero**
  `minutes.md` until we found the second endpoint.)
- The populated payload comes from **`GetMeetingMinutes`**, which the Angular app
  only requests when the **top-level MINUTES tab is activated**. So we click it:
  `page.locator("[role=tab][aria-controls='tab2']")`. (Watch out: there are
  *two* "Minutes" controls in the DOM — the top-level meeting tab `tab2`, and a
  hidden per-item detail tab `itmMinutesTab`. Only `tab2` is the right one; the
  per-item one errors with `{"Message":"An error has occurred."}`.)
- `GetMeetingMinutes` returns `AttendessHtml` (attendance roster) +
  `LstItemMinutes`, a recursive tree (`Title`, `Minutes` HTML, `ChildMinutesLst`,
  `Level`) mirroring the agenda outline. This district records vote outcomes as
  prose inside each item's `Minutes` HTML; the structured `MeetingOnlineVotings`
  / `VotingHTML` fields are empty.
- We only click the tab when the listing flagged the meeting as published
  (`want_minutes`), then click back to the **AGENDA tab (`tab1`)** so the agenda
  accordion is restored for the per-item attachment download that follows.
- Whether minutes are published is also visible in `GetVerticalTab`
  (`MinutePublishStatus: "2"`), independent of the listing's `ViewMinutes` flag.

### Per-item attachment PDFs (the fiddliest part)

Backup documents are attached to **individual agenda items**, not the meeting, so
`GetSupportingDocuments` (meeting-level) does not list them. The attachment
metadata (`EncrId`, `FileName`, `ContentType`, …) is in
`MeetingView/GetMeetingItemDetailsModel`, fetched only when an item is expanded.
The actual file download is a **POST** (the GET endpoints return HTTP 405) that
makes the server mint a temp file under `/meetings/TempFolder/Meetings/<name>_<id>.ext`
and stream it back.

Rather than reverse-engineer the POST body, we **drive the UI and catch the
browser download event**:

1. Each item with files shows an attachment icon (`img[src*='AttachmentIcon']`).
2. The tree is an **accordion** — expanding one item collapses the previous — and
   it **re-renders on every click**, which invalidates Playwright element
   handles. So: loop by index, **re-query the icons each iteration**, click icon
   *i*, and download its files *while it is open* before moving to *i+1*.
3. Each file is a `span.supportingDocTitle`; clicking it triggers a Playwright
   `download` event captured with `page.expect_download()` → `save_as()`.
4. Downloaded files arrive as `<realname>_<longid>.ext`; strip the temp id with
   `_clean_download_name()`.

Observed reality for this district: meetings expose meeting-level **hyperlinks**
and, on committee/board agendas, **per-item PDF backups** (e.g. a policy meeting
had 7). The meeting-level `Attachment[]` array is usually empty.

---

## Scraper architecture

A thin, layered pipeline — each module maps to one layer/decision above.

```
listing grid ─► fetch (Playwright + Incapsula) ─► capture JSON API
                                                      │
                                                      ▼
                                   api.py (parse JSON) ──► models
                                                      │
                                         render.py (Markdown) + downloads
                                                      │
                                                      ▼
                                              storage.py (disk)
```

| module | responsibility |
|--------|----------------|
| `config.py` | site URLs, `S` id, user-agent, throttle delay, default look-back |
| `listing.py` | parse the meeting grid → `MeetingRef` (mid, date, type, minutes flag) |
| `fetch.py` | **the hard layer**: Playwright session, Incapsula clearance, cookie persistence, JSON-API capture, and accordion attachment downloads |
| `api.py` | turn captured JSON into structured data (flatten agenda tree, supporting docs, minutes blocks, header/footer) |
| `render.py` | structured data / HTML fragments → Markdown (`agenda.md`, `minutes.md`) |
| `models.py` | dataclasses: `MeetingRef`, `MeetingRecord`, `Attachment`, `Hyperlink` |
| `storage.py` | on-disk layout + `index.json` |
| `scraper.py` | orchestration + the rolling-window date filter |
| `cli.py` | argparse entry point (`pusd-board`) |

### Control flow (`scraper.run`)

1. Open a `BrowserSession` (launch Chromium, load `state.json`, warm up on the
   listing to clear Incapsula).
2. `select_meetings` — parse the listing, keep meetings inside the **rolling
   window** (every upcoming meeting + `lookback_days` of past, default 31).
3. For each meeting: `capture_meeting(mid)` loads ViewMeeting and intercepts the
   JSON (and, when minutes are published, clicks the MINUTES tab to capture
   `GetMeetingMinutes`, then returns to the agenda tab); `build_record` parses
   it; attachments are downloaded (meeting-level by URL, per-item via the
   accordion-click flow); then `agenda.md`, `minutes.md`, `meeting.json`, and the
   raw HTML/JSON are written.
4. Write a top-level `index.json`. One failed meeting is logged and skipped, not
   fatal.

### Design principles that paid off

- **Parse data, not presentation.** Capturing JSON beats scraping an Angular DOM
  that holds its content in component state, not text nodes.
- **Let the browser hold the secrets.** The `sct` token, encrypted ids, Incapsula
  cookies and temp-file download URLs are all session-minted — we never compute
  them, we observe them. This is robust to the obfuscation and avoids a brittle
  re-implementation of the site's crypto.
- **One warmed session, reused.** Clear Incapsula once; reuse the context for
  every page and every file so we never re-challenge.
- **Be polite.** A throttle (`config.REQUEST_DELAY_SECONDS`) between navigations;
  scope limited to a rolling window rather than the full archive by default.
- **Degrade gracefully.** Defensive JSON access (any endpoint may be `null`),
  best-effort attachment downloads, and per-meeting error isolation.

### Output layout

```
data/meetings/<YYYY-MM-DD-mid>/
    meeting.json          structured record (agenda outline, links, attachments, minutes status)
    agenda.md             rendered agenda: procedures + outline + links + attachment list
    minutes.md            rendered minutes (only when published)
    raw/viewmeeting.html  raw meeting page (archive)
    raw/api.json          the captured JSON API payloads (archive / re-parse source)
    attachments/<file>    downloaded per-item backup PDFs
data/meetings/index.json  one entry per scraped meeting
```

---

## Gotchas cheat-sheet

- `_Incapsula_Resource` in the HTML ≠ blocked. Only `"Incapsula incident ID"` is.
- Use `chromium.launch()` + fresh context, **not** `launch_persistent_context()`.
- Swallow `net::ERR_ABORTED` on `goto` and "page is navigating" on `content()`.
- Agenda `Title` already includes its `I.`/`A.`/`1.` label — don't re-add `bulletLabel`.
- `GetMinutes` is an empty decoy; real minutes come from `GetMeetingMinutes`,
  which only fires after clicking the top-level MINUTES tab (`role=tab`,
  `aria-controls=tab2`). Click back to `tab1` afterward.
- Attachment GET endpoints return 405; the real download is a POST → catch the
  browser **download event** instead.
- The agenda tree is an **accordion** and re-renders on click → re-query icons by
  index and download each item's files while it's open.
- Downloaded filenames carry a `_<longid>` temp suffix → strip it.

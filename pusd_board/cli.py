"""Command-line entry point.

Examples::

    pusd-board                      # default rolling window -> data/meetings/
    pusd-board --lookback-days 90
    pusd-board --limit 3 --headful  # quick visible test run
    pusd-board --list-only          # just print the meetings in the window
"""

from __future__ import annotations

import argparse

from . import config
from .fetch import BrowserSession
from .scraper import Window, run, select_meetings


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pusd-board",
        description="Scrape Pleasanton USD public board agendas and minutes.",
    )
    p.add_argument(
        "--lookback-days",
        type=int,
        default=config.DEFAULT_LOOKBACK_DAYS,
        help="Days of past meetings to include (all upcoming are always kept). "
        f"Default: {config.DEFAULT_LOOKBACK_DAYS}.",
    )
    p.add_argument("--out", default="data/meetings", help="Output root directory.")
    p.add_argument("--limit", type=int, default=None, help="Cap number of meetings scraped.")
    p.add_argument("--headful", action="store_true", help="Show the browser window.")
    p.add_argument("--no-downloads", action="store_true", help="Skip downloading attachment files.")
    p.add_argument("--list-only", action="store_true", help="List meetings in the window and exit.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.list_only:
        window = Window(lookback_days=args.lookback_days)
        with BrowserSession(headless=not args.headful) as sess:
            refs = select_meetings(sess, window)
        for r in refs:
            mark = "M" if r.minutes_published else " "
            when = r.start.strftime("%Y-%m-%d %H:%M") if r.start else "undated"
            print(f"  [{mark}] {when}  {r.mid:>7}  {r.title}")
        print(f"\n{len(refs)} meeting(s) in window.")
        return 0

    run(
        lookback_days=args.lookback_days,
        out_root=args.out,
        headless=not args.headful,
        limit=args.limit,
        download_files=not args.no_downloads,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

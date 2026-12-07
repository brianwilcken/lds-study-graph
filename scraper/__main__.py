#!/usr/bin/env python
"""Command-line interface for the LDS General Conference scraper.

Usage examples:
    python -m scraper scrape 2026/04 -o data/2026-04.json
    python -m scraper list-conferences
    python -m scraper list-talks 2026/04
"""

import argparse
import sys

from scraper.scraper import ConferenceScraper


def cmd_list_conferences(args):
    scraper = ConferenceScraper(delay=args.delay)
    conferences = scraper.list_conferences()
    for code in conferences:
        print(code)


def cmd_list_talks(args):
    scraper = ConferenceScraper(delay=args.delay)
    for slug, text in scraper.list_talks(args.conference):
        print(f"{slug}\t{text}")


def cmd_scrape(args):
    scraper = ConferenceScraper(delay=args.delay)

    def progress(i, total, slug):
        print(f"[{i + 1}/{total}] {slug}", file=sys.stderr)

    talks = scraper.scrape_conference(args.conference, progress=progress)
    if args.output:
        scraper.save_json(talks, args.output)
        print(f"Saved {len(talks)} talks to {args.output}")
    else:
        import json
        for t in talks:
            print(json.dumps({
                "title": t.title,
                "author": t.author,
                "session": t.session,
                "conference": t.conference,
                "url": t.url,
                "body_length": len(t.body),
            }, ensure_ascii=False))


def cmd_scrape_all(args):
    scraper = ConferenceScraper(delay=args.delay)
    conferences = scraper.list_conferences()
    if args.years:
        years = {y.strip() for y in args.years.split(",")}
        conferences = [c for c in conferences if c.split("/")[0] in years]
    if not conferences:
        print("No conferences matched.", file=sys.stderr)
        sys.exit(1)

    print(f"Scraping {len(conferences)} conferences...", file=sys.stderr)

    def conference_progress(idx, total, code):
        print(f"[conference {idx + 1}/{total}] {code}", file=sys.stderr)

    def talk_progress(i, total, slug):
        print(f"  [{i + 1}/{total}] {slug}", file=sys.stderr)

    talks = scraper.scrape_all(
        conferences,
        conference_progress=conference_progress,
        talk_progress=talk_progress,
    )

    if args.output:
        scraper.save_json(talks, args.output)
        print(f"Saved {len(talks)} talks to {args.output}")
    else:
        print(f"Scraped {len(talks)} talks (use -o to save).", file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="scraper",
        description="Scrape LDS General Conference talks.",
    )
    parser.add_argument(
        "--delay", type=float, default=1.0,
        help="Seconds to wait between requests (default: 1.0)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list-conferences", help="List available conferences")
    p_list.set_defaults(func=cmd_list_conferences)

    p_talks = sub.add_parser("list-talks", help="List talks in a conference")
    p_talks.add_argument("conference", help="Conference code, e.g. 2026/04")
    p_talks.set_defaults(func=cmd_list_talks)

    p_scrape = sub.add_parser("scrape", help="Scrape all talks in a conference")
    p_scrape.add_argument("conference", help="Conference code, e.g. 2026/04")
    p_scrape.add_argument("-o", "--output", help="Output JSON file path")
    p_scrape.set_defaults(func=cmd_scrape)

    p_all = sub.add_parser("scrape-all", help="Scrape talks across all years")
    p_all.add_argument("-o", "--output", help="Output JSON file path")
    p_all.add_argument(
        "--years",
        help="Comma-separated years to limit scraping, e.g. 2020,2021,2022",
    )
    p_all.set_defaults(func=cmd_scrape_all)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
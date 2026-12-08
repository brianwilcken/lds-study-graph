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


def cmd_topics(args):
    from pathlib import Path
    from scraper.topics import load_talks, run_lda, save_results, summarize

    paths = sorted(Path(p) for p in args.input)
    missing = [p for p in paths if not p.exists()]
    if missing:
        print(f"Files not found: {', '.join(map(str, missing))}", file=sys.stderr)
        sys.exit(1)

    model_path = (
        Path(args.model_output)
        if args.model_output
        else paths[0].with_suffix("")
    )
    talks = load_talks(paths)
    print(f"Loaded {len(talks)} talks from {len(paths)} file(s)", file=sys.stderr)

    interactive = sys.stderr.isatty()

    def progress(current, total, stage):
        if stage == "tokenize":
            label = f"tokenizing [{current}/{total}]"
        elif stage == "phrase_generation":
            label = "generated bigrams and trigrams"
        elif stage == "dictionary":
            label = "building dictionary"
        elif stage == "train":
            if args.fits > 1:
                label = f"training and scoring {args.fits} LDA fits ({total} passes each)"
            else:
                label = f"training LDA ({total} passes)"
        elif stage == "model_saved":
            label = f"Saved trained LDA model, feature dictionary, and phrasers to {model_path}"
        elif stage == "coherence":
            label = "computing coherence"
        elif stage == "infer":
            label = f"inferring topics [{current}/{total}]"
        else:
            label = stage

        if stage in ("tokenize", "infer"):
            if interactive:
                end = "\n" if current == total else ""
                print(f"\r{label}\x1b[K", end=end, flush=True, file=sys.stderr)
            elif current in (1, total):
                print(label, flush=True, file=sys.stderr)
        else:
            print(label, flush=True, file=sys.stderr)

    alpha = args.alpha
    if alpha not in ("auto", "symmetric", "asymmetric"):
        alpha = float(alpha)

    result = run_lda(
        talks,
        num_topics=args.num_topics,
        passes=args.passes,
        alpha=alpha,
        random_state=args.seed,
        compute_coherence=args.compute_coherence,
        keep_model=bool(args.viz),
        progress=progress,
        n_fits=args.fits,
        workers=args.workers,
        model_output=model_path,
    )

    print(summarize(result, top_n=args.top_n))

    if args.output:
        save_results(result, Path(args.output))
        print(f"Saved topic results to {args.output}")

    if args.viz:
        from scraper.topics import save_visualization
        save_visualization(result, Path(args.viz))
        print(f"Saved pyLDAvis visualization to {args.viz}")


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

    p_topics = sub.add_parser("topics", help="Run LDA topic modeling on scraped talks")
    p_topics.add_argument(
        "input", nargs="+",
        help="JSON file(s) with talk data, e.g. data/all-2026.json",
    )
    p_topics.add_argument("-k", "--num-topics", type=int, default=8,
                          help="Number of topics (default: 8)")
    p_topics.add_argument("--passes", type=int, default=20,
                          help="Corpus passes during training (default: 20)")
    p_topics.add_argument("--seed", type=int, default=42,
                          help="Random seed for reproducibility (default: 42)")
    p_topics.add_argument("--fits", type=int, default=1,
                          help="Fit N independent single-core LDA models in parallel and keep the best (default: 1)")
    p_topics.add_argument(
        "--no-coherence", dest="compute_coherence", action="store_false",
        help="Skip coherence scoring for a single fit",
    )
    p_topics.add_argument("--workers", type=int, default=None,
                          help="Worker processes for one LdaMulticore fit; only used when --fits=1 (default: 1)")
    p_topics.add_argument("--alpha", default="auto",
                          help="LDA alpha prior: 'auto', 'symmetric', or a float "
                               "(uses 'symmetric' with --workers > 1)")
    p_topics.add_argument("--top-n", type=int, default=10,
                          help="Top terms to show per topic (default: 10)")
    p_topics.add_argument("-o", "--output", help="Save results to JSON file")
    p_topics.add_argument(
        "--model-output",
        help="Directory for trained Gensim model (default: first input path without extension)",
    )
    p_topics.add_argument("--viz", help="Save pyLDAvis HTML visualization to this path")
    p_topics.set_defaults(func=cmd_topics)

    args = parser.parse_args(argv)
    if args.command == "topics" and args.fits > 1 and not args.compute_coherence:
        p_topics.error("--no-coherence requires a single fit because --fits ranks models by coherence")
    args.func(args)


if __name__ == "__main__":
    main()

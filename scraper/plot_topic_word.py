"""Plot topic word probabilities across conferences."""

from __future__ import annotations

import argparse
import csv
from calendar import monthrange
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from matplotlib.axes import Axes
from matplotlib.colors import PowerNorm
from matplotlib.dates import DateFormatter, date2num
from matplotlib.figure import Figure


# Service dates from the Church Newsroom's profiles of Church presidents.
_CHURCH_PRESIDENCIES = (
    ("Joseph Fielding Smith", datetime(1970, 1, 23), datetime(1972, 7, 2)),
    ("Harold B. Lee", datetime(1972, 7, 7), datetime(1973, 12, 26)),
    ("Spencer W. Kimball", datetime(1973, 12, 30), datetime(1985, 11, 5)),
    ("Ezra Taft Benson", datetime(1985, 11, 10), datetime(1994, 5, 30)),
    ("Howard W. Hunter", datetime(1994, 6, 5), datetime(1995, 3, 3)),
    ("Gordon B. Hinckley", datetime(1995, 3, 12), datetime(2008, 1, 27)),
    ("Thomas S. Monson", datetime(2008, 2, 3), datetime(2018, 1, 2)),
    ("Russell M. Nelson", datetime(2018, 1, 14), datetime(2025, 9, 27)),
    ("Dallin H. Oaks", datetime(2025, 10, 14), None),
)


def _load_probability_sums(
    report_path: Path,
) -> tuple[dict[str, int], dict[str, dict[str, float]]]:
    scored_talks = {}
    probability_sums = defaultdict(dict)
    with report_path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        required = {"conference", "word", "talks_scored", "probability_sum"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError(f"{report_path} must be a conference word probability sums CSV")
        for row in reader:
            conference = row["conference"]
            scored_talks[conference] = int(row["talks_scored"])
            if term := row["word"]:
                probability_sums[term][conference] = float(row["probability_sum"])
    return scored_talks, probability_sums


def _plot_least_squares_fit(
    ax: Axes, dates: np.ndarray, sums: np.ndarray, *,
    color: str, linestyle: str, label: str,
) -> None:
    days = date2num(dates)
    fit = np.polynomial.Polynomial.fit(days, sums, deg=1)
    endpoints = [0, -1]
    ax.plot(
        dates[endpoints], fit(days[endpoints]), color=color, linestyle=linestyle,
        linewidth=2, label=label,
    )


def _add_presidency_overlay(ax: Axes, dates: np.ndarray, conference_sums: np.ndarray) -> bool:
    first_month, last_month = dates[0], dates[-1]
    plot_end = last_month + timedelta(days=monthrange(last_month.year, last_month.month)[1])
    observed = np.isfinite(conference_sums)
    fit_label = "Presidency least-squares fit"
    added = False
    for index, (name, start, end) in enumerate(_CHURCH_PRESIDENCIES):
        left = max(start, first_month)
        right = min(end or plot_end, plot_end)
        if left >= right:
            continue

        upper_row = index % 2
        color = "#245a9c" if upper_row else "#9b5300"
        ax.axvspan(left, right, color=color, alpha=0.30, linewidth=0, zorder=0)
        midpoint = left + (right - left) / 2
        ax.annotate(
            name, (date2num(midpoint), 1), xycoords=ax.get_xaxis_transform(),
            xytext=(0, 7 + 18 * upper_row), textcoords="offset points",
            ha="center", va="bottom", fontsize=8.5, color=color,
            arrowprops={"arrowstyle": "-", "color": color, "linewidth": 0.8},
            annotation_clip=False, zorder=5 - upper_row,
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.7},
        )
        in_term = observed & (dates >= left) & (dates < right)
        if np.count_nonzero(in_term) >= 2:
            _plot_least_squares_fit(
                ax, dates[in_term], conference_sums[in_term],
                color="#a84629", linestyle="--", label=fit_label,
            )
            fit_label = "_nolegend_"
        added = True
    return added


def plot_topic_word(report_path: Path, word: str) -> Figure:
    """Plot conference sums with overall and per-presidency least-squares fits."""
    scored_talks, sums_by_term = _load_probability_sums(report_path)
    term = "_".join(word.lower().split())
    if term not in sums_by_term:
        raise ValueError(f"{word!r} does not appear in the top-word report")
    probability_sums = sums_by_term[term]

    conferences = sorted(scored_talks)
    dates = np.array([datetime.strptime(conference, "%Y/%m") for conference in conferences])
    conference_sums = np.array([
        probability_sums.get(conference, 0.0) if scored_talks[conference] else np.nan
        for conference in conferences
    ])

    figure = Figure(figsize=(12.5, 5.4), layout="constrained")
    ax = figure.subplots()
    ax.plot(
        dates, conference_sums, color="#176b87", linewidth=1.8, marker="o", markersize=3,
        label="Conference sum",
    )
    observed = np.isfinite(conference_sums)
    has_overall_fit = np.count_nonzero(observed) >= 2
    if has_overall_fit:
        _plot_least_squares_fit(
            ax, dates[observed], conference_sums[observed],
            color="#526371", linestyle=":", label="Overall least-squares fit",
        )

    has_presidencies = _add_presidency_overlay(ax, dates, conference_sums)
    if has_overall_fit:
        ax.legend(frameon=False)

    ax.set_title(
        f"{term.replace('_', ' ')} across General Conference",
        loc="left", fontweight="bold", pad=44 if has_presidencies else None,
    )
    ax.margins(x=0.025)
    ax.set_xlabel("Conference month and year")
    ax.set_ylabel("Summed probability across talks")
    if ax.dataLim.ymin >= 0:
        ax.set_ylim(bottom=0)
    tick_indices = np.linspace(0, len(dates) - 1, min(len(dates), 10), dtype=int)
    ax.set_xticks([dates[index] for index in tick_indices])
    ax.xaxis.set_major_formatter(DateFormatter("%b %Y"))
    ax.grid(axis="y", alpha=0.3)
    ax.spines[["top", "right"]].set_visible(False)
    return figure


def plot_topic_heatmap(report_path: Path, top_words: int = 100) -> Figure:
    """Plot conference probability sums for the highest-ranked terms overall."""
    if top_words < 1:
        raise ValueError("The number of top words must be at least 1")

    import seaborn as sns

    scored_talks, sums_by_term = _load_probability_sums(report_path)
    conferences = sorted(scored_talks)
    if not sums_by_term or not any(scored_talks.values()):
        raise ValueError("The heatmap requires topic terms and at least one scored conference")

    terms = sorted(
        sums_by_term, key=lambda term: (-sum(sums_by_term[term].values()), term)
    )[:top_words]
    conference_sums = [
        [
            sums_by_term[term].get(conference, 0.0) if scored_talks[conference] else np.nan
            for conference in conferences
        ]
        for term in terms
    ]
    dates = [datetime.strptime(conference, "%Y/%m") for conference in conferences]
    tick_indices = np.linspace(0, len(dates) - 1, min(len(dates), 13), dtype=int)

    figure = Figure(figsize=(15, max(4.5, len(terms) * 0.23 + 1.5)), layout="constrained")
    ax = figure.subplots()
    sns.heatmap(
        conference_sums,
        ax=ax,
        xticklabels=False,
        yticklabels=[term.replace("_", " ") for term in terms],
        cmap="YlGnBu",
        norm=PowerNorm(gamma=0.5, vmin=0),
        cbar_kws={"label": "Summed probability across talks", "shrink": 0.62},
    )
    ax.set_title(
        f"Conference probability sums for the top {len(terms)} topic terms",
        loc="left", fontweight="bold",
    )
    ax.set_xlabel("Conference month and year")
    ax.set_ylabel("Topic word or phrase")
    ax.set_xticks(
        tick_indices + 0.5, [dates[index].strftime("%b %Y") for index in tick_indices],
        rotation=45, ha="right",
    )
    ax.tick_params(axis="y", labelsize=8, length=0, labelrotation=0)
    ax.set_facecolor("#e2e8ef")
    return figure


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("word", nargs="?", help="Topic word or phrase, such as 'holy ghost'")
    mode.add_argument(
        "--top-words-heatmap", type=int, metavar="N",
        help="Plot a conference probability-sum heatmap for the N highest-ranked terms overall",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/conference-analysis/all-conferences-word-probability-sums.csv"),
        help="Conference word probability sums CSV",
    )
    parser.add_argument("-o", "--output", type=Path, required=True, help="Plot file, such as testimony.png")
    args = parser.parse_args(argv)

    try:
        if args.top_words_heatmap is not None:
            figure = plot_topic_heatmap(args.input, args.top_words_heatmap)
        else:
            figure = plot_topic_word(args.input, args.word)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(args.output, dpi=180)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Saved topic probability plot to {args.output}")


if __name__ == "__main__":
    main()

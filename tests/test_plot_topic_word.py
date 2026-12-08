from datetime import datetime

import numpy as np
import seaborn as sns
from matplotlib.dates import date2num

from scraper.plot_topic_word import plot_topic_heatmap, plot_topic_word


def test_plot_fits_conference_probability_sums_against_date(tmp_path):
    report_path = tmp_path / "probabilities.csv"
    report_path.write_text(
        "conference,talks_scored,word,probability_sum\n"
        "1972/10,40,holy_ghost,0.40\n"
        "1971/10,10,faith,0.50\n"
        "1971/04,10,holy_ghost,0.20\n"
        "1972/04,0,,\n",
        encoding="utf-8",
    )

    figure = plot_topic_word(report_path, "Holy Ghost")
    ax = figure.axes[0]
    line, trend, smith_fit = ax.lines
    assert line.get_xdata().tolist() == [
        datetime(1971, 4, 1),
        datetime(1971, 10, 1),
        datetime(1972, 4, 1),
        datetime(1972, 10, 1),
    ]
    np.testing.assert_allclose(line.get_ydata(), [0.20, 0.0, np.nan, 0.40])
    assert trend.get_xdata().tolist() == [datetime(1971, 4, 1), datetime(1972, 10, 1)]
    np.testing.assert_allclose(trend.get_ydata(), [3 / 35, 12 / 35])
    assert trend.get_label() == "Overall least-squares fit"
    assert smith_fit.get_xdata().tolist() == [datetime(1971, 4, 1), datetime(1971, 10, 1)]
    np.testing.assert_allclose(smith_fit.get_ydata(), [0.20, 0.0], atol=1e-12)
    assert smith_fit.get_label() == "Presidency least-squares fit"
    assert "holy ghost" in ax.get_title(loc="left")
    assert ax.xaxis.get_major_formatter()(ax.get_xticks()[0]) == "Apr 1971"


def test_presidency_bands_and_fits_preserve_the_october_2025_gap(tmp_path):
    report_path = tmp_path / "probabilities.csv"
    report_path.write_text(
        "conference,talks_scored,word,probability_sum\n"
        "2024/10,10,faith,0.10\n"
        "2025/04,10,faith,0.20\n"
        "2025/10,10,faith,0.30\n"
        "2026/04,10,hope,0.50\n"
        "2026/10,10,faith,0.40\n",
        encoding="utf-8",
    )

    ax = plot_topic_word(report_path, "faith").axes[0]
    assert [label.get_text() for label in ax.texts] == ["Russell M. Nelson", "Dallin H. Oaks"]
    bands = [
        band.get_path().transformed(band.get_patch_transform()).get_extents().intervalx
        for band in ax.patches
    ]
    np.testing.assert_array_equal(bands, [
        date2num([datetime(2024, 10, 1), datetime(2025, 9, 27)]),
        date2num([datetime(2025, 10, 14), datetime(2026, 11, 1)]),
    ])
    _, _, nelson_fit, oaks_fit = ax.lines
    assert nelson_fit.get_xdata().tolist() == [datetime(2024, 10, 1), datetime(2025, 4, 1)]
    np.testing.assert_allclose(nelson_fit.get_ydata(), [0.10, 0.20])
    assert oaks_fit.get_xdata().tolist() == [datetime(2026, 4, 1), datetime(2026, 10, 1)]
    np.testing.assert_allclose(oaks_fit.get_ydata(), [0.0, 0.40], atol=1e-12)


def test_heatmap_uses_global_term_ranks_and_conference_probability_sums(tmp_path, monkeypatch):
    report_path = tmp_path / "probabilities.csv"
    report_path.write_text(
        "conference,talks_scored,word,probability_sum\n"
        "1971/04,2,alpha,0.20\n"
        "1971/04,2,charlie,0.30\n"
        "1971/10,4,bravo,0.60\n"
        "1971/10,4,alpha,0.10\n"
        "1972/04,0,,\n"
        "1972/10,5,alpha,0.40\n"
        "1972/10,5,bravo,0.50\n",
        encoding="utf-8",
    )

    heatmap = sns.heatmap

    def check_heatmap_cells(data, **kwargs):
        np.testing.assert_allclose(data, [[0, 0.60, np.nan, 0.50], [0.20, 0.10, np.nan, 0.40]])
        return heatmap(data, **kwargs)

    monkeypatch.setattr(sns, "heatmap", check_heatmap_cells)
    figure = plot_topic_heatmap(report_path, top_words=2)
    ax = figure.axes[0]
    assert "top 2" in ax.get_title(loc="left")
    assert [tick.get_text() for tick in ax.get_yticklabels()] == ["bravo", "alpha"]
    assert [tick.get_text() for tick in ax.get_xticklabels()] == ["Apr 1971", "Oct 1971", "Apr 1972", "Oct 1972"]
    assert figure.axes[1].get_ylabel() == "Summed probability across talks"

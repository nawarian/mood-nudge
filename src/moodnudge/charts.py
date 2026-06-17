"""Matplotlib chart rendering for Mood Nudge bot.

All charts are rendered to in-memory PNG buffers (``io.BytesIO``) so they can be
sent straight into the Telegram chat without touching disk.

The non-interactive ``Agg`` backend is selected before importing ``pyplot`` so the
module works in a headless container with no display.
"""

from __future__ import annotations

import io
from datetime import datetime

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402  (must follow matplotlib.use)
import numpy as np  # noqa: E402

# Mood scale is fixed at −2..+2 (see DESIGN.md).
_SCORE_MIN = -2
_SCORE_MAX = 2
_CMAP = "RdYlGn"
_DPI = 120


def _parse_ts(entry: dict) -> datetime:
    """Parse an entry's ``local_ts`` ISO-8601 string into a ``datetime``."""
    return datetime.fromisoformat(entry["local_ts"])


def _rolling_average(scores: list[float], window: int) -> np.ndarray:
    """Simple moving average of ``scores`` over ``window`` samples.

    Returns an array the same length as ``scores`` where the first
    ``window - 1`` positions are NaN (not enough history yet) so they are not
    drawn.
    """
    arr = np.asarray(scores, dtype=float)
    out = np.full(arr.shape, np.nan, dtype=float)
    if window <= 0:
        return out
    cumsum = np.cumsum(arr)
    # Sum of each window ending at index i (for i >= window - 1).
    out[window - 1] = cumsum[window - 1] / window
    if len(arr) > window:
        windowed = cumsum[window:] - cumsum[:-window]
        out[window:] = windowed / window
    return out


def _new_buffer(fig) -> io.BytesIO:
    """Render ``fig`` to a PNG buffer, close the figure, and seek to 0."""
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=_DPI, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf


def mood_line_chart(
    entries: list[dict], period_label: str, rolling_window: int = 7
) -> io.BytesIO:
    """Line chart of mood score over time plus a rolling-average line.

    The rolling-average line uses a simple moving average over the last
    ``rolling_window`` entries and is only drawn when there are at least
    ``rolling_window`` entries. The y-axis is fixed to the −2..+2 mood scale
    with gridlines. ``period_label`` is woven into the title.

    Returns an in-memory PNG buffer seeked to 0.
    """
    times = [_parse_ts(e) for e in entries]
    scores = [int(e["score"]) for e in entries]

    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(
        times,
        scores,
        marker="o",
        markersize=4,
        linewidth=1.2,
        color="#3b78c2",
        label="Mood",
    )

    if len(entries) >= rolling_window:
        rolling = _rolling_average(scores, rolling_window)
        ax.plot(
            times,
            rolling,
            linewidth=2.0,
            color="#c23b3b",
            label=f"{rolling_window}-entry avg",
        )

    ax.set_ylim(_SCORE_MIN - 0.2, _SCORE_MAX + 0.2)
    ax.set_yticks(range(_SCORE_MIN, _SCORE_MAX + 1))
    ax.axhline(0, color="#999999", linewidth=0.8, linestyle="--")
    ax.grid(True, axis="both", linestyle=":", alpha=0.5)
    ax.set_xlabel("Date")
    ax.set_ylabel("Mood score")
    ax.set_title(f"Mood over time — {period_label}")
    ax.legend(loc="best", fontsize="small")
    fig.autofmt_xdate()

    return _new_buffer(fig)


def calendar_heatmap(entries: list[dict], period_label: str) -> io.BytesIO:
    """Calendar-style heatmap of average daily mood.

    Entries are grouped by calendar date and averaged, then laid out on a grid
    of ISO weeks (rows) by weekdays (columns, Mon..Sun) and colored with a
    diverging colormap centered at 0 (``RdYlGn``, vmin=-2, vmax=2). A colorbar
    is included. Robust to a single day of data.

    Returns an in-memory PNG buffer seeked to 0.
    """
    # Average score per calendar date.
    daily: dict = {}
    for e in entries:
        d = _parse_ts(e).date()
        daily.setdefault(d, []).append(int(e["score"]))
    daily_avg = {d: float(np.mean(v)) for d, v in daily.items()}

    dates = sorted(daily_avg)

    # Map each date to a (row, col) cell. Rows are consecutive ISO weeks counted
    # from the first week present; columns are weekday index (Mon=0 .. Sun=6).
    def _week_key(d) -> tuple[int, int]:
        iso = d.isocalendar()
        return (iso[0], iso[1])  # (iso_year, iso_week)

    week_keys = sorted({_week_key(d) for d in dates})
    week_row = {wk: i for i, wk in enumerate(week_keys)}
    n_rows = len(week_keys)

    grid = np.full((n_rows, 7), np.nan, dtype=float)
    for d in dates:
        row = week_row[_week_key(d)]
        col = d.weekday()  # Mon=0 .. Sun=6
        grid[row, col] = daily_avg[d]

    masked = np.ma.masked_invalid(grid)
    cmap = plt.get_cmap(_CMAP).copy()
    cmap.set_bad(color="#eeeeee")  # days with no data

    fig_height = max(2.0, 0.5 * n_rows + 1.5)
    fig, ax = plt.subplots(figsize=(7, fig_height))
    mesh = ax.imshow(
        masked,
        cmap=cmap,
        vmin=_SCORE_MIN,
        vmax=_SCORE_MAX,
        aspect="auto",
        interpolation="nearest",
    )

    ax.set_xticks(range(7))
    ax.set_xticklabels(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    ax.set_yticks(range(n_rows))
    ax.set_yticklabels([f"{wk[0]}-W{wk[1]:02d}" for wk in week_keys])
    ax.set_title(f"Daily mood heatmap — {period_label}")
    ax.tick_params(length=0)

    cbar = fig.colorbar(mesh, ax=ax, shrink=0.8)
    cbar.set_label("Avg mood score")
    cbar.set_ticks(range(_SCORE_MIN, _SCORE_MAX + 1))

    return _new_buffer(fig)


_PERIOD_LABELS = {
    "week": "This week",
    "month": "This month",
    "year": "This year",
    "all": "All time",
}


def render_chart(entries: list[dict], period: str) -> io.BytesIO:
    """Dispatch to the appropriate chart for ``period``.

    ``period`` is one of ``"week"``, ``"month"``, ``"year"``, ``"all"``. Shorter
    ranges (``week``, ``month``) use the line chart; longer ranges (``year``,
    ``all``) use the calendar heatmap. Assumes ``entries`` is non-empty (the
    caller is responsible for the empty-range case).

    Returns an in-memory PNG buffer seeked to 0.
    """
    label = _PERIOD_LABELS.get(period, period)
    if period in ("week", "month"):
        return mood_line_chart(entries, label)
    if period in ("year", "all"):
        return calendar_heatmap(entries, label)
    raise ValueError(f"Unknown chart period: {period!r}")

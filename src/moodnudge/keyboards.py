"""Inline keyboards and callback_data helpers for the mood-nudge bot.

Two keyboards drive the check-in flow:

* :func:`rating_keyboard` — a single row of five rating buttons
  (``😣 -2 … 😄 +2``). Each carries both the chosen ``score`` and the
  ``source`` slot (``morning``/``lunch``/``night``/``checkin``) so the
  callback handler can record the entry immediately.
* :func:`skip_keyboard` — a single "Skip" button offered after recording,
  letting the owner finish without attaching a reason. It carries the new
  ``entry_id`` so the handler knows which entry to leave reason-less.

callback_data is encoded as short colon-separated strings to stay well under
Telegram's 64-byte cap. The ``parse_*`` helpers decode them back and raise
``ValueError`` on anything that doesn't match.
"""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

# The five rating options in display order, as (score, emoji) tuples.
RATINGS: list[tuple[int, str]] = [(-2, "😣"), (-1, "🙁"), (0, "😐"), (1, "🙂"), (2, "😄")]

# callback_data prefixes (kept short; Telegram caps callback_data at 64 bytes).
RATE_PREFIX = "rate"  # "rate:{score}:{source}"
SKIP_PREFIX = "skip"  # "skip:{entry_id}"


def emoji_for(score: int) -> str:
    """Return the emoji for a score (-2..2).

    Raises:
        ValueError: if ``score`` is not one of the five known ratings.
    """
    for s, emoji in RATINGS:
        if s == score:
            return emoji
    raise ValueError(f"no emoji for score {score!r}")


def _label(score: int, emoji: str) -> str:
    """Build a button label: emoji + space + signed number, but plain "0" for neutral."""
    return f"{emoji} {score:+d}" if score != 0 else f"{emoji} 0"


def rating_keyboard(source: str) -> InlineKeyboardMarkup:
    """Single row of five rating buttons for the given ``source`` slot.

    Each button label is ``f"{emoji} {score:+d}"`` (e.g. ``"🙂 +1"``), except the
    neutral score is shown as ``"😐 0"`` rather than ``"😐 +0"``. The
    callback_data is ``f"{RATE_PREFIX}:{score}:{source}"``.
    """
    buttons = [
        InlineKeyboardButton(
            _label(score, emoji),
            callback_data=f"{RATE_PREFIX}:{score}:{source}",
        )
        for score, emoji in RATINGS
    ]
    return InlineKeyboardMarkup([buttons])


def skip_keyboard(entry_id: int) -> InlineKeyboardMarkup:
    """A single "Skip" button; callback_data = ``f"{SKIP_PREFIX}:{entry_id}"``."""
    button = InlineKeyboardButton(
        "Skip",
        callback_data=f"{SKIP_PREFIX}:{entry_id}",
    )
    return InlineKeyboardMarkup([[button]])


def parse_rate_callback(data: str) -> tuple[int, str]:
    """Parse ``"rate:{score}:{source}"`` -> ``(score, source)``.

    Raises:
        ValueError: if ``data`` doesn't match the ``RATE_PREFIX`` format.
    """
    parts = data.split(":")
    if len(parts) != 3 or parts[0] != RATE_PREFIX:
        raise ValueError(f"not a {RATE_PREFIX} callback: {data!r}")
    prefix, score_str, source = parts
    try:
        score = int(score_str)
    except ValueError as exc:
        raise ValueError(f"invalid score in {data!r}") from exc
    if not source:
        raise ValueError(f"empty source in {data!r}")
    return score, source


def parse_skip_callback(data: str) -> int:
    """Parse ``"skip:{entry_id}"`` -> ``entry_id``.

    Raises:
        ValueError: if ``data`` doesn't match the ``SKIP_PREFIX`` format.
    """
    parts = data.split(":")
    if len(parts) != 2 or parts[0] != SKIP_PREFIX:
        raise ValueError(f"not a {SKIP_PREFIX} callback: {data!r}")
    try:
        return int(parts[1])
    except ValueError as exc:
        raise ValueError(f"invalid entry_id in {data!r}") from exc

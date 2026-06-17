"""Telegram command and callback handlers.

All bot interaction lives here: ``/start``, ``/checkin``, ``/chart``,
``/summary``, the rating button taps, the Skip button, and the free-text reason
replies. Shared state (settings, the SQLite connection, the LLM provider) is read
from ``context.bot_data`` where it was placed by :mod:`moodnudge.bot`.

Design notes
------------
* The bot is single-user: every handler is guarded by :func:`_guard`, which only
  lets the configured ``OWNER_CHAT_ID`` through (``/start`` is exempt so the owner
  can discover their chat ID on a fresh install).
* A mood entry is recorded the instant a rating button is tapped — capturing the
  reason is optional and must never block or fail the score capture.
* Reason parsing by the LLM happens on a background task; if Ollama is down the
  entry (and its reason) are already safely stored.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from telegram import ForceReply, Update
from telegram.constants import ChatAction
from telegram.ext import ContextTypes

from moodnudge import charts, db, keyboards
from moodnudge.llm.ollama_provider import LLMUnavailableError

logger = logging.getLogger(__name__)

PROMPT_TEXT = "How's your mood right now?"
REASON_PROMPT = "Reply to this message with what's behind it 💬"

# Key under which the pending entry awaiting a reason is stashed in user_data.
_PENDING_KEY = "pending_entry_id"

# Valid /chart and /summary ranges and how many days back they cover. "all" uses
# a sentinel far-past start so every entry is included.
_RANGES = {"week": 7, "month": 30, "year": 365, "all": None}
_RANGE_LABELS = {
    "week": "This week",
    "month": "This month",
    "year": "This year",
    "all": "All time",
}


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #


def _settings(context: ContextTypes.DEFAULT_TYPE):
    return context.bot_data["settings"]


def _conn(context: ContextTypes.DEFAULT_TYPE):
    return context.bot_data["db"]


def _llm(context: ContextTypes.DEFAULT_TYPE):
    return context.bot_data["llm"]


def _timestamps(tzinfo) -> tuple[str, str]:
    """Return ``(utc_iso, local_iso)`` for *now* in UTC and the configured tz."""
    now_utc = datetime.now(timezone.utc)
    now_local = now_utc.astimezone(tzinfo)
    return now_utc.isoformat(), now_local.isoformat()


async def _guard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Return True if the update is from the configured owner.

    Strangers are ignored silently. If ``OWNER_CHAT_ID`` is not configured yet,
    the user is told to run ``/start`` (the only handler that works pre-config).
    """
    settings = _settings(context)
    chat = update.effective_chat
    if chat is None:
        return False
    if settings.owner_chat_id is None:
        if update.effective_message:
            await update.effective_message.reply_text(
                "OWNER_CHAT_ID isn't set yet. Send /start to get your chat ID, "
                "put it in .env, and restart me."
            )
        return False
    return chat.id == settings.owner_chat_id


def _resolve_range(args: list[str]) -> str | None:
    """Pick the range keyword from command args (default ``week``).

    Returns the validated keyword, or ``None`` if the argument is invalid.
    """
    if not args:
        return "week"
    candidate = args[0].lower()
    return candidate if candidate in _RANGES else None


def _range_bounds(period: str, tzinfo) -> tuple[str, str]:
    """Return ``(start_local_iso, end_local_iso)`` for a range keyword."""
    now_local = datetime.now(timezone.utc).astimezone(tzinfo)
    end = now_local + timedelta(seconds=1)
    days = _RANGES[period]
    if days is None:
        start = now_local.replace(year=1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        start = now_local - timedelta(days=days)
    return start.isoformat(), end.isoformat()


def _schedule_analysis(context: ContextTypes.DEFAULT_TYPE, entry_id: int, text: str) -> None:
    """Kick off background LLM parsing of a reason; never blocks the handler."""
    conn = _conn(context)
    llm = _llm(context)

    async def _run() -> None:
        loop = asyncio.get_running_loop()
        try:
            # parse_reason is synchronous (blocking httpx) and never raises; run it
            # off the event loop, then write the result back on the loop thread.
            result = await loop.run_in_executor(None, llm.parse_reason, text)
            db.upsert_analysis(
                conn, entry_id, result["themes"], result["tags"], result["note"]
            )
            logger.info("Stored analysis for entry %s", entry_id)
        except Exception:  # noqa: BLE001 - background task, must not crash the bot
            logger.exception("Background analysis failed for entry %s", entry_id)

    context.application.create_task(_run())


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """``/start`` — report the sender's chat ID so the owner can configure the bot.

    Exempt from the owner guard: on a fresh install ``OWNER_CHAT_ID`` is unknown
    and this is how the owner discovers it.
    """
    settings = _settings(context)
    chat = update.effective_chat
    if chat is None or update.message is None:
        return
    chat_id = chat.id

    if settings.owner_chat_id is None:
        await update.message.reply_text(
            f"👋 Your chat ID is `{chat_id}`.\n\n"
            "Set `OWNER_CHAT_ID` to this value in your .env and restart me, "
            "then I'll start sending mood check-ins.",
            parse_mode="Markdown",
        )
        return

    if chat_id != settings.owner_chat_id:
        # Configured for someone else — ignore.
        return

    await update.message.reply_text(
        f"👋 Ready to go! Your chat ID is `{chat_id}`.\n\n"
        "I'll nudge you at 09:00, 13:00 and 21:00. Anytime, use /checkin to log a "
        "mood, /chart to see trends, or /summary for a written recap.",
        parse_mode="Markdown",
    )


async def checkin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """``/checkin`` — ad-hoc mood log.

    With no arguments it shows the rating buttons (``source = checkin``). With an
    inline form ``/checkin +1 great run`` it parses the score and attaches the
    trailing text as the reason in one shot.
    """
    if not await _guard(update, context):
        return
    if update.message is None:
        return

    args = context.args or []
    if not args:
        await update.message.reply_text(
            PROMPT_TEXT, reply_markup=keyboards.rating_keyboard("checkin")
        )
        return

    # Inline form: first token is the score, the rest is the reason.
    try:
        score = int(args[0])
    except ValueError:
        await update.message.reply_text(
            "Couldn't read that. Usage: `/checkin +1 optional reason` "
            "(score from -2 to +2), or just /checkin for buttons.",
            parse_mode="Markdown",
        )
        return

    if score < -2 or score > 2:
        await update.message.reply_text(
            "Score must be between -2 and +2. Try `/checkin +1 optional reason`.",
            parse_mode="Markdown",
        )
        return

    reason = " ".join(args[1:]).strip() or None
    utc_ts, local_ts = _timestamps(_settings(context).tzinfo)
    entry_id = db.insert_entry(
        _conn(context), utc_ts, local_ts, score, "checkin", reason
    )

    emoji = keyboards.emoji_for(score)
    confirm = f"Recorded {emoji} {score:+d}."
    if reason:
        confirm += " Parsing your reason in the background 🧠"
        _schedule_analysis(context, entry_id, reason)
    await update.message.reply_text(confirm)


async def chart(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """``/chart [week|month|year|all]`` — render a PNG of the period and send it."""
    if not await _guard(update, context):
        return
    if update.message is None:
        return

    period = _resolve_range(context.args or [])
    if period is None:
        await update.message.reply_text(
            "Unknown range. Use one of: week, month, year, all."
        )
        return

    start_iso, end_iso = _range_bounds(period, _settings(context).tzinfo)
    entries = db.entries_in_range(_conn(context), start_iso, end_iso)
    if not entries:
        await update.message.reply_text(
            f"No entries for *{_RANGE_LABELS[period].lower()}* yet. Log one with "
            "/checkin and try again.",
            parse_mode="Markdown",
        )
        return

    await update.message.chat.send_action(ChatAction.UPLOAD_PHOTO)
    loop = asyncio.get_running_loop()
    # matplotlib rendering is blocking — keep it off the event loop.
    buf = await loop.run_in_executor(None, charts.render_chart, entries, period)
    await update.message.reply_photo(
        photo=buf, caption=f"{_RANGE_LABELS[period]} · {len(entries)} check-ins"
    )


async def summary(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """``/summary [week|month|year|all]`` — LLM recap of the period's entries."""
    if not await _guard(update, context):
        return
    if update.message is None:
        return

    period = _resolve_range(context.args or [])
    if period is None:
        await update.message.reply_text(
            "Unknown range. Use one of: week, month, year, all."
        )
        return

    start_iso, end_iso = _range_bounds(period, _settings(context).tzinfo)
    conn = _conn(context)
    entries = db.entries_in_range(conn, start_iso, end_iso)
    if not entries:
        await update.message.reply_text(
            f"No entries for *{_RANGE_LABELS[period].lower()}* yet.",
            parse_mode="Markdown",
        )
        return

    # Enrich entries with any stored analysis (themes/tags/note) for the summary.
    analysis = {a["entry_id"]: a for a in db.get_analysis_in_range(conn, start_iso, end_iso)}
    enriched = []
    for e in entries:
        merged = dict(e)
        if e["id"] in analysis:
            a = analysis[e["id"]]
            merged["themes"] = a["themes"]
            merged["tags"] = a["tags"]
            merged["note"] = a["note"]
        enriched.append(merged)

    await update.message.chat.send_action(ChatAction.TYPING)
    loop = asyncio.get_running_loop()
    try:
        text = await loop.run_in_executor(None, _llm(context).summarize, enriched)
    except LLMUnavailableError:
        await update.message.reply_text(
            "I couldn't reach the language model to write a summary right now. "
            "Your data is safe — try again once Ollama is back up."
        )
        return

    await update.message.reply_text(f"*{_RANGE_LABELS[period]}*\n\n{text}", parse_mode="Markdown")


# --------------------------------------------------------------------------- #
# Callbacks & reason replies
# --------------------------------------------------------------------------- #


async def on_rating(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Rating button tapped — record the entry immediately, then offer to add why."""
    if not await _guard(update, context):
        return
    query = update.callback_query
    if query is None or query.data is None:
        return

    try:
        score, source = keyboards.parse_rate_callback(query.data)
    except ValueError:
        await query.answer()
        return

    utc_ts, local_ts = _timestamps(_settings(context).tzinfo)
    entry_id = db.insert_entry(_conn(context), utc_ts, local_ts, score, source)

    emoji = keyboards.emoji_for(score)
    await query.answer(f"Recorded {emoji} {score:+d}")
    # Replace the rating buttons with a Skip button; the alternative to Skip is
    # simply replying with text to the ForceReply prompt that follows.
    await query.edit_message_text(
        f"Recorded {emoji} {score:+d}. Want to add why?",
        reply_markup=keyboards.skip_keyboard(entry_id),
    )

    # Remember which entry the next free-text reply belongs to, and nudge with a
    # ForceReply so the keyboard opens ready to reply.
    context.user_data[_PENDING_KEY] = entry_id
    if query.message is not None:
        await query.message.reply_text(
            REASON_PROMPT, reply_markup=ForceReply(selective=False)
        )


async def on_skip(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Skip button tapped — finish the check-in without a reason."""
    if not await _guard(update, context):
        return
    query = update.callback_query
    if query is None or query.data is None:
        return

    try:
        entry_id = keyboards.parse_skip_callback(query.data)
    except ValueError:
        await query.answer()
        return

    # Clear the pending reason only if it's the one being skipped.
    if context.user_data.get(_PENDING_KEY) == entry_id:
        context.user_data.pop(_PENDING_KEY, None)

    entry = db.get_entry(_conn(context), entry_id)
    await query.answer("Done ✓")
    if entry is not None:
        emoji = keyboards.emoji_for(entry["score"])
        await query.edit_message_text(f"Recorded {emoji} {entry['score']:+d}. ✓")
    else:
        await query.edit_message_text("Recorded. ✓")


async def on_reason(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Free-text message — if a check-in is awaiting a reason, attach it.

    Captured via ForceReply, but we key off the pending entry stashed in
    ``user_data`` so a plain reply works too. Messages with no pending entry are
    ignored (the bot isn't a chat partner).
    """
    if not await _guard(update, context):
        return
    if update.message is None or update.message.text is None:
        return

    entry_id = context.user_data.get(_PENDING_KEY)
    if entry_id is None:
        return  # nothing awaiting a reason — stay quiet

    reason = update.message.text.strip()
    if not reason:
        return

    db.set_reason(_conn(context), entry_id, reason)
    context.user_data.pop(_PENDING_KEY, None)
    await update.message.reply_text("Got it — saved your reason 📝")
    _schedule_analysis(context, entry_id, reason)

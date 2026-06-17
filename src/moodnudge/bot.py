"""Application wiring and entry point.

Builds the ``python-telegram-bot`` :class:`Application`, initialises the database,
wires up the LLM provider, registers all handlers, schedules the three daily
mood prompts via the built-in :class:`JobQueue`, and starts long-polling.

Run with::

    python -m moodnudge.bot
"""
from __future__ import annotations

import datetime as dt
import logging

from telegram import BotCommand, Update
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from moodnudge import db, handlers, keyboards
from moodnudge.config import Settings, load_settings
from moodnudge.llm.ollama_provider import OllamaProvider

logger = logging.getLogger(__name__)

# Daily prompt slots: (hour, minute, source). Times are interpreted in the
# configured timezone (America/Sao_Paulo by default).
DAILY_SLOTS = [
    (9, 0, "morning"),
    (13, 0, "lunch"),
    (21, 0, "night"),
]

# Commands shown in Telegram's "/" autocomplete menu (registered at startup).
BOT_COMMANDS = [
    BotCommand("start", "Show your chat ID and status"),
    BotCommand("checkin", "Log a mood now (buttons, or: /checkin +1 reason)"),
    BotCommand("chart", "Mood chart: /chart [week|month|year|all]"),
    BotCommand("summary", "Written recap: /summary [week|month|year|all]"),
]


async def _post_init(application: Application) -> None:
    """Register the command menu so the commands appear in Telegram's "/" list."""
    await application.bot.set_my_commands(BOT_COMMANDS)
    logger.info("Registered %d bot commands with Telegram.", len(BOT_COMMANDS))


async def _send_scheduled_prompt(context: ContextTypes.DEFAULT_TYPE) -> None:
    """JobQueue callback: send the rating prompt to the owner for a given slot."""
    settings: Settings = context.bot_data["settings"]
    source = context.job.data
    if settings.owner_chat_id is None:
        logger.warning(
            "Skipping %s prompt: OWNER_CHAT_ID is not configured.", source
        )
        return
    await context.bot.send_message(
        chat_id=settings.owner_chat_id,
        text=handlers.PROMPT_TEXT,
        reply_markup=keyboards.rating_keyboard(source),
    )
    logger.info("Sent %s prompt to owner.", source)


def _schedule_daily_prompts(application: Application, settings: Settings) -> None:
    """Register the three timezone-aware daily prompt jobs."""
    tzinfo = settings.tzinfo
    job_queue = application.job_queue
    for hour, minute, source in DAILY_SLOTS:
        job_queue.run_daily(
            _send_scheduled_prompt,
            time=dt.time(hour=hour, minute=minute, tzinfo=tzinfo),
            data=source,
            name=f"daily-{source}",
        )
        logger.info("Scheduled %s prompt at %02d:%02d %s", source, hour, minute, settings.tz)


def build_application(settings: Settings | None = None) -> Application:
    """Build a fully wired :class:`Application` (without starting it).

    Initialises the DB, the LLM provider, shared state, handlers and jobs. Kept
    separate from :func:`main` so it can be constructed in tests or scripts.
    """
    settings = settings or load_settings()

    # Storage: one connection, used only from the event-loop thread.
    conn = db.connect(settings.db_path)
    db.init_db(conn)

    # LLM provider (v1: Ollama). Swappable behind the LLMProvider interface.
    llm = OllamaProvider(
        host=settings.ollama_host,
        model=settings.ollama_model,
        timeout=settings.ollama_timeout,
    )

    application = (
        ApplicationBuilder().token(settings.bot_token).post_init(_post_init).build()
    )

    # Shared state available to every handler via context.bot_data.
    application.bot_data["settings"] = settings
    application.bot_data["db"] = conn
    application.bot_data["llm"] = llm

    # Commands
    application.add_handler(CommandHandler("start", handlers.start))
    application.add_handler(CommandHandler("checkin", handlers.checkin))
    application.add_handler(CommandHandler("chart", handlers.chart))
    application.add_handler(CommandHandler("summary", handlers.summary))

    # Inline button callbacks
    application.add_handler(
        CallbackQueryHandler(handlers.on_rating, pattern=rf"^{keyboards.RATE_PREFIX}:")
    )
    application.add_handler(
        CallbackQueryHandler(handlers.on_skip, pattern=rf"^{keyboards.SKIP_PREFIX}:")
    )

    # Free-text reason replies (anything that isn't a command).
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handlers.on_reason)
    )

    _schedule_daily_prompts(application, settings)

    return application


def main() -> None:
    """Configure logging, build the app and start long-polling."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )
    settings = load_settings()
    if settings.owner_chat_id is None:
        logger.warning(
            "OWNER_CHAT_ID is not set. Send /start to the bot to get your chat ID, "
            "set it in .env, and restart."
        )

    application = build_application(settings)
    logger.info("Starting mood-nudge bot (long-polling)...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

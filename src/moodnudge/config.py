"""Environment / settings loading.

Config is read from the process environment (populated from ``.env`` in local dev
via ``python-dotenv``; injected by Docker Compose in production). ``OWNER_CHAT_ID``
is intentionally optional at boot: on a fresh setup the owner runs ``/start`` to
discover their chat ID before populating it.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

# Load a local .env if present. In Docker the env is provided by compose and this
# is a harmless no-op.
load_dotenv()

# Default on-disk location for the SQLite file. In Docker this path lives on a
# named volume (see docker-compose.yml); locally it lands under the repo (and is
# gitignored via *.db).
DEFAULT_DB_PATH = os.path.join("data", "mood.db")


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    """Typed, validated runtime configuration."""

    bot_token: str
    owner_chat_id: int | None
    ollama_host: str
    ollama_model: str
    ollama_timeout: float
    tz: str
    db_path: str

    @property
    def tzinfo(self) -> ZoneInfo:
        return ZoneInfo(self.tz)


def _get_owner_chat_id(raw: str | None) -> int | None:
    if raw is None or raw.strip() == "":
        return None
    try:
        return int(raw.strip())
    except ValueError as exc:  # pragma: no cover - defensive
        raise ConfigError(
            f"OWNER_CHAT_ID must be an integer, got: {raw!r}"
        ) from exc


def _get_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw.strip())
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got: {raw!r}") from exc


def load_settings() -> Settings:
    """Read and validate settings from the environment.

    Raises ``ConfigError`` if a required variable is missing. ``OWNER_CHAT_ID``
    may be unset at boot (the bot will instruct the owner to run ``/start``).
    """
    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise ConfigError(
            "BOT_TOKEN is required. Create a bot with @BotFather and set it in .env."
        )

    tz = os.getenv("TZ", "America/Sao_Paulo").strip() or "America/Sao_Paulo"
    # Validate the timezone eagerly so a typo fails fast at boot.
    try:
        ZoneInfo(tz)
    except Exception as exc:  # pragma: no cover - defensive
        raise ConfigError(f"Invalid TZ: {tz!r}") from exc

    return Settings(
        bot_token=bot_token,
        owner_chat_id=_get_owner_chat_id(os.getenv("OWNER_CHAT_ID")),
        ollama_host=os.getenv(
            "OLLAMA_HOST", "http://host.docker.internal:11434"
        ).strip(),
        ollama_model=os.getenv("OLLAMA_MODEL", "llama3.1:8b").strip(),
        # Per-request timeout for Ollama. Generation (esp. cold model load + CPU
        # inference for /summary) can be slow, so the default is generous.
        ollama_timeout=_get_float("OLLAMA_TIMEOUT", 300.0),
        tz=tz,
        db_path=os.getenv("DB_PATH", DEFAULT_DB_PATH).strip() or DEFAULT_DB_PATH,
    )

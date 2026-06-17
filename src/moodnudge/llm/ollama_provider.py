"""Ollama-backed :class:`LLMProvider` implementation.

Talks to a local Ollama server over its HTTP ``/api/generate`` endpoint using a
synchronous :class:`httpx.Client`. Two operations are supported:

* :meth:`OllamaProvider.parse_reason` — extract structured themes/tags/note from
  a free-text reason. This runs on a background path after a mood entry is saved
  and therefore **never raises**; on any failure it degrades to a graceful
  fallback so a mood capture is never lost because the LLM was unavailable.
* :meth:`OllamaProvider.summarize` — produce a friendly natural-language summary
  of a period of entries. This is user-initiated (``/summary``), so on failure it
  raises :class:`LLMUnavailableError` and the caller shows a "summary unavailable"
  message rather than a fabricated summary.
"""

from __future__ import annotations

import json
import logging

import httpx

from moodnudge.llm.base import LLMProvider

logger = logging.getLogger(__name__)

# How much of the original text we keep as a fallback "note" when parsing fails.
_NOTE_FALLBACK_LIMIT = 200


class LLMUnavailableError(RuntimeError):
    """Raised when the LLM cannot produce a result the caller must surface.

    Used by :meth:`OllamaProvider.summarize` so the caller can show a graceful
    "summary unavailable" message instead of a fabricated summary.
    """


def _coerce_str_list(value: object) -> list[str]:
    """Best-effort coercion of an arbitrary value into a list of strings."""
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value:
        if isinstance(item, str):
            text = item.strip()
        else:
            text = str(item).strip()
        if text:
            result.append(text)
    return result


class OllamaProvider(LLMProvider):
    """LLM provider backed by a local Ollama server over HTTP."""

    def __init__(self, host: str, model: str, timeout: float = 60.0) -> None:
        """Create the provider.

        Args:
            host: Base URL of the Ollama server,
                e.g. ``"http://host.docker.internal:11434"``.
            model: Model name to use, e.g. ``"llama3.1:8b"``.
            timeout: Per-request timeout in seconds.
        """
        self.host = host.rstrip("/")
        self.model = model
        self.timeout = timeout

    # -- low-level call ---------------------------------------------------

    def _generate(self, prompt: str, *, force_json: bool) -> str:
        """POST to ``/api/generate`` and return the model's ``response`` text.

        Raises on any transport/HTTP/JSON error; callers decide how to handle it.
        """
        body: dict = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
        }
        if force_json:
            body["format"] = "json"

        url = f"{self.host}/api/generate"
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(url, json=body)
            resp.raise_for_status()
            data = resp.json()

        response = data.get("response")
        if not isinstance(response, str):
            raise ValueError("Ollama response missing 'response' string field")
        return response

    # -- parse_reason -----------------------------------------------------

    def parse_reason(self, text: str) -> dict:
        '''Return {"themes": list[str], "tags": list[str], "note": str}.

        Extracts structured information from a free-text mood reason. This is
        called off the handler path (after a reason is saved) and must **never**
        raise: on any failure it returns a graceful fallback that preserves the
        original text as the note.
        '''
        fallback = {
            "themes": [],
            "tags": [],
            "note": text[:_NOTE_FALLBACK_LIMIT],
        }

        prompt = (
            "You are analyzing a short note explaining someone's mood. "
            "From the note below, extract:\n"
            '- "themes": a list of short topic strings (e.g. "work", "sleep", '
            '"relationships"),\n'
            '- "tags": a list of short keyword strings drawn from the note,\n'
            '- "note": a single short sentence describing the sentiment.\n'
            "Reply with ONLY a JSON object of exactly this shape:\n"
            '{"themes": [...], "tags": [...], "note": "..."}\n\n'
            f"Note: {text}"
        )

        try:
            raw = self._generate(prompt, force_json=True)
        except Exception:  # noqa: BLE001 - background path must never crash the bot
            logger.warning("parse_reason: Ollama request failed", exc_info=True)
            return fallback

        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            logger.warning("parse_reason: model returned non-JSON output: %r", raw)
            return fallback

        if not isinstance(parsed, dict):
            logger.warning("parse_reason: model JSON was not an object: %r", parsed)
            return fallback

        note = parsed.get("note")
        if isinstance(note, str) and note.strip():
            note_str = note.strip()
        else:
            note_str = text[:_NOTE_FALLBACK_LIMIT]

        return {
            "themes": _coerce_str_list(parsed.get("themes")),
            "tags": _coerce_str_list(parsed.get("tags")),
            "note": note_str,
        }

    # -- summarize --------------------------------------------------------

    def summarize(self, entries: list[dict]) -> str:
        '''Return a short natural-language summary of the period.

        Args:
            entries: List of entry dicts, each with at least ``local_ts`` (ISO
                string), ``score`` (int -2..2), ``source`` (str), ``reason``
                (str | None), and optionally ``themes``/``tags``/``note``.

        Raises:
            LLMUnavailableError: if the LLM cannot be reached or returns no text.
        '''
        if not entries:
            return "No entries in this period."

        digest_lines: list[str] = []
        for entry in entries:
            local_ts = entry.get("local_ts", "?")
            score = entry.get("score", "?")
            source = entry.get("source", "?")

            detail = entry.get("reason")
            themes = entry.get("themes")
            if not detail and themes:
                if isinstance(themes, list):
                    detail = ", ".join(str(t) for t in themes)
                else:
                    detail = str(themes)
            if not detail:
                note = entry.get("note")
                if note:
                    detail = str(note)

            line = f"- {local_ts} | score {score} | {source}"
            if detail:
                line += f" | {detail}"
            digest_lines.append(line)

        digest = "\n".join(digest_lines)

        prompt = (
            "You are a friendly mood-tracking assistant. Below is a list of mood "
            "check-ins (mood scored from -2 worst to +2 best), each with an "
            "optional reason or themes. Write a concise, warm, natural-language "
            "summary of the person's mood trends over this period. Mention the "
            "overall direction and call out any recurring reasons or themes. "
            "Keep it to a short paragraph and do not invent details that are not "
            "in the data.\n\n"
            f"Entries:\n{digest}"
        )

        try:
            response = self._generate(prompt, force_json=False)
        except Exception as exc:  # noqa: BLE001 - re-raised as a typed error below
            logger.warning("summarize: Ollama request failed", exc_info=True)
            raise LLMUnavailableError("LLM summary is unavailable") from exc

        summary = response.strip()
        if not summary:
            logger.warning("summarize: model returned empty summary")
            raise LLMUnavailableError("LLM returned an empty summary")
        return summary

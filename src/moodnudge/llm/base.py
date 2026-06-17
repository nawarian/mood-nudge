"""Swappable LLM provider interface for Mood Nudge.

The bot delegates two language tasks to an LLM:

* parsing a free-text *reason* into structured themes/tags plus a short note, and
* summarizing a period's worth of entries into friendly natural language.

Both live behind the :class:`LLMProvider` abstract base class so the concrete
backend can be swapped freely without touching bot logic. v1 ships
:class:`~moodnudge.llm.ollama_provider.OllamaProvider` (local Ollama over
HTTP); a hosted implementation (e.g. a Claude-backed provider) can be dropped in
later and selected via configuration.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class LLMProvider(ABC):
    """Abstract interface every LLM backend must implement."""

    @abstractmethod
    def parse_reason(self, text: str) -> dict:
        '''Return {"themes": list[str], "tags": list[str], "note": str}.'''

    @abstractmethod
    def summarize(self, entries: list[dict]) -> str:
        '''Return a short natural-language summary of the period.'''

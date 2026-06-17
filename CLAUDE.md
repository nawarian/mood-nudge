# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

This repository is **pre-implementation**: only `DESIGN.md` exists. `DESIGN.md` is the
authoritative spec — read it before writing code, and keep its "Decisions (locked in)"
table in sync if anything changes. The summary below is a quick orientation, not a
replacement for it.

## What this is

A standalone, **single-user** Telegram bot that prompts three times a day to rate mood
on a **−2…+2** scale via inline buttons, optionally captures *why*, stores everything in
SQLite, and uses a local LLM (Ollama) behind a swappable interface to parse reasons and
summarize trends. Charts are matplotlib PNGs sent directly into the chat.

> This bot is **separate** from any Telegram integration used to chat with Claude Code.
> It has its own BotFather token and is meant to run continuously (Docker) so scheduled
> prompts fire even when Claude Code is closed.

## Stack & locked decisions

- **Python** + `python-telegram-bot` v21 (async).
- Scheduling via PTB's built-in `JobQueue.run_daily` (timezone-aware) — no separate cron.
- **SQLite** on a Docker volume.
- **matplotlib** → PNG for charts.
- LLM through an `LLMProvider` interface; v1 impl is `OllamaProvider` over Ollama's HTTP
  API. Model is chosen via `OLLAMA_MODEL` and meant to be swapped freely. Ollama runs on
  the **host**, reached from the container via `host.docker.internal` (host-gateway).
- All times in **America/Sao_Paulo**. Daily prompts at 09:00 (`morning`), 13:00 (`lunch`),
  21:00 (`night`); ad-hoc `/checkin` uses source `checkin`.
- Single owner: the bot only responds to `OWNER_CHAT_ID`.

## Planned layout (from DESIGN.md)

```
src/moodnudge/
  config.py      # env / settings loading
  db.py          # schema + queries
  bot.py         # app wiring, JobQueue daily jobs
  handlers.py    # /start, /checkin, /chart, /summary, button callbacks
  keyboards.py   # rating + skip inline keyboards
  charts.py      # matplotlib -> PNG
  llm/base.py    # LLMProvider interface
  llm/ollama_provider.py
```

Two tables: `entries` (raw mood records) and `entry_analysis` (LLM-extracted
themes/tags/note, keyed by `entry_id`). They are kept separate on purpose so reasons can
be re-parsed/backfilled without touching raw entries.

## Configuration

Runtime config comes from `.env` (create `.env.example` alongside): `BOT_TOKEN`,
`OWNER_CHAT_ID`, `OLLAMA_HOST`, `OLLAMA_MODEL`, `TZ`. `/start` is how the owner discovers
their chat ID to populate `OWNER_CHAT_ID`.

## Run & build

- `docker compose up -d --build` — build and run the bot.
- `docker compose logs -f bot` — follow logs.
- `ollama pull <model>` on the host before first run; set `OLLAMA_MODEL` to match.

Local (no Docker):

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=src python -m moodnudge.bot      # entry point is moodnudge.bot:main
```

Config smoke test: `PYTHONPATH=src python -c "from moodnudge.config import load_settings; load_settings()"`.

No automated test suite is committed (v1 is manually verified per TODO.md phase).
When adding tests, record the run commands here.

## Git workflow (repo rule)

Commits and PRs follow the **git-workflow** skill: never commit directly to `main` —
always branch + PR. Commit messages are in **Brazilian Portuguese** using Conventional
Commits and reference the related issue/task. Invoke the skill when committing, pushing,
or opening PRs.

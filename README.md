# Mood Nudge

A standalone, **single-user** Telegram bot that nudges you three times a day to
rate your mood on a **−2…+2** scale via tap buttons, optionally captures *why*,
stores everything in SQLite, and uses a local LLM (Ollama) — behind a swappable
interface — to parse reasons and summarize trends. Charts are rendered as PNGs
and sent straight into the chat.

See [`DESIGN.md`](DESIGN.md) for the full design and [`TODO.md`](TODO.md) for the
implementation plan.

> This bot is **separate** from any Telegram integration used to chat with Claude
> Code. It has its own BotFather token and is meant to run continuously (Docker)
> so scheduled prompts fire even when Claude Code is closed.

## Features

- Three daily prompts in **America/Sao_Paulo**: 09:00 (`morning`), 13:00
  (`lunch`), 21:00 (`night`).
- Inline rating buttons: 😣 -2 · 🙁 -1 · 😐 0 · 🙂 +1 · 😄 +2.
- Optional free-text *reason* per check-in (captured via Telegram ForceReply),
  parsed by the LLM into themes/tags/note in the background.
- `/checkin` — ad-hoc rating, with an inline form: `/checkin +1 great run`.
- `/chart [week|month|year|all]` — line chart with rolling average (week/month)
  or a calendar heatmap (year/all), sent as a PNG.
- `/summary [week|month|year|all]` — LLM-written recap of the period.
- Single owner: the bot only responds to `OWNER_CHAT_ID`.

## Commands

| Command | Description |
|---------|-------------|
| `/start` | Print your chat ID (needed to set `OWNER_CHAT_ID`). |
| `/checkin` | Show the rating buttons (`source = checkin`). |
| `/checkin +1 great run` | Log a score and reason in one shot. |
| `/chart [range]` | PNG chart for `week` (default), `month`, `year`, or `all`. |
| `/summary [range]` | Natural-language summary for the range (default `week`). |

## Configuration

Copy `.env.example` to `.env` and fill it in:

| Variable | Purpose |
|----------|---------|
| `BOT_TOKEN` | Telegram bot token from [@BotFather](https://t.me/BotFather). |
| `OWNER_CHAT_ID` | The only chat the bot responds to (discover it via `/start`). |
| `OLLAMA_HOST` | e.g. `http://host.docker.internal:11434` (host Ollama from the container). |
| `OLLAMA_MODEL` | Model name — swap freely (e.g. `llama3.1:8b`). |
| `TZ` | `America/Sao_Paulo`. |
| `DB_PATH` | Optional; defaults to `/data/mood.db` in Docker, `data/mood.db` locally. |

## One-time setup

1. Create a bot with **@BotFather** and copy the token into `.env` (`BOT_TOKEN`).
2. On the host, pull a model and make sure Ollama is running:
   ```bash
   ollama pull llama3.1:8b      # set OLLAMA_MODEL to match
   ```
3. Start the bot:
   ```bash
   docker compose up -d --build
   ```
4. Send `/start` to the bot. It replies with your chat ID — put it in `.env`
   (`OWNER_CHAT_ID`) and restart:
   ```bash
   docker compose up -d
   ```

The bot now sends prompts at 09:00, 13:00 and 21:00 (America/Sao_Paulo).

## Running locally (without Docker)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then edit it
PYTHONPATH=src python -m moodnudge.bot
```

The SQLite file defaults to `data/mood.db` (gitignored). Ollama must be reachable
at `OLLAMA_HOST` — when running on the host directly, use
`http://localhost:11434`.

## Logs & data

```bash
docker compose logs -f bot     # follow logs
```

Data lives on the `mood-data` Docker volume (or `data/mood.db` locally). The LLM
is optional at runtime: if Ollama is down, check-ins are still recorded — only
reason parsing and `/summary` degrade gracefully.

## License

This project is licensed under the **GNU General Public License v3.0** — see
[`LICENSE`](LICENSE) for the full text.

## Project layout

```
src/moodnudge/
  config.py            # env / settings loading
  db.py                # SQLite schema + queries
  bot.py               # app wiring, JobQueue daily jobs, entry point
  handlers.py          # /start, /checkin, /chart, /summary, button callbacks
  keyboards.py         # rating + skip inline keyboards
  charts.py            # matplotlib -> PNG
  llm/base.py          # LLMProvider interface
  llm/ollama_provider.py
```

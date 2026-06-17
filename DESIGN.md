# Mood Nudge — Design & Handover

A standalone, single-user Telegram bot that prompts you three times a day to rate
your mood on a **−2…+2** scale via tap buttons, optionally captures *why*, stores
everything in SQLite, and uses a local LLM (Ollama to start) — behind a swappable
interface — to parse reasons and summarize trends over time. Charts are rendered as
PNGs and sent straight into the Telegram chat.

> **Important:** This bot is **separate** from any Telegram integration used to chat
> with Claude Code. It has its own BotFather token and must run continuously (Docker)
> so scheduled prompts fire even when Claude Code is not open.

---

## Decisions (locked in)

| Area | Decision |
|------|----------|
| Language / framework | **Python** + `python-telegram-bot` v21 (async) |
| Scheduling | PTB built-in `JobQueue.run_daily` (timezone-aware) — no separate cron |
| Storage | **SQLite** on a Docker volume |
| Charts | **matplotlib**, rendered to PNG, sent in chat |
| LLM | **Ollama** via HTTP API, wrapped behind an `LLMProvider` interface |
| LLM model | **Configurable via env var** (`OLLAMA_MODEL`) so it can be swapped freely |
| Hosting | **Docker Compose** on the user's machine; Ollama runs on the host |
| Visualization delivery | PNG charts in chat (no web dashboard in v1) |
| Users | Single user — bot only responds to the owner chat ID |

---

## Mood scale & buttons

Five inline buttons (emoji + number):

```
😣 -2   🙁 -1   😐 0   🙂 +1   😄 +2
```

---

## Schedule

Three daily prompts in **America/Sao_Paulo**:

| Slot | Time | `source` value |
|------|------|----------------|
| Morning | 09:00 | `morning` |
| Lunch | 13:00 | `lunch` |
| Night (wind-down) | 21:00 | `night` |

Each prompt sends the message *"How's your mood right now?"* with the five rating
buttons to the owner chat.

---

## Interaction flows

### Scheduled / button check-in
1. Scheduler fires → bot sends the prompt with five rating buttons.
2. User taps a rating → entry is **recorded immediately** (score + source slot).
3. Bot edits the message → *"Recorded 🙂 +1. Want to add why?"* with a **Skip** button.
4. Branch:
   - User **replies with text** → text saved as the entry's `reason`; LLM parses it
     for themes/tags in the background; bot confirms.
   - User taps **Skip** → check-in complete, no reason recorded.

### `/checkin`
Ad-hoc rating anytime. Same button flow as above (`source = checkin`).
Also supports an inline form: `/checkin +1 great run this morning` — parses the
score and attaches the trailing text as the reason in one shot.

### `/chart [week|month|year|all]`
Renders a PNG and sends it in chat:
- Scored line over time + rolling average.
- Calendar heatmap for longer ranges.

### `/summary [week|month|year|all]`
LLM-generated natural-language summary of the selected period, referencing the
parsed reasons/themes.

### `/start`
Registers the sender's chat as the owner and prints the chat ID (needed for
`.env` configuration).

---

## Data model (SQLite)

### `entries`
| column | type | notes |
|--------|------|-------|
| id | INTEGER PK | |
| utc_ts | TEXT | ISO-8601 UTC timestamp |
| local_ts | TEXT | ISO-8601 local (America/Sao_Paulo) timestamp |
| score | INTEGER | −2..+2 |
| source | TEXT | `morning` \| `lunch` \| `night` \| `checkin` |
| reason | TEXT | nullable free-text |

### `entry_analysis`
| column | type | notes |
|--------|------|-------|
| entry_id | INTEGER FK → entries.id | |
| themes | TEXT (json) | LLM-extracted themes |
| tags | TEXT (json) | LLM-extracted tags |
| note | TEXT | short sentiment note |

Kept in a separate table so reasons can be re-parsed / backfilled without touching
the raw entries.

---

## LLM abstraction

Swappable provider interface so Ollama can later be replaced by a hosted API
(e.g. Claude) without rewriting bot logic.

```python
class LLMProvider:                     # base
    def parse_reason(self, text: str) -> dict:   # -> {themes, tags, note}
        ...
    def summarize(self, entries: list) -> str:
        ...

class OllamaProvider(LLMProvider):     # v1 implementation
    ...
# later: ClaudeProvider, etc. — selected via config/env
```

---

## Configuration (`.env`)

| Variable | Purpose |
|----------|---------|
| `BOT_TOKEN` | Telegram bot token from @BotFather |
| `OWNER_CHAT_ID` | The only chat the bot responds to |
| `OLLAMA_HOST` | e.g. `http://host.docker.internal:11434` |
| `OLLAMA_MODEL` | Model name — **swap freely** (e.g. `llama3.1:8b`) |
| `TZ` | `America/Sao_Paulo` |

---

## Proposed project layout

```
mood-nudge/
  DESIGN.md                   # this document
  docker-compose.yml          # bot + volume; extra_hosts host-gateway for Ollama
  Dockerfile
  requirements.txt
  .env.example
  src/moodnudge/
    config.py                 # env / settings loading
    db.py                     # schema + queries
    bot.py                    # app wiring, JobQueue daily jobs
    handlers.py               # /start, /checkin, /chart, /summary, button callbacks
    keyboards.py              # rating + skip inline keyboards
    charts.py                 # matplotlib -> PNG
    llm/
      base.py                 # LLMProvider interface
      ollama_provider.py      # Ollama implementation
  README.md                   # setup + run instructions
```

---

## One-time setup (to be documented in README)

1. Create a bot with **@BotFather**; copy the token into `.env` (`BOT_TOKEN`).
2. Pull a model: `ollama pull <model>`; set `OLLAMA_MODEL` in `.env`.
3. `docker compose up -d`.
4. Send `/start` to the bot to obtain your chat ID; set `OWNER_CHAT_ID` in `.env`
   and restart.

---

## Out of scope for v1 (future ideas)

- Re-nudge if a scheduled prompt goes unanswered.
- Web dashboard with interactive charts.
- Multi-user support.

# Mood Nudge Bot — Implementation Plan

Phased plan derived from `DESIGN.md`. Each phase ends at a runnable/verifiable
milestone so progress can be tested incrementally. v1 ships **without an automated
test suite** (manual verification per phase). Free-text reasons are captured via
Telegram **ForceReply**.

Conventions: code under `src/moodnudge/`, config from `.env`, all scheduling in
`America/Sao_Paulo`. Commits go through the **git-workflow** skill (branch + PR,
pt-BR Conventional Commits).

---

## Phase 0 — Scaffolding & dependencies
- [x] `.env`, `.env.example`, `.gitignore` (done)
- [ ] `requirements.txt`: `python-telegram-bot[job-queue]==21.*`, `httpx`,
      `matplotlib`, `python-dotenv`
- [ ] `src/moodnudge/__init__.py` and package skeleton (empty modules per DESIGN layout)
- [ ] `config.py`: load + validate env (`BOT_TOKEN`, `OWNER_CHAT_ID` optional at boot,
      `OLLAMA_HOST`, `OLLAMA_MODEL`, `TZ`); expose a typed `Settings` object
- **Milestone:** `python -c "from moodnudge.config import load_settings; load_settings()"` runs.

## Phase 1 — Storage layer (`db.py`)
- [ ] Connection helper (SQLite path from a `DB_PATH`/default volume location)
- [ ] Schema init (idempotent `CREATE TABLE IF NOT EXISTS`): `entries`,
      `entry_analysis` (FK → `entries.id`), with indexes on `entries.local_ts`
- [ ] Query functions: `insert_entry`, `set_reason`, `upsert_analysis`,
      `entries_in_range(start, end)`, `get_entry(id)`
- [ ] Timestamp helpers: store both `utc_ts` and `local_ts` (ISO-8601)
- **Milestone:** schema created on first run; insert/read round-trips manually.

## Phase 2 — Bot wiring & ownership (`bot.py`, `handlers.py`)
- [ ] `bot.py`: build `Application`, register handlers, start polling, init DB on boot
- [ ] Owner guard: a filter/decorator rejecting any chat ≠ `OWNER_CHAT_ID`
- [ ] `/start`: register sender as owner, reply with their chat ID (for `.env` setup);
      if `OWNER_CHAT_ID` unset, instruct user to set it and restart
- **Milestone:** bot boots, `/start` returns the chat ID, non-owner is ignored.

## Phase 3 — Check-in flow & scheduled prompts (`keyboards.py`, `handlers.py`, `bot.py`)
- [ ] `keyboards.py`: rating inline keyboard (😣 -2 … 😄 +2) and Skip keyboard
- [ ] Button-tap callback: record entry immediately (score + source), then edit message
      to "Recorded {emoji} {score}. Want to add why?" with a **Skip** button +
      **ForceReply** prompt for the reason
- [ ] ForceReply reply handler: save replied text as the entry's `reason`; confirm
      (LLM parsing wired in Phase 5)
- [ ] Skip handler: complete check-in, no reason
- [ ] `JobQueue.run_daily` jobs at 09:00 `morning`, 13:00 `lunch`, 21:00 `night`
      (tz-aware) sending the prompt to the owner
- **Milestone:** scheduled (or manually triggered) prompt → tap → optional reason →
      stored in DB.

## Phase 4 — Ad-hoc check-in (`handlers.py`)
- [ ] `/checkin`: same button flow, `source = checkin`
- [ ] Inline form parsing: `/checkin +1 great run` → score `+1`, reason `great run`
      in one shot (validate score ∈ −2..+2; reject malformed input with usage hint)
- **Milestone:** both `/checkin` modes store correct entries.

## Phase 5 — LLM abstraction & reason parsing (`llm/base.py`, `llm/ollama_provider.py`)
- [ ] `LLMProvider` base: `parse_reason(text) -> {themes, tags, note}`, `summarize(entries) -> str`
- [ ] `OllamaProvider`: call Ollama HTTP API (`OLLAMA_HOST`/`OLLAMA_MODEL`) via `httpx`;
      prompt for structured JSON, parse defensively
- [ ] Provider selection in `config.py`/`bot.py` (Ollama for v1)
- [ ] Background reason parsing: after a reason is saved, run `parse_reason` off the
      handler path and `upsert_analysis`. **Mood capture must never fail/block if Ollama
      is down** — log and degrade gracefully
- **Milestone:** saving a reason populates `entry_analysis`; LLM outage doesn't break check-ins.

## Phase 6 — Charts (`charts.py`, `handlers.py`)
- [ ] `charts.py`: matplotlib → PNG (in-memory buffer). Scored line over time +
      rolling average; calendar heatmap for longer ranges
- [ ] `/chart [week|month|year|all]` (default `week`): query range, render, send PNG;
      friendly message when range has no data
- **Milestone:** `/chart` returns a readable PNG for each range.

## Phase 7 — Summaries (`handlers.py`)
- [ ] `/summary [week|month|year|all]`: gather entries + analysis for the range, call
      `summarize`, send the natural-language result; graceful message if LLM unavailable
- **Milestone:** `/summary` returns a coherent period summary referencing reasons/themes.

## Phase 8 — Packaging & docs
- [ ] `Dockerfile` (Python slim, install requirements, run `bot.py`)
- [ ] `docker-compose.yml`: bot service, SQLite volume, `extra_hosts: host-gateway`
      for reaching host Ollama, env from `.env`, `restart: unless-stopped`
- [ ] `README.md`: one-time setup (BotFather, `ollama pull`, compose up, `/start` →
      set `OWNER_CHAT_ID`, restart) + command reference
- [ ] Update `CLAUDE.md` with the real build/run/single-component commands
- **Milestone:** `docker compose up -d` runs the full bot end-to-end on a clean machine.

---

## Open assumptions (flag if any are wrong)
- SQLite file lives on a named Docker volume; local dev uses a path under the repo
  (gitignored).
- Default `/chart` and `/summary` range is `week` when omitted.
- "Rolling average" window: 7 entries (tune later).
- LLM JSON parsing is best-effort; malformed responses are stored as a plain `note`
  with empty themes/tags rather than failing.
- No re-nudge / re-parse-backfill command in v1 (DESIGN out-of-scope), though the
  schema supports backfilling later.

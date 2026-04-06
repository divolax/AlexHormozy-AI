# Phase 7: Telegram Bot

## Goal

Ship a Telegram bot adapter over the existing advisor core without breaking CLI or browser UI.

## Scope

- Add Telegram Bot API integration via long polling.
- Support per-chat mode switching.
- Support plain text ask flow and explicit `/ask`.
- Expose last-answer sources via `/sources`.
- Add one-command local launch script.
- Update docs and planning artifacts.

## Success Criteria

1. Bot starts locally with `.\run_bot.ps1`.
2. `/start`, `/help`, `/mode`, `/ask`, `/sources`, `/reset` work.
3. Plain text messages trigger answers in the current mode.
4. Sources remain timestamped and clickable.
5. Shared advisor core remains the single Q&A implementation.

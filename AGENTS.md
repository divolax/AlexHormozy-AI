# AGENTS

## Project Guidance

Hormozi Advisor is a local-first RAG assistant over Alex Hormozi YouTube transcripts.
Primary goal: answer business questions quickly with timestamped evidence.

## Current Architecture

- `src/advisor_core.py`: reusable Q&A core for retrieval + answer generation.
- `src/ask.py`: CLI wrapper over the shared advisor core.
- `src/ui.py`: local browser chat UI for desktop usage.
- `src/telegram_bot.py`: Telegram bot adapter over the same advisor core.
- `chat.ps1`: terminal mini-chat wrapper.
- `run_ui.ps1`: one-command browser UI launcher.
- `run_bot.ps1`: one-command Telegram bot launcher.
- `src/ingest_videos.py`, `src/ingest_transcripts.py`, `src/build_index.py`: data pipeline.

## Engineering Rules

- Preserve the current low-cost defaults unless explicitly changing budget/performance tradeoffs.
- Keep `quick / standard / deep` behavior aligned across CLI and UI.
- Do not break existing PowerShell workflows.
- All answers must stay source-grounded and cite timestamped clips.
- Do not imply Alex Hormozi identity; keep it "inspired by", not impersonation.
- Never overwrite transcript or catalog JSONL files without an automatic local backup.
- All JSONL pipeline writes must go through `src.common.write_jsonl()` so backups and atomic writes stay enforced.
- Partial reruns with `--limit`, `--resume`, or `--only-failed` must preserve untouched rows in the destination file.

## Backup Protocol

- Automatic backups for JSONL outputs are stored next to the target file under `_backups/<filename>/`.
- Before restoring any backup, also snapshot the current target so rollback stays possible in both directions.
- If a recovery or backfill run looks suspicious, write into a new output path first and only promote after verification.
- For transcript recovery, prefer restoring from local free-only backups before reusing paid transcript artifacts.

## Extension Direction

- Prefer adding new delivery channels as thin adapters over `src/advisor_core.py`.
- Telegram bot should call the same shared advisor module rather than reimplementing prompts or retrieval.
- Keep UI/session concerns outside the advisor core so future chat surfaces can reuse it.

## Local Runbook

1. Activate `.venv`.
2. Ensure `.env` contains `OPENAI_API_KEY`.
3. Ensure `.chroma` already contains the built `hormozi` collection.
4. Launch terminal chat with `.\chat.ps1` or browser UI with `.\run_ui.ps1`.

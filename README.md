# Hormozi Advisor MVP

RAG assistant based on Alex Hormozi public YouTube content.

## Current Status

- local browser UI is implemented
- Telegram bot is implemented on top of the shared advisor core
- bot is deployed on a VPS and runs independently from the local machine
- Telegram UX is Russian-first
- text, voice messages, and audio files are supported
- Postgres-backed session memory and compact per-user profile memory are live

## What This Project Demonstrates

- end-to-end RAG pipeline over public video transcript data
- one shared advisor core reused across CLI, browser UI, and Telegram bot
- Russian-first Telegram product UX with text and voice input
- cheap persistent memory design with Postgres and low token overhead
- Dockerized deployment and VPS operations with backup and restore steps

## What is implemented

- `src/ingest_videos.py`: fetch latest or curated long-form channel videos using YouTube Data API.
- `src/ingest_transcripts.py`: fetch transcripts with a free-first pipeline over public YouTube subtitles, with optional paid audio fallback.
- `src/ingest_transcripts_browser.py`: harvest transcripts through a dedicated local Chrome session with Playwright, optimized for free large backfills.
- `src/build_index.py`: chunk transcripts, embed, and index into local Chroma.
- `src/advisor_core.py`: shared retrieval + answer generation core for all clients.
- `src/ask.py`: CLI wrapper with source citations.
- `src/ui.py`: local browser chat UI.
- `src/telegram_bot.py`: Telegram bot adapter over the shared advisor core.
- `.planning/*`: project 3-level planning artifacts.
- `AGENTS.md`: project guidance for future development.

## Prerequisites

- Python 3.11+
- YouTube Data API key
- Playwright with Chrome installed locally
- Browser-exported YouTube `cookies.txt` for reliable free transcript ingest
- OpenAI API key

## Quick start (PowerShell)

```powershell
cd C:\Users\trung\.config\opencode\hormozi
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chrome
copy .env.example .env
```

Fill `.env` values:

- `YOUTUBE_API_KEY=...`
- `YOUTUBE_COOKIES_FILE=C:\path\to\youtube-cookies.txt`
- `OPENAI_API_KEY=...`

Run pipeline:

```powershell
python -m src.ingest_videos --channel @AlexHormozi --limit 100 --output data/videos.jsonl

# Phase 9 curated corpus expansion
python -m src.ingest_videos --channel @AlexHormozi --curated --limit 750 --catalog-factor 4 --min-duration-minutes 8 --output data/videos.curated.jsonl
python -m src.ingest_transcripts --input data/videos.jsonl --output data/transcripts.jsonl

# recommended free local browser harvester for large backfills
.\run_browser_transcripts.ps1 -Login
.\run_browser_transcripts.ps1 -InputPath data/videos.curated.jsonl -OutputPath data/transcripts.browser.jsonl -Resume

# retry only failed rows with paid audio transcription
python -m src.ingest_transcripts --input data/videos.jsonl --output data/transcripts.jsonl --only-failed --fallback-mode openai-audio

python -m src.build_index --input data/transcripts.jsonl --collection hormozi --persist-dir .chroma --reset
python -m src.ask --question "How to increase cash flow in a service business?" --mode standard --collection hormozi --persist-dir .chroma

# mini-chat
.\chat.ps1

# mini-chat against mixed trial collection
.\chat_mixed.ps1

# one-question side-by-side compare
.\compare_collections.ps1 -Question "How do I increase cash flow in a service business?"

# browser UI
.\run_ui.ps1

# telegram bot
.\run_bot.ps1
```

## Architecture

```text
YouTube videos/transcripts
    -> ingest pipeline
    -> local Chroma index
    -> shared advisor core
       -> CLI
       -> Browser UI
       -> Telegram bot
            -> voice/audio transcription
            -> Postgres-backed chat memory
            -> VPS Docker deployment
```

## Notes

- `YOUTUBE_API_KEY` is only used to discover channel videos. It is not enough to download transcript text from someone else's public channel.
- Transcript ingest now defaults to free providers only: `youtube_transcript_api` first, then `yt-dlp` subtitle download.
- JSONL pipeline outputs now write atomically and create automatic local backups under sibling `_backups/<filename>/` folders before overwrite.
- Reliable free ingest is local-first and browser-assisted: export a Netscape-format `cookies.txt` from the same browser/session where YouTube works for you, then set `YOUTUBE_COOKIES_FILE`.
- For 500-1000 video free backfills, prefer the dedicated browser harvester in `src.ingest_transcripts_browser.py` over the lower-reliability network-only pipeline.
- Paid audio transcription is opt-in. Use `--fallback-mode openai-audio` only for the rows that still fail after the free pass.
- Temporary audio files are deleted after transcription unless `--keep-audio` is passed.
- Curated ingest enriches videos with duration, source type, and topic labels, then filters out likely shorts/clips.
- Index build now targets smaller semantic chunks with richer chunk metadata for retrieval quality upgrades.
- Advisor runtime now asks one targeted clarifying question when the prompt is too underspecified and uses saved business facts to personalize framing.
- `src.ask` supports `--mode quick`, `--mode standard`, and `--mode deep`. `standard` is the best default cost/quality tradeoff.
- `chat.ps1` starts a local terminal chat with mode switching.
- `run_ui.ps1` starts a local browser chat at `http://127.0.0.1:7860`.
- `run_bot.ps1` starts the Telegram bot in long polling mode.
- Answers include citations and timestamped URLs.

## Free Transcript Workflow

1. Open YouTube in your browser and make sure the target videos load normally.
2. If YouTube shows a CAPTCHA or anti-bot check, solve it in that browser first.
3. Export a Netscape-format `cookies.txt` from the same browser session.
4. Set `YOUTUBE_COOKIES_FILE` in `.env` or pass `--cookies-file C:\path\to\youtube-cookies.txt`.
5. Run the free ingest pass:

```powershell
python -m src.ingest_transcripts --input data/videos.jsonl --output data/transcripts.jsonl
```

6. Inspect `provider_attempts`, `initial_error`, and `final_error` in `data/transcripts.jsonl` for anything that still failed.
7. If needed, rerun only the failures with paid audio transcription:

```powershell
python -m src.ingest_transcripts --input data/videos.jsonl --output data/transcripts.jsonl --only-failed --fallback-mode openai-audio
```

The output file keeps compatibility with the previous schema and adds diagnostics for which providers were attempted and why a video failed.

## Browser Transcript Harvester

The browser harvester is the recommended free path for large local backfills because it works through a trusted interactive Chrome session instead of anonymous caption requests.

One-time setup:

1. Install Playwright and Chrome support:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chrome
```

2. Initialize the dedicated browser profile and sign into YouTube:

```powershell
.\run_browser_transcripts.ps1 -Login
```

This opens a separate Chrome profile under `.browser-profiles/youtube-harvester`. Sign in there, confirm YouTube pages load normally, then press Enter in PowerShell to save the profile.

Batch harvest:

```powershell
.\run_browser_transcripts.ps1 -InputPath data/videos.curated.jsonl -OutputPath data/transcripts.browser.jsonl -Resume
```

Direct CLI usage is also supported:

```powershell
python -m src.ingest_transcripts_browser --login
python -m src.ingest_transcripts_browser --input data/videos.curated.jsonl --output data/transcripts.browser.jsonl --resume
```

Behavior:

- sequential single-tab harvesting through one visible Chrome session
- restartable batches with `--batch-size`
- light cooldowns with `--cooldown-every`
- `--resume` skips completed rows
- `--only-failed` retries just the leftovers
- skips short-form videos in v1

Output rows stay KB-ready and include:

- `provider: "youtube_browser"`
- `transcript_source: "youtubei_get_transcript"` or `"dom_panel"`
- `segments`
- `text`
- `error`
- `attempt_count`
- `browser_profile`

## Backup And Restore

Transcript and catalog JSONL files now get automatic versioned backups before overwrite.

Examples:

```powershell
# list backups for a JSONL file
.\restore_jsonl_backup.ps1 -TargetPath data/transcripts.free1000.jsonl -List

# restore the latest backup
.\restore_jsonl_backup.ps1 -TargetPath data/transcripts.free1000.jsonl

# restore a specific backup file
.\restore_jsonl_backup.ps1 -TargetPath data/transcripts.free1000.jsonl -BackupPath data\_backups\transcripts.free1000.jsonl\YYYYMMDD-HHMMSS-ffffffZ-transcripts.free1000.jsonl
```

Operational rule:

- for risky reruns, write to a new output file first
- verify counts and statuses
- then promote it to the main file only after inspection

## Mixed Corpus Trial

Paid and free transcript corpora stay separate. Build the mixed experiment as new files and a new collection only.

Recommended flow:

```powershell
# 1. snapshot paid/free files, baseline chunks, and the current bot collection
.\snapshot_merge_trial.ps1

# 2. create a merged corpus without mutating the originals
.\merge_transcript_corpora.ps1 `
  --paid-input data/transcripts.jsonl `
  --free-input data/transcripts.free1000.jsonl `
  --output data/transcripts.merged.jsonl

# 3. build an isolated mixed collection
python -m src.build_index `
  --input data/transcripts.merged.jsonl `
  --chunks-output data/chunks.merged.jsonl `
  --collection hormozi_mixed_trial `
  --persist-dir .chroma `
  --reset

# 4. run side-by-side evaluation on a fixed question set
.\evaluate_collections.ps1 `
  --benchmark benchmarks/hormozi_manual_eval.jsonl `
  --baseline-collection hormozi `
  --baseline-chunks data/chunks.jsonl `
  --mixed-collection hormozi_mixed_trial `
  --mixed-chunks data/chunks.merged.jsonl `
  --output data/evals/hormozi_mixed_trial.report.json

# 5. if needed, restore the baseline state from a snapshot manifest
.\rollback_merge_trial.ps1 --manifest data/snapshots/merge-trial-YYYYMMDD-HHMMSSZ/manifest.json
```

Notes:

- `data/transcripts.jsonl` and `data/transcripts.free1000.jsonl` are never overwritten by the merge step.
- overlap policy is `free-first, paid-fallback`.
- promotion should happen only after manual review shows at least `+10 p.p.` acceptable-answer lift without citation regression.

## Browser UI

Install dependencies if you have not refreshed the environment since UI was added:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Launch:

```powershell
.\run_ui.ps1
```

Then open `http://127.0.0.1:7860` if the browser does not open automatically.

UI features:

- question input
- dialog history
- mode switcher: `quick / standard / deep`
- source list with timestamps
- local desktop-first workflow

## Telegram Bot

Required in `.env`:

```powershell
TELEGRAM_BOT_TOKEN=...
```

Launch:

```powershell
.\run_bot.ps1
```

Bot behavior:

- plain text messages work as questions
- voice messages and audio files are transcribed, then answered in text
- `/mode` shows current mode
- `/mode quick|standard|deep` switches mode per chat
- `/ask <question>` asks explicitly
- `/memory` shows saved profile facts for the current chat
- `/forget` clears saved profile facts
- `/forget <key>` removes one saved fact such as `goal` or `niche`
- `/sources` shows sources from the last answer
- `/reset` clears the current chat session but keeps saved profile facts

By default local runs keep Telegram session state in memory. If Postgres env vars are present, the bot switches to persistent Postgres-backed chat memory, including compact per-user profile facts.

Optional env for Telegram audio:

```text
TELEGRAM_AUDIO_TRANSCRIPTION_MODEL=gpt-4o-mini-transcribe
TELEGRAM_MEMORY_HISTORY_LIMIT=6
TELEGRAM_MEMORY_HISTORY_CHARS=1200
TELEGRAM_MEMORY_FACT_LIMIT=8
TELEGRAM_MEMORY_FACT_CHARS=700
```

## VPS Deployment

The recommended cheap server shape is one Ubuntu 24.04 VPS with:

- 2 vCPU
- 4 GB RAM
- 40+ GB SSD
- Docker Engine + Compose plugin

For the Telegram bot, a public IP is not required for runtime if the server has outbound internet and you can access it through the provider console. The bot uses long polling, not webhooks.

### Persistent Telegram Memory

Telegram chat state now supports a Postgres backend:

- if Postgres env vars are present, the bot stores mode, last question, last sources, and rolling chat history in Postgres
- the bot also stores compact per-chat profile facts such as goals, niche, offer, and constraints
- if Postgres is not configured, the bot falls back to in-memory sessions for local usage

Env vars:

```text
DATABASE_URL=postgresql://hormozi:change-me@postgres:5432/hormozi
POSTGRES_HOST=postgres
POSTGRES_PORT=5432
POSTGRES_DB=hormozi
POSTGRES_USER=hormozi
POSTGRES_PASSWORD=change-me
TELEGRAM_HISTORY_LIMIT=100
TELEGRAM_MEMORY_HISTORY_LIMIT=6
TELEGRAM_MEMORY_HISTORY_CHARS=1200
TELEGRAM_MEMORY_FACT_LIMIT=8
TELEGRAM_MEMORY_FACT_CHARS=700
```

`DATABASE_URL` is optional. If it is empty, the bot builds the connection string from the `POSTGRES_*` variables.

### Docker Compose

The repo includes:

- `Dockerfile`
- `compose.yaml`
- `ops/RUNBOOK.md`

Deploy on the VPS:

```bash
cd /srv/hormozi-advisor
chmod +x ops/*.sh
docker compose up -d --build
docker compose ps
docker compose logs -f bot
```

Backup helpers:

- `ops/backup-postgres.sh`
- `ops/backup-chroma.sh`
- `ops/restore-postgres.sh`

## Reproducibility Notes

This repository is designed to be repeatable, but not zero-config:

- you need your own OpenAI API key
- you need your own Telegram bot token
- you need your own YouTube API key for catalog discovery in the ingest pipeline
- you need your own browser-exported `cookies.txt` for reliable free transcript ingest
- you need to build or copy a Chroma index before the advisor can answer questions

The intended flow is:

1. clone the repo
2. copy `.env.example` to `.env`
3. add your keys
4. build the index or restore an existing one
5. run locally or deploy with Docker Compose

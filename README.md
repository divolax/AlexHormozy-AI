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

- `src/ingest_videos.py`: fetch latest channel videos using YouTube Data API.
- `src/ingest_transcripts.py`: fetch transcripts with retries and fallback to audio transcription when YouTube blocks subtitles.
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
- OpenAI API key

## Quick start (PowerShell)

```powershell
cd C:\Users\trung\.config\opencode\hormozi
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Fill `.env` values:

- `YOUTUBE_API_KEY=...`
- `OPENAI_API_KEY=...`

Run pipeline:

```powershell
python -m src.ingest_videos --channel @AlexHormozi --limit 100 --output data/videos.jsonl
python -m src.ingest_transcripts --input data/videos.jsonl --output data/transcripts.jsonl
python -m src.build_index --input data/transcripts.jsonl --collection hormozi --persist-dir .chroma --reset
python -m src.ask --question "How to increase cash flow in a service business?" --mode standard --collection hormozi --persist-dir .chroma

# mini-chat
.\chat.ps1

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

- MVP tries free YouTube subtitles first. If YouTube blocks them, it falls back to `yt-dlp` + OpenAI `whisper-1`.
- Temporary audio files are deleted after transcription unless `--keep-audio` is passed.
- `src.ask` supports `--mode quick`, `--mode standard`, and `--mode deep`. `standard` is the best default cost/quality tradeoff.
- `chat.ps1` starts a local terminal chat with mode switching.
- `run_ui.ps1` starts a local browser chat at `http://127.0.0.1:7860`.
- `run_bot.ps1` starts the Telegram bot in long polling mode.
- Answers include citations and timestamped URLs.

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
- you may need your own YouTube API key for the ingest pipeline
- you need to build or copy a Chroma index before the advisor can answer questions

The intended flow is:

1. clone the repo
2. copy `.env.example` to `.env`
3. add your keys
4. build the index or restore an existing one
5. run locally or deploy with Docker Compose

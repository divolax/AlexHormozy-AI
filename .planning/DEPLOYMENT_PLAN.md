# Deployment Plan: Hormozi Advisor VPS MVP

## Target Outcome

Run the Telegram bot continuously on one cheap Linux VPS with:

- Dockerized app runtime
- Postgres-backed Telegram memory
- persistent Chroma index storage
- simple backups
- layout reusable for future small services

## Current Live State

As of 2026-04-07, this plan is implemented.

- VPS: `204.168.220.178`
- runtime: Docker Compose
- services: `app-hormozi-bot`, `db-hormozi-postgres`
- bot mode: Telegram long polling
- language UX: Russian-first
- input modes: text, voice messages, audio files
- memory: Postgres-backed session memory plus compact per-user profile facts
- verification rule learned during deploy: always confirm code inside the running container, not just on the host

## Recommended Hosting Envelope

- VPS: 2 vCPU / 4 GB RAM / 60+ GB SSD
- OS: Ubuntu 24.04 LTS
- Runtime: Docker Engine + Docker Compose plugin
- Deploy mode: long polling Telegram bot, no webhook required

This is the cheapest operationally sane baseline. Going lower than 4 GB is possible, but it reduces headroom once Postgres, Chroma, and multiple demo containers share the machine.

## Server Blueprint

```text
/srv/hormozi-advisor
  compose.yaml
  .env
  /ops
    backup-postgres.sh
    backup-chroma.sh
    restore-postgres.sh
  /data
    /chroma
    /postgres
```

Compose project: `hormozi`

Containers:

- `app-hormozi-bot`
- `db-hormozi-postgres`

Networks:

- one internal app network

Volumes / mounts:

- bind mount `/srv/hormozi-advisor/data/chroma` -> app container path for Chroma
- bind mount `/srv/hormozi-advisor/data/postgres` or named volume for Postgres

## Persistence Contract

### What must persist

- Telegram chat mode
- last question
- last answer sources
- optional rolling history window for future continuity
- Chroma vector store

### What should not persist yet

- full prompt payloads
- full retrieved context blocks
- expensive analytics tables

## App Refactor Plan

### New modules

`src/db.py`
- builds Postgres connection from env
- exposes lightweight connection/context helpers

`src/telegram_memory.py`
- repository for chat state
- methods like `get_session(chat_id)`, `set_mode(...)`, `save_exchange(...)`, `reset_session(...)`

### Telegram adapter changes

`src/telegram_bot.py`
- replace global `SESSIONS` dict with repository-backed reads/writes
- keep router, mode behavior, and `/sources` behavior stable
- keep `advisor_core` unchanged except where new metadata access is genuinely needed

### Config additions

`.env.example`
- `POSTGRES_HOST`
- `POSTGRES_PORT`
- `POSTGRES_DB`
- `POSTGRES_USER`
- `POSTGRES_PASSWORD`

Optional later:

- `DATABASE_URL`

## Infra Files To Add

`Dockerfile`
- python slim base image
- install dependencies from `requirements.txt`
- copy `src/`, scripts, and runtime files
- default command should be overridable

`.dockerignore`
- exclude `.venv/`, `.git/`, `.planning/`, `tmp/`, `__pycache__/`, local backup files

`compose.yaml`
- service `postgres`
- service `bot`
- restart policy `unless-stopped`
- healthcheck for Postgres
- env file loading
- persistent mounts

`ops/backup-postgres.sh`
- `pg_dump -Fc`

`ops/backup-chroma.sh`
- tar/gzip Chroma directory

`ops/restore-postgres.sh`
- restore from dump

## Backup Policy

Daily:

- Postgres custom-format dump

Weekly:

- compressed Chroma snapshot

Retention:

- 7 daily Postgres dumps
- 4 weekly Chroma archives

Storage:

- local backup directory first
- optional offsite sync later

## Runbook Checklist

### Fresh deploy

1. Provision Ubuntu VPS.
2. Install Docker Engine and Compose plugin.
3. Create `/srv/hormozi-advisor`.
4. Copy repo and `.env`.
5. Copy existing `.chroma` data into `/srv/hormozi-advisor/data/chroma`.
6. Run `docker compose up -d`.
7. Validate bot logs and Telegram responses.

### Update deploy

1. Pull latest git commit.
2. Rebuild image.
3. Run `docker compose up -d --build`.
4. Check bot logs and health.
5. Confirm the changed code exists inside `/app/...` in the running container.

### Restore

1. Restore Postgres dump.
2. Restore Chroma snapshot if needed.
3. Restart compose stack.
4. Validate `/mode`, `/sources`, and a real RAG query.

## Implementation Sequence

1. Add Postgres env/config.
2. Add schema/init path.
3. Add `telegram_memory` repository.
4. Swap Telegram bot session backend to Postgres.
5. Add container files.
6. Add backup scripts.
7. Update README with VPS deployment section.

## Deferred Until Needed

- Traefik / Caddy reverse proxy
- HTTPS ingress
- webhooks
- Redis
- multi-node orchestration
- managed database

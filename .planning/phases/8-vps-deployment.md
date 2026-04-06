# Phase 8: VPS Deployment & Persistent Memory

## Goal

Ship a cheap 24/7 VPS deployment for the Telegram bot with durable user memory, simple operations, and a layout that can later host several small MVP services on one server.

## Outcome

Completed on 2026-04-07.

Delivered:

- live deploy on VPS `204.168.220.178`
- Docker Compose stack with `bot` and `postgres`
- persistent Chroma and Postgres storage on disk
- Russian-first Telegram UX
- voice and audio transcription routed into the shared advisor core
- Postgres-backed Telegram session memory
- compact per-user profile memory with cheap heuristic fact extraction
- backup scripts and VPS runbook

Live verification completed:

- bot answered in Telegram after deploy
- mode switching worked
- `/sources` worked
- voice transcription worked
- persistent memory worked
- container contents were verified from inside Docker after rebuild

## Scope

- Choose a low-cost VPS strategy for always-on polling bots and demo apps.
- Design a reusable server layout for multiple containerized services.
- Replace Telegram in-memory sessions with Postgres-backed persistence.
- Prepare deployment artifacts: `Dockerfile`, `docker-compose.yml`, env handling, volumes, backups, and runbook.
- Keep current local Windows/PowerShell workflows working unchanged.

## Success Criteria

1. Telegram bot can run on a VPS continuously and restart automatically.
2. Per-user Telegram mode and recent context survive process restarts.
3. Chroma index and Postgres data persist on disk through container recreation.
4. Backups are simple, cheap, and restorable by runbook.
5. Deployment layout can host more than one bot/app later without redesign.

## Recommended VPS Strategy

- Provider class: low-end Linux VPS with predictable monthly pricing, 2 vCPU, 4 GB RAM, 60-80 GB SSD.
- OS: Ubuntu 24.04 LTS.
- Runtime: Docker Engine + Compose plugin, no Kubernetes.
- Network model: one reverse proxy entrypoint later, but Telegram bot can run without public HTTP for now because long polling is enough.
- Storage model: named Docker volumes for Postgres, bind mount or named volume for `.chroma`, rest backed by git checkout + `.env`.

Why this is the right cheap default:

- Long polling bot does not need managed orchestration.
- One small VPS can host Postgres, bot container, and 1-3 small demo containers if memory is controlled.
- 4 GB RAM leaves headroom for Python app, embeddings/chat calls, Postgres, and future reverse proxy.
- Compose is easier to operate than systemd-managed bare Python once multiple services appear.

## Universal Server Layout

Suggested filesystem layout on VPS:

```text
/srv
  /traefik                # optional later
  /shared
    /backups
    /logs
  /hormozi-advisor
    /.env
    /compose.yaml
    /ops
    /data
      /chroma
      /postgres
```

Container naming pattern:

- `edge-*` for shared infrastructure later (`edge-traefik`, `edge-watchtower` if ever needed)
- `app-*` for user-facing apps (`app-hormozi-bot`)
- `db-*` for stateful databases (`db-hormozi-postgres`)

Principles:

- One compose project per app stack.
- Shared reverse proxy can be added later without moving app data.
- Keep every MVP isolated by directory and compose project name.
- Default to internal Docker network; only expose ports that are actually needed.

## Persistence Design

Use Postgres only for Telegram session and memory state. Keep Chroma as the knowledge index store on disk.

### Why Postgres for memory

- Cheap and reliable for small conversational state.
- Easier backups than ad hoc JSON/session files.
- Flexible enough for future analytics, feedback, and admin tables.
- Avoids coupling user state to Python process memory.

### Recommended memory model for MVP

Persist only what is operationally useful:

- current mode per Telegram chat
- last user question
- last assistant answer summary or excerpt
- last answer sources as JSON
- recent message history window for future continuity
- timestamps for auditing and cleanup

Do not store full retrieved transcript chunks redundantly.

### Proposed schema

`telegram_chats`
- `chat_id bigint primary key`
- `user_id bigint null`
- `username text null`
- `first_name text null`
- `last_name text null`
- `current_mode text not null default 'standard'`
- `created_at timestamptz not null default now()`
- `updated_at timestamptz not null default now()`
- check `current_mode in ('quick','standard','deep')`

`telegram_messages`
- `id bigserial primary key`
- `chat_id bigint not null references telegram_chats(chat_id) on delete cascade`
- `role text not null`
- `message_text text not null`
- `sources_json jsonb null`
- `created_at timestamptz not null default now()`
- check `role in ('user','assistant','system')`

`telegram_chat_state`
- `chat_id bigint primary key references telegram_chats(chat_id) on delete cascade`
- `last_question text not null default ''`
- `last_answer_text text not null default ''`
- `last_sources_json jsonb not null default '[]'::jsonb`
- `context_summary text not null default ''`
- `updated_at timestamptz not null default now()`

Retention policy for cheap hosting:

- keep `telegram_chat_state` indefinitely
- keep `telegram_messages` rolling for last 100-200 messages per chat or 30-90 days
- prune old raw history with a scheduled job later

## Deployment Plan

### 1. Containerize the app

- Add `Dockerfile` for Python runtime and app startup.
- Add `.dockerignore` to avoid copying `.venv`, `tmp`, and local caches.
- Keep entrypoint configurable so the same image can run bot or UI later.

### 2. Add compose stack

Services:

- `bot`: runs `python -m src.telegram_bot`
- `postgres`: stores Telegram user/session memory

Volumes:

- `postgres_data`
- `chroma_data`

Environment:

- load from `.env`
- add Postgres DSN variables
- mount `.chroma` or `data/chroma` persistently

### 3. Add storage abstraction in app

- Introduce a small persistence module for Telegram session state.
- Keep adapter boundary in `src/telegram_bot.py`.
- Do not move RAG logic into the persistence layer.
- Preserve current chat behavior while swapping session backend from dict to Postgres.

### 4. Backups

MVP backup policy:

- nightly `pg_dump -Fc`
- weekly tarball of Chroma persist directory
- store under `/srv/shared/backups/hormozi-advisor`
- optional off-server sync later with `rclone` or provider snapshots

### 5. Runbook

Runbook must cover:

- fresh server bootstrap
- `.env` setup
- initial copy of `.chroma`
- compose up/down/restart
- logs
- backup and restore
- app update from git
- rollback to previous image or commit

## Implementation Order

1. Add Postgres settings and persistence module.
2. Migrate Telegram session state from in-memory dict to repository-backed storage.
3. Add Dockerfile and compose stack.
4. Add backup scripts and restore instructions.
5. Update README and PowerShell/VPS runbook.

## Risks To Control

- Chroma local persistence can grow; monitor disk and keep transcript corpus bounded.
- Postgres should not become a dump for full transcript context; store only user/session state.
- UI container should stay optional so the bot remains the default always-on workload.
- Avoid webhook complexity until there is a real need for HTTPS ingress.

## Notes For Next Phase

- The deployed VPS baseline is now stable enough to start the next feature phase directly.
- Future deploys should always verify:
  1. updated file on host
  2. rebuilt container/image
  3. updated file inside container
  4. live runtime behavior in Telegram or logs

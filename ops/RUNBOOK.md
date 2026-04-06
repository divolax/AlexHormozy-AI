# VPS Runbook

## Scope

Deploy the Telegram bot on a Linux VPS without requiring a public browser endpoint or Telegram webhook.

## Server Prerequisites

- Ubuntu 24.04 LTS
- Docker Engine
- Docker Compose plugin
- outbound internet access
- no public IP required for bot runtime if provider console access exists

## Directory Layout

```text
/srv/hormozi-advisor
  compose.yaml
  .env
  /data
    /chroma
    /postgres
  /ops
```

## Bootstrap

```bash
apt update && apt upgrade -y
apt install -y ca-certificates curl git
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | tee /etc/apt/sources.list.d/docker.list > /dev/null
apt update
apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
mkdir -p /srv/hormozi-advisor/data/chroma /srv/hormozi-advisor/data/postgres
```

## Deploy

1. Copy the repo into `/srv/hormozi-advisor`.
2. Make the helper scripts executable.
3. Copy the existing local `.chroma` contents into `/srv/hormozi-advisor/data/chroma`.
4. Create `.env` with OpenAI, Telegram, and Postgres settings.
5. Start the stack:

```bash
cd /srv/hormozi-advisor
chmod +x ops/*.sh
docker compose up -d --build
docker compose ps
```

## Required Env

```text
OPENAI_API_KEY=...
TELEGRAM_BOT_TOKEN=...
DATABASE_URL=
POSTGRES_DB=hormozi
POSTGRES_USER=hormozi
POSTGRES_PASSWORD=change-me
TELEGRAM_HISTORY_LIMIT=100
TELEGRAM_MEMORY_HISTORY_LIMIT=6
TELEGRAM_MEMORY_HISTORY_CHARS=1200
TELEGRAM_MEMORY_FACT_LIMIT=8
TELEGRAM_MEMORY_FACT_CHARS=700
```

If `DATABASE_URL` is empty, set these too:

```text
POSTGRES_HOST=postgres
POSTGRES_PORT=5432
```

## Operations

Logs:

```bash
cd /srv/hormozi-advisor
docker compose logs -f bot
docker compose logs -f postgres
```

First validation:

```bash
cd /srv/hormozi-advisor
docker compose exec postgres pg_isready -U "${POSTGRES_USER:-hormozi}" -d "${POSTGRES_DB:-hormozi}"
docker compose logs --tail=100 bot
```

Container validation after code changes:

```bash
cd /srv/hormozi-advisor
docker compose exec -T bot sed -n '1,80p' /app/src/telegram_bot.py
docker compose exec -T bot sed -n '1,80p' /app/src/telegram_facts.py
docker compose exec -T bot python -c "import src.telegram_bot, src.telegram_facts; print('imports-ok')"
```

Then send three Telegram checks:

1. `/start`
2. `/mode deep`
3. one real business question, then `/sources`
4. `/memory`

Restart:

```bash
cd /srv/hormozi-advisor
docker compose restart bot
```

Update:

```bash
cd /srv/hormozi-advisor
git pull
docker compose up -d --build
```

If the container still behaves like old code after a deploy, rebuild the bot image without cache and re-check the files inside the container:

```bash
cd /srv/hormozi-advisor
docker compose build --no-cache bot
docker compose up -d bot
docker compose exec -T bot sed -n '1,80p' /app/src/telegram_bot.py
```

Rollback:

```bash
cd /srv/hormozi-advisor
git log --oneline -n 5
git checkout <previous-good-commit>
docker compose up -d --build
```

## Backup

```bash
cd /srv/hormozi-advisor
POSTGRES_USER=hormozi POSTGRES_DB=hormozi ./ops/backup-postgres.sh
./ops/backup-chroma.sh
```

## Restore

```bash
cd /srv/hormozi-advisor
POSTGRES_USER=hormozi POSTGRES_DB=hormozi ./ops/restore-postgres.sh ./ops/backups/postgres/postgres-YYYYMMDD-HHMMSS.dump
```

If Chroma also needs restore:

```bash
cd /srv/hormozi-advisor
docker compose stop bot
rm -rf data/chroma
mkdir -p data/chroma
tar -xzf ./ops/backups/chroma/chroma-YYYYMMDD-HHMMSS.tar.gz -C data
docker compose up -d bot
```

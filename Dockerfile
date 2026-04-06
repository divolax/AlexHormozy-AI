FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential curl ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY README.md .
COPY run_bot.ps1 .
COPY run_ui.ps1 .

CMD ["python", "-m", "src.telegram_bot", "--collection", "hormozi", "--persist-dir", ".chroma"]

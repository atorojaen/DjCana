FROM python:3.12-slim

# FFmpeg para el audio; libopus lo usa discord.py
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libopus0 \
    && rm -rf /var/lib/apt/lists/*

# yt-dlp necesita un intérprete de JavaScript para YouTube
COPY --from=denoland/deno:bin /deno /usr/local/bin/deno

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY djcana ./djcana

# Aquí se guardan los audios que añadáis
RUN useradd --create-home bot && mkdir data && chown bot data
USER bot

ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "djcana"]

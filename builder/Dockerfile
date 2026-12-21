# Soundboard builder: Flask app + ffmpeg. Pinned base image.
# Deno: JavaScript runtime yt-dlp needs for YouTube. Pinned.
FROM denoland/deno:bin-2.9.9 AS deno
FROM python:3.13.18-slim
COPY --from=deno /deno /usr/local/bin/deno
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ /app/
RUN useradd -u 1000 -M -s /usr/sbin/nologin builder
ENV DATA_DIR=/data BOARD_DIR=/board PORT=8810 PYTHONUNBUFFERED=1 XDG_CACHE_HOME=/data/cache
EXPOSE 8810
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8810/healthz')"
CMD ["python", "server.py"]

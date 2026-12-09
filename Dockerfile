# TRIKAL AI container image (used by Railway; works with any Docker host).
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    APP_ENV=production TRIKAL_DB=/data/trikal.sqlite3 PORT=8000

# Tesseract with Hindi, Sanskrit and English for scanned books; ffmpeg for audio/video sources.
# build-essential is only needed while pip compiles pyswisseph, then removed.
RUN apt-get update && apt-get install -y --no-install-recommends \
      tesseract-ocr tesseract-ocr-hin tesseract-ocr-san tesseract-ocr-eng ffmpeg build-essential \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.lock.txt .
RUN pip install --no-cache-dir -r requirements.lock.txt \
 && apt-get purge -y build-essential && apt-get autoremove -y

COPY apps apps
COPY astrology_engine astrology_engine
COPY astronomy_engine astronomy_engine
COPY core core
COPY migrations migrations
COPY services services
COPY scripts scripts
COPY LICENSE* NOTICE* ./

# Railway mounts its volume at /data owned by root, so the app runs as the container's root user.
# The container has no other services; the app itself never runs shell commands from user input.
RUN mkdir -p /data
EXPOSE 8000

# APP_ENV=production refuses to start without TRIKAL_API_TOKEN. --proxy-headers so that rate limits
# and the token-guess limiter see the visitor's address behind Railway's proxy.
CMD ["sh", "-c", "exec python -m uvicorn apps.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*' --no-access-log"]

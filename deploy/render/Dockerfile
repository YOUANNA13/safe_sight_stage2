FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY api/requirements-online.txt api/requirements-online.txt
RUN pip install --no-cache-dir -r api/requirements-online.txt

COPY api api
COPY Frontend Frontend
COPY powerbi/AI_SafeSight_CHV.pdf powerbi/AI_SafeSight_CHV.pdf
# The Flutter app for browsers, already built (see mobile/README.md). The server shows it at /app/.
COPY deploy/web_app mobile/build/web
RUN rm -f api/seed_users.example.json api/seed_users.json api/*.db

# TZ: report and dashboard times are the server's local time: Egypt, not UTC. Override it on Render for another country.
# v2: the first version of the site keeps its database in /app/data itself. This version must never open that file:
# it would convert it, and the first version could not safely go back to it.
ENV PYTHONUNBUFFERED=1 \
    TZ=Africa/Cairo \
    SAFESIGHT_DB=/app/data/v2/safesight.db \
    SAFESIGHT_SNAPSHOTS=/app/data/v2/snapshots \
    SAFESIGHT_FONT_DIR=/usr/share/fonts/truetype/dejavu \
    SAFESIGHT_FONT=DejaVuSans.ttf \
    SAFESIGHT_FONT_BOLD=DejaVuSans-Bold.ttf \
    SAFESIGHT_SERVE_FRONTEND=1 \
    SAFESIGHT_DETECT=0 \
    SAFESIGHT_TRANSLATE=0

CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-10000}"]

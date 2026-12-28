# Cloud Run image for the CM3 dashboard.
#
# Mirrors the pattern campaign-dashboard already uses in this project:
# asia-south1, Cloud SQL reached through the connector rather than a
# public IP, and DATABASE_URL supplied from Secret Manager rather than
# baked in here. Nothing secret belongs in this file.
FROM python:3.11-slim

# psycopg2-binary ships its own libpq, so no build toolchain is needed.
# curl is kept only for the container healthcheck.
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl \
 && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Requirements first so an unchanged dependency set reuses the layer.
# pandas and numpy are the slow part of the build and rarely move.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Cloud Run supplies PORT; 8080 is its default and the local fallback.
ENV PORT=8080
EXPOSE 8080

# --timeout 300 so a slow upstream cannot kill a legitimate request. The
# hourly CPT section fetches nine Meta accounts per date, and even
# fetched in parallel three dates runs past the old 120s ceiling. 300 is
# Cloud Run's own default request timeout, so the platform is now the
# thing that gives up first rather than gunicorn killing a worker that
# was still doing useful work.
#
# ONE worker, not two, and that is the important line here. Each worker
# carries its own in-memory cache, so two workers meant two copies of
# every Meta and Shopify fetch -- double the memory and double the load
# on the Meta API for the same figures. With five to ten people reading
# at once that is what ran the container out of its memory limit.
#
# One worker with many threads is the right shape for this app anyway:
# the work is waiting on Meta and Shopify, not computing, so threads are
# not fighting over the GIL, and a single process means a single cache
# that the background warmer can keep current for everybody.
#
# --preload still imports the app once before forking, which is most of
# the cold start on Cloud Run. Note the warmer thread is started from the
# first request, not at import, precisely because preload forks after
# import and a thread started there would stay in the master.
CMD exec gunicorn app:app \
      --bind 0.0.0.0:$PORT \
      --workers 1 \
      --threads 16 \
      --timeout 300 \
      --preload \
      --access-logfile - \
      --error-logfile -

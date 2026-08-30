FROM python:3.12-slim

# curl is only used by the HEALTHCHECK below
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY seed.py .
COPY data ./data
COPY start.sh .

ENV PYTHONUNBUFFERED=1

RUN chmod +x start.sh \
    && useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /data/media \
    && chown -R appuser:appuser /app /data
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Seed the DB once (idempotent) then serve. Uses Render's $PORT if provided.
CMD ["bash", "start.sh"]

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    ANTIVOL_DATA_DIR=/data \
    TRUST_PROXY=1 \
    PROTECT_UPLOADS=1 \
    STRICT_FRAME_HEADERS=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py report_pdf.py turso_db.py dashboard.html app.html nuit.html urgence.html verifier.html manifest.json sw.js icon-192.png icon-512.png gunicorn.conf.py ./
COPY scripts/ ./scripts/

RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /data/uploads \
    && chown -R appuser:appuser /app /data

USER appuser

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)" || exit 1

CMD ["gunicorn", "-c", "gunicorn.conf.py", "app:app"]

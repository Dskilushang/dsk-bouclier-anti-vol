import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"

# SQLite + limitation de debit en memoire fonctionnent au mieux avec 1 worker
# multi-thread (gthread). Augmentez WEB_CONCURRENCY uniquement apres migration
# vers PostgreSQL / Supabase.
workers = int(os.environ.get("WEB_CONCURRENCY", "1"))
worker_class = "gthread"
threads = int(os.environ.get("GUNICORN_THREADS", "8"))

timeout = int(os.environ.get("GUNICORN_TIMEOUT", "60"))
keepalive = 5
max_requests = 1000
max_requests_jitter = 100

accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info")
capture_output = True

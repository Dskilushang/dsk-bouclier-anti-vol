import base64
import datetime
import hashlib
import hmac
import io
import ipaddress
import json
import math
import os
import re
import secrets
import smtplib
import socket
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import defaultdict, deque
from email.message import EmailMessage
from functools import wraps

from flask import Flask, Response, abort, jsonify, request, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

from report_pdf import build_device_pdf, safe_pdf_filename

APP_VERSION = "1.1.0"
STARTED_AT = time.time()

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.abspath(os.environ.get("ANTIVOL_DATA_DIR", BASE))
UPLOADS = os.path.join(DATA_DIR, "uploads")
DB_PATH = os.path.join(DATA_DIR, "antivol.db")
os.makedirs(UPLOADS, exist_ok=True)


def _env_bool(name, default=False):
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


TRUST_PROXY = _env_bool("TRUST_PROXY", True)
PROTECT_UPLOADS = _env_bool("PROTECT_UPLOADS", False)
STRICT_FRAME_HEADERS = _env_bool("STRICT_FRAME_HEADERS", False)
ALLOW_LOCAL_WEBHOOK = _env_bool("ALLOW_LOCAL_WEBHOOK", False)
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
CORS_ORIGINS_RAW = os.environ.get("CORS_ORIGINS", "").strip()
CORS_ORIGINS = [o.strip() for o in CORS_ORIGINS_RAW.split(",") if o.strip()]
MAX_UPLOAD_MB = max(1, int(os.environ.get("MAX_UPLOAD_MB", "5")))
MAX_PHOTO_BYTES = min(MAX_UPLOAD_MB, 5) * 1024 * 1024
PHOTO_RETENTION_DAYS = max(0, int(os.environ.get("PHOTO_RETENTION_DAYS", "30")))
SIGNED_URL_TTL = max(300, int(os.environ.get("SIGNED_URL_TTL", "604800")))  # 7 days

SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASS = os.environ.get("SMTP_PASS", "").strip()
SMTP_TO = os.environ.get("SMTP_TO", "").strip()
SMTP_FROM = os.environ.get("SMTP_FROM", "").strip() or SMTP_USER
SMTP_USE_SSL = _env_bool("SMTP_USE_SSL", SMTP_PORT == 465)

UPLOAD_NAME_RE = re.compile(r"^[0-9a-f]{32}\.jpg$")
BLOCKED_META_HOSTS = {
    "169.254.169.254",
    "metadata.google.internal",
    "metadata.goog",
    "100.100.100.200",
}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
if TRUST_PROXY:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

_lock = threading.Lock()
_rate_lock = threading.Lock()
_rate_buckets = defaultdict(deque)
_last_cleanup = 0.0

db = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=10)
db.row_factory = sqlite3.Row
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA busy_timeout=5000")
db.execute("PRAGMA foreign_keys=ON")

db.executescript("""
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS devices (
  device_id TEXT PRIMARY KEY, name TEXT, token TEXT,
  created_at REAL, last_seen REAL
);
CREATE TABLE IF NOT EXISTS locations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id TEXT, lat REAL, lng REAL, acc REAL, battery REAL, ts REAL
);
CREATE TABLE IF NOT EXISTS photos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id TEXT, file TEXT, lat REAL, lng REAL, ts REAL, auto INTEGER
);
CREATE TABLE IF NOT EXISTS commands (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id TEXT, command TEXT, created_at REAL, done INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS webhook_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  channel TEXT, event TEXT, device_id TEXT,
  status_code INTEGER, ok INTEGER, error TEXT, latency_ms INTEGER, ts REAL
);
""")


def query(sql, args=(), one=False):
    with _lock:
        rows = [dict(r) for r in db.execute(sql, args).fetchall()]
    if one:
        return rows[0] if rows else None
    return rows


def execute(sql, args=()):
    with _lock:
        db.execute(sql, args)
        db.commit()


def get_setting(k, default=None):
    r = query("SELECT value FROM settings WHERE key=?", (k,), one=True)
    return r["value"] if r else default


def set_setting(k, v):
    execute(
        "INSERT INTO settings(key,value) VALUES(?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (k, v),
    )


def _get_signing_secret():
    env_key = os.environ.get("SECRET_KEY", "").strip()
    if env_key:
        return env_key.encode("utf-8")
    existing = get_setting("signing_secret")
    if existing:
        return existing.encode("utf-8")
    generated = secrets.token_hex(32)
    set_setting("signing_secret", generated)
    return generated.encode("utf-8")


def _sign_upload(fname, ttl=SIGNED_URL_TTL):
    exp = int(time.time()) + int(ttl)
    msg = f"{fname}:{exp}".encode("utf-8")
    sig = hmac.new(_get_signing_secret(), msg, hashlib.sha256).hexdigest()[:32]
    return exp, sig


def _verify_upload_sig(fname, exp_raw, sig):
    if not exp_raw or not sig:
        return False
    try:
        exp = int(exp_raw)
    except (TypeError, ValueError):
        return False
    if exp < int(time.time()):
        return False
    msg = f"{fname}:{exp}".encode("utf-8")
    expected = hmac.new(_get_signing_secret(), msg, hashlib.sha256).hexdigest()[:32]
    return hmac.compare_digest(expected, sig)


def photo_path_url(fname, absolute=False):
    path = f"/uploads/{fname}"
    if PROTECT_UPLOADS:
        exp, sig = _sign_upload(fname)
        path = f"{path}?exp={exp}&sig={sig}"
    if absolute:
        base = PUBLIC_BASE_URL or request.url_root.rstrip("/")
        return base + path
    return path


def smtp_configured():
    return bool(SMTP_HOST and SMTP_USER and SMTP_PASS and SMTP_TO)


def _legacy_pin_hash(pin):
    return hashlib.sha256(("antivol:" + pin).encode("utf-8")).hexdigest()


def hash_pin(pin):
    return generate_password_hash(pin, method="pbkdf2:sha256:200000")


def verify_pin(pin, stored):
    if not pin or not stored:
        return False, False
    if stored.startswith(("pbkdf2:", "scrypt:")):
        return check_password_hash(stored, pin), False
    ok = hmac.compare_digest(_legacy_pin_hash(pin), stored)
    return ok, ok  # second value indicates legacy hash should be upgraded


def check_admin():
    p = request.headers.get("X-Pin", "")
    expected = get_setting("pin")
    ok, upgrade = verify_pin(p, expected)
    if ok and upgrade:
        set_setting("pin", hash_pin(p))
    return ok


def admin_required(fn):
    @wraps(fn)
    def wrapper(*a, **k):
        if not check_admin():
            return jsonify({"error": "unauthorized"}), 401
        return fn(*a, **k)

    return wrapper


def device_ok(dev_id, token):
    if not dev_id or not token:
        return None
    row = query("SELECT * FROM devices WHERE device_id=?", (dev_id,), one=True)
    if not row or not row.get("token"):
        return None
    if not hmac.compare_digest(str(row["token"]), str(token)):
        return None
    return row


def device_required(fn):
    @wraps(fn)
    def wrapper(*a, **k):
        dev = request.get_json(silent=True) or {}
        d = device_ok(
            dev.get("device_id") or request.headers.get("X-Device"),
            dev.get("token") or request.headers.get("X-Token"),
        )
        if not d:
            return jsonify({"error": "unauthorized"}), 401
        request.device = d
        return fn(*a, **k)

    return wrapper


def _client_ip():
    return request.remote_addr or "unknown"


def rate_limit(bucket_name, max_hits, window_s):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*a, **k):
            key = f"{bucket_name}:{_client_ip()}"
            now = time.time()
            with _rate_lock:
                dq = _rate_buckets[key]
                cutoff = now - window_s
                while dq and dq[0] < cutoff:
                    dq.popleft()
                if len(dq) >= max_hits:
                    retry_after = max(1, int(dq[0] + window_s - now))
                    resp = jsonify({"error": "trop de requetes, reessayez plus tard"})
                    resp.status_code = 429
                    resp.headers["Retry-After"] = str(retry_after)
                    return resp
                dq.append(now)
            return fn(*a, **k)

        return wrapper

    return decorator


def _finite_float(val, min_v=None, max_v=None):
    if val is None or val == "":
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    if min_v is not None and num < min_v:
        return None
    if max_v is not None and num > max_v:
        return None
    return num


def validate_webhook_url(url):
    url = (url or "").strip()
    if not url:
        return "", None
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return None, "L'URL du webhook doit commencer par https:// ou http://."
    host = (parsed.hostname or "").lower().strip()
    if not host:
        return None, "Nom d'hote du webhook invalide."
    if host in BLOCKED_META_HOSTS:
        return None, "Adresse de metadonnees interdite."
    if not ALLOW_LOCAL_WEBHOOK:
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_link_local:
                return None, "Adresse link-local interdite."
        except ValueError:
            pass
    return url, None


def _is_safe_connect_target(url):
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower().strip()
    if host in BLOCKED_META_HOSTS:
        return False
    if ALLOW_LOCAL_WEBHOOK:
        return True
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror:
        return True  # Let urlopen report the DNS failure cleanly
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
            if ip.is_link_local:
                return False
        except ValueError:
            continue
    return True


def _log_delivery(channel, event, device_id, status_code, ok, error, latency_ms):
    execute(
        "INSERT INTO webhook_logs(channel,event,device_id,status_code,ok,error,latency_ms,ts) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (channel, event, device_id, status_code, 1 if ok else 0,
         (error or "")[:300], int(latency_ms or 0), time.time() * 1000),
    )
    execute(
        "DELETE FROM webhook_logs WHERE id NOT IN "
        "(SELECT id FROM webhook_logs ORDER BY id DESC LIMIT 50)"
    )


def _format_ts(ts_ms):
    try:
        dt = datetime.datetime.fromtimestamp(ts_ms / 1000.0, tz=datetime.timezone.utc)
    except Exception:
        dt = datetime.datetime.now(tz=datetime.timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ"), dt.strftime("%d/%m/%Y %H:%M:%S UTC")


def build_photo_payload(
    *,
    event,
    device_name,
    device_id,
    url,
    ts_ms,
    lat,
    lng,
    auto,
    filename,
    raw_bytes=None,
    include_image=None,
):
    iso_ts, local_ts = _format_ts(ts_ms)
    maps_url = (
        f"https://www.google.com/maps?q={lat:.6f},{lng:.6f}"
        if (lat is not None and lng is not None)
        else None
    )
    if include_image is None:
        include_image = get_setting("webhook_include_image", "1") == "1"
    label = "Test webhook" if event == "test" else ("Photo auto" if auto else "Photo manuelle")
    subject = f"[Bouclier Anti-Vol] {label} — {device_name}"
    payload = {
        "type": event,
        "event": event,
        "subject": subject,
        "device": device_name,
        "device_id": device_id,
        "url": url,
        "filename": filename,
        "ts": ts_ms,
        "timestamp_iso": iso_ts,
        "timestamp_local": local_ts,
        "lat": lat,
        "lng": lng,
        "maps_url": maps_url,
        "auto": bool(auto),
    }
    if include_image and raw_bytes:
        payload["image_base64"] = base64.b64encode(raw_bytes).decode("ascii")
        payload["image_mime"] = "image/jpeg"
    return payload


def _send_webhook_once(url, payload, secret="", timeout=10):
    t0 = time.time()
    if not _is_safe_connect_target(url):
        return {
            "ok": False,
            "status_code": 0,
            "error": "Cible reseau bloquee par la politique de securite.",
            "latency_ms": 0,
        }
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "User-Agent": f"BouclierAntiVol/{APP_VERSION}",
    }
    if secret:
        headers["X-Webhook-Secret"] = secret
        sig = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
        headers["X-Webhook-Signature"] = f"sha256={sig}"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = resp.getcode()
            ok = 200 <= code < 300
            return {
                "ok": ok,
                "status_code": code,
                "error": "" if ok else f"HTTP {code}",
                "latency_ms": int((time.time() - t0) * 1000),
            }
    except urllib.error.HTTPError as e:
        return {
            "ok": False,
            "status_code": e.code,
            "error": f"HTTP {e.code}: {e.reason}",
            "latency_ms": int((time.time() - t0) * 1000),
        }
    except Exception as e:
        return {
            "ok": False,
            "status_code": 0,
            "error": str(e),
            "latency_ms": int((time.time() - t0) * 1000),
        }


def _send_smtp(payload, raw_bytes=None):
    t0 = time.time()
    if not smtp_configured():
        return {"ok": False, "status_code": 0, "error": "SMTP non configure", "latency_ms": 0}
    msg = EmailMessage()
    msg["Subject"] = payload["subject"]
    msg["From"] = SMTP_FROM
    msg["To"] = SMTP_TO
    lines = [
        f"Appareil : {payload['device']}",
        f"Evenement : {payload['event']}",
        f"Date : {payload['timestamp_local']}",
    ]
    if payload.get("maps_url"):
        lines.append(f"Position : {payload['lat']:.6f}, {payload['lng']:.6f}")
        lines.append(f"Google Maps : {payload['maps_url']}")
    if payload.get("url"):
        lines.append(f"Lien photo : {payload['url']}")
    msg.set_content("\n".join(lines))
    if raw_bytes:
        msg.add_attachment(
            raw_bytes,
            maintype="image",
            subtype="jpeg",
            filename=payload.get("filename") or "capture.jpg",
        )
    try:
        if SMTP_USE_SSL:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=15) as s:
                s.login(SMTP_USER, SMTP_PASS)
                s.send_message(msg)
        else:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as s:
                s.ehlo()
                s.starttls()
                s.ehlo()
                s.login(SMTP_USER, SMTP_PASS)
                s.send_message(msg)
        return {
            "ok": True,
            "status_code": 250,
            "error": "",
            "latency_ms": int((time.time() - t0) * 1000),
        }
    except Exception as e:
        return {
            "ok": False,
            "status_code": 0,
            "error": str(e),
            "latency_ms": int((time.time() - t0) * 1000),
        }


def notify(payload, raw_bytes=None):
    url = get_setting("webhook", "")
    secret = get_setting("webhook_secret", "")
    do_smtp = smtp_configured()
    if not url and not do_smtp:
        return

    def _dispatch():
        if url:
            res = _send_webhook_once(url, payload, secret=secret, timeout=10)
            if not res["ok"] and (res["status_code"] == 0 or res["status_code"] >= 500):
                time.sleep(2)
                res = _send_webhook_once(url, payload, secret=secret, timeout=10)
            _log_delivery(
                "webhook", payload["event"], payload.get("device_id"),
                res["status_code"], res["ok"], res["error"], res["latency_ms"],
            )
        if do_smtp:
            res = _send_smtp(payload, raw_bytes=raw_bytes)
            _log_delivery(
                "smtp", payload["event"], payload.get("device_id"),
                res["status_code"], res["ok"], res["error"], res["latency_ms"],
            )

    threading.Thread(target=_dispatch, daemon=True).start()


def _make_test_jpeg():
    try:
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (320, 180), (10, 14, 26))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([14, 14, 306, 166], radius=16, outline=(56, 132, 255), width=3)
        draw.text((34, 62), "BOUCLIER ANTI-VOL", fill=(207, 224, 255))
        draw.text((34, 96), "Test webhook Gmail OK", fill=(55, 214, 122))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=82)
        return buf.getvalue()
    except Exception:
        return b""


def cleanup_expired_photos(force=False):
    global _last_cleanup
    if PHOTO_RETENTION_DAYS <= 0:
        return 0
    now = time.time()
    if not force and now - _last_cleanup < 3600:
        return 0
    _last_cleanup = now
    cutoff_ms = (now - PHOTO_RETENTION_DAYS * 86400) * 1000
    old = query("SELECT id, file FROM photos WHERE ts < ?", (cutoff_ms,))
    if not old:
        return 0
    for p in old:
        try:
            os.remove(os.path.join(UPLOADS, p["file"]))
        except OSError:
            pass
    execute("DELETE FROM photos WHERE ts < ?", (cutoff_ms,))
    return len(old)


cleanup_expired_photos(force=True)


@app.after_request
def security_and_cors(resp):
    origin = request.headers.get("Origin", "")
    if "*" in CORS_ORIGINS:
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type,X-Pin,X-Device,X-Token"
        resp.headers["Access-Control-Allow-Methods"] = "GET,POST,DELETE,OPTIONS"
    elif origin and origin in CORS_ORIGINS:
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Vary"] = "Origin"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type,X-Pin,X-Device,X-Token"
        resp.headers["Access-Control-Allow-Methods"] = "GET,POST,DELETE,OPTIONS"

    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    if request.path == "/nuit":
        resp.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=(self)"
    else:
        resp.headers["Permissions-Policy"] = "geolocation=(self), camera=(self), microphone=()"
    if STRICT_FRAME_HEADERS:
        resp.headers["X-Frame-Options"] = "DENY"
    if request.is_secure:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.errorhandler(413)
def too_large(_e):
    return jsonify({"error": f"fichier trop volumineux (max {MAX_UPLOAD_MB} Mo)"}), 413


@app.route("/healthz")
def healthz():
    try:
        query("SELECT 1 AS ok", one=True)
        return jsonify({
            "ok": True,
            "db": "ok",
            "version": APP_VERSION,
            "uptime_s": int(time.time() - STARTED_AT),
        })
    except Exception as e:
        return jsonify({"ok": False, "db": "error", "error": str(e)}), 500


@app.route("/")
def home():
    return send_from_directory(BASE, "dashboard.html")


@app.route("/app")
def phone_app():
    return send_from_directory(BASE, "app.html")


@app.route("/nuit")
def night_shield():
    return send_from_directory(BASE, "nuit.html")


@app.route("/manifest.json")
def manifest():
    return send_from_directory(BASE, "manifest.json")


@app.route("/sw.js")
def sw():
    resp = send_from_directory(BASE, "sw.js")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.route("/icon-<int:size>.png")
def icon(size):
    if size not in (192, 512):
        abort(404)
    return send_from_directory(BASE, f"icon-{size}.png")


@app.route("/uploads/<path:f>")
def uploads(f):
    if not UPLOAD_NAME_RE.match(f):
        abort(404)
    if PROTECT_UPLOADS:
        exp = request.args.get("exp", "")
        sig = request.args.get("sig", "")
        if not (_verify_upload_sig(f, exp, sig) or check_admin()):
            return jsonify({"error": "unauthorized"}), 401
    resp = send_from_directory(UPLOADS, f, mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "private, max-age=3600"
    return resp


@app.route("/api/status")
def status():
    return jsonify({"setup": bool(get_setting("pin")), "version": APP_VERSION})


@app.route("/api/setup", methods=["POST"])
@rate_limit("setup", 10, 300)
def setup():
    if get_setting("pin"):
        return jsonify({"error": "deja configure"}), 409
    pin = str((request.get_json(silent=True) or {}).get("pin", "")).strip()
    if len(pin) < 4:
        return jsonify({"error": "code trop court (4 min)"}), 400
    set_setting("pin", hash_pin(pin))
    return jsonify({"ok": True})


@app.route("/api/auth", methods=["POST"])
@rate_limit("auth", 10, 300)
def auth():
    pin = str((request.get_json(silent=True) or {}).get("pin", "")).strip()
    ok, upgrade = verify_pin(pin, get_setting("pin"))
    if ok and upgrade:
        set_setting("pin", hash_pin(pin))
    return jsonify({"ok": ok}), (200 if ok else 401)


@app.route("/api/settings", methods=["GET", "POST"])
@admin_required
def settings():
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        if "webhook" in body:
            wh, err = validate_webhook_url(body.get("webhook", ""))
            if err:
                return jsonify({"error": err}), 400
            set_setting("webhook", wh)
        if body.get("clear_webhook_secret"):
            set_setting("webhook_secret", "")
        elif "webhook_secret" in body and body.get("webhook_secret") != "":
            set_setting("webhook_secret", str(body.get("webhook_secret")).strip())
        if "webhook_include_image" in body:
            set_setting("webhook_include_image", "1" if body.get("webhook_include_image") else "0")
        return jsonify({"ok": True})

    logs = query(
        "SELECT id,channel,event,device_id,status_code,ok,error,latency_ms,ts "
        "FROM webhook_logs ORDER BY id DESC LIMIT 10"
    )
    return jsonify({
        "webhook": get_setting("webhook", ""),
        "webhook_secret_set": bool(get_setting("webhook_secret", "")),
        "webhook_include_image": get_setting("webhook_include_image", "1") == "1",
        "smtp_configured": smtp_configured(),
        "protect_uploads": PROTECT_UPLOADS,
        "photo_retention_days": PHOTO_RETENTION_DAYS,
        "logs": logs,
    })


@app.route("/api/webhook/logs")
@admin_required
def webhook_logs():
    rows = query(
        "SELECT id,channel,event,device_id,status_code,ok,error,latency_ms,ts "
        "FROM webhook_logs ORDER BY id DESC LIMIT 30"
    )
    return jsonify(rows)


@app.route("/api/webhook/test", methods=["POST"])
@admin_required
@rate_limit("webhook_test", 6, 60)
def webhook_test():
    body = request.get_json(silent=True) or {}
    url = get_setting("webhook", "")
    secret = get_setting("webhook_secret", "")
    channel = body.get("channel", "auto")
    use_smtp = smtp_configured() and (channel == "smtp" or (channel == "auto" and not url))

    if not url and not use_smtp:
        return jsonify({
            "ok": False,
            "error": "Aucun webhook configure. Enregistrez une URL Make / Zapier / n8n / Apps Script d'abord.",
        }), 400

    sample = _make_test_jpeg()
    ts_ms = time.time() * 1000
    payload = build_photo_payload(
        event="test",
        device_name="Test Tableau de bord",
        device_id="test",
        url="",
        ts_ms=ts_ms,
        lat=-8.8383,
        lng=13.2344,
        auto=False,
        filename="test-bouclier.jpg",
        raw_bytes=sample,
    )

    results = {}
    if url and channel in ("auto", "webhook"):
        res = _send_webhook_once(url, payload, secret=secret, timeout=10)
        _log_delivery(
            "webhook", "test", "test",
            res["status_code"], res["ok"], res["error"], res["latency_ms"],
        )
        results["webhook"] = res
    if use_smtp or (smtp_configured() and channel == "all"):
        res = _send_smtp(payload, raw_bytes=sample)
        _log_delivery(
            "smtp", "test", "test",
            res["status_code"], res["ok"], res["error"], res["latency_ms"],
        )
        results["smtp"] = res

    primary = results.get("webhook") or results.get("smtp")
    overall_ok = all(r["ok"] for r in results.values())
    return jsonify({
        "ok": overall_ok,
        "status_code": primary["status_code"],
        "error": primary["error"],
        "latency_ms": primary["latency_ms"],
        "results": results,
    }), (200 if overall_ok else 502)


@app.route("/api/devices", methods=["GET", "POST"])
@admin_required
def devices():
    if request.method == "POST":
        name = str((request.get_json(silent=True) or {}).get("name", "")).strip()[:80] or "Telephone"
        dev_id = uuid.uuid4().hex
        token = uuid.uuid4().hex
        execute(
            "INSERT INTO devices(device_id,name,token,created_at) VALUES(?,?,?,?)",
            (dev_id, name, token, time.time()),
        )
        return jsonify({"device_id": dev_id, "token": token, "name": name})
    rows = query("SELECT device_id,name,created_at,last_seen FROM devices ORDER BY created_at")
    for r in rows:
        loc = query(
            "SELECT lat,lng,battery,ts FROM locations WHERE device_id=? ORDER BY ts DESC LIMIT 1",
            (r["device_id"],),
            one=True,
        )
        r["last_lat"] = loc["lat"] if loc else None
        r["last_lng"] = loc["lng"] if loc else None
        r["last_ts"] = loc["ts"] if loc else None
        r["battery"] = loc["battery"] if loc else None
        r["photos"] = query(
            "SELECT COUNT(*) c FROM photos WHERE device_id=?", (r["device_id"],), one=True
        )["c"]
    return jsonify(rows)


@app.route("/api/devices/<dev_id>", methods=["DELETE"])
@admin_required
def delete_device(dev_id):
    execute("DELETE FROM devices WHERE device_id=?", (dev_id,))
    execute("DELETE FROM locations WHERE device_id=?", (dev_id,))
    for p in query("SELECT file FROM photos WHERE device_id=?", (dev_id,)):
        try:
            os.remove(os.path.join(UPLOADS, p["file"]))
        except OSError:
            pass
    execute("DELETE FROM photos WHERE device_id=?", (dev_id,))
    execute("DELETE FROM commands WHERE device_id=?", (dev_id,))
    return jsonify({"ok": True})


@app.route("/api/locations/<dev_id>")
@admin_required
def locations(dev_id):
    rows = query(
        "SELECT * FROM locations WHERE device_id=? ORDER BY ts DESC LIMIT 300", (dev_id,)
    )
    return jsonify(rows)


@app.route("/api/export/<dev_id>/pdf")
@admin_required
@rate_limit("export_pdf", 10, 60)
def export_device_pdf(dev_id):
    dev = query(
        "SELECT device_id,name,created_at,last_seen FROM devices WHERE device_id=?",
        (dev_id,),
        one=True,
    )
    if not dev:
        return jsonify({"error": "appareil inconnu"}), 404
    locs = query(
        "SELECT * FROM locations WHERE device_id=? ORDER BY ts DESC LIMIT 300", (dev_id,)
    )
    pics = query(
        "SELECT * FROM photos WHERE device_id=? ORDER BY ts DESC LIMIT 200", (dev_id,)
    )
    pdf_bytes = build_device_pdf(dev, locs, pics, UPLOADS)
    fname = safe_pdf_filename(dev.get("name"))
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "Cache-Control": "no-store",
        },
    )


@app.route("/api/photos/<dev_id>")
@admin_required
def photos(dev_id):
    rows = query(
        "SELECT * FROM photos WHERE device_id=? ORDER BY ts DESC LIMIT 200", (dev_id,)
    )
    for r in rows:
        r["url"] = photo_path_url(r["file"], absolute=False)
    return jsonify(rows)


@app.route("/api/data/<dev_id>", methods=["DELETE"])
@admin_required
def wipe_data(dev_id):
    for p in query("SELECT file FROM photos WHERE device_id=?", (dev_id,)):
        try:
            os.remove(os.path.join(UPLOADS, p["file"]))
        except OSError:
            pass
    execute("DELETE FROM photos WHERE device_id=?", (dev_id,))
    execute("DELETE FROM locations WHERE device_id=?", (dev_id,))
    return jsonify({"ok": True})


@app.route("/api/cmd", methods=["POST"])
@admin_required
def send_cmd():
    body = request.get_json(silent=True) or {}
    dev_id, command = body.get("device_id"), body.get("command")
    if not query("SELECT 1 FROM devices WHERE device_id=?", (dev_id,), one=True):
        return jsonify({"error": "appareil inconnu"}), 404
    if command not in ("photo", "siren", "lock", "wipe", "ping"):
        return jsonify({"error": "commande inconnue"}), 400
    execute(
        "INSERT INTO commands(device_id,command,created_at) VALUES(?,?,?)",
        (dev_id, command, time.time()),
    )
    return jsonify({"ok": True})


@app.route("/api/cmds")
@device_required
def poll_cmds():
    rows = query(
        "SELECT id,command FROM commands WHERE device_id=? AND done=0 ORDER BY id",
        (request.device["device_id"],),
    )
    return jsonify(rows)


@app.route("/api/cmd-done", methods=["POST"])
@device_required
def cmd_done():
    body = request.get_json(silent=True) or {}
    execute(
        "UPDATE commands SET done=1 WHERE id=? AND device_id=?",
        (body.get("id"), request.device["device_id"]),
    )
    return jsonify({"ok": True})


@app.route("/api/loc", methods=["POST"])
@device_required
def post_loc():
    b = request.get_json(silent=True) or {}
    lat = _finite_float(b.get("lat"), -90, 90)
    lng = _finite_float(b.get("lng"), -180, 180)
    if lat is None or lng is None:
        return jsonify({"error": "coordonnees invalides"}), 400
    acc = _finite_float(b.get("acc"), 0, 1_000_000)
    battery = _finite_float(b.get("battery"), 0, 100)
    ts = _finite_float(b.get("ts"), 0) or (time.time() * 1000)
    execute(
        "INSERT INTO locations(device_id,lat,lng,acc,battery,ts) VALUES(?,?,?,?,?,?)",
        (request.device["device_id"], lat, lng, acc, battery, ts),
    )
    execute(
        "UPDATE devices SET last_seen=? WHERE device_id=?",
        (time.time(), request.device["device_id"]),
    )
    return jsonify({"ok": True})


@app.route("/api/photo", methods=["POST"])
@device_required
@rate_limit("photo", 60, 60)
def post_photo():
    cleanup_expired_photos(force=False)
    b = request.get_json(silent=True) or {}
    data = b.get("image", "")
    if not isinstance(data, str) or not data:
        return jsonify({"error": "image manquante"}), 400
    if "," in data:
        data = data.split(",", 1)[1]
    data = re.sub(r"\s+", "", data)
    try:
        raw = base64.b64decode(data, validate=True)
    except Exception:
        return jsonify({"error": "image invalide"}), 400
    if not raw or len(raw) > MAX_PHOTO_BYTES or not raw.startswith(b"\xff\xd8\xff"):
        return jsonify({"error": "format JPEG invalide ou image trop volumineuse"}), 400

    fname = uuid.uuid4().hex + ".jpg"
    with open(os.path.join(UPLOADS, fname), "wb") as f:
        f.write(raw)

    lat = _finite_float(b.get("lat"), -90, 90)
    lng = _finite_float(b.get("lng"), -180, 180)
    ts = _finite_float(b.get("ts"), 0) or (time.time() * 1000)
    is_auto = bool(b.get("auto"))
    execute(
        "INSERT INTO photos(device_id,file,lat,lng,ts,auto) VALUES(?,?,?,?,?,?)",
        (request.device["device_id"], fname, lat, lng, ts, 1 if is_auto else 0),
    )
    execute(
        "UPDATE devices SET last_seen=? WHERE device_id=?",
        (time.time(), request.device["device_id"]),
    )

    abs_url = photo_path_url(fname, absolute=True)
    payload = build_photo_payload(
        event="photo",
        device_name=request.device["name"],
        device_id=request.device["device_id"],
        url=abs_url,
        ts_ms=ts,
        lat=lat,
        lng=lng,
        auto=is_auto,
        filename=fname,
        raw_bytes=raw,
    )
    notify(payload, raw_bytes=raw)
    return jsonify({"ok": True, "url": abs_url})


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
        threaded=True,
        debug=_env_bool("FLASK_DEBUG", False),
    )

import base64
import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid
import urllib.request
from functools import wraps

from flask import Flask, request, jsonify, send_from_directory

BASE = os.path.dirname(os.path.abspath(__file__))
UPLOADS = os.path.join(BASE, "uploads")
os.makedirs(UPLOADS, exist_ok=True)

app = Flask(__name__)
_lock = threading.Lock()
db = sqlite3.connect(os.path.join(BASE, "antivol.db"), check_same_thread=False)
db.row_factory = sqlite3.Row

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


def pin_hash(pin):
    return hashlib.sha256(("antivol:" + pin).encode()).hexdigest()


def check_admin():
    p = request.headers.get("X-Pin") or request.args.get("pin")
    expected = get_setting("pin")
    return bool(p and expected and pin_hash(p) == expected)


def admin_required(fn):
    @wraps(fn)
    def wrapper(*a, **k):
        if not check_admin():
            return jsonify({"error": "unauthorized"}), 401
        return fn(*a, **k)

    return wrapper


def device_ok(dev_id, token):
    return query(
        "SELECT * FROM devices WHERE device_id=? AND token=?", (dev_id, token), one=True
    )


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


def notify(payload):
    url = get_setting("webhook")
    if not url:
        return

    def _post():
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
            )
            urllib.request.urlopen(req, timeout=8)
        except Exception:
            pass

    threading.Thread(target=_post, daemon=True).start()


@app.after_request
def cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type,X-Pin,X-Device,X-Token"
    resp.headers["Access-Control-Allow-Methods"] = "GET,POST,DELETE,OPTIONS"
    return resp


@app.route("/")
def home():
    return send_from_directory(BASE, "dashboard.html")


@app.route("/app")
def phone_app():
    return send_from_directory(BASE, "app.html")


@app.route("/manifest.json")
def manifest():
    return send_from_directory(BASE, "manifest.json")


@app.route("/sw.js")
def sw():
    return send_from_directory(BASE, "sw.js")


@app.route("/icon-<int:size>.png")
def icon(size):
    return send_from_directory(BASE, "icon-%d.png" % size)


@app.route("/uploads/<path:f>")
def uploads(f):
    return send_from_directory(UPLOADS, f)


@app.route("/api/status")
def status():
    return jsonify({"setup": bool(get_setting("pin"))})


@app.route("/api/setup", methods=["POST"])
def setup():
    if get_setting("pin"):
        return jsonify({"error": "deja configure"}), 409
    pin = (request.get_json(silent=True) or {}).get("pin", "")
    if len(pin) < 4:
        return jsonify({"error": "code trop court (4 min)"}), 400
    set_setting("pin", pin_hash(pin))
    return jsonify({"ok": True})


@app.route("/api/auth", methods=["POST"])
def auth():
    pin = (request.get_json(silent=True) or {}).get("pin", "")
    ok = get_setting("pin") == pin_hash(pin)
    return jsonify({"ok": ok}), (200 if ok else 401)


@app.route("/api/settings", methods=["GET", "POST"])
@admin_required
def settings():
    if request.method == "POST":
        wh = (request.get_json(silent=True) or {}).get("webhook", "")
        set_setting("webhook", wh.strip())
        return jsonify({"ok": True})
    return jsonify({"webhook": get_setting("webhook", "")})


@app.route("/api/devices", methods=["GET", "POST"])
@admin_required
def devices():
    if request.method == "POST":
        name = (request.get_json(silent=True) or {}).get("name", "").strip() or "Telephone"
        dev_id = uuid.uuid4().hex
        token = uuid.uuid4().hex
        execute(
            "INSERT INTO devices(device_id,name,token,created_at) VALUES(?,?,?,?)",
            (dev_id, name, token, time.time()),
        )
        return jsonify({"device_id": dev_id, "token": token, "name": name})
    rows = query("SELECT * FROM devices ORDER BY created_at")
    for r in rows:
        loc = query(
            "SELECT * FROM locations WHERE device_id=? ORDER BY ts DESC LIMIT 1",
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


@app.route("/api/photos/<dev_id>")
@admin_required
def photos(dev_id):
    rows = query(
        "SELECT * FROM photos WHERE device_id=? ORDER BY ts DESC LIMIT 200", (dev_id,)
    )
    for r in rows:
        r["url"] = "/uploads/" + r["file"]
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
        "SELECT id,command FROM commands WHERE device_id=? AND done=0",
        (request.device["device_id"],),
    )
    return jsonify(rows)


@app.route("/api/cmd-done", methods=["POST"])
@device_required
def cmd_done():
    body = request.get_json(silent=True) or {}
    execute("UPDATE commands SET done=1 WHERE id=?", (body.get("id"),))
    return jsonify({"ok": True})


@app.route("/api/loc", methods=["POST"])
@device_required
def post_loc():
    b = request.get_json(silent=True) or {}
    execute(
        "INSERT INTO locations(device_id,lat,lng,acc,battery,ts) VALUES(?,?,?,?,?,?)",
        (
            request.device["device_id"],
            b.get("lat"),
            b.get("lng"),
            b.get("acc"),
            b.get("battery"),
            b.get("ts") or time.time() * 1000,
        ),
    )
    execute("UPDATE devices SET last_seen=? WHERE device_id=?",
            (time.time(), request.device["device_id"]))
    return jsonify({"ok": True})


@app.route("/api/photo", methods=["POST"])
@device_required
def post_photo():
    b = request.get_json(silent=True) or {}
    data = b.get("image", "")
    if "," in data:
        data = data.split(",", 1)[1]
    try:
        raw = base64.b64decode(data)
    except Exception:
        return jsonify({"error": "image invalide"}), 400
    fname = uuid.uuid4().hex + ".jpg"
    with open(os.path.join(UPLOADS, fname), "wb") as f:
        f.write(raw)
    ts = b.get("ts") or time.time() * 1000
    execute(
        "INSERT INTO photos(device_id,file,lat,lng,ts,auto) VALUES(?,?,?,?,?,?)",
        (request.device["device_id"], fname, b.get("lat"), b.get("lng"), ts,
         1 if b.get("auto") else 0),
    )
    execute("UPDATE devices SET last_seen=? WHERE device_id=?",
            (time.time(), request.device["device_id"]))
    url = request.url_root + "uploads/" + fname
    notify({
        "type": "photo",
        "device": request.device["name"],
        "device_id": request.device["device_id"],
        "url": url,
        "ts": ts,
        "lat": b.get("lat"),
        "lng": b.get("lng"),
    })
    return jsonify({"ok": True, "url": url})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, threaded=True)

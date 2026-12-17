"""Client HTTP leger pour Turso (protocole Hrana /v2/pipeline, sans dependance externe)."""

import base64
import json
import urllib.error
import urllib.request


def normalize_turso_url(raw_url):
    url = (raw_url or "").strip()
    if not url:
        return ""
    for prefix in ("libsql://", "wss://", "ws://"):
        if url.startswith(prefix):
            url = "https://" + url[len(prefix):]
            break
    if not url.startswith(("https://", "http://")):
        url = "https://" + url
    url = url.rstrip("/")
    for suffix in ("/v2/pipeline", "/v3/pipeline"):
        if url.endswith(suffix):
            url = url[: -len(suffix)]
            break
    return url + "/v2/pipeline"


def encode_arg(val):
    if val is None:
        return {"type": "null"}
    if isinstance(val, bool):
        return {"type": "integer", "value": "1" if val else "0"}
    if isinstance(val, int):
        return {"type": "integer", "value": str(val)}
    if isinstance(val, float):
        return {"type": "float", "value": val}
    if isinstance(val, (bytes, bytearray, memoryview)):
        return {
            "type": "blob",
            "base64": base64.b64encode(bytes(val)).decode("ascii"),
        }
    return {"type": "text", "value": str(val)}


def decode_cell(cell):
    if not isinstance(cell, dict):
        return cell
    ctype = cell.get("type")
    if ctype == "null":
        return None
    if ctype == "integer":
        return int(cell["value"])
    if ctype == "float":
        return float(cell["value"])
    if ctype == "blob":
        return base64.b64decode(cell.get("base64", ""))
    return cell.get("value")


class TursoClient:
    def __init__(self, database_url, auth_token, timeout=15):
        self.pipeline_url = normalize_turso_url(database_url)
        self.auth_token = (auth_token or "").strip()
        self.timeout = timeout
        if not self.pipeline_url or not self.auth_token:
            raise ValueError("TURSO_DATABASE_URL et TURSO_AUTH_TOKEN sont requis.")

    def pipeline(self, stmts):
        """Execute a pipeline once.

        Do not automatically retry writes: after a timeout the server may have
        committed the operation even though the response was lost. The caller
        must resolve ambiguous outcomes using an idempotency key or a read.
        """
        requests_body = []
        for sql, args in stmts:
            stmt = {"sql": sql}
            if args:
                stmt["args"] = [encode_arg(a) for a in args]
            requests_body.append({"type": "execute", "stmt": stmt})
        requests_body.append({"type": "close"})
        body = json.dumps({"requests": requests_body}).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json",
            "User-Agent": "BouclierAntiVol/1.3.0",
        }
        req = urllib.request.Request(
            self.pipeline_url, data=body, headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "ignore")[:300]
            raise RuntimeError(f"Turso HTTP {e.code}: {detail}") from e

        results = data.get("results", [])
        if len(results) < len(stmts):
            raise RuntimeError(
                f"Réponse Turso incomplète : {len(results)} résultat(s) "
                f"pour {len(stmts)} instruction(s)."
            )
        out = []
        for res in results[: len(stmts)]:
            if res.get("type") == "error":
                err_msg = (res.get("error") or {}).get("message") or str(res)
                raise RuntimeError(f"Turso SQL error: {err_msg}")
            exec_res = (res.get("response") or {}).get("result") or {}
            cols = [c.get("name") for c in exec_res.get("cols", [])]
            rows = []
            for raw_row in exec_res.get("rows", []):
                rows.append({cols[i]: decode_cell(raw_row[i]) for i in range(len(cols))})
            out.append(rows)
        return out

    def query(self, sql, args=(), one=False):
        rows = self.pipeline([(sql, args)])[0]
        if one:
            return rows[0] if rows else None
        return rows

    def execute(self, sql, args=()):
        self.pipeline([(sql, args)])

    def executescript(self, statements):
        stmts = [(s.strip(), ()) for s in statements if s and s.strip()]
        if stmts:
            self.pipeline(stmts)

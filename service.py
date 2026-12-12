"""Local scenario API. Run with Python 3.11+."""
import json
import os
import re
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from engine import analyze

ROOT = Path(__file__).resolve().parent
SPEC = json.loads((ROOT / "scenario.json").read_text(encoding="utf-8"))
STATIC = {"/": ("index.html", "text/html"), "/dashboard.js": ("dashboard.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
MAX_BODY = 128 * 1024


def validate(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
        raise ValueError("Use 1 to 100 rows.")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != set(SPEC["fields"]):
            raise ValueError("Use exactly the columns shown in the example.")
        for name, rule in SPEC["fields"].items():
            value = row[name]
            if isinstance(rule, int):
                if type(value) is not int or not 0 <= value <= rule:
                    raise ValueError(f"{name} must be an integer from 0 to {rule}.")
            elif isinstance(rule, list):
                if value not in rule:
                    raise ValueError(f"Unknown {name}.")
            elif not isinstance(value, str) or not re.fullmatch(rule, value):
                raise ValueError(f"Invalid {name}.")
        if row["id"] in seen:
            raise ValueError("Each row needs a unique ID.")
        seen.add(row["id"])
    return analyze(rows, SPEC["limit"])


class Store:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS runs (
                    id INTEGER PRIMARY KEY, request_id TEXT UNIQUE NOT NULL,
                    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    payload TEXT NOT NULL, result TEXT NOT NULL);
            """)

    def record(self, request_id, rows):
        if not re.fullmatch("[a-zA-Z0-9_-]{8,64}", request_id):
            raise ValueError("Provide an Idempotency-Key of 8–64 letters, digits, dashes or underscores.")
        result = validate(rows)
        payload = json.dumps(rows, sort_keys=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO runs(request_id, payload, result) VALUES(?,?,?) ON CONFLICT(request_id) DO NOTHING",
                       (request_id, payload, json.dumps(result)))
            run_id, saved, report = db.execute("SELECT id,payload,result FROM runs WHERE request_id=?",
                                               (request_id,)).fetchone()
            if saved != payload:
                raise FileExistsError("Request ID already used with different input.")
            return {"run": run_id, **json.loads(report)}

    def history(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT id,created,payload,result FROM runs ORDER BY id DESC LIMIT 20")
            return [dict(run=i, created=created, rows=json.loads(payload), **json.loads(result))
                    for i, created, payload, result in rows]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, mime="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def permitted(self):
        port = self.server.server_port
        host = self.headers.get("Host", "")
        return host in (f"localhost:{port}", f"127.0.0.1:{port}") and self.headers.get(
            "Origin", f"http://{host}") == f"http://{host}"

    def do_GET(self):
        if not self.permitted():
            return self.reply(403, {"error": "Invalid origin."})
        if self.path in STATIC:
            file, mime = STATIC[self.path]
            return self.reply(200, (ROOT / file).read_bytes(), mime)
        if self.path == "/health":
            return self.reply(200, {"status": "ok"})
        if self.path == "/api/scenario":
            return self.reply(200, SPEC)
        if self.path == "/api/runs":
            return self.reply(200, self.server.store.history())
        self.reply(404, {"error": "Unknown route."})

    def do_POST(self):
        if not self.permitted() or self.path != "/api/runs":
            return self.reply(403, {"error": "Invalid route or origin."})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "Send JSON."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY:
                return self.reply(413, {"error": "The limit is 128 KiB."})
            rows = json.loads(self.rfile.read(size))
            result = self.server.store.record(self.headers.get("Idempotency-Key", ""), rows)
            self.reply(200, result)
        except FileExistsError as exc:
            self.reply(409, {"error": str(exc)})
        except (ValueError, RecursionError):
            self.reply(400, {"error": "Check the row fields, ranges and IDs against the example."})
        except sqlite3.Error:
            self.reply(503, {"error": "Storage unavailable. Retry with the same request ID."})


def server(address, database):
    store = Store(database)
    http = ThreadingHTTPServer(address, Handler)
    http.store = store
    return http


if __name__ == "__main__":
    folder = Path(os.environ.get("DATA_DIR", "data"))
    folder.mkdir(exist_ok=True)
    with server((os.environ.get("BIND", "127.0.0.1"), 8080), folder/"runs.sqlite3") as http:
        print("Dashboard at http://127.0.0.1:8080", flush=True)
        http.serve_forever()

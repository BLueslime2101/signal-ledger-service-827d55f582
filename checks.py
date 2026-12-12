"""Offline API integration, persistence, validation and domain tests."""
import json
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from service import Handler, SPEC, Store, validate


class Request:
    def __init__(self, content):
        self.content = content
        self.output = BytesIO()

    def makefile(self, *args):
        return BytesIO(self.content)

    def sendall(self, data):
        self.output.write(data)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name)/"test.db")
        self.rows = SPEC["sample"]

    def call(self, path, body=None, origin="http://127.0.0.1:8080", key="request-1"):
        method = "GET" if body is None else "POST"
        payload = b"" if body is None else json.dumps(body).encode()
        request = Request((f"{method} {path} HTTP/1.0\r\nHost: 127.0.0.1:8080\r\nOrigin: {origin}\r\n"
                           f"Content-Type: application/json\r\nContent-Length: {len(payload)}\r\n"
                           f"Idempotency-Key: {key}\r\n\r\n").encode() + payload)
        Handler(request, ("127.0.0.1", 10000), SimpleNamespace(server_port=8080, store=self.store))
        header, data = request.output.getvalue().split(b"\r\n\r\n", 1)
        return int(header.split()[1]), data

    def test_expected_results(self):
        self.assertEqual(validate(self.rows)["metric"], SPEC["baseline"])
        changed = [dict(row) for row in self.rows]
        changed[0].update(SPEC["change"])
        self.assertEqual(validate(changed)["metric"], SPEC["alternative"])

    def test_api_and_restart(self):
        status, body = self.call("/api/runs", self.rows)
        self.assertEqual(status, 200)
        self.store = Store(self.store.path)
        saved = json.loads(self.call("/api/runs")[1])
        self.assertEqual(saved[0]["rows"], self.rows)
        self.assertEqual(saved[0]["run"], json.loads(body)["run"])

    def test_concurrent_delivery(self):
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(lambda _: self.store.record("request-1", self.rows), range(3)))
        self.assertEqual(len({item["run"] for item in results}), 1)
        self.assertEqual(len(self.store.history()), 1)
        self.assertEqual(self.call("/api/runs", self.rows[::-1])[0], 409)

    def test_origin_and_paths(self):
        self.assertEqual(self.call("/api/runs", self.rows, "https://example.org")[0], 403)
        self.assertEqual(self.call("/../service.py")[0], 404)
        self.assertEqual(self.call("/api/runs", self.rows, key="bad")[0], 400)

    def test_rejections_leave_no_data(self):
        for bad in ([], self.rows * 2, [dict(self.rows[0], id="<script>")], [{}], [self.rows[0]]*101):
            self.assertEqual(self.call("/api/runs", bad)[0], 400)
        self.assertEqual(self.store.history(), [])

    def test_dashboard_assets(self):
        for path in ("/", "/style.css", "/dashboard.js", "/health", "/api/scenario"):
            self.assertEqual(self.call(path)[0], 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)

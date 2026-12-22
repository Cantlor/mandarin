"""Граница локального API: чужие сайты, размер запроса, подмена полей и файлы сервера."""
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from app import MAX_BODY, create_app

HOME = "http://127.0.0.1:8000"
PROTECTION = ("content-security-policy", "x-content-type-options", "cache-control")


class LocalBoundary(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "security.sqlite3"
        self.api = self.enterContext(TestClient(create_app(self.path), base_url=HOME))
        self.start = self.state()

    def state(self):
        return self.api.get("/api/state").json()

    def sell(self, **headers):
        body = {"store": 1, "revision": self.state()["revision"]}
        return self.api.post("/api/sell", json=body,
                             headers={k.replace("_", "-"): v for k, v in headers.items()})

    def refused(self, response, status):
        self.assertEqual(response.status_code, status, response.text[:300])
        for name in PROTECTION:
            self.assertIn(name, response.headers)
        self.assertEqual(self.state(), self.start)

    def test_foreign_pages_cannot_send_commands(self):
        for origin in ("http://evil.example", "null", "", "http://127.0.0.1:3000",
                       "https://127.0.0.1:8000", "http://127.0.0.1:8000.evil.example"):
            with self.subTest(origin=origin):
                self.refused(self.sell(origin=origin), 403)
        for site in ("cross-site", "same-site"):
            with self.subTest(site=site):
                self.refused(self.sell(sec_fetch_site=site), 403)
        self.refused(self.sell(content_type="text/plain"), 403)

    def test_own_page_and_local_scripts_still_work(self):
        self.assertEqual(self.sell(origin=HOME, sec_fetch_site="same-origin").status_code, 200)
        self.assertEqual(self.sell(host="localhost:8080", origin="http://localhost:8080").status_code, 200)
        self.assertEqual(self.sell().status_code, 200)

    def test_only_local_host_names_are_served(self):
        for host in ("evil.example", "testserver", "127.0.0.1.evil.example"):
            with self.subTest(host=host):
                self.refused(self.api.get("/api/state", headers={"host": host}), 400)

    def test_body_size_is_limited_before_reading(self):
        def post(body, **headers):
            return self.api.post("/api/sell", content=body, headers={
                "content-type": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}})

        command = b'{"store":1,"revision":0}'
        self.refused(post(command.ljust(MAX_BODY + 1)), 413)
        self.refused(post(command, content_length="9" * 5000), 413)
        self.refused(post(command, content_length="-1"), 411)
        # Без объявленного размера тело могло бы расти бесконечно.
        self.refused(post(iter([command])), 411)
        self.assertEqual(post(command.ljust(MAX_BODY)).status_code, 200)

    def test_largest_order_fits_the_limit(self):
        lines = {"abcdefghijklmnop"[:-1] + chr(97 + i): 200 for i in range(20)}
        body = {"store": 1, "revision": 0, "lines": lines}
        # Таких товаров нет: 422 означает, что размер запроса прошёл проверку.
        self.refused(self.api.post("/api/order", json=body), 422)

    def test_server_files_and_ledger_changes_are_unavailable(self):
        for url in ("/app.py", "/security.sqlite3", "/.git/config", "/web/%2e%2e/app.py",
                    "/web/..%2fgame.py", "/web/..%5capp.py", "/web//etc/passwd"):
            with self.subTest(url=url):
                self.refused(self.api.get(url), 404)
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(method=method):
                self.refused(self.api.request(method, "/api/ledger", json={}), 405)

    def test_input_cannot_change_prices_or_queries(self):
        base = {"store": 1, "revision": 0, "sku": "apple", "qty": 1}
        for change in ({"cost": 0}, {"qty": -5}, {"qty": True}, {"qty": "5"}, {"sku": "a' OR 1=1--"}):
            with self.subTest(change=change):
                self.refused(self.api.post("/api/buy", json=base | change), 422)
        found = self.api.get("/api/ledger", params={"q": "' OR 1=1--"})
        self.assertEqual(found.json()["totals"]["n"], 0)
        self.refused(self.api.get("/api/ledger", params={"kind": "sale') OR 1=1--"}), 422)


if __name__ == "__main__":
    unittest.main()

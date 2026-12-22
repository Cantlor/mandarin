"""Граница API: чужие сайты, размер запроса, подмена полей, файлы сервера, домен и пароль."""
import base64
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


class PublicServer(unittest.TestCase):
    DOMAIN, PASSWORD = "shop.example", "мандарин-и-ещё-слова"

    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "public.sqlite3"
        self.api = self.enterContext(TestClient(create_app(self.path, self.DOMAIN, self.PASSWORD),
                                                base_url="https://" + self.DOMAIN))

    def basic(self, password, scheme="Basic"):
        return {"authorization": scheme + " " + base64.b64encode(f"гость:{password}".encode()).decode()}

    def test_password_covers_everything_except_health(self):
        for url in ("/", "/web/main.js", "/api/state", "/api/ledger", "/openapi.json", "/health/", "//health"):
            with self.subTest(url=url):
                response = self.api.get("https://" + self.DOMAIN + url, follow_redirects=False)
                self.assertEqual(response.status_code, 401)
                self.assertIn("Basic", response.headers["www-authenticate"])
        self.assertEqual(self.api.get("/health").json(), {"ok": True})

    def test_wrong_credentials_are_refused(self):
        for headers in (self.basic(""), self.basic(self.PASSWORD + "1"), self.basic(self.PASSWORD, "Bearer"),
                        {"authorization": "Basic"}, {"authorization": "Basic !!!"}, {"authorization": "Basic 0Y8="}):
            with self.subTest(headers=headers):
                self.assertEqual(self.api.get("/api/state", headers=headers).status_code, 401)

    def test_player_with_password_sells_only_from_own_page(self):
        login = self.basic(self.PASSWORD)
        def sell(revision, origin):
            return self.api.post("/api/sell", json={"store": 1, "revision": revision},
                                 headers=login | {"origin": origin}).status_code
        self.assertEqual(self.api.get("/", headers=login).status_code, 200)
        self.assertEqual(sell(0, "https://shop.example"), 200)
        self.assertEqual(sell(1, "https://evil.example"), 403)
        self.assertEqual(self.api.get("/api/state", headers=login | {"host": "evil.example"}).status_code, 400)

    def test_domain_requires_a_long_password(self):
        for domain, password in ((self.DOMAIN, ""), (self.DOMAIN, "short"), ("", "short")):
            with self.subTest(domain=domain, password=password), self.assertRaises(RuntimeError):
                create_app(self.path, domain, password)


if __name__ == "__main__":
    unittest.main()

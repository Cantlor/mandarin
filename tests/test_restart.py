"""Новая игра: чистое начало, прежняя партия цела, старые вкладки и сбои ничего не портят."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import create_app


class Restart(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.folder / "game.sqlite3"
        self.api = self.enterContext(TestClient(create_app(self.path), base_url="http://127.0.0.1",
                                                raise_server_exceptions=False))

    def state(self, store=1):
        return self.api.get("/api/state", params={"store": store}).json()

    def act(self, route, status=200, **fields):
        data = {"store": 1, "revision": self.state()["revision"], **fields}
        result = self.api.post("/api/" + route, json=data)
        self.assertEqual(result.status_code, status, result.text[:300])
        return result.json()

    def play(self):
        self.act("sell")
        self.act("auto", enabled=True, low=2, target=5)
        self.act("advance", days=1)
        self.act("grow")
        self.act("advance", days=7)
        self.act("grow")
        self.act("advance", days=2)

    def copies(self):
        return sorted(p for p in self.folder.glob("game-*.sqlite3"))

    def rows(self, path):
        with closing(sqlite3.connect(path)) as db:
            return db.execute("SELECT * FROM ledger ORDER BY id").fetchall()

    def test_new_game_equals_first_launch(self):
        first = self.state()
        self.play()
        before = self.state()
        # Просим из второй точки: после перезапуска её нет, ответ приходит по первой.
        new = self.act("restart", store=2)["state"]
        self.assertEqual(new.pop("revision"), before["revision"] + 1)
        first.pop("revision")
        self.assertEqual(new, first)
        self.assertEqual(self.api.get("/api/state?store=2").status_code, 422)
        self.assertTrue(self.api.get("/api/audit?store=1").json()["ok"])

    def test_new_game_plays_the_same(self):
        self.play()
        played = [s["cash"] for s in self.state()["stores"]]
        self.act("restart")
        self.play()
        self.assertEqual([s["cash"] for s in self.state()["stores"]], played)
        for store in (1, 2):
            self.assertTrue(self.api.get("/api/audit", params={"store": store}).json()["ok"])

    def test_previous_game_is_kept_and_opens(self):
        self.play()
        before, rows = self.state(), self.rows(self.path)
        message = self.act("restart")["message"]
        kept, = self.copies()
        self.assertIn(kept.name, message)
        self.assertEqual(self.rows(kept), rows)
        with TestClient(create_app(kept), base_url="http://127.0.0.1") as old:
            self.assertEqual(old.get("/api/state").json(), before)

    def test_each_restart_keeps_its_own_copy(self):
        for _ in range(3):
            self.act("restart")
        self.assertEqual(len(self.copies()), 3)

    def test_stale_tab_changes_nothing(self):
        stale = self.state()["revision"]
        self.act("sell")
        rows = self.rows(self.path)
        self.act("restart", status=409, revision=stale)
        self.assertEqual((self.rows(self.path), self.copies()), (rows, []))
        now = self.state()["revision"]
        self.act("restart")
        self.act("sell", status=409, revision=now)

    def test_failure_leaves_the_game_untouched(self):
        self.act("sell")
        rows, before = self.rows(self.path), self.state()
        command = {"store": 1, "revision": before["revision"]}
        for target, error in (("app.keep_copy", OSError), ("game.Game.open_store", RuntimeError)):
            with self.subTest(target), patch(target, side_effect=error("stop")):
                self.assertEqual(self.api.post("/api/restart", json=command).status_code, 500)
        self.assertEqual((self.rows(self.path), self.state()), (rows, before))


if __name__ == "__main__":
    unittest.main()

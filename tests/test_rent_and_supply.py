"""Поставка на следующее утро, аренда, налог, долг и сохранение прежней версии."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from fastapi.testclient import TestClient

from app import create_app
from game import tax


class DailyCosts(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "daily.sqlite3"
        self.api = self.enterContext(TestClient(create_app(self.path), base_url="http://127.0.0.1"))

    def state(self, store=1):
        return self.api.get("/api/state", params={"store": store}).json()

    def act(self, route, store=1, status=200, **fields):
        result = self.api.post("/api/" + route, json={
            "store": store, "revision": self.state()["revision"], **fields})
        self.assertEqual(result.status_code, status, result.text[:300])
        return result.json()

    def rows(self, **params):
        return self.api.get("/api/ledger", params=params).json()["rows"]

    def audit(self, store=1):
        return self.api.get("/api/audit", params={"store": store}).json()

    def sql(self, *commands):
        with closing(sqlite3.connect(self.path)) as db, db:
            for command in commands:
                db.execute(command)

    def broke(self):
        """Почти вся касса ушла в виноград, выручки нет: на аренду не хватает 600 ₽."""
        self.act("buy", sku="grape", qty=88)
        self.act("buy", sku="apple", qty=7)
        for _ in range(12):
            self.act("skip")
        self.assertEqual(self.state()["store"]["cash"], 210)
        return self.act("advance", days=1)

    def test_goods_arrive_next_morning(self):
        self.act("buy", sku="pear", qty=7)
        ordered = self.act("buy", sku="pear", qty=3)["state"]
        pear = ordered["stock"][2]
        self.assertEqual((pear["qty"], pear["coming"], ordered["store"]["cash"]), (6, 10, 17560 - 1900))
        self.assertEqual((self.audit()["coming_cost"], self.audit()["ok"]), (1900, True))
        for _ in range(12):
            self.act("skip")
        morning = self.act("advance", days=1)
        self.assertEqual(morning["delivery"], {"1": ["pear"]})
        pear = morning["state"]["stock"][2]
        self.assertEqual((pear["qty"], pear["coming"]), (16, 0))
        arrival = self.rows(kind="delivery", start=2, end=2)
        self.assertEqual([(r["units"], r["amount"], r["stock_after"]) for r in arrival], [(10, 0, 16)])
        self.assertTrue(self.audit()["ok"])

    def test_shortage_cannot_be_fixed_the_same_day(self):
        # Первой партии хватает на два дня. На третий без заказа полки пустеют.
        order = self.act("advance", days=2)["state"]["order"]
        while order["available"] >= order["qty"]:
            order = self.act("sell")["state"]["order"]
        self.act("buy", sku=order["sku"], qty=20)
        self.assertIn("на завтра", self.act("sell", status=422)["detail"])

    def test_first_batch_lasts_two_days(self):
        """В первый день можно только продавать. Ко второму вечеру игра уже просит заказать товар."""
        self.assertEqual(self.state()["came"], 0)
        day2 = self.act("advance", days=1)["state"]
        self.assertTrue(all(p["qty"] for p in day2["stock"]), "С первого дня должен остаться запас")
        self.assertGreater(day2["plan"]["units"], 0)
        self.act("sell")
        self.assertEqual((self.act("skip")["state"]["came"], self.state()["queue"]), (2, 10))
        day3 = self.act("advance", days=1)["state"]
        self.assertEqual((self.rows(kind="miss"), day3["came"]), ([], 0))
        self.act("advance", days=1)
        self.assertTrue(self.rows(kind="miss"), "Без заказа на третий день товара не хватает")

    def test_first_day_by_hand(self):
        s = self.act("advance", days=1)["state"]
        paid = {r["kind"]: (r["amount"], r["profit"], r["note"]) for r in self.rows(kind="dues")}
        revenue = self.api.get("/api/report?start=1&end=1").json()["totals"]["revenue"]
        self.assertEqual(paid["rent"], (-800, -800, "6 м² по 4\u00a0000\u00a0₽ в месяц"))
        self.assertEqual(paid["tax"][:2], (-tax(revenue), -tax(revenue)))
        self.assertEqual(s["store"]["cash"], 17560 + revenue - 800 - tax(revenue))
        self.assertEqual([tax(n) for n in (0, 8, 9, 500, 4500, 8325)], [0, 0, 1, 30, 270, 500])

    def test_rent_grows_with_business_and_branch_starts_tomorrow(self):
        self.act("auto", enabled=True, low=2, target=5)
        self.act("advance", days=1)
        self.act("grow")
        self.act("advance", days=7)
        self.act("grow")
        self.act("advance", days=2)
        rents = [(r["day"], -r["amount"]) for r in self.rows(kind="rent")]
        self.assertEqual(rents, [(d, 800 if d == 1 else 2000) for d in range(10, 0, -1)])
        self.assertEqual([r["day"] for r in self.rows(store=2, kind="rent")], [10])
        self.assertEqual({r["day"] for r in self.rows(store=2, kind="delivery")}, {10})
        self.assertTrue(self.audit()["ok"] and self.audit(2)["ok"])

    def test_unpaid_rent_becomes_debt_and_owner_can_help(self):
        s = self.broke()["state"]["store"]
        self.assertEqual((s["cash"], s["debt"], s["earned"], s["available"]), (0, 590, -800, 0))
        rent = self.rows(kind="rent")[0]
        self.assertEqual((rent["amount"], rent["profit"]), (-210, -800))
        self.assertIn("Не хватило 590\u00a0₽, записали в долг", rent["note"])
        self.assertTrue(self.audit()["ok"])
        report = self.api.get("/api/report").json()
        self.assertEqual((report["totals"]["rent"], report["totals"]["dues"], report["debt"]), (800, 210, 590))
        self.assertIn("долг", report["advice"][0]["text"])
        s = self.act("invest", amount=2000)["state"]["store"]
        self.assertEqual((s["cash"], s["debt"], s["earned"], s["available"]), (1410, 0, -800, 0))
        self.act("invest", status=422, amount=100)
        self.assertTrue(self.audit()["ok"])

    def test_debt_is_repaid_from_next_sales(self):
        self.broke()
        s = self.act("advance", days=1)["state"]["store"]
        self.assertEqual(s["debt"], 0)
        self.assertEqual([r["amount"] for r in self.rows(kind="debt")], [-590])
        self.assertTrue(self.audit()["ok"])

    def test_no_expansion_with_debt(self):
        self.act("advance", days=1)
        self.sql("UPDATE stores SET debt=1")
        self.assertIn("Сначала погасите долг", self.act("grow", status=422)["detail"])

    def test_simulation_stops_before_ruin(self):
        result = self.act("advance", days=60)
        self.assertIn("Симуляция остановлена", result["message"])
        self.assertIn("полки пусты", result["message"])
        self.assertLess(result["state"]["day"], 10)
        self.assertGreater(result["state"]["store"]["cash"], 10000)
        # Один день можно закрыть всегда, поэтому игра не застревает.
        self.act("advance", days=1)
        self.assertTrue(self.audit()["ok"])

    def test_audit_sees_changed_costs_and_orders(self):
        self.act("advance", days=1)
        self.act("buy", sku="apple", qty=4)
        self.assertTrue(self.audit()["ok"])
        with closing(sqlite3.connect(self.path)) as db:
            whole = db.serialize()
        for change in ("UPDATE ledger SET units=5 WHERE kind='delivery' AND sku='apple'",
                       "UPDATE ledger SET profit=-1 WHERE kind='tax'",
                       "UPDATE ledger SET kind='tax' WHERE kind='rent'",
                       "UPDATE orders SET units=5", "DELETE FROM orders",
                       "UPDATE stores SET debt=10"):
            with self.subTest(change=change):
                self.sql(change)
                self.assertFalse(self.audit()["ok"])
                with closing(sqlite3.connect(":memory:")) as src, closing(sqlite3.connect(self.path)) as dst:
                    src.deserialize(whole)
                    src.backup(dst)
        self.assertTrue(self.audit()["ok"])


class PreviousSave(unittest.TestCase):
    def test_old_game_is_kept_under_another_name(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = folder / "mandarin.sqlite3"
        for n, kept in enumerate(("mandarin-v1.sqlite3", "mandarin-v1-2.sqlite3")):
            path.unlink(missing_ok=True)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE game(id)")
                db.execute("INSERT INTO game VALUES(?)", (n,))
            before = path.read_bytes()
            with self.assertLogs("uvicorn.error", "WARNING") as log:
                with TestClient(create_app(path), base_url="http://127.0.0.1") as api:
                    self.assertEqual(api.get("/api/state").json()["day"], 1)
            self.assertIn(kept, log.output[0])
            self.assertEqual((folder / kept).read_bytes(), before)

    def test_newer_save_is_not_touched(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "future.sqlite3"
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE game(id)")
            db.execute("PRAGMA user_version=99")
        before = path.read_bytes()
        with self.assertRaises(RuntimeError), TestClient(create_app(path)):
            pass
        self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

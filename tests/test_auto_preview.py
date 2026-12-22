"""Предварительный расчёт автозаказа обязан совпадать с проводками. Числа посчитаны вручную."""
from pathlib import Path
import sqlite3
import tempfile
import unittest

from fastapi.testclient import TestClient

from app import create_app


class Shop(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "preview.sqlite3"
        self.api = self.enterContext(TestClient(create_app(self.path), base_url="http://127.0.0.1"))

    def state(self, store=1):
        return self.api.get("/api/state", params={"store": store}).json()

    def act(self, route, store=1, **fields):
        body = {"store": store, "revision": self.state(store)["revision"], **fields}
        result = self.api.post("/api/" + route, json=body)
        self.assertEqual(result.status_code, 200, result.text[:200])
        return result.json()["state"]


class AutoPreview(Shop):
    def preview(self, low, target, enabled=True, store=1):
        result = self.api.get("/api/auto/preview", params=dict(
            store=store, enabled=enabled, low=low, target=target))
        self.assertEqual(result.status_code, 200, result.text[:200])
        return result.json()

    def decisions(self, plan):
        return [(x["sku"], x["status"], x["want"], x["units"], x["missing"]) for x in plan["lines"]]

    def dump(self):
        db = sqlite3.connect(self.path)
        try:
            return list(db.iterdump())
        finally:
            db.close()

    def save_and_compare(self, low, target, store=1):
        """Сохраняем правило и сопоставляем план с новыми строками журнала."""
        plan = self.preview(low, target, store=store)
        db = sqlite3.connect(self.path)
        last = db.execute("SELECT MAX(id) FROM ledger").fetchone()[0]
        db.close()
        after = self.act("auto", store=store, enabled=True, low=low, target=target)
        db = sqlite3.connect(self.path)
        rows = db.execute("""SELECT sku, kind, units, amount, cash_after FROM ledger
                             WHERE id>? AND kind<>'rule' ORDER BY id""", (last,)).fetchall()
        db.close()
        planned = []
        for x in plan["lines"]:
            if x["units"]:
                planned.append((x["sku"], "auto", x["units"], -x["total"], x["cash_after"]))
            if x["short"]:
                planned.append((x["sku"], "blocked", x["short"], 0, x["cash_after"]))
        self.assertEqual(planned, rows)
        self.assertEqual(plan["cash_after"], after["store"]["cash"])
        self.assertEqual(plan["cash"] - plan["total"], plan["cash_after"])
        self.assertTrue(self.api.get("/api/audit", params={"store": store}).json()["ok"])
        return plan

    def test_shared_budget_from_start(self):
        """Ждём к вечеру 20, 8, 2 и 2 кг. На 80 + 92 + 98 + 98 кг денег нет, делим 16 760 ₽."""
        plan = self.save_and_compare(25, 100)
        self.assertEqual([(x["evening"], x["want"]) for x in plan["lines"]], [(20, 80), (8, 92), (2, 98), (2, 98)])
        self.assertTrue(all(x["status"] == "part" for x in plan["lines"][:2]))
        # 800 ₽ на вечернюю аренду правило не тратит, и на остаток нельзя купить даже килограмм яблок.
        self.assertEqual((plan["cash"], plan["reserve"]), (17560, 800))
        self.assertTrue(800 <= plan["cash_after"] < 800 + 90)

    def test_money_goes_where_a_ruble_earns_more(self):
        """Сначала закрываем вероятный спрос каждого товара и только потом копим лишнее."""
        plan = self.save_and_compare(14, 100)
        goals = {p["sku"]: p["goal"] for p in self.state()["stock"]}
        for x in plan["lines"]:
            self.assertGreaterEqual(x["evening"] + x["units"], goals[x["sku"]])

    def test_partial_lot_is_explained_in_journal(self):
        self.act("buy", sku="berry" if len(self.state()["stock"]) > 4 else "grape", qty=84)
        # 17 560 − 84 × 190 = 1 600 ₽, на заказ остаётся 800 ₽.
        plan = self.save_and_compare(2, 5)
        self.assertEqual(plan["cash"], 1600)
        self.assertLessEqual(plan["total"], 800)
        self.assertGreater(plan["total"], 800 - 90)
        note = self.api.get("/api/ledger", params={"kind": "blocked", "q": "груши"}).json()["rows"][0]["note"]
        self.assertIn("Остаток 6, к вечеру около 2. Цель на утро 9 кг. Не хватило", note)

    def test_threshold_is_inclusive(self):
        for _ in range(12):
            self.act("skip")
        # Очередь пуста: вечером останутся те же 14 кг яблок.
        apple = lambda low: self.preview(low, 40)["lines"][1]
        self.assertEqual((apple(13)["status"], apple(13)["units"]), ("enough", 0))
        self.assertEqual((apple(14)["status"], apple(14)["units"]), ("buy", 26))

    def test_disabled_rule_plans_nothing(self):
        plan = self.preview(14, 100, enabled=False)
        self.assertEqual({x["status"] for x in plan["lines"]}, {"off"})
        self.assertEqual((plan["total"], plan["cash_after"]), (0, 17560))
        self.assertEqual((plan["lines"][0]["low"], plan["lines"][0]["target"]), (14, 100))

    def test_preview_never_writes(self):
        before = self.dump()
        for low, target, enabled in ((14, 100, True), (0, 1, True), (3, 10, False)):
            self.preview(low, target, enabled)
        self.assertEqual(before, self.dump())

    def test_invalid_input(self):
        for bad in (dict(low=5, target=5), dict(low=9, target=3), dict(low=-1, target=5),
                    dict(low=3, target=201), dict(low="", target=10), dict(target=10),
                    dict(low="1.5", target=10)):
            result = self.api.get("/api/auto/preview", params={"store": 1, "enabled": True, **bad})
            self.assertEqual(result.status_code, 422, bad)
        absent = self.api.get("/api/auto/preview", params=dict(store=2, enabled=True, low=2, target=5))
        self.assertEqual(absent.status_code, 422)

    def test_other_window_between_preview_and_save(self):
        plan = self.preview(25, 100)
        self.act("sell")
        stale = dict(store=1, revision=plan["revision"], enabled=True, low=25, target=100)
        self.assertEqual(self.api.post("/api/auto", json=stale).status_code, 409)
        self.assertEqual(self.state()["store"]["auto"], 0)
        # Новый расчёт видит продажу: в кассе 18 060 ₽, к вечеру останется около 18 кг вместо 20.
        fresh = self.preview(25, 100)
        self.assertGreater(fresh["revision"], plan["revision"])
        self.assertEqual((fresh["cash"], fresh["lines"][0]["want"]), (18060, 82))

    def test_plan_matches_postings_after_learning_in_both_stores(self):
        self.act("auto", enabled=True, low=2, target=5)
        self.act("advance", days=1)
        self.act("grow")
        self.act("advance", days=7)
        # Прогноз мандаринов 14,33 и запас поднимают 2 → 5 до 22 → 23.
        orange = self.preview(2, 5)["lines"][0]
        self.assertEqual((orange["low"], orange["target"]), (22, 23))
        self.act("grow")
        self.save_and_compare(12, 60)
        self.save_and_compare(10, 25, store=2)


class ProfitBreakdown(Shop):
    """Себестоимость проданного в отобранных записях отдельно от оплаченных поставок."""

    def totals(self, **options):
        return self.api.get("/api/ledger", params=options).json()["totals"]

    def test_cost_of_sales_by_filter(self):
        self.act("sell")
        everything = self.totals()
        self.assertEqual((everything["purchases"], everything["cost_of_sales"], everything["profit"]),
                         (7440, 300, 200))
        supplies = self.totals(kind="buy")
        self.assertEqual((supplies["purchases"], supplies["cost_of_sales"], supplies["profit"]), (7440, 0, 0))
        nothing = self.totals(q="такого нет")
        self.assertEqual((nothing["n"], nothing["cost_of_sales"]), (0, 0))

    def test_expansion_and_day_nine(self):
        self.act("sell")
        self.act("buy", sku="apple", qty=10)
        self.act("auto", enabled=True, low=2, target=5)
        self.act("advance", days=1)
        self.act("grow")
        self.act("advance", days=7)
        fee = self.totals(kind="grow")
        self.assertEqual((fee["fees"], fee["cost_of_sales"], fee["profit"]), (3000, 0, -3000))
        t = self.totals()
        self.assertEqual((t["revenue"], t["cost_of_sales"], t["rent"], t["tax"], t["fees"], t["profit"]),
                         (71910, 43430, 14800, 4315, 3000, 6365))
        a = self.api.get("/api/audit").json()
        self.assertEqual((a["store"]["cash"], a["inventory_cost"], a["totals"]["funding"]), (18505, 12860, 25000))
        self.assertEqual((a["assets_plus_draws"], a["funding_plus_profit"]), (31365, 31365))


if __name__ == "__main__":
    unittest.main()

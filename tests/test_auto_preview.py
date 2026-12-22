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
        return [(x["sku"], x["status"], x["units"], x["total"], x["missing"]) for x in plan["lines"]]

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
        planned = [(x["sku"], "auto" if x["status"] == "buy" else "blocked", x["units"],
                    -x["total"] if x["status"] == "buy" else 0, x["cash_after"])
                   for x in plan["lines"] if x["units"]]
        self.assertEqual(planned, rows)
        self.assertEqual(plan["cash_after"], after["store"]["cash"])
        self.assertEqual(plan["cash"] - plan["total"], plan["cash_after"])
        self.assertTrue(self.api.get("/api/audit", params={"store": store}).json()["ok"])
        return plan

    def test_shared_budget_from_start(self):
        plan = self.save_and_compare(14, 100)
        self.assertEqual(self.decisions(plan), [
            ("orange", "buy", 86, 2064, 0),
            ("apple", "blocked", 88, 1408, 548),
            ("pear", "blocked", 92, 2576, 1716),
            ("grape", "blocked", 91, 3276, 2416),
        ])
        self.assertEqual((plan["cash"], plan["total"], plan["cash_after"]), (2924, 2064, 860))

    def test_refused_lot_does_not_stop_next_affordable_one(self):
        # 126 × 24 = 3 024 ₽ больше кассы, но 128 × 16 = 2 048 ₽ проходит.
        plan = self.save_and_compare(14, 140)
        self.assertEqual(self.decisions(plan)[:2], [
            ("orange", "blocked", 126, 3024, 100), ("apple", "buy", 128, 2048, 0)])
        self.assertEqual(plan["cash_after"], 876)
        refusal = self.api.get("/api/ledger", params={"kind": "blocked", "q": "мандарины"}).json()["rows"][0]
        self.assertEqual(refusal["note"], "Остаток 14 ≤ 14. Цель 140 шт. Не хватило денег на партию за 3024 ₽")

    def test_cash_for_exactly_one_lot(self):
        # 2 924 − 5 × 28 = 2 784 = 116 × 24.
        self.act("buy", sku="pear", qty=5)
        plan = self.save_and_compare(14, 130)
        self.assertEqual(self.decisions(plan)[0], ("orange", "buy", 116, 2784, 0))
        self.assertEqual(plan["cash_after"], 0)

    def test_threshold_is_inclusive(self):
        apple = lambda low: self.preview(low, 40)["lines"][1]
        self.assertEqual((apple(11)["status"], apple(11)["units"]), ("enough", 0))
        self.assertEqual((apple(12)["status"], apple(12)["units"]), ("buy", 28))

    def test_disabled_rule_plans_nothing(self):
        plan = self.preview(14, 100, enabled=False)
        self.assertEqual({x["status"] for x in plan["lines"]}, {"off"})
        self.assertEqual((plan["total"], plan["cash_after"]), (0, 2924))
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
        absent = self.api.get("/api/auto/preview", params=dict(store=2, enabled=True, low=3, target=10))
        self.assertEqual(absent.status_code, 422)

    def test_other_window_between_preview_and_save(self):
        plan = self.preview(14, 100)
        self.act("sell")
        stale = dict(store=1, revision=plan["revision"], enabled=True, low=14, target=100)
        self.assertEqual(self.api.post("/api/auto", json=stale).status_code, 409)
        self.assertEqual(self.state()["store"]["auto"], 0)
        # Новый расчёт видит продажу: 100 − 12 = 88 шт., касса 3 014 ₽.
        fresh = self.preview(14, 100)
        self.assertGreater(fresh["revision"], plan["revision"])
        self.assertEqual((fresh["cash"], fresh["lines"][0]["units"]), (3014, 88))

    def test_plan_matches_postings_after_learning_in_both_stores(self):
        self.act("auto", enabled=True, low=3, target=10)
        self.act("advance", days=1)
        self.act("grow")
        self.act("advance", days=7)
        # Прогноз мандаринов 13,56 поднимает 3 → 10 до 7 → 21.
        orange = self.preview(3, 10)["lines"][0]
        self.assertEqual((orange["low"], orange["target"]), (7, 21))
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
                         (1076, 48, 42))
        supplies = self.totals(kind="buy")
        self.assertEqual((supplies["purchases"], supplies["cost_of_sales"], supplies["profit"]), (1076, 0, 0))
        nothing = self.totals(q="такого нет")
        self.assertEqual((nothing["n"], nothing["cost_of_sales"]), (0, 0))

    def test_expansion_and_day_nine(self):
        self.act("sell")
        self.act("buy", sku="apple", qty=10)
        self.act("auto", enabled=True, low=3, target=10)
        self.act("advance", days=1)
        self.act("grow")
        self.act("advance", days=7)
        fee = self.totals(kind="grow")
        self.assertEqual((fee["fees"], fee["cost_of_sales"], fee["profit"]), (650, 0, -650))
        t = self.totals()
        self.assertEqual((t["revenue"], t["cost_of_sales"], t["fees"], t["profit"]), (20529, 11006, 650, 8873))
        a = self.api.get("/api/audit").json()
        self.assertEqual((a["store"]["cash"], a["inventory_cost"], a["totals"]["funding"]), (10941, 1932, 4000))
        self.assertEqual((a["assets_plus_draws"], a["funding_plus_profit"]), (12873, 12873))


if __name__ == "__main__":
    unittest.main()

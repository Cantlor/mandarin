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
            ("orange", "buy", 88, 13200, 0),
            ("apple", "blocked", 86, 7740, 2080),
            ("pear", "blocked", 94, 17860, 12200),
            ("grape", "blocked", 94, 17860, 12200),
        ])
        # 800 ₽ на вечернюю аренду правило не тратит: 7 740 − (6 460 − 800) = 2 080.
        self.assertEqual((plan["cash"], plan["reserve"], plan["total"], plan["cash_after"]), (19660, 800, 13200, 6460))

    def test_refused_lot_does_not_stop_next_affordable_one(self):
        # 128 × 150 = 19 200 ₽ не оставит денег на аренду, а 126 × 90 = 11 340 ₽ проходит.
        plan = self.save_and_compare(14, 140)
        self.assertEqual(self.decisions(plan)[:2], [
            ("orange", "blocked", 128, 19200, 340), ("apple", "buy", 126, 11340, 0)])
        self.assertEqual(plan["cash_after"], 8320)
        refusal = self.api.get("/api/ledger", params={"kind": "blocked", "q": "мандарины"}).json()["rows"][0]
        self.assertEqual(refusal["note"], "Остаток 12, порог 14. Цель 140 кг. Не хватило денег на партию за 19\u00a0200\u00a0₽")

    def test_cash_for_exactly_one_lot(self):
        # 19 660 − 14 × 190 − 800 = 16 200 = 108 × 150.
        self.act("buy", sku="pear", qty=14)
        plan = self.save_and_compare(14, 120)
        self.assertEqual(self.decisions(plan)[0], ("orange", "buy", 108, 16200, 0))
        self.assertEqual(plan["cash_after"], 800)

    def test_threshold_is_inclusive(self):
        apple = lambda low: self.preview(low, 40)["lines"][1]
        self.assertEqual((apple(13)["status"], apple(13)["units"]), ("enough", 0))
        self.assertEqual((apple(14)["status"], apple(14)["units"]), ("buy", 26))

    def test_disabled_rule_plans_nothing(self):
        plan = self.preview(14, 100, enabled=False)
        self.assertEqual({x["status"] for x in plan["lines"]}, {"off"})
        self.assertEqual((plan["total"], plan["cash_after"]), (0, 19660))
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
        plan = self.preview(14, 100)
        self.act("sell")
        stale = dict(store=1, revision=plan["revision"], enabled=True, low=14, target=100)
        self.assertEqual(self.api.post("/api/auto", json=stale).status_code, 409)
        self.assertEqual(self.state()["store"]["auto"], 0)
        # Новый расчёт видит продажу: 100 − 10 = 90 кг, касса 20 160 ₽.
        fresh = self.preview(14, 100)
        self.assertGreater(fresh["revision"], plan["revision"])
        self.assertEqual((fresh["cash"], fresh["lines"][0]["units"]), (20160, 90))

    def test_plan_matches_postings_after_learning_in_both_stores(self):
        self.act("auto", enabled=True, low=2, target=5)
        self.act("advance", days=1)
        self.act("grow")
        self.act("advance", days=7)
        # Прогноз мандаринов 13,49 поднимает 2 → 5 до 14 → 21.
        orange = self.preview(2, 5)["lines"][0]
        self.assertEqual((orange["low"], orange["target"]), (14, 21))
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
                         (5340, 300, 200))
        supplies = self.totals(kind="buy")
        self.assertEqual((supplies["purchases"], supplies["cost_of_sales"], supplies["profit"]), (5340, 0, 0))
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
                         (67410, 40720, 14800, 4045, 3000, 4845))
        a = self.api.get("/api/audit").json()
        self.assertEqual((a["store"]["cash"], a["inventory_cost"], a["totals"]["funding"]), (18485, 11360, 25000))
        self.assertEqual((a["assets_plus_draws"], a["funding_plus_profit"]), (29845, 29845))


if __name__ == "__main__":
    unittest.main()

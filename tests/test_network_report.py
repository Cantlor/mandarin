"""Отчёт за период, общий заказ, правило на всю сеть и переводы между кассами."""
from pathlib import Path
import sqlite3
import tempfile
import unittest

from fastapi.testclient import TestClient

from app import create_app


class NetworkReport(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "report.sqlite3"
        self.api = self.enterContext(TestClient(create_app(self.path), base_url="http://127.0.0.1"))

    def state(self, store=1):
        return self.api.get("/api/state", params={"store": store}).json()

    def act(self, route, store=1, status=200, **fields):
        data = {"store": store, "revision": self.state()["revision"], **fields}
        result = self.api.post("/api/" + route, json=data)
        self.assertEqual(result.status_code, status, result.text[:300])
        return result.json()

    def report(self, **params):
        return self.api.get("/api/report", params=params).json()

    def play(self, *, branch):
        self.act("sell")
        self.act("buy", sku="apple", qty=10)
        self.act("auto", enabled=True, low=2, target=5)
        self.act("advance", days=1)
        self.act("grow")
        self.act("advance", days=7)
        if branch:
            self.act("grow")
            self.act("advance", days=3)

    def audits(self):
        for store in self.state()["stores"]:
            result = self.api.get("/api/audit", params={"store": store["id"]}).json()
            self.assertTrue(result["ok"], result["errors"])

    def test_day_nine_matches_manual_calculation(self):
        self.play(branch=False)
        r = self.report(store=1)
        t = r["totals"]
        self.assertEqual((t["revenue"], t["cost_of_sales"], t["rent"], t["tax"], t["fees"], t["profit"]),
                         (71410, 43130, 14800, 4285, 3000, 6195))
        self.assertEqual((t["opening"], t["capital"], t["purchases"], t["dues"], t["closing"]),
                         (0, 25000, 55990, 19085, 18335))
        self.assertEqual(r["inventory_cost"], 12860)

    def test_every_breakdown_adds_up(self):
        self.play(branch=True)
        for params in ({}, {"store": 1}, {"store": 2}, {"start": 3, "end": 9}, {"store": 2, "start": 10, "end": 11}):
            with self.subTest(params):
                r = self.report(**params)
                t = r["totals"]
                for field in ("revenue", "cost_of_sales", "receipts", "lost", "passed", "lost_profit", "passed_profit", "purchases"):
                    for part in ("products", "days", "stores"):
                        self.assertEqual(sum(x[field] for x in r[part]), t[field], (part, field))
                for field in ("rent", "tax", "dues", "fees", "profit"):
                    for part in ("days", "stores"):
                        self.assertEqual(sum(x[field] for x in r[part]), t[field], (part, field))
                self.assertEqual(sum(p["profit"] for p in r["products"]) - t["fees"] - t["rent"] - t["tax"], t["profit"])
                self.assertEqual(t["opening"] + t["capital"] + t["transfers"] + t["revenue"] - t["purchases"]
                                 - t["dues"] - t["fees"] - t["withdrawals"], t["closing"])
        whole = self.report()
        self.assertEqual(whole["totals"]["transfers"], 0)
        self.assertEqual(whole["totals"]["closing"], sum(s["cash"] for s in self.state()["stores"]))

    def test_charts_add_up_to_totals(self):
        self.play(branch=True)
        for params in ({}, {"store": 2}, {"start": 3, "end": 10}):
            with self.subTest(params):
                r = self.report(**params)
                self.assertEqual(sum(x["profit"] for x in r["trend"]), r["totals"]["profit"])
                for x in r["stores"]:
                    self.assertEqual(sum(y["profit"] for y in r["trend"] if y["store"] == x["id"]), x["profit"])
                for p in r["products"]:
                    for key in ("profit", "revenue", "sold", "lost_profit", "passed_profit"):
                        self.assertEqual(sum(x[key] for x in r["mix"] if x["sku"] == p["sku"]), p[key], (p["sku"], key))

    def test_periods_join_without_gap(self):
        self.play(branch=False)
        first, second = self.report(start=1, end=4)["totals"], self.report(start=5, end=9)["totals"]
        whole = self.report()["totals"]
        self.assertEqual(first["closing"], second["opening"])
        self.assertEqual(first["profit"] + second["profit"], whole["profit"])
        self.assertEqual(self.api.get("/api/report?start=5&end=2").status_code, 422)
        self.assertEqual(self.api.get("/api/report?store=2").status_code, 422)

    def test_empty_shelves_reach_advice(self):
        self.act("advance", days=5)
        r = self.report()
        self.assertGreater(r["totals"]["lost_amount"], 0)
        self.assertIn("Из-за нехватки товара упущено", r["advice"][0]["text"])
        self.assertTrue(any("Автозаказ там выключен" in x["text"] for x in r["advice"]))

    def test_order_is_whole_or_nothing(self):
        old = self.state()
        error = self.act("order", status=422, lines={"orange": 10, "grape": 100})
        self.assertIn("Уменьшите заказ на", error["detail"])
        for lines in ({}, {"orange": 0}, {"orange": "5"}, {"lemon": 3}, {"orange": 5, "lemon": 3}):
            self.act("order", status=422, lines=lines)
        self.assertEqual(self.state(), old)
        result = self.act("order", lines={"grape": 5, "orange": 10})
        self.assertEqual(result["delivery"], {})
        self.assertEqual([p["coming"] for p in result["state"]["stock"]], [10, 0, 0, 5])
        self.assertEqual(result["state"]["store"]["cash"], 19660 - 1500 - 950)
        self.assertEqual(self.act("advance", days=1)["delivery"], {"1": ["orange", "grape"]})
        self.audits()

    def test_rule_for_whole_network(self):
        self.play(branch=True)
        plan = self.api.get("/api/auto/preview", params=dict(
            store=1, enabled=True, low=20, target=40, everywhere=True)).json()
        cash = [s["cash"] for s in self.state()["stores"]]
        self.act("auto", enabled=True, low=20, target=40, everywhere=True)
        after = self.state()["stores"]
        self.assertEqual([s["auto"] for s in after], [1, 1])
        self.assertEqual(cash[0] - after[0]["cash"], plan["total"])
        self.assertEqual(cash[1] - after[1]["cash"], plan["others"][0]["total"])
        self.assertGreater(plan["others"][0]["total"], 0)
        self.audits()

    def test_transfer_keeps_network_total_and_profit(self):
        self.act("transfer", status=422, amount=100)
        self.play(branch=True)
        old = self.state()
        self.act("transfer", status=422, amount=old["store"]["cash"] + 1)
        state = self.act("transfer", amount=500)["state"]
        self.assertEqual([s["cash"] for s in state["stores"]],
                         [old["stores"][0]["cash"] - 500, old["stores"][1]["cash"] + 500])
        self.assertEqual(state["store"]["earned"], old["store"]["earned"])
        self.act("transfer", store=2, amount=200)
        self.audits()
        # Подмена получателя при верных суммах касс не должна пройти сверку.
        db = sqlite3.connect(self.path)
        with db:
            db.execute("UPDATE ledger SET day=day-1 WHERE id=(SELECT MAX(id) FROM ledger WHERE kind='transfer_in')")
        db.close()
        self.assertFalse(self.api.get("/api/audit?store=1").json()["ok"])

    def test_journal_groups(self):
        self.play(branch=False)
        def kinds(kind):
            rows, page = set(), 1
            while True:
                data = self.api.get("/api/ledger", params={"kind": kind, "page": page}).json()
                rows |= {r["kind"] for r in data["rows"]}
                if page == data["pages"]:
                    return rows
                page += 1
        self.assertEqual(kinds("supply"), {"buy", "auto", "delivery"})
        self.assertEqual(kinds("dues"), {"rent", "tax"})
        self.assertEqual(kinds("money"), {"seed", "grow"})
        self.assertEqual(self.api.get("/api/ledger?kind=other").status_code, 422)


if __name__ == "__main__":
    unittest.main()

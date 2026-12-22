"""Проверки API и файловой SQLite без зависимости от запущенного сервера."""
import concurrent.futures
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from fastapi.testclient import TestClient

from app import create_app


class Market(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.sqlite3"
        self.client = self.enterContext(TestClient(create_app(self.path), base_url="http://127.0.0.1"))

    def state(self, store=1):
        return self.client.get("/api/state", params={"store": store}).json()

    def act(self, route, store=1, status=200, **fields):
        data = {"revision": self.state(store)["revision"], "store": store, **fields}
        result = self.client.post("/api/" + route, json=data)
        self.assertEqual(result.status_code, status, result.text[:300])
        return result.json().get("state")

    def auto(self, store=1):
        return self.act("auto", store=store, enabled=True, low=2, target=5)

    def audit(self, store=1):
        result = self.client.get("/api/audit", params={"store": store}).json()
        self.assertTrue(result["ok"], result["errors"])
        return result["totals"]

    def network(self):
        self.auto()
        self.act("advance", days=1)
        self.act("grow")
        self.act("advance", days=7)
        return self.act("grow")

    def test_initial_sale_and_balance(self):
        s = self.state()
        self.assertEqual((s["store"]["cash"], s["today"]["purchases"]), (19660, 5340))
        s = self.act("buy", sku="orange", qty=3)
        orange = s["stock"][0]
        self.assertEqual((s["store"]["cash"], orange["qty"], orange["coming"]), (19210, 12, 3))
        s = self.act("sell")
        self.assertEqual((s["store"]["cash"], s["stock"][0]["qty"]), (19710, 10))
        self.assertEqual((s["store"]["earned"], s["today"]["revenue"]), (200, 500))
        self.assertEqual(s["queue"], 11)
        self.audit()

    def test_rejects_bad_inputs_and_insufficient_funds(self):
        old = self.state()
        for sku, qty in (("orange", -1), ("orange", 0), ("orange", "3"), ("orange", True),
                         ("grape", 200), ("lemon", 4), ("unknown", 1)):
            self.act("buy", status=422, sku=sku, qty=qty)
        self.act("auto", enabled=True, low=5, target=5, status=422)
        self.act("advance", days=61, status=422)
        self.act("grow", status=422)
        self.assertEqual(old, self.state())

    def test_no_overselling_or_consuming_failed_order(self):
        self.act("advance", days=5)
        for _ in range(12):
            s = self.state()
            if s["order"]["available"] < s["order"]["qty"]:
                break
            self.act("sell")
        else:
            self.fail("Ожидался дефицит")
        self.act("sell", status=422)
        self.assertEqual(s, self.state())
        skipped = self.act("skip")
        self.assertEqual(skipped["store"]["cash"], s["store"]["cash"])
        self.assertEqual(skipped["queue"], s["queue"] - 1)
        self.assertTrue(any(p["history"][0]["sold"] < p["history"][0]["demand"] for p in s["stock"]))
        self.audit()

    def test_double_submit_under_concurrency(self):
        def close_order(_):
            return self.client.post("/api/sell", json={"store": 1, "revision": 0}).status_code
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(close_order, [1, 2])), [200, 409])
        self.assertEqual(self.state()["queue"], 11)
        self.assertEqual(self.audit()["revenue"], 500)

    def test_draw_only_earned_profit(self):
        self.act("withdraw", amount=1, status=422)
        for _ in range(7):
            self.act("sell")
        # 11 кг мандаринов, 2 кг яблок, 1 кг винограда: 1 330 ₽ валовой прибыли с 3 350 ₽ выручки.
        # Вечером уйдут 800 ₽ аренды и 201 ₽ налога, поэтому забрать можно 329 ₽.
        self.act("withdraw", amount=330, status=422)
        s = self.act("withdraw", amount=329)
        self.assertEqual(s["store"]["cash"], 19660 + 3350 - 329)
        self.assertEqual((s["store"]["wallet"], s["store"]["available"]), (329, 0))
        self.assertEqual(self.audit()["profit"], 1330)

    def test_auto_shortfall(self):
        cash = self.act("buy", sku="grape", qty=98)["store"]["cash"]
        self.assertEqual(cash, 1040)
        s = self.act("auto", enabled=True, low=26, target=200)
        # Винограда с учётом пути 100 кг, он выше порога. После 800 ₽ на аренду остаётся 240 ₽: один-два килограмма, остальное записано отказом.
        spent = cash - s["store"]["cash"]
        self.assertTrue(150 < spent <= 240, spent)
        refused = self.client.get("/api/ledger?kind=blocked").json()["rows"]
        self.assertEqual({r["amount"] for r in refused}, {0})
        self.assertEqual(sum(p["coming"] for p in s["stock"]) - 98 + sum(r["units"] for r in refused),
                         sum(200 - x for x in (6, 8, 2)))
        self.audit()

    def test_forecast_includes_skips_and_alters_order(self):
        for _ in range(12):
            self.act("skip")
        self.act("sell", status=422)
        self.auto()
        s = self.act("advance", days=1)
        for p in s["stock"]:
            h = p["history"][0]
            self.assertEqual(h["sold"], 0)
            # Стартовая оценка 12 × (pack + 1) / 2 / 4 весит как один день, поэтому берём среднее двух чисел.
            start = 12 * (p["pack"] + 1) / 2 / 4
            self.assertEqual(p["forecast"], max(1, round((start + h["demand"]) / 2, 2)))
            self.assertGreater(p["target"], p["forecast"])
        saved = self.act("adaptation/reset")
        self.assertEqual([(p["forecast"], p["target"], p["samples"]) for p in saved["stock"]],
                         [(6, 12, 0), (6, 12, 0), (4.5, 9, 0), (4.5, 9, 0)])
        self.assertEqual(saved["store"], s["store"])
        self.assertEqual(saved["stock"][0]["history"], s["stock"][0]["history"])
        self.assertEqual(saved["recent"][1:], s["recent"][:4])
        self.assertEqual(self.audit()["revenue"], 0)

    def test_new_shelf_before_first_offer(self):
        self.auto()
        self.act("advance", days=1)
        first = self.act("grow")
        self.assertEqual(len(first["stock"]), 6)
        second = self.act("advance", days=1)
        self.assertEqual(second["stock"][-1]["samples"], 0)
        third = self.act("advance", days=1)
        self.assertEqual(third["stock"][-1]["samples"], 1)

    def test_persist_on_restart(self):
        self.auto()
        self.act("advance", days=2)
        original = self.act("sell")
        # Новый экземпляр приложения заново выполняет инициализацию той же базы.
        with TestClient(create_app(self.path), base_url="http://127.0.0.1") as another:
            self.assertEqual(another.get("/api/state").json(), original)

    def test_filters_search_and_aggregate(self):
        self.auto()
        self.act("advance", days=10)
        def get(**opts):
            return self.client.get("/api/ledger", params=opts).json()

        one, two = get(kind="sale"), get(kind="sale", page=2)
        self.assertEqual(one["totals"], two["totals"])
        self.assertEqual(len(one["rows"]), 20)
        self.assertLess(two["rows"][0]["id"], one["rows"][-1]["id"])
        self.assertEqual(one["totals"]["revenue"], self.audit()["revenue"])
        apples = get(q="ЯБЛОК", start=1, end=1, kind="buy")
        self.assertEqual(apples["totals"]["purchases"], 1260)
        self.assertEqual(get(q="несуществующий товар")["totals"]["n"], 0)
        self.assertEqual(self.client.get("/api/ledger?start=4&end=2").status_code, 422)

    def test_expansion_transfer_and_store_independence(self):
        first = self.network()
        self.assertEqual(first["level"], 3)
        second = self.state(2)
        self.assertEqual((second["store"]["cash"], second["store"]["auto"]), (2060, 0))
        self.assertEqual((second["queue"], second["order"], second["store"]["opened"]), (0, None, 10))
        self.assertEqual(self.audit()["funding"] + self.audit(2)["funding"], 25000)
        first = self.act("advance", days=1)
        self.assertEqual(self.state(2)["queue"], 24)
        self.act("sell", store=2)
        self.assertEqual(self.state()["store"], first["store"])
        self.act("grow", status=422)
        self.audit(2)

    def test_rollback_if_journal_write_fails(self):
        original = self.state()
        with sqlite3.connect(self.path) as db:
            db.execute("""CREATE TRIGGER fail BEFORE INSERT ON ledger
                          BEGIN SELECT RAISE(ABORT,'test'); END""")
        db.close()
        with self.assertRaises(sqlite3.IntegrityError):
            self.act("sell")
        self.assertEqual(original, self.state())

    def test_audit_detects_discrepancy(self):
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE stock SET qty=qty+1 WHERE sku='orange'")
        db.close()
        result = self.client.get("/api/audit").json()
        self.assertFalse(result["ok"])
        self.assertIn("Мандарины", result["errors"][0])

    def test_screenshot_walkthrough(self):
        self.act("sell")
        self.act("buy", sku="apple", qty=10)
        self.auto()
        self.act("advance", days=1)
        self.act("grow")
        day9 = self.act("advance", days=7)
        self.assertEqual(day9["day"], 9)
        total = self.audit()
        self.assertEqual((total["n"], total["revenue"], total["net"]), (281, 71410, 18335))
        orange = day9["stock"][0]
        self.assertEqual((orange["forecast"], orange["low"], orange["target"]), (14.33, 22, 23))
        self.act("grow")
        self.assertEqual((self.audit()["net"], self.audit(2)["net"]), (4335, 2060))

    def test_same_queue_after_forecast_reset(self):
        """Меняется размер автопоставки, а спрос и прежние проводки остаются теми же."""
        self.act("sell")
        self.act("buy", sku="apple", qty=10)
        self.auto()
        self.act("advance", days=1)
        self.act("grow")
        before = self.act("advance", days=7)
        self.assertEqual(before["day"], 9)
        other = self.path.with_name("reset.sqlite3")
        with closing(sqlite3.connect(self.path)) as src, closing(sqlite3.connect(other)) as dst:
            src.backup(dst)
            old = src.execute("SELECT * FROM ledger ORDER BY id").fetchall()

        with TestClient(create_app(other), base_url="http://127.0.0.1") as second:
            command = {"store": 1, "revision": before["revision"]}
            reset = second.post("/api/adaptation/reset", json=command).raise_for_status().json()["state"]
            self.assertEqual(reset["store"], before["store"])
            for left, right in zip(before["stock"], reset["stock"], strict=True):
                for key in ("sku", "qty", "history"):
                    self.assertEqual(left[key], right[key])
            second.post("/api/advance", json={"store": 1, "revision": reset["revision"],
                                              "days": 1}).raise_for_status()
            self.assertTrue(second.get("/api/audit").json()["ok"])
        self.act("advance", days=1)
        self.audit()

        def day_nine(path):
            with closing(sqlite3.connect(path)) as db:
                previous = db.execute("SELECT * FROM ledger WHERE id<=? ORDER BY id", (old[-1][0],))
                self.assertEqual(previous.fetchall(), old)
                orders = db.execute("""SELECT note, sku, units FROM ledger WHERE day=9
                                       AND kind IN ('sale','miss','skip') ORDER BY id""").fetchall()
                lots = db.execute("""SELECT units FROM ledger WHERE day=9 AND kind='auto'
                                     AND sku='orange' ORDER BY id""").fetchall()
                return orders, [row[0] for row in lots]

        orders, learned_lots = day_nine(self.path)
        same_orders, reset_lots = day_nine(other)
        self.assertEqual(orders, same_orders)
        self.assertEqual([qty for _, sku, qty in orders if sku == "orange"], [3, 1, 3, 1, 3, 2])
# Осталось 10 кг из 23. С историей (129 + 13) / 10 = 14,2, цель 22. После сброса (8 + 13) / 2 = 10,5, цель 18.
        self.assertEqual((learned_lots, reset_lots), ([12], [8]))
        print("Day 9, same queue: 12 kg of mandarins with forecast, 8 after reset.")

    def test_delivery_names_goods_brought_by_command(self):
        def delivery(route, store=1, **fields):
            data = {"revision": self.state()["revision"], "store": store, **fields}
            result = self.client.post("/api/" + route, json=data)
            self.assertEqual(result.status_code, 200, result.text[:300])
            return result.json()["delivery"]
        self.assertEqual(delivery("buy", sku="pear", qty=2), {})
        self.assertEqual(delivery("sell"), {})
        self.assertEqual(delivery("auto", enabled=True, low=1, target=2), {})
        self.act("auto", enabled=False, low=2, target=5)
        self.assertEqual(delivery("advance", days=1), {"1": ["orange", "apple", "pear", "grape"]})

    def test_delivery_on_opening_branch(self):
        self.auto()
        self.act("advance", days=1)
        self.act("grow")
        self.act("advance", days=7)
        self.act("grow")
        result = self.client.post("/api/advance", json={"revision": self.state()["revision"], "store": 1, "days": 1})
        self.assertEqual(result.json()["delivery"]["2"],
                         ["orange", "apple", "pear", "grape", "berry", "lemon"])

    def test_large_run(self):
        self.network()
        self.auto(2)
        self.act("advance", days=60)
        a, b = self.audit(), self.audit(2)
        self.assertGreater(a["n"] + b["n"], 3000)
        self.assertEqual(self.state(2)["day"], self.state()["day"])
        print(f"60 days, both stores: {a['n'] + b['n']} total rows, cash {a['net']} + {b['net']} RUB")

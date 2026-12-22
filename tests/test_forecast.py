"""Математика заказа. Ожидания посчитаны без функций игры: по формулам, перебором или случайной проверкой."""
from math import sqrt
from pathlib import Path
import random
import tempfile
import unittest

from fastapi.testclient import TestClient

from app import create_app
import forecast as f


def visitors(rng, chance, customers=24, pack=3):
    return sum(rng.randint(1, pack) for _ in range(customers) if rng.random() < chance)


class Formulas(unittest.TestCase):
    def test_start_and_first_days_by_hand(self):
        # 12 покупателей по 2 кг на 4 товара = 6 кг. Разброс чеков 6 × 7/3 = 14.
        self.assertEqual(f.first_guess(12, 3, 4), 6)
        empty = f.predict([], 6, 3)
        self.assertEqual((empty["forecast"], empty["sigma"]), (6, round(sqrt(14), 2)))
        # Старт весит как один день: (6 + 10 + 14) / 3 = 10. Ошибка второго дня 14 − 8 = 6.
        two = f.predict([10, 14], 6, 3)
        self.assertEqual(two["forecast"], 10)
        self.assertEqual(two["sigma"], round(sqrt((5 * 10 * 7 / 3 + 36) / 6), 2))

    def test_service_level_is_the_most_profitable(self):
        """Перебираем запас и сравниваем с ответом формулы на том же распределении."""
        cost, price, tax, mean, sigma = 150, 250, 6, 14, 5
        short, extra = 250 * 0.94 - 150, 150 * 0.05
        rng = random.Random(1)
        days = [rng.gauss(mean, sigma) for _ in range(40000)]
        def loss(stock):
            return sum(short * max(0, d - stock) + extra * max(0, stock - d) for d in days) / len(days)
        best = min(range(10, 30), key=loss)
        exact = mean + f.NORMAL.inv_cdf(f.service(cost, price, tax)) * sigma
        self.assertAlmostEqual(f.service(cost, price, tax), short / (short + extra))
        self.assertLessEqual(abs(best - exact), 1)
        self.assertEqual(f.goal(mean, sigma, f.service(cost, price, tax)), 21)

    def test_expected_sales_match_random_days(self):
        rng = random.Random(2)
        for stock in (5, 14, 25):
            seen = sum(min(stock, max(0, rng.gauss(14, 5))) for _ in range(40000)) / 40000
            self.assertAlmostEqual(f.expected_sales(14, 5, stock), seen, delta=0.1)

    def test_no_look_ahead(self):
        """Прогноз на день не меняется, если подменить всё, что было после."""
        for method in f.METHODS.values():
            self.assertEqual(f.errors(method, [5, 9, 4], 6), f.errors(method, [5, 9, 4, 80], 6)[:3])

    def test_method_changes_only_for_a_reason(self):
        steady = shifted = 0
        main = next(iter(f.METHODS))
        for seed in range(60):
            rng = random.Random(seed)
            past = [visitors(rng, 0.26) for _ in range(20)]
            steady += f.predict(past, 8, 3)["method"] != main
            past += [visitors(rng, 0.8) for _ in range(6)]
            shifted += f.predict(past, 8, 3)["method"] != main
        self.assertLessEqual(steady, 3)
        self.assertGreaterEqual(shifted, 40)

    def test_money_is_shared_best_way(self):
        """Жадное деление против полного перебора на двух товарах с равной ценой килограмма."""
        wishes = [dict(want=9, have=2, cost=100, price=180, forecast=6, sigma=2.5),
                  dict(want=9, have=0, cost=100, price=150, forecast=5, sigma=3)]
        def gain(given):
            total = 0
            for p, n in zip(wishes, given):
                short, extra = f.stakes(p["cost"], p["price"], 6)
                demand = f.NormalDist(p["forecast"], p["sigma"])
                total += sum((short + extra) * (1 - demand.cdf(p["have"] + k - 0.5)) - extra for k in range(1, n + 1))
            return total
        best = max(((a, 7 - a) for a in range(8)), key=gain)
        self.assertEqual(tuple(f.share_out(wishes, 700, 6)), best)
        self.assertEqual(f.share_out(wishes, 99, 6), [0, 0])


class Game(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "plan.sqlite3"
        self.api = self.enterContext(TestClient(create_app(path), base_url="http://127.0.0.1"))

    def state(self, store=1):
        return self.api.get("/api/state", params={"store": store}).json()

    def act(self, route, store=1, **fields):
        result = self.api.post("/api/" + route, json={"store": store, "revision": self.state()["revision"], **fields})
        self.assertEqual(result.status_code, 200, result.text[:300])
        return result.json()["state"]

    def report(self, **params):
        return self.api.get("/api/report", params=params).json()

    def test_order_counts_the_rest_of_today(self):
        orange, plan = self.state()["stock"][0], self.state()["plan"]["lines"][0]
        # В очереди весь дневной спрос, 6 кг. Из 12 останется 6, на утро нужно 12.
        self.assertEqual((orange["evening"], orange["goal"], plan["units"]), (6, 12, 6))
        for _ in range(12):
            s = self.act("skip")
        self.assertEqual((s["stock"][0]["evening"], s["plan"]["lines"][0]["units"]), (12, 0))

    def test_recommended_order_equals_automatic_one(self):
        lines = {x["sku"]: x["units"] for x in self.state()["plan"]["lines"] if x["units"]}
        self.act("auto", enabled=True, low=2, target=5)
        rows = self.api.get("/api/ledger?kind=auto").json()["rows"]
        self.assertEqual({r["sku"]: r["units"] for r in rows}, lines)
        self.assertEqual(self.state()["plan"]["total"], 0)

    def test_growth_scales_forecast_to_new_queue(self):
        self.act("auto", enabled=True, low=2, target=5)
        old = self.act("advance", days=1)["stock"][0]
        new = self.act("grow")["stock"][0]
        # Спрос 14 кг у 12 покупателей = 28 кг у 24. Старт теперь 24 × 2 / 6 = 8.
        self.assertEqual((old["history"][0]["demand"], old["forecast"], new["forecast"]), (14, 10, 18))

    def test_every_lost_customer_is_known(self):
        first = self.state()["order"]
        self.act("skip")
        for _ in range(60):
            order = self.state()["order"]
            if not order:
                self.act("advance", days=1)
            elif order["available"] < order["qty"]:
                break
            else:
                self.act("sell")
        self.act("skip")
        r = self.report()
        t, gone = r["totals"], r["gone"]
        self.assertEqual((t["lost"], t["passed"], len(gone)), (1, 1, 2))
        empty, passed = gone
        self.assertEqual((passed["buyer"], passed["sku"], passed["units"], passed["short"]), ("Соня", "orange", 2, 0))
        self.assertEqual((first["buyer"], first["qty"]), ("Соня", 2))
        # 2 кг: наценка 2 × (250 − 150) = 200, налог 6% с 500 = 30.
        self.assertEqual((passed["profit"], t["passed_profit"], t["passed_amount"]), (170, 170, 500))
        self.assertEqual((empty["buyer"], empty["sku"], empty["units"], empty["stock_after"], empty["short"]),
                         (order["buyer"], order["sku"], order["qty"], order["available"], 1))
        self.assertEqual(t["lost_profit"], empty["profit"])

    def test_analytics_of_each_store(self):
        self.act("auto", enabled=True, low=2, target=5)
        self.act("advance", days=1)
        self.act("grow")
        self.act("advance", days=7)
        self.act("grow")
        self.act("advance", days=2)
        whole = self.report()
        self.assertEqual([s["name"] for s in whole["stores"]], ["У парка", "У реки"])
        for s in whole["stores"]:
            one = self.report(store=s["id"])
            self.assertEqual({x["store"] for x in one["gone"]} | {s["id"]}, {s["id"]})
            self.assertEqual((one["totals"]["lost_profit"], one["stores"][0]["plan"]), (s["lost_profit"], s["plan"]))
            self.assertEqual(s["plan"]["customers"], 24)
            self.assertLessEqual(s["plan"]["sales"], s["plan"]["demand"])
            self.assertGreater(s["accuracy"]["error"], 0)
        self.assertEqual(whole["stores"][1]["plan"]["lines"], self.state(2)["plan"]["lines"])


if __name__ == "__main__":
    unittest.main()

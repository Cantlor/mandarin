"""Одна команда меняет состояние и пишет журнал в одной транзакции."""
from contextlib import contextmanager
from math import ceil
from pathlib import Path
import random
import sqlite3

SCHEMA = Path(__file__).with_name("schema.sql")
NAMES = ("Соня", "Лёша", "Мила", "Тимур", "Даша", "Илья", "Вера", "Саша")
STEPS = {
    1: dict(goal=10, fee=650, capital=0, title="Открыть магазин"),
    2: dict(goal=40, fee=1250, capital=2000, title="Открыть филиал"),
}
INITIAL = 6
ALPHA = 0.4


class RuleError(ValueError):
    pass


@contextmanager
def transaction(path, write=False):
    connection = sqlite3.connect(path, timeout=15, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.create_function("fold", 1, str.casefold)
    try:
        connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize(path):
    db = sqlite3.connect(path, timeout=15)
    try:
        db.executescript(SCHEMA.read_text(encoding="utf-8"))
    finally:
        db.close()
    with transaction(path, True) as db:
        if not db.execute("SELECT 1 FROM game").fetchone():
            db.execute("INSERT INTO game VALUES(1,1,1,0)")
            Game(db).open_store(1)


def limits(store, forecast):
    # Держим запас минимум на полдня, пополняем минимум на полтора.
    low = max(store["low"], ceil(forecast / 2))
    target = max(store["target"], ceil(1.5 * forecast))
    return low, max(target, low + 1)


class Game:
    def __init__(self, db):
        self.db = db
        g = self.one("SELECT * FROM game")
        self.day, self.level, self.revision = g["day"], g["level"], g["revision"]

    def rows(self, sql, *values):
        return [dict(r) for r in self.db.execute(sql, values)]

    def one(self, sql, *values):
        row = self.db.execute(sql, values).fetchone()
        if row is None:
            raise RuleError("Запись не найдена. Обновите страницу.")
        return dict(row)

    def store(self, sid):
        return self.one("SELECT * FROM stores WHERE id=?", sid)

    def stock(self, sid):
        rows = self.rows("""SELECT p.*, s.qty, s.forecast, s.samples
                             FROM stock s JOIN products p USING(sku)
                             WHERE s.store=? ORDER BY p.rowid""", sid)
        s = self.store(sid)
        for p in rows:
            p["low"], p["target"] = limits(s, p["forecast"])
        return rows

    def post(self, sid, kind, amount, note, *, sku=None, units=0, unit_price=0,
             movement=0, profit=0):
        """Единственная операция проведения. Сохраняем цены и остатки на момент записи."""
        balance = self.store(sid)["cash"] + amount
        if balance < 0:
            raise RuleError(f"В кассе не хватает {-balance} ₽. Деньги не списаны.")
        after = None
        if sku is not None:
            row = self.one("SELECT qty FROM stock WHERE store=? AND sku=?", sid, sku)
            after = row["qty"] + movement
            if after < 0:
                raise RuleError("Товара недостаточно. Пополните запас или пропустите заказ.")
            if movement:
                self.db.execute("UPDATE stock SET qty=? WHERE store=? AND sku=?", (after, sid, sku))
        self.db.execute("""UPDATE stores SET cash=?, earned=earned+?, served=served+?,
                           wallet=wallet+? WHERE id=?""",
                        (balance, profit, int(kind == "sale"), -amount if kind == "draw" else 0, sid))
        self.db.execute("""INSERT INTO ledger(day,store,kind,sku,units,unit_price,movement,
                           stock_after,amount,cash_after,profit,note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (self.day, sid, kind, sku, units, unit_price, movement, after,
                         amount, balance, profit, note))

    def open_store(self, sid):
        first = sid == 1
        self.db.execute("INSERT INTO stores(id,name) VALUES(?,?)",
                        (sid, "У парка" if first else "У реки"))
        if first:
            self.post(sid, "seed", 4000, "Стартовый капитал")
        else:
            self.post(sid, "transfer_in", STEPS[2]["capital"], "Из точки «У парка»")
        self.unlock(sid)
        quantities = [14, 12, 8, 9] if first else [10, 10, 8, 8, 6, 6]
        for p, qty in zip(self.stock(sid), quantities):
            self.buy(sid, p["sku"], qty, note="Первая поставка")
        self.new_queue(sid)

    def unlock(self, sid):
        self.db.execute("""INSERT OR IGNORE INTO stock(store,sku,forecast)
                           SELECT ?,sku,? FROM products WHERE tier<=?""", (sid, INITIAL, self.level))

    def new_queue(self, sid):
        rng = random.Random(811 * self.day + 37 * sid)
        products = [p["sku"] for p in self.stock(sid)]
        portraits = []
        for j in range(12 if self.level == 1 else 24):
            avatar, sku, qty = rng.randrange(len(NAMES)), rng.choice(products), rng.randint(1, 4)
            if (sid, self.day, j) == (1, 1, 0):
                avatar, sku, qty = 0, "orange", 2
            if (sid, self.day) == (1, 1) and j < 4:
                avatar = (0, 3, 5, 2)[j]
            while avatar in portraits[-3:]:
                avatar = (avatar + 1) % len(NAMES)
            portraits.append(avatar)
            self.db.execute("INSERT INTO queue VALUES(?,?,?,?,?,?)",
                            (sid, j + 1, NAMES[avatar], avatar, sku, qty))

    def buy(self, sid, sku, qty, *, automatic=False, note="Поставка вручную"):
        p = self.one("""SELECT cost,title FROM stock JOIN products USING(sku)
                        WHERE store=? AND sku=?""", sid, sku)
        if qty <= 0:
            raise RuleError("Укажите положительное количество.")
        total = p["cost"] * qty
        if automatic and self.store(sid)["cash"] < total:
            self.post(sid, "blocked", 0, f"{note}. Не хватило денег на партию за {total} ₽",
                      sku=sku, units=qty, unit_price=p["cost"])
            return False
        self.post(sid, "auto" if automatic else "buy", -total, note, sku=sku,
                  units=qty, unit_price=p["cost"], movement=qty)
        return True

    def replenish(self, sid, only=None):
        if not self.store(sid)["auto"]:
            return 0
        count = 0
        for p in self.stock(sid):
            if (only is None or p["sku"] == only) and p["qty"] <= p["low"]:
                reason = f"Остаток {p['qty']} ≤ {p['low']}. Цель {p['target']} шт."
                count += self.buy(sid, p["sku"], p["target"] - p["qty"],
                                  automatic=True, note=reason)
        return count

    def next_order(self, sid):
        row = self.db.execute("""SELECT q.*, p.title, p.price, p.cost, s.qty available
                                 FROM queue q JOIN products p USING(sku)
                                 JOIN stock s USING(store,sku)
                                 WHERE q.store=? ORDER BY ticket LIMIT 1""", (sid,)).fetchone()
        return dict(row) if row else None

    def serve(self, sid, *, skip=False, simulation=False):
        order = self.next_order(sid)
        if not order:
            raise RuleError("Очередь закончилась. Начните следующий день.")
        qty, price, sku = order["qty"], order["price"], order["sku"]
        missed = simulation and order["available"] < qty
        sold = not (skip or missed)
        kind = "sale" if sold else ("miss" if missed else "skip")
        self.post(sid, kind, qty * price if sold else 0, order["buyer"],
                  sku=sku, units=qty, unit_price=price, movement=-qty if sold else 0,
                  profit=(price - order["cost"]) * qty if sold else 0)
        self.db.execute("DELETE FROM queue WHERE store=? AND ticket=?", (sid, order["ticket"]))
        if sold:
            self.replenish(sid, sku)
        return sold

    def learn(self, sid):
        # Невыполненные запросы тоже отражают спрос. Данные продаж не переписываем.
        rows = self.rows("""SELECT sku,SUM(units) demand, -SUM(movement) sold
                            FROM ledger WHERE day=? AND store=? AND kind IN ('sale','skip','miss')
                            GROUP BY sku""", self.day, sid)
        totals = {r["sku"]: r for r in rows}
        # После расширения новая очередь появится лишь завтра.
        # Сегодня клубника и лимоны ещё не предлагались ни одному покупателю.
        upgraded_today = self.db.execute(
            "SELECT 1 FROM ledger WHERE store=? AND day=? AND kind='grow' AND note=?",
            (sid, self.day, STEPS[1]["title"])
        ).fetchone()
        for p in self.stock(sid):
            if upgraded_today and p["tier"] == 2:
                continue
            r = totals.get(p["sku"], {"demand": 0, "sold": 0})
            prediction = round((1 - ALPHA) * p["forecast"] + ALPHA * r["demand"], 2)
            prediction = max(1, min(60, prediction))
            self.db.execute("INSERT INTO observations VALUES(?,?,?,?,?,?,?)",
                            (sid, p["sku"], self.day, r["demand"], r["sold"], p["forecast"], prediction))
            self.db.execute("""UPDATE stock SET forecast=?,samples=samples+1
                               WHERE store=? AND sku=?""", (prediction, sid, p["sku"]))

    def advance(self, days):
        ids = [s["id"] for s in self.rows("SELECT id FROM stores ORDER BY id")]
        sold = missed = 0
        for _ in range(days):
            for sid in ids:
                while self.next_order(sid):
                    if self.serve(sid, simulation=True):
                        sold += 1
                    else:
                        missed += 1
                self.learn(sid)
            self.day += 1
            self.db.execute("UPDATE game SET day=?", (self.day,))
            for sid in ids:
                self.replenish(sid)
                self.new_queue(sid)
        return f"День {self.day}. Продаж за прогон: {sold}. Без товара ушли: {missed}."

    def withdraw(self, sid, amount):
        s = self.store(sid)
        if amount <= 0 or amount > min(s["cash"], s["earned"] - s["wallet"]):
            raise RuleError("Вывод ограничен кассой и ещё не выведенной прибылью.")
        self.post(sid, "draw", -amount, "В личный кошелёк игрока")

    def grow(self):
        s = self.store(1)
        step = STEPS.get(self.level)
        if not step or s["served"] < step["goal"] or s["cash"] < step["fee"] + step["capital"]:
            raise RuleError("Пока не выполнены условия расширения.")
        self.post(1, "grow", -step["fee"], step["title"], profit=-step["fee"])
        self.level += 1
        self.db.execute("UPDATE game SET level=?", (self.level,))
        if self.level == 2:
            self.unlock(1)
            self.replenish(1)
            return "Магазин открыт. Добавлены клубника и лимоны. Завтра придут 24 покупателя."
        self.post(1, "transfer_out", -step["capital"], "В точку «У реки»")
        self.open_store(2)
        return "Сеть открыта. У филиала своя касса, склад и настройки заказа."

    def set_rule(self, sid, enabled, low, target):
        if not 0 <= low < target <= 200:
            raise RuleError("Запас должен быть выше порога и не больше 200 шт.")
        self.db.execute("UPDATE stores SET auto=?,low=?,target=? WHERE id=?", (enabled, low, target, sid))
        note = f"Автозаказ включён. Минимумы: порог {low}, запас {target}" if enabled else "Автозаказ выключен"
        self.post(sid, "rule", 0, note)
        return self.replenish(sid)

    def reset_forecast(self, sid):
        self.db.execute("UPDATE stock SET forecast=?,samples=0 WHERE store=?", (INITIAL, sid))
        self.post(sid, "reset", 0, f"Прогноз снова {INITIAL} шт. для каждого товара")

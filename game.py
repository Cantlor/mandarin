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


def check_rule(low, target):
    if not 0 <= low < target <= 200:
        raise RuleError("Запас должен быть выше порога и не больше 200 шт.")


def plan_orders(products, cash):
    """Решает, какие партии купить. Касса общая, позиции идут в порядке каталога.

    Чистая функция. По ней строится предварительный расчёт и проводится автозаказ.
    """
    plan = []
    for p in products:
        units = p["target"] - p["qty"] if p["qty"] <= p["low"] else 0
        total = units * p["cost"]
        missing = max(0, total - cash)
        status = "enough" if not units else "blocked" if missing else "buy"
        if status == "buy":
            cash -= total
        plan.append(dict(sku=p["sku"], title=p["title"], qty=p["qty"], low=p["low"],
                         target=p["target"], cost=p["cost"], units=units, total=total,
                         status=status, missing=missing, cash_after=cash))
    return plan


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

    def stock(self, sid, rule=None):
        rows = self.rows("""SELECT p.*, s.qty, s.forecast, s.samples, s.first_offered
                             FROM stock s JOIN products p USING(sku)
                             WHERE s.store=? ORDER BY p.rowid""", sid)
        rule = rule or self.store(sid)
        for p in rows:
            p["low"], p["target"] = limits(rule, p["forecast"])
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

    def unlock(self, sid, *, tomorrow=False):
        # Расширение добавляет полки сразу, покупателей новых товаров — со следующего дня.
        first_day = self.day + int(tomorrow)
        self.db.execute("""INSERT OR IGNORE INTO stock(store,sku,forecast,first_offered)
                           SELECT ?,sku,?,? FROM products WHERE tier<=?""",
                        (sid, INITIAL, first_day, self.level))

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

    def buy(self, sid, sku, qty, *, note="Поставка вручную"):
        p = self.one("""SELECT cost,title FROM stock JOIN products USING(sku)
                        WHERE store=? AND sku=?""", sid, sku)
        if qty <= 0:
            raise RuleError("Укажите положительное количество.")
        self.post(sid, "buy", -p["cost"] * qty, note, sku=sku,
                  units=qty, unit_price=p["cost"], movement=qty)

    def replenish(self, sid, only=None):
        store = self.store(sid)
        if not store["auto"]:
            return
        products = [p for p in self.stock(sid, store) if only in (None, p["sku"])]
        for order in plan_orders(products, store["cash"]):
            if not order["units"]:
                continue
            reason = f"Остаток {order['qty']} ≤ {order['low']}. Цель {order['target']} шт."
            fields = dict(sku=order["sku"], units=order["units"], unit_price=order["cost"])
            if order["status"] == "buy":
                self.post(sid, "auto", -order["total"], reason, movement=order["units"], **fields)
            else:
                self.post(sid, "blocked", 0,
                          f"{reason} Не хватило денег на партию за {order['total']} ₽", **fields)

    def preview_rule(self, sid, enabled, low, target, everywhere=False):
        """Что сделает set_rule в этой версии игры. Только чтение."""
        check_rule(low, target)
        cash = self.store(sid)["cash"]
        lines = plan_orders(self.stock(sid, dict(low=low, target=target)), cash)
        if not enabled:
            for line in lines:
                line.update(status="off", units=0, total=0, missing=0, cash_after=cash)
        after = lines[-1]["cash_after"]
        others = []
        for store in self.rows("SELECT id,name FROM stores WHERE id<>?", sid) if everywhere else ():
            plan = self.preview_rule(store["id"], enabled, low, target)
            others.append(dict(name=store["name"], total=plan["total"], cash_after=plan["cash_after"],
                               blocked=sum(p["status"] == "blocked" for p in plan["lines"])))
        return dict(others=others, revision=self.revision, day=self.day, enabled=enabled, lines=lines,
                    cash=cash, total=cash - after, cash_after=after)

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
        for p in self.stock(sid):
            if self.day < p["first_offered"]:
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

    def order(self, sid, lines):
        """Один заказ поставщику на несколько товаров. Либо приезжает целиком, либо отклоняется."""
        products = [p for p in self.stock(sid) if lines.get(p["sku"])]
        if not products or len(products) != len(lines):
            raise RuleError("Выберите товары из ассортимента этой точки.")
        total = sum(p["cost"] * lines[p["sku"]] for p in products)
        cash = self.store(sid)["cash"]
        if total > cash:
            raise RuleError(f"Заказ стоит {total} ₽, в кассе {cash} ₽. Уменьшите заказ на {total - cash} ₽.")
        for p in products:
            self.buy(sid, p["sku"], lines[p["sku"]], note="Заказ поставщику")
        return total

    def transfer(self, sid, amount):
        """Деньги переходят в кассу другой точки. Для сети в целом это не доход и не расход."""
        if self.level < 3:
            raise RuleError("Переводить деньги можно после открытия второй точки.")
        source, other = self.store(sid), self.store(3 - sid)
        if not 0 < amount <= source["cash"]:
            raise RuleError(f"В кассе «{source['name']}» только {source['cash']} ₽.")
        self.post(sid, "transfer_out", -amount, f"В точку «{other['name']}»")
        self.post(other["id"], "transfer_in", amount, f"Из точки «{source['name']}»")
        return other["name"]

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
            self.unlock(1, tomorrow=True)
            self.replenish(1)
            return "Магазин открыт. Добавлены клубника и лимоны. Завтра придут 24 покупателя."
        self.post(1, "transfer_out", -step["capital"], "В точку «У реки»")
        self.open_store(2)
        return "Сеть открыта. У филиала своя касса, склад и настройки заказа."

    def set_rule(self, sid, enabled, low, target, everywhere=False):
        check_rule(low, target)
        if everywhere:
            for store in self.rows("SELECT id FROM stores ORDER BY id"):
                self.set_rule(store["id"], enabled, low, target)
            return
        self.db.execute("UPDATE stores SET auto=?,low=?,target=? WHERE id=?", (enabled, low, target, sid))
        note = f"Автозаказ включён. Минимумы: порог {low}, запас {target}" if enabled else "Автозаказ выключен"
        self.post(sid, "rule", 0, note)
        self.replenish(sid)

    def reset_forecast(self, sid):
        self.db.execute("UPDATE stock SET forecast=?,samples=0 WHERE store=?", (INITIAL, sid))
        self.post(sid, "reset", 0, f"Прогноз снова {INITIAL} шт. для каждого товара")

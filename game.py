"""Одна команда меняет состояние и пишет журнал в одной транзакции."""
from contextlib import closing, contextmanager
from datetime import datetime
import logging
from pathlib import Path
import random
import sqlite3

import forecast as science

SCHEMA = Path(__file__).with_name("schema.sql")
NAMES = ("Соня", "Лёша", "Мила", "Тимур", "Даша", "Илья", "Вера", "Саша")
STEPS = {
    1: dict(goal=10, fee=3000, capital=0, title="Открыть магазин"),
    2: dict(goal=40, fee=3000, capital=11000, title="Открыть филиал"),
}
CAPITAL = 25000
# Аренда: ставка за м² в месяц, 30 дней. Налог: УСН «Доходы».
METER = 4000
TAX = 6
DUES = ("rent", "tax", "debt")
# Растёт, когда прежнюю партию нельзя продолжить по новым правилам.
SAVE = 2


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


def rub(n):
    return f"{n:,}\u00a0₽".replace(",", "\u00a0")


def area(level):
    return 6 if level == 1 else 15


def rent(level):
    """Аренда одной точки за день."""
    return area(level) * METER // 30


def tax(revenue):
    """Налог с выручки. Копейки округляем до рубля: 50 и больше — вверх."""
    return (revenue * TAX + 50) // 100


def free_name(path, mark):
    """Имя для отложенной партии рядом с текущей. Существующие файлы не перезаписываем."""
    kept, n = path.with_name(f"{path.stem}-{mark}{path.suffix}"), 1
    while kept.exists():
        n += 1
        kept = path.with_name(f"{path.stem}-{mark}-{n}{path.suffix}")
    return kept


def keep_copy(path):
    """Копия партии перед новой игрой. Вызывать под блокировкой записи: тогда в копию попадёт всё."""
    path = Path(path)
    kept = free_name(path, datetime.now().strftime("%Y%m%d-%H%M%S"))
    try:
        with closing(sqlite3.connect(path, timeout=15)) as source, closing(sqlite3.connect(kept)) as copy:
            source.backup(copy)
    except sqlite3.Error:
        kept.unlink(missing_ok=True)
        raise
    return kept.name


def set_aside(path):
    """Партию прежней версии не трогаем: переименовываем файл и начинаем новую."""
    path = Path(path)
    if not path.exists():
        return
    with closing(sqlite3.connect(path, timeout=15)) as db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        started = db.execute("SELECT 1 FROM sqlite_master WHERE name='game'").fetchone()
    if not started or version == SAVE:
        return
    if version > SAVE:
        raise RuntimeError("Сохранение создано более новой версией игры. Обновите файлы игры.")
    kept = free_name(path, f"v{version or 1}")
    path.rename(kept)
    logging.getLogger("uvicorn.error").warning("Правила игры изменились. Прежняя партия сохранена в %s", kept.name)


def initialize(path):
    set_aside(path)
    with closing(sqlite3.connect(path, timeout=15)) as db:
        db.executescript(SCHEMA.read_text(encoding="utf-8"))
        db.execute(f"PRAGMA user_version={SAVE}")
    with transaction(path, True) as db:
        if not db.execute("SELECT 1 FROM game").fetchone():
            db.execute("INSERT INTO game VALUES(1,1,1,0)")
            Game(db).open_store(1)


def visitors(level):
    """Сколько покупателей приходит в одну точку за день."""
    return 12 if level == 1 else 24


def limits(store, goal):
    # Привозят каждое утро и без платы за рейс, поэтому выгодно добирать до цели каждый вечер.
    # Порог и цель игрока — нижние границы.
    low = max(store["low"], goal - 1)
    return low, max(store["target"], goal, low + 1)


def check_rule(low, target):
    if not 0 <= low < target <= 200:
        raise RuleError("Запас должен быть выше порога и не больше 200 кг.")


def plan_orders(products, cash, reserve=0):
    """Решает, сколько заказать на завтра. reserve — деньги на вечерние аренду и налог.

    Считаем от остатка, который ждём к вечеру, вместе с товаром в пути. Если денег на всё не хватает,
    делим их по ожидаемой прибыли на рубль. Чистая функция: по ней строится предварительный расчёт,
    заполняется заказ поставщику и проводится автозаказ.
    """
    wishes = []
    for p in products:
        have = p["evening"] + p["coming"]
        wishes.append(dict(p, have=have, want=p["target"] - have if have <= p["low"] else 0))
    plan = []
    for p, units in zip(wishes, science.share_out(wishes, max(0, cash - reserve), TAX)):
        want, total = p["want"], units * p["cost"]
        cash -= total
        status = "enough" if not want else "buy" if units == want else "part" if units else "blocked"
        plan.append(dict({k: p[k] for k in ("sku", "title", "qty", "evening", "coming", "low", "target", "cost")},
                         want=want, units=units, short=want - units, total=total, status=status,
                         missing=(want - units) * p["cost"], cash_after=cash))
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
        rows = self.rows("""SELECT p.*, s.qty, s.samples, s.first_offered,
                                    (SELECT COALESCE(SUM(units),0) FROM orders o
                                     WHERE o.store=s.store AND o.sku=s.sku) coming
                             FROM stock s JOIN products p USING(sku)
                             WHERE s.store=? ORDER BY p.rowid""", sid)
        rule = rule or self.store(sid)
        customers = visitors(self.level)
        days = {r["day"]: r["n"] for r in self.rows(
            """SELECT day, COUNT(*) n FROM ledger WHERE store=? AND day>=? AND kind IN ('sale','skip','miss')
               GROUP BY day""", sid, self.day - science.WINDOW)}
        waiting = self.one("SELECT COUNT(*) n FROM queue WHERE store=?", sid)["n"]
        for p in rows:
            # Дни с другим числом покупателей приводим к завтрашнему: спрос на одного × сколько придёт.
            past = [r["demand"] * customers / days.get(r["day"], customers) for r in self.rows(
                """SELECT day, demand FROM observations WHERE store=? AND sku=? AND day>=?
                   ORDER BY day DESC LIMIT ?""", sid, p["sku"], self.day - science.WINDOW, p["samples"])][::-1]
            p["initial"] = round(science.first_guess(customers, p["pack"], len(rows)), 2)
            p.update(science.predict(past, p["initial"], p["pack"]))
            p["service"] = round(science.service(p["cost"], p["price"], TAX), 4)
            p["goal"] = science.goal(p["forecast"], p["sigma"], p["service"])
            # Сегодняшняя очередь ещё не разошлась. Ждём от неё среднюю долю дневного спроса.
            rest = p["forecast"] * waiting / customers if p["first_offered"] <= self.day else 0
            p["evening"] = max(0, round(p["qty"] - rest))
            p["low"], p["target"] = limits(rule, p["goal"])
        return rows

    def post(self, sid, kind, amount, note, *, sku=None, units=0, unit_price=0,
             movement=0, profit=0):
        """Единственная операция проведения. Сохраняем цены и остатки на момент записи."""
        balance = self.store(sid)["cash"] + amount
        if balance < 0:
            raise RuleError(f"В кассе не хватает {rub(-balance)}. Деньги не списаны.")
        after = None
        if sku is not None:
            row = self.one("SELECT qty FROM stock WHERE store=? AND sku=?", sid, sku)
            after = row["qty"] + movement
            if after < 0:
                raise RuleError("Товара недостаточно. Закажите его на завтра или пропустите покупателя.")
            if movement:
                self.db.execute("UPDATE stock SET qty=? WHERE store=? AND sku=?", (after, sid, sku))
        self.db.execute("""UPDATE stores SET cash=?, earned=earned+?, served=served+?,
                           wallet=wallet+?, debt=debt+? WHERE id=?""",
                        (balance, profit, int(kind == "sale"), -amount if kind == "draw" else 0,
                         amount - profit if kind in DUES else 0, sid))
        self.db.execute("""INSERT INTO ledger(day,store,kind,sku,units,unit_price,movement,
                           stock_after,amount,cash_after,profit,note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (self.day, sid, kind, sku, units, unit_price, movement, after,
                         amount, balance, profit, note))

    def restart(self):
        """Новая партия в том же файле. Номер версии растёт дальше: старые вкладки получат отказ."""
        for table in ("queue", "orders", "observations", "ledger", "stock", "stores"):
            self.db.execute(f"DELETE FROM {table}")
        self.db.execute("UPDATE game SET day=1, level=1")
        self.day = self.level = 1
        self.open_store(1)

    def open_store(self, sid):
        first = sid == 1
        # Филиал закупается сегодня, а торгует с завтрашнего утра, когда приедет товар.
        self.db.execute("INSERT INTO stores(id,name,opened) VALUES(?,?,?)",
                        (sid, "У парка" if first else "У реки", self.day + int(not first)))
        if first:
            self.post(sid, "seed", CAPITAL, "Стартовый капитал")
        else:
            self.post(sid, "transfer_in", STEPS[2]["capital"], "Из точки «У парка»")
        self.unlock(sid, tomorrow=not first)
        # Первой партии хватает на два дня: в первый игрок учится продавать, во второй — заказывать.
        quantities = [26, 14, 6, 6] if first else [16, 18, 7, 7, 3, 5]
        for p, qty in zip(self.stock(sid), quantities):
            self.buy(sid, p["sku"], qty, note="Первая партия")
        if first:
            # Первую партию заказали накануне открытия.
            self.db.execute("UPDATE orders SET placed=placed-1, arrives=arrives-1")
            self.receive(sid)
            self.new_queue(sid)

    def unlock(self, sid, *, tomorrow=False):
        # Расширение добавляет полки сразу, покупателей новых товаров — со следующего дня.
        first_day = self.day + int(tomorrow)
        self.db.execute("""INSERT OR IGNORE INTO stock(store,sku,first_offered)
                           SELECT ?,sku,? FROM products WHERE tier<=?""",
                        (sid, first_day, self.level))

    def new_queue(self, sid):
        rng = random.Random(811 * self.day + 37 * sid)
        products = self.stock(sid)
        weights = [p["weight"] for p in products]
        portraits = []
        for j in range(visitors(self.level)):
            avatar, product = rng.randrange(len(NAMES)), rng.choices(products, weights)[0]
            sku, qty = product["sku"], rng.randint(1, product["pack"])
            if (sid, self.day, j) == (1, 1, 0):
                avatar, sku, qty = 0, "orange", 2
            if (sid, self.day) == (1, 1) and j < 4:
                avatar = (0, 3, 5, 2)[j]
            while avatar in portraits[-3:]:
                avatar = (avatar + 1) % len(NAMES)
            portraits.append(avatar)
            self.db.execute("INSERT INTO queue VALUES(?,?,?,?,?,?)",
                            (sid, j + 1, NAMES[avatar], avatar, sku, qty))

    def buy(self, sid, sku, qty, *, note="Заказ вручную", kind="buy"):
        """Деньги уходят сразу, товар приезжает следующим утром отдельной записью."""
        p = self.one("""SELECT cost,title FROM stock JOIN products USING(sku)
                        WHERE store=? AND sku=?""", sid, sku)
        if qty <= 0:
            raise RuleError("Укажите положительное количество.")
        self.post(sid, kind, -p["cost"] * qty, note, sku=sku, units=qty, unit_price=p["cost"])
        self.db.execute("INSERT INTO orders(store,sku,units,placed,arrives) VALUES(?,?,?,?,?)",
                        (sid, sku, qty, self.day, self.day + 1))

    def receive(self, sid):
        """Утро: всё заказанное накануне встаёт на полки."""
        for r in self.rows("""SELECT o.sku, SUM(o.units) units, p.cost FROM orders o JOIN products p USING(sku)
                              WHERE o.store=? AND o.arrives<=? GROUP BY o.sku ORDER BY p.rowid""", sid, self.day):
            self.post(sid, "delivery", 0, "Оплачено при заказе", sku=r["sku"], units=r["units"],
                      unit_price=r["cost"], movement=r["units"])
        self.db.execute("DELETE FROM orders WHERE store=? AND arrives<=?", (sid, self.day))

    def replenish(self, sid, *, evening=False):
        """Вечером аренда и налог уже списаны. Днём оставляем на них деньги."""
        store = self.store(sid)
        if not store["auto"]:
            return
        reserve = 0 if evening else self.dues(sid)["total"]
        for order in plan_orders(self.stock(sid, store), store["cash"], reserve):
            if not order["want"]:
                continue
            coming = f" и {order['coming']} в пути" if order["coming"] else ""
            tonight = f", к вечеру около {order['evening']}" if order["evening"] != order["qty"] else ""
            reason = f"Остаток {order['qty']}{tonight}{coming}. Цель на утро {order['target']} кг."
            if order["units"]:
                self.buy(sid, order["sku"], order["units"], note=reason, kind="auto")
            if order["short"]:
                self.post(sid, "blocked", 0, f"{reason} Не хватило {rub(order['missing'])}",
                          sku=order["sku"], units=order["short"], unit_price=order["cost"])

    def dues(self, sid):
        """Сколько точка должна заплатить сегодня вечером."""
        store = self.store(sid)
        revenue = self.one("SELECT COALESCE(SUM(amount),0) n FROM ledger WHERE store=? AND day=? AND kind='sale'",
                           sid, self.day)["n"]
        due = dict(debt=store["debt"], rent=rent(self.level) if self.day >= store["opened"] else 0,
                   tax=tax(revenue), revenue=revenue)
        return dict(due, total=due["debt"] + due["rent"] + due["tax"])

    def charge(self, sid):
        """Закрытие дня: прежний долг, аренда, налог. Чего не хватило, переходит в долг."""
        due = self.dues(sid)
        for kind, note in (("debt", "Долг по аренде и налогу"),
                           ("rent", f"{area(self.level)} м² по {rub(METER)} в месяц"),
                           ("tax", f"{TAX}% с выручки {rub(due['revenue'])}")):
            paid = min(due[kind], self.store(sid)["cash"])
            if not due[kind] or kind == "debt" and not paid:
                continue
            if paid < due[kind]:
                note += f". Не хватило {rub(due[kind] - paid)}" + (", записали в долг" if kind != "debt" else "")
            self.post(sid, kind, -paid, note, profit=0 if kind == "debt" else -due[kind])

    def available(self, sid):
        """Сколько можно вывести: прибыль без прошлых выводов и вечерних платежей, но не больше кассы."""
        store, due = self.store(sid), self.dues(sid)
        return max(0, min(store["cash"] - due["total"],
                          store["earned"] - store["wallet"] - due["rent"] - due["tax"]))

    def preview_rule(self, sid, enabled, low, target, everywhere=False):
        """Что сделает set_rule в этой версии игры. Только чтение."""
        check_rule(low, target)
        cash, reserve = self.store(sid)["cash"], self.dues(sid)["total"]
        lines = plan_orders(self.stock(sid, dict(low=low, target=target)), cash, reserve)
        if not enabled:
            for line in lines:
                line.update(status="off", want=0, units=0, short=0, total=0, missing=0, cash_after=cash)
        after = lines[-1]["cash_after"]
        others = []
        for store in self.rows("SELECT id,name FROM stores WHERE id<>?", sid) if everywhere else ():
            plan = self.preview_rule(store["id"], enabled, low, target)
            others.append(dict(name=store["name"], total=plan["total"], cash_after=plan["cash_after"],
                               blocked=sum(p["short"] > 0 for p in plan["lines"])))
        return dict(others=others, revision=self.revision, day=self.day, enabled=enabled, lines=lines,
                    cash=cash, reserve=reserve, total=cash - after, cash_after=after)

    def tomorrow(self, sid):
        """План на завтра. lines — что можно оплатить сейчас, остальное — ожидание к вечеру после продаж."""
        products, cash, reserve = self.stock(sid), self.store(sid)["cash"], self.dues(sid)["total"]
        lines = plan_orders(products, cash, reserve)
        income = round(sum((p["qty"] - p["evening"]) * p["price"] for p in products))
        evening = plan_orders(products, cash + income, reserve + tax(income))
        kilos = revenue = gross = 0
        for p, line in zip(products, evening):
            sold = science.expected_sales(p["forecast"], p["sigma"], p["evening"] + p["coming"] + line["units"])
            kilos, revenue, gross = kilos + sold, revenue + sold * p["price"], gross + sold * (p["price"] - p["cost"])
        fee = rent(self.level)
        return dict(lines=lines, short=sum(x["missing"] for x in lines), customers=visitors(self.level), rent=fee,
                    total=sum(x["total"] for x in evening), units=sum(x["units"] for x in evening),
                    missing=sum(x["missing"] for x in evening), demand=round(sum(p["forecast"] for p in products), 1),
                    sales=round(kilos, 1), revenue=round(revenue), profit=round(gross - revenue * TAX / 100 - fee))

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
        return sold

    def learn(self, sid):
        # Невыполненные запросы тоже отражают спрос. Данные продаж не переписываем.
        rows = self.rows("""SELECT sku,SUM(units) demand, -SUM(movement) sold
                            FROM ledger WHERE day=? AND store=? AND kind IN ('sale','skip','miss')
                            GROUP BY sku""", self.day, sid)
        totals = {r["sku"]: r for r in rows}
        today = sum(1 for _ in self.rows("""SELECT 1 FROM ledger WHERE day=? AND store=?
                                            AND kind IN ('sale','skip','miss')""", self.day, sid))
        for p in self.stock(sid):
            if self.day < p["first_offered"]:
                continue
            r = totals.get(p["sku"], {"demand": 0, "sold": 0})
            expected = round(p["forecast"] * today / visitors(self.level), 2)
            self.db.execute("INSERT INTO observations VALUES(?,?,?,?,?,?,0)",
                            (sid, p["sku"], self.day, r["demand"], r["sold"], expected))
            self.db.execute("UPDATE stock SET samples=samples+1 WHERE store=? AND sku=?", (sid, p["sku"]))
        for p in self.stock(sid):
            self.db.execute("UPDATE stock SET forecast=? WHERE store=? AND sku=?", (p["forecast"], sid, p["sku"]))
            self.db.execute("UPDATE observations SET forecast=? WHERE store=? AND sku=? AND day=?",
                            (p["forecast"], sid, p["sku"], self.day))

    def advance(self, days):
        """Закрывает дни подряд. Останавливается раньше, если дальше точка только копила бы убытки."""
        ids = [s["id"] for s in self.rows("SELECT id FROM stores ORDER BY id")]
        sold = missed = 0
        last, stop = self.day + days, ""
        for _ in range(days):
            for sid in ids:
                while self.next_order(sid):
                    if self.serve(sid, simulation=True):
                        sold += 1
                    else:
                        missed += 1
                self.charge(sid)
                self.learn(sid)
                self.replenish(sid, evening=True)
            self.day += 1
            self.db.execute("UPDATE game SET day=?", (self.day,))
            for sid in ids:
                self.receive(sid)
                self.new_queue(sid)
            stop = next(filter(None, map(self.trouble, ids)), "")
            if stop and self.day < last:
                stop = f" Симуляция остановлена. {stop}"
                break
        return f"День {self.day}. Продаж за прогон: {sold}. Без товара ушли: {missed}.{stop and ' ' + stop.strip()}"

    def trouble(self, sid):
        store = self.store(sid)
        if store["debt"]:
            return f"«{store['name']}»: не хватило денег на аренду и налог, долг {rub(store['debt'])}."
        if not any(p["qty"] or p["coming"] for p in self.stock(sid)):
            return f"«{store['name']}»: полки пусты, и ничего не заказано."
        return ""

    def invest(self, sid, amount):
        """Выход из тупика: при долге владелец добавляет капитал. Это финансирование, а не доход."""
        debt = self.store(sid)["debt"]
        if not debt:
            raise RuleError("Свои деньги нужны, только когда у точки есть долг.")
        self.post(sid, "seed", amount, "Владелец внёс свои деньги")
        self.post(sid, "debt", -min(debt, amount), "Долг по аренде и налогу")

    def order(self, sid, lines):
        """Один заказ поставщику на несколько товаров. Либо принят целиком, либо отклонён."""
        products = [p for p in self.stock(sid) if lines.get(p["sku"])]
        if not products or len(products) != len(lines):
            raise RuleError("Выберите товары из ассортимента этой точки.")
        total = sum(p["cost"] * lines[p["sku"]] for p in products)
        cash = self.store(sid)["cash"]
        if total > cash:
            raise RuleError(f"Заказ стоит {rub(total)}, в кассе {rub(cash)}. Уменьшите заказ на {rub(total - cash)}.")
        for p in products:
            self.buy(sid, p["sku"], lines[p["sku"]], note="Заказ поставщику")
        return total

    def transfer(self, sid, amount):
        """Деньги переходят в кассу другой точки. Для сети в целом это не доход и не расход."""
        if self.level < 3:
            raise RuleError("Переводить деньги можно после открытия второй точки.")
        source, other = self.store(sid), self.store(3 - sid)
        if not 0 < amount <= source["cash"]:
            raise RuleError(f"В кассе «{source['name']}» только {rub(source['cash'])}.")
        self.post(sid, "transfer_out", -amount, f"В точку «{other['name']}»")
        self.post(other["id"], "transfer_in", amount, f"Из точки «{source['name']}»")
        return other["name"]

    def withdraw(self, sid, amount):
        if not 0 < amount <= self.available(sid):
            raise RuleError("Можно вывести только заработанное, оставив деньги на аренду и налог.")
        self.post(sid, "draw", -amount, "В личный кошелёк игрока")

    def grow(self):
        s = self.store(1)
        step = STEPS.get(self.level)
        if not step or s["served"] < step["goal"] or s["cash"] < step["fee"] + step["capital"]:
            raise RuleError("Пока не выполнены условия расширения.")
        if s["debt"]:
            raise RuleError(f"Сначала погасите долг по аренде и налогу: {rub(s['debt'])}.")
        self.post(1, "grow", -step["fee"], step["title"], profit=-step["fee"])
        self.level += 1
        self.db.execute("UPDATE game SET level=?", (self.level,))
        if self.level == 2:
            self.unlock(1, tomorrow=True)
            self.replenish(1)
            return "Магазин открыт. Завтра придут 24 покупателя, в том числе за клубникой и лимонами."
        self.post(1, "transfer_out", -step["capital"], "В точку «У реки»")
        self.open_store(2)
        return "Филиал снят и закупился. Торговля начнётся завтра утром, когда приедет товар."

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
        self.db.execute("UPDATE stock SET samples=0 WHERE store=?", (sid,))
        for p in self.stock(sid):
            self.db.execute("UPDATE stock SET forecast=? WHERE store=? AND sku=?", (p["forecast"], sid, p["sku"]))
        self.post(sid, "reset", 0, "Прогноз снова стартовый. Накопленные наблюдения не учитываем")

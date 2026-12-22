"""Чтение журнала и независимая сверка с текущим состоянием."""
from collections import defaultdict

from game import ALPHA, INITIAL, STEPS, RuleError

TITLES = {
    "sale": "Продажа", "buy": "Поставка", "auto": "Автозаказ", "blocked": "Отказ в закупке",
    "skip": "Пропуск", "miss": "Дефицит", "draw": "Вывод", "grow": "Расширение",
    "seed": "Капитал", "transfer_in": "Перевод в кассу", "transfer_out": "В филиал",
    "reset": "Сброс прогноза", "rule": "Настройка",
}
# Группы для фильтра журнала.
GROUPS = {
    "supply": ("buy", "auto", "blocked"),
    "lost": ("miss", "skip"),
    "money": ("seed", "transfer_in", "transfer_out", "draw", "grow"),
}
# Меняется вместе с полями, на которые рассчитан интерфейс.
BUILD = 2
ENTRIES = """SELECT l.*, p.title FROM ledger l LEFT JOIN products p USING(sku)"""
SUMS = """COUNT(*) n,
    COALESCE(SUM(CASE WHEN kind='sale' THEN amount ELSE 0 END),0) revenue,
    COALESCE(SUM(CASE WHEN kind IN ('buy','auto') THEN -amount ELSE 0 END),0) purchases,
    COALESCE(SUM(CASE WHEN kind='sale' THEN amount-profit ELSE 0 END),0) cost_of_sales,
    COALESCE(SUM(CASE WHEN kind='grow' THEN -amount ELSE 0 END),0) fees,
    COALESCE(SUM(CASE WHEN kind='draw' THEN -amount ELSE 0 END),0) withdrawals,
    COALESCE(SUM(CASE WHEN kind IN ('seed','transfer_in','transfer_out') THEN amount ELSE 0 END),0) funding,
    COALESCE(SUM(amount),0) net, COALESCE(SUM(profit),0) profit"""


def snapshot(game, sid):
    current = game.store(sid)
    current["available"] = max(0, min(current["cash"], current["earned"] - current["wallet"]))
    shops = game.rows("""SELECT id, name, cash, wallet, auto, low, target,
                                (SELECT COUNT(*) FROM queue q WHERE q.store=s.id) queue,
                                (SELECT COUNT(*) FROM stock k WHERE k.store=s.id AND k.qty=0) empty
                         FROM stores s ORDER BY id""")
    products = game.stock(sid)
    for product in products:
        product["history"] = game.rows("""SELECT * FROM observations WHERE store=? AND sku=?
                                         ORDER BY day DESC LIMIT 7""", sid, product["sku"])
    return dict(
        build=BUILD, revision=game.revision, day=game.day, level=game.level, store=current, stores=shops,
        growth=STEPS.get(game.level), stock=products, alpha=ALPHA, initial=INITIAL,
        order=game.next_order(sid), titles=TITLES,
        portraits=[r["avatar"] for r in game.rows(
            "SELECT avatar FROM queue WHERE store=? ORDER BY ticket LIMIT 4", sid
        )],
        queue=game.one("SELECT count(*) n FROM queue WHERE store=?", sid)["n"],
        today=game.one(f"SELECT {SUMS} FROM ledger WHERE store=? AND day=?", sid, game.day),
        recent=game.rows(ENTRIES + " WHERE l.store=? ORDER BY l.id DESC LIMIT 5", sid),
    )


def report(game, sid, start, end, kind, search, page):
    if end < start or end > game.day:
        raise RuleError(f"Выберите дни от 1 до {game.day}.")
    if kind and kind not in TITLES and kind not in GROUPS:
        raise RuleError("Неизвестная операция.")
    where = " WHERE l.store=? AND l.day BETWEEN ? AND ?"
    args = [sid, start, end]
    if kind:
        kinds = GROUPS.get(kind, (kind,))
        where += f" AND l.kind IN ({','.join('?' * len(kinds))})"
        args.extend(kinds)
    if search.strip():
        where += " AND instr(fold(COALESCE(p.title,'') || ' ' || l.note || ' ' || l.id), ?)>0"
        args.append(search.strip().casefold())
    result = game.one(f"SELECT {SUMS} FROM ledger l LEFT JOIN products p USING(sku)" + where, *args)
    pages = max(1, (result["n"] + 19) // 20)
    page = min(page, pages)
    entries = game.rows(ENTRIES + where + " ORDER BY l.id DESC LIMIT 20 OFFSET ?", *args, (page - 1)*20)
    return dict(rows=entries, totals=result, pages=pages, page=page, revision=game.revision)


TURNOVER = """COUNT(*) FILTER (WHERE kind='sale') receipts,
    COALESCE(SUM(units) FILTER (WHERE kind='sale'),0) sold,
    COALESCE(SUM(units) FILTER (WHERE kind IN ('buy','auto')),0) bought,
    COUNT(*) FILTER (WHERE kind='miss') lost,
    COALESCE(SUM(units) FILTER (WHERE kind='miss'),0) lost_units,
    COALESCE(SUM(units*unit_price) FILTER (WHERE kind='miss'),0) lost_amount,
    COUNT(*) FILTER (WHERE kind='skip') skipped"""


def overview(game, sid, start, end):
    """Управленческий отчёт за дни start–end по одной точке или по всей сети."""
    if end < start or end > game.day:
        raise RuleError(f"Выберите дни от 1 до {game.day}.")
    shops = game.rows("SELECT id,name,cash,auto FROM stores WHERE ? IN (0,id) ORDER BY id", sid)
    where, args = "WHERE l.day BETWEEN ? AND ? AND ? IN (0,l.store)", (start, end, sid)
    fields = f"{SUMS}, {TURNOVER}"
    total = game.one(f"""SELECT {fields},
        COALESCE(SUM(amount) FILTER (WHERE kind='seed'),0) capital,
        COALESCE(SUM(amount) FILTER (WHERE kind IN ('transfer_in','transfer_out')),0) transfers
        FROM ledger l {where}""", *args)
    opening = game.one("SELECT COALESCE(SUM(amount),0) n FROM ledger l WHERE l.day<? AND ? IN (0,l.store)",
                       start, sid)["n"]
    total.update(opening=opening, closing=opening + total["net"])

    products = game.rows("""SELECT p.sku,p.title,p.cost,p.price,SUM(s.qty) qty,SUM(s.forecast) forecast
                            FROM stock s JOIN products p USING(sku) WHERE ? IN (0,s.store)
                            GROUP BY p.sku ORDER BY p.rowid""", sid)
    by_sku = {r["sku"]: r for r in game.rows(
        f"SELECT l.sku, {fields} FROM ledger l {where} AND l.sku IS NOT NULL GROUP BY l.sku", *args)}
    empty = {k: 0 for k in total}
    for p in products:
        p.update({k: v for k, v in by_sku.get(p["sku"], empty).items() if k in empty})

    by_day = {r["day"]: r for r in game.rows(f"SELECT l.day, {fields} FROM ledger l {where} GROUP BY l.day", *args)}
    keys = ("revenue", "cost_of_sales", "receipts", "lost", "purchases", "fees")
    days = [dict(day=d, **{k: by_day.get(d, empty)[k] for k in keys}) for d in range(start, end + 1)]

    by_store = {r["store"]: r for r in game.rows(
        f"SELECT l.store, {fields} FROM ledger l {where} GROUP BY l.store", *args)}
    for shop in shops:
        shop.update({k: v for k, v in by_store.get(shop["id"], empty).items() if k in empty})
        shop["inventory_cost"] = game.one("""SELECT COALESCE(SUM(s.qty*p.cost),0) n FROM stock s
                                             JOIN products p USING(sku) WHERE s.store=?""", shop["id"])["n"]
    return dict(store=sid, start=start, end=end, day=game.day, revision=game.revision, totals=total,
                products=products, days=days, stores=shops,
                inventory_cost=sum(s["inventory_cost"] for s in shops), advice=advice(game, sid, total, products))


def rub(n):
    return f"{n:,}\u00a0₽".replace(",", "\u00a0")


def advice(game, sid, total, products):
    """До четырёх выводов из тех же чисел. Каждый ведёт к действию или называет факт."""
    notes = []
    lost = max(products, key=lambda p: p["lost_amount"])
    if lost["lost_amount"]:
        notes.append(dict(tone="bad", action="supply", text=(
            f"Не хватило товара на {rub(total['lost_amount'])} продаж. "
            f"Больше всего недосчитались: {lost['title'].casefold()}, {lost['lost_units']} шт.")))
    for shop in game.rows("""SELECT s.name, s.auto, group_concat(lower_title, ', ') empty FROM stores s
                             LEFT JOIN (SELECT k.store, fold(p.title) lower_title FROM stock k JOIN products p USING(sku)
                                        WHERE k.qty=0 ORDER BY p.rowid) e ON e.store=s.id
                             WHERE ? IN (0,s.id) GROUP BY s.id ORDER BY s.id""", sid):
        if shop["empty"]:
            tail = "" if shop["auto"] else " Автозаказ там выключен."
            notes.append(dict(tone="bad", action="supply",
                              text=f"«{shop['name']}»: на полках сейчас нет — {shop['empty']}.{tail}"))
    best = max(products, key=lambda p: p["profit"])
    if best["profit"] > 0:
        notes.append(dict(tone="good", action="", text=(
            f"Больше всего валовой прибыли принёс товар «{best['title']}»: "
            f"{rub(best['profit'])}, продано {best['sold']} шт.")))
    return notes[:4]


def check_entries(game, sid):
    """Идём по чекам в порядке проведения, независимо от сохранённых итогов."""
    rows = game.db.execute("""
        SELECT l.*, p.cost, p.price
        FROM ledger AS l LEFT JOIN products AS p USING(sku)
        WHERE l.store=? ORDER BY l.id
    """, (sid,))
    cash = served = 0
    stock = defaultdict(int)
    errors = []
    for row in rows:
        sku, kind = row["sku"], row["kind"]
        n, price = row["units"], row["unit_price"]
        cash += row["amount"]
        issues = []
        if cash != row["cash_after"] or cash < 0:
            issues.append("остаток кассы")
        if kind not in TITLES:
            issues.append("неизвестная операция")
        product_event = kind in {"sale", "buy", "auto", "skip", "miss", "blocked"}
        if product_event != (sku is not None):
            issues.append("привязка к товару")
        if sku is not None:
            stock[sku] += row["movement"]
            if stock[sku] != row["stock_after"] or stock[sku] < 0:
                issues.append("остаток товара")
            if n <= 0 or price != row["cost" if kind in {"buy","auto","blocked"} else "price"]:
                issues.append("цена или количество")
        elif n or price or row["stock_after"] is not None:
            issues.append("поля товара")
        movement = n if kind in {"buy", "auto"} else -n if kind == "sale" else 0
        if row["movement"] != movement:
            issues.append("движение товара")
        if product_event and row["amount"] != -movement * price:
            issues.append("сумма по товару")
        if kind in {"draw", "grow", "transfer_out"} and row["amount"] >= 0:
            issues.append("ожидался расход")
        if kind in {"seed", "transfer_in"} and row["amount"] <= 0:
            issues.append("ожидалось поступление")
        if kind in {"rule", "reset"} and row["amount"]:
            issues.append("изменение денег при настройке")
        margin = row["amount"] if kind == "grow" else 0
        if kind == "sale":
            served += 1
            margin = row["amount"] - (row["cost"] or 0) * n
        if row["profit"] != margin:
            issues.append("прибыль")
        if issues and len(errors) < 5:
            errors.append(f"Запись №{row['id']} — " + ", ".join(issues))
    return served, errors


def audit(game, sid):
    shop = game.store(sid)
    total = game.one(f"SELECT {SUMS} FROM ledger WHERE store=?", sid)
    inventory = game.rows("""
        SELECT p.title, p.cost, s.qty actual, COALESCE(SUM(l.movement),0) expected
        FROM stock s JOIN products p USING(sku)
        LEFT JOIN ledger l ON l.store=s.store AND l.sku=s.sku
        WHERE s.store=? GROUP BY s.sku ORDER BY p.rowid""", sid)
    served, errors = check_entries(game, sid)
    # Перевод пишется двумя соседними записями. Первый создаёт кассу второй точки.
    transfer = game.one("""
        SELECT COUNT(*) FILTER (WHERE kind='transfer_out') sent,
               COUNT(*) FILTER (WHERE kind='transfer_in') received,
               (SELECT COUNT(*) FROM ledger a JOIN ledger b ON b.id=a.id+1
                 WHERE a.kind='transfer_out' AND b.kind='transfer_in' AND a.store<>b.store
                   AND a.day=b.day AND a.amount=-b.amount) paired
          FROM ledger
    """)
    if (not transfer["sent"] == transfer["received"] == transfer["paired"]
            or bool(transfer["sent"]) != (game.level == 3)):
        errors.append("Внутренний перевод не сходится между точками")
    # При постоянной закупочной цене остаток можно оценить по каталогу.
    inventory_cost = sum(r["actual"] * r["cost"] for r in inventory)
    assets = shop["cash"] + inventory_cost + shop["wallet"]
    sources = total["funding"] + shop["earned"]
    for label, a, b in [
        ("Касса", shop["cash"], total["net"]),
        ("Прибыль", shop["earned"], total["profit"]),
        ("Кошелёк", shop["wallet"], total["withdrawals"]),
        ("Обслужено", shop["served"], served),
        *((r["title"], r["actual"], r["expected"]) for r in inventory),
    ]:
        if a != b:
            errors.append(f"{label} — в игре {a}, по журналу {b}")
    if assets != sources:
        errors.append(f"Касса + склад + выводы = {assets}, финансирование + прибыль = {sources}")
    return dict(ok=not errors, errors=errors, totals=total, stock=inventory, store=shop,
                inventory_cost=inventory_cost, assets_plus_draws=assets,
                funding_plus_profit=sources, revision=game.revision)

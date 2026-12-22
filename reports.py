"""Чтение журнала и независимая сверка с текущим состоянием."""
from collections import defaultdict

from forecast import HOLD, WINDOW
from game import STEPS, TAX, RuleError, rent, rub, tax

TITLES = {
    "sale": "Продажа", "buy": "Заказ", "auto": "Автозаказ", "delivery": "Поставка", "blocked": "Отказ в закупке",
    "skip": "Пропуск", "miss": "Дефицит", "draw": "Вывод", "grow": "Расширение",
    "rent": "Аренда", "tax": "Налог", "debt": "Погашение долга",
    "seed": "Капитал", "transfer_in": "Перевод в кассу", "transfer_out": "В филиал",
    "reset": "Сброс прогноза", "rule": "Настройка",
}
# Группы для фильтра журнала.
GROUPS = {
    "supply": ("buy", "auto", "delivery", "blocked"),
    "dues": ("rent", "tax", "debt"),
    "lost": ("miss", "skip"),
    "money": ("seed", "transfer_in", "transfer_out", "draw", "grow"),
}
# Меняется вместе с полями, на которые рассчитан интерфейс.
BUILD = 6
ENTRIES = """SELECT l.*, p.title FROM ledger l LEFT JOIN products p USING(sku)"""
SUMS = """COUNT(*) n,
    COALESCE(SUM(CASE WHEN kind='sale' THEN amount ELSE 0 END),0) revenue,
    COALESCE(SUM(CASE WHEN kind IN ('buy','auto') THEN -amount ELSE 0 END),0) purchases,
    COALESCE(SUM(CASE WHEN kind='sale' THEN amount-profit ELSE 0 END),0) cost_of_sales,
    COALESCE(SUM(CASE WHEN kind='grow' THEN -amount ELSE 0 END),0) fees,
    COALESCE(SUM(CASE WHEN kind='rent' THEN -profit ELSE 0 END),0) rent,
    COALESCE(SUM(CASE WHEN kind='tax' THEN -profit ELSE 0 END),0) tax,
    COALESCE(SUM(CASE WHEN kind IN ('rent','tax','debt') THEN -amount ELSE 0 END),0) dues,
    COALESCE(SUM(CASE WHEN kind='draw' THEN -amount ELSE 0 END),0) withdrawals,
    COALESCE(SUM(CASE WHEN kind IN ('seed','transfer_in','transfer_out') THEN amount ELSE 0 END),0) funding,
    COALESCE(SUM(amount),0) net, COALESCE(SUM(profit),0) profit"""


def snapshot(game, sid):
    current = game.store(sid)
    current["available"] = game.available(sid)
    current["due"] = game.dues(sid)
    shops = game.rows("""SELECT id, name, cash, wallet, debt, opened, auto, low, target,
                                (SELECT COUNT(*) FROM queue q WHERE q.store=s.id) queue,
                                (SELECT COUNT(*) FROM stock k WHERE k.store=s.id AND k.qty=0) empty,
                                (SELECT COALESCE(SUM(o.units),0) FROM orders o WHERE o.store=s.id) coming
                         FROM stores s ORDER BY id""")
    products = game.stock(sid)
    for product in products:
        product["history"] = game.rows("""SELECT * FROM observations WHERE store=? AND sku=?
                                         ORDER BY day DESC LIMIT 7""", sid, product["sku"])
    return dict(
        build=BUILD, revision=game.revision, day=game.day, level=game.level, store=current, stores=shops,
        rent=rent(game.level), next_rent=rent(game.level + 1), tax_rate=TAX,
        growth=STEPS.get(game.level), stock=products, plan=game.tomorrow(sid), hold=HOLD, window=WINDOW,
        order=game.next_order(sid), titles=TITLES,
        portraits=[r["avatar"] for r in game.rows(
            "SELECT avatar FROM queue WHERE store=? ORDER BY ticket LIMIT 4", sid
        )],
        queue=game.one("SELECT count(*) n FROM queue WHERE store=?", sid)["n"],
        came=game.one("SELECT COUNT(*) n FROM ledger WHERE store=? AND day=? AND kind IN ('sale','skip','miss')",
                      sid, game.day)["n"],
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


# Прибыль, которую принёс бы ушедший: наценка минус налог с его чека. Аренда от него не зависит.
MARGIN = f"(units*(unit_price-p.cost) - (units*unit_price*{TAX}+50)/100)"
# Ушедшие без покупки. lost — не хватило товара, passed — товар был, но покупателя пропустили.
TURNOVER = """COUNT(*) FILTER (WHERE kind='sale') receipts,
    COALESCE(SUM(units) FILTER (WHERE kind='sale'),0) sold,
    COALESCE(SUM(units) FILTER (WHERE kind IN ('buy','auto')),0) bought,
    COALESCE(SUM(units) FILTER (WHERE kind='delivery'),0) delivered,
    COUNT(*) FILTER (WHERE {short}) lost,
    COALESCE(SUM(units) FILTER (WHERE {short}),0) lost_units,
    COALESCE(SUM(units*unit_price) FILTER (WHERE {short}),0) lost_amount,
    COALESCE(SUM({margin}) FILTER (WHERE {short}),0) lost_profit,
    COUNT(*) FILTER (WHERE {passed}) passed,
    COALESCE(SUM(units) FILTER (WHERE {passed}),0) passed_units,
    COALESCE(SUM(units*unit_price) FILTER (WHERE {passed}),0) passed_amount,
    COALESCE(SUM({margin}) FILTER (WHERE {passed}),0) passed_profit""".format(
    # Пропуск при пустой полке — тоже нехватка товара. Иначе игрок отпустил покупателя сам.
    margin=MARGIN, short="(kind='miss' OR kind='skip' AND stock_after<units)", passed="(kind='skip' AND stock_after>=units)")
JOURNAL = "FROM ledger l LEFT JOIN products p USING(sku)"


def overview(game, sid, start, end):
    """Управленческий отчёт за дни start–end по одной точке или по всей сети."""
    if end < start or end > game.day:
        raise RuleError(f"Выберите дни от 1 до {game.day}.")
    shops = game.rows("SELECT id,name,cash,debt,auto,opened FROM stores WHERE ? IN (0,id) ORDER BY id", sid)
    where, args = "WHERE l.day BETWEEN ? AND ? AND ? IN (0,l.store)", (start, end, sid)
    fields = f"{SUMS}, {TURNOVER}"
    total = game.one(f"""SELECT {fields},
        COALESCE(SUM(amount) FILTER (WHERE kind='seed'),0) capital,
        COALESCE(SUM(amount) FILTER (WHERE kind IN ('transfer_in','transfer_out')),0) transfers
        {JOURNAL} {where}""", *args)
    opening = game.one("SELECT COALESCE(SUM(amount),0) n FROM ledger l WHERE l.day<? AND ? IN (0,l.store)",
                       start, sid)["n"]
    total.update(opening=opening, closing=opening + total["net"])

    products = {}
    for shop in shops:
        for p in game.stock(shop["id"]):
            row = products.setdefault(p["sku"], dict(sku=p["sku"], title=p["title"], cost=p["cost"], price=p["price"],
                                                     qty=0, forecast=0, coming=0))
            for key in ("qty", "forecast", "coming"):
                row[key] = round(row[key] + p[key], 2)
    products = list(products.values())
    by_sku = {r["sku"]: r for r in game.rows(
        f"SELECT l.sku, {fields} {JOURNAL} {where} AND l.sku IS NOT NULL GROUP BY l.sku", *args)}
    empty = {k: 0 for k in total}
    for p in products:
        p.update({k: v for k, v in by_sku.get(p["sku"], empty).items() if k in empty})

    by_day = {r["day"]: r for r in game.rows(f"SELECT l.day, {fields} {JOURNAL} {where} GROUP BY l.day", *args)}
    keys = ("revenue", "cost_of_sales", "receipts", "lost", "passed", "lost_profit", "passed_profit", "purchases", "fees", "rent", "tax", "dues", "profit")
    days = [dict(day=d, **{k: by_day.get(d, empty)[k] for k in keys}) for d in range(start, end + 1)]

    by_store = {r["store"]: r for r in game.rows(
        f"SELECT l.store, {fields} {JOURNAL} {where} GROUP BY l.store", *args)}
    for shop in shops:
        shop.update({k: v for k, v in by_store.get(shop["id"], empty).items() if k in empty})
        # Насколько утренний прогноз расходился со спросом за день, в среднем по товарам и дням.
        shop["accuracy"] = game.one("""SELECT ROUND(AVG(ABS(demand-previous)),1) error, ROUND(AVG(demand),1) demand
                                       FROM observations WHERE store=? AND day BETWEEN ? AND ?""",
                                    shop["id"], start, end)
        shop["plan"] = game.tomorrow(shop["id"])
        shop["inventory_cost"] = game.one("""SELECT COALESCE(SUM(s.qty*p.cost),0) n FROM stock s
                                             JOIN products p USING(sku) WHERE s.store=?""", shop["id"])["n"]
        shop["coming_cost"] = transit_cost(game, shop["id"])
    # Для графиков: вклад каждой точки в товар и прибыль точек по дням.
    mix = game.rows(f"""SELECT l.store, l.sku, {fields} {JOURNAL} {where} AND l.sku IS NOT NULL
                        GROUP BY l.store, l.sku""", *args)
    keep = ("store", "sku", "profit", "revenue", "sold", "lost_profit", "passed_profit")
    mix = [{k: row[k] for k in keep} for row in mix]
    trend = game.rows(f"""SELECT l.store, l.day, SUM(l.profit) profit {JOURNAL} {where}
                          GROUP BY l.store, l.day ORDER BY l.day, l.store""", *args)
    gone = game.rows(f"""SELECT l.id, l.day, l.store, l.sku, p.title, l.note buyer, l.units, l.stock_after,
                                {MARGIN} profit,
                                l.kind='miss' OR l.stock_after<l.units short
                         {JOURNAL} {where} AND l.kind IN ('miss','skip') ORDER BY l.id DESC LIMIT 12""", *args)
    return dict(gone=gone, mix=mix, trend=trend, store=sid, start=start, end=end, day=game.day, revision=game.revision, totals=total,
                products=products, days=days, stores=shops,
                inventory_cost=sum(s["inventory_cost"] for s in shops),
                coming_cost=sum(s["coming_cost"] for s in shops), debt=sum(s["debt"] for s in shops),
                advice=advice(game, sid, total, products))


def transit_cost(game, sid):
    return game.one("""SELECT COALESCE(SUM(o.units*p.cost),0) n FROM orders o JOIN products p USING(sku)
                       WHERE o.store=?""", sid)["n"]


def advice(game, sid, total, products):
    """До четырёх выводов из тех же чисел. Каждый ведёт к действию или называет факт."""
    notes = []
    for shop in game.rows("SELECT name, debt FROM stores WHERE debt>0 AND ? IN (0,id) ORDER BY id", sid):
        notes.append(dict(tone="bad", action="", text=(
            f"«{shop['name']}»: долг по аренде и налогу {rub(shop['debt'])}. Спишется вечером из выручки.")))
    gross = total["revenue"] - total["cost_of_sales"]
    if total["rent"] and gross < total["rent"] + total["tax"]:
        notes.append(dict(tone="bad", action="", text=(
            f"Валовая прибыль {rub(gross)} не покрыла аренду и налог: {rub(total['rent'] + total['tax'])}.")))
    lost = max(products, key=lambda p: p["lost_amount"])
    if lost["lost_amount"]:
        notes.append(dict(tone="bad", action="supply", text=(
            f"Из-за нехватки товара упущено {rub(total['lost_profit'])} прибыли. "
            f"Больше всего недосчитались: {lost['title'].casefold()}, {lost['lost_units']} кг.")))
    if total["passed_amount"]:
        notes.append(dict(tone="bad", action="", text=(
            f"Вы пропустили покупателей, хотя товар был: {total['passed']}. Это ещё {rub(total['passed_profit'])} прибыли.")))
    for shop in game.rows("""SELECT s.name, s.auto,
                             EXISTS(SELECT 1 FROM orders o WHERE o.store=s.id) coming, group_concat(lower_title, ', ') empty FROM stores s
                             LEFT JOIN (SELECT k.store, fold(p.title) lower_title FROM stock k JOIN products p USING(sku)
                                        WHERE k.qty=0 ORDER BY p.rowid) e ON e.store=s.id
                             WHERE ? IN (0,s.id) GROUP BY s.id ORDER BY s.id""", sid):
        if shop["empty"]:
            tail = " Заказанное приедет завтра утром." if shop["coming"] else ""
            tail += "" if shop["auto"] else " Автозаказ там выключен."
            notes.append(dict(tone="bad", action="supply",
                              text=f"«{shop['name']}»: на полках сейчас нет — {shop['empty']}.{tail}"))
    best = max(products, key=lambda p: p["profit"])
    if best["profit"] > 0:
        notes.append(dict(tone="good", action="", text=(
            f"Больше всего валовой прибыли принёс товар «{best['title']}»: "
            f"{rub(best['profit'])}, продано {best['sold']} кг.")))
    return notes[:4]


def check_entries(game, sid):
    """Идём по чекам в порядке проведения, независимо от сохранённых итогов."""
    rows = game.db.execute("""
        SELECT l.*, p.cost, p.price
        FROM ledger AS l LEFT JOIN products AS p USING(sku)
        WHERE l.store=? ORDER BY l.id
    """, (sid,))
    cash = served = debt = day = revenue = rents = 0
    level = 1 if sid == 1 else 3
    stock, pending = defaultdict(int), defaultdict(int)
    errors = []
    for row in rows:
        sku, kind = row["sku"], row["kind"]
        n, price = row["units"], row["unit_price"]
        cash += row["amount"]
        issues = []
        if row["day"] != day:
            day, revenue = row["day"], 0
        if cash != row["cash_after"] or cash < 0:
            issues.append("остаток кассы")
        if kind not in TITLES:
            issues.append("неизвестная операция")
        product_event = kind in {"sale", "buy", "auto", "delivery", "skip", "miss", "blocked"}
        if product_event != (sku is not None):
            issues.append("привязка к товару")
        if sku is not None:
            stock[sku] += row["movement"]
            if stock[sku] != row["stock_after"] or stock[sku] < 0:
                issues.append("остаток товара")
            if n <= 0 or price != row["cost" if kind in {"buy", "auto", "delivery", "blocked"} else "price"]:
                issues.append("цена или количество")
        elif n or price or row["stock_after"] is not None:
            issues.append("поля товара")
        if kind in {"buy", "auto"}:
            pending[sku] += n
        if kind == "delivery":
            # Утром приезжает всё заказанное накануне, не больше и не меньше.
            if n != pending.pop(sku, 0):
                issues.append("поставка без заказа")
        movement = n if kind == "delivery" else -n if kind == "sale" else 0
        if row["movement"] != movement:
            issues.append("движение товара")
        paid = n * price if kind == "sale" else -n * price if kind in {"buy", "auto"} else 0
        if product_event and row["amount"] != paid:
            issues.append("сумма по товару")
        if kind in {"draw", "grow", "transfer_out"} and row["amount"] >= 0:
            issues.append("ожидался расход")
        if kind in {"seed", "transfer_in"} and row["amount"] <= 0:
            issues.append("ожидалось поступление")
        if kind in {"rule", "reset"} and row["amount"]:
            issues.append("изменение денег при настройке")
        margin = row["amount"] if kind == "grow" else 0
        level += kind == "grow" and sid == 1
        if kind in {"rent", "tax"}:
            margin = -rent(level) if kind == "rent" else -tax(revenue)
            rents += kind == "rent"
        if kind in {"rent", "tax", "debt"}:
            debt += row["amount"] - margin
            if row["amount"] > 0 or row["amount"] < margin and kind != "debt" or debt < 0:
                issues.append("оплата аренды и налога")
        if kind == "sale":
            served += 1
            revenue += row["amount"]
            margin = row["amount"] - (row["cost"] or 0) * n
        if row["profit"] != margin:
            issues.append("прибыль")
        if issues and len(errors) < 5:
            errors.append(f"Запись №{row['id']} — " + ", ".join(issues))
    return dict(served=served, debt=debt, rents=rents, pending=pending), errors


def audit(game, sid):
    shop = game.store(sid)
    total = game.one(f"SELECT {SUMS} FROM ledger WHERE store=?", sid)
    inventory = game.rows("""
        SELECT p.sku, p.title, p.cost, s.qty actual, COALESCE(SUM(l.movement),0) expected,
               (SELECT COALESCE(SUM(o.units),0) FROM orders o WHERE o.store=s.store AND o.sku=s.sku) coming
        FROM stock s JOIN products p USING(sku)
        LEFT JOIN ledger l ON l.store=s.store AND l.sku=s.sku
        WHERE s.store=? GROUP BY s.sku ORDER BY p.rowid""", sid)
    seen, errors = check_entries(game, sid)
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
    coming_cost = transit_cost(game, sid)
    assets = shop["cash"] + inventory_cost + coming_cost + shop["wallet"]
    sources = total["funding"] + shop["earned"] + shop["debt"]
    for label, a, b in [
        ("Касса", shop["cash"], total["net"]),
        ("Прибыль", shop["earned"], total["profit"]),
        ("Кошелёк", shop["wallet"], total["withdrawals"]),
        ("Обслужено", shop["served"], seen["served"]),
        ("Долг", shop["debt"], seen["debt"]),
        ("Дней с арендой", game.day - shop["opened"] if game.day > shop["opened"] else 0, seen["rents"]),
        *((r["title"], r["actual"], r["expected"]) for r in inventory),
        *((r["title"] + " в пути", r["coming"], seen["pending"][r["sku"]]) for r in inventory),
    ]:
        if a != b:
            errors.append(f"{label} — в игре {a}, по журналу {b}")
    if assets != sources:
        errors.append(f"Касса + товар + выводы = {assets}, финансирование + прибыль + долг = {sources}")
    return dict(ok=not errors, errors=errors, totals=total, stock=inventory, store=shop,
                inventory_cost=inventory_cost, coming_cost=coming_cost, assets_plus_draws=assets,
                funding_plus_profit=sources, revision=game.revision)

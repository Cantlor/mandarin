"""Чтение журнала и независимая сверка с текущим состоянием."""
from collections import defaultdict

from game import ALPHA, INITIAL, STEPS, RuleError

TITLES = {
    "sale": "Продажа", "buy": "Поставка", "auto": "Автозаказ", "blocked": "Отказ в закупке",
    "skip": "Пропуск", "miss": "Дефицит", "draw": "Вывод", "grow": "Расширение",
    "seed": "Капитал", "transfer_in": "Перевод в кассу", "transfer_out": "В филиал",
    "reset": "Сброс прогноза", "rule": "Настройка",
}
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
    shops = game.rows("SELECT id, name, cash, wallet FROM stores ORDER BY id")
    products = game.stock(sid)
    for product in products:
        product["history"] = game.rows("""SELECT * FROM observations WHERE store=? AND sku=?
                                         ORDER BY day DESC LIMIT 7""", sid, product["sku"])
    return dict(
        revision=game.revision, day=game.day, level=game.level, store=current, stores=shops,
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
    if kind and kind not in TITLES:
        raise RuleError("Неизвестная операция.")
    where = " WHERE l.store=? AND l.day BETWEEN ? AND ?"
    args = [sid, start, end]
    if kind:
        where += " AND l.kind=?"
        args.append(kind)
    if search.strip():
        where += " AND instr(fold(COALESCE(p.title,'') || ' ' || l.note || ' ' || l.id), ?)>0"
        args.append(search.strip().casefold())
    result = game.one(f"SELECT {SUMS} FROM ledger l LEFT JOIN products p USING(sku)" + where, *args)
    pages = max(1, (result["n"] + 19) // 20)
    page = min(page, pages)
    entries = game.rows(ENTRIES + where + " ORDER BY l.id DESC LIMIT 20 OFFSET ?", *args, (page - 1)*20)
    return dict(rows=entries, totals=result, pages=pages, page=page, revision=game.revision)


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
    # Сейчас в игре один перевод при создании второй точки.
    transfer = game.one("""
        SELECT COUNT(*) AS n, COALESCE(SUM(amount),0) AS net,
               COUNT(DISTINCT day) AS days,
               COUNT(*) FILTER (WHERE kind='transfer_out' AND store=1) AS sent,
               COUNT(*) FILTER (WHERE kind='transfer_in' AND store=2) AS received
          FROM ledger WHERE kind IN ('transfer_in','transfer_out')
    """)
    pairs = int(game.level == 3)
    if (transfer["net"] or transfer["n"] != 2*pairs or transfer["days"] != pairs
            or transfer["sent"] != pairs or transfer["received"] != pairs):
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

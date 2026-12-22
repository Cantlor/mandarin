"""Чтение журнала и независимая сверка с текущим состоянием."""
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


def audit(game, sid):
    shop = game.store(sid)
    total = game.one(f"SELECT {SUMS} FROM ledger WHERE store=?", sid)
    inventory = game.rows("""
        SELECT p.title, s.qty actual, COALESCE(SUM(l.movement),0) expected
        FROM stock s JOIN products p USING(sku)
        LEFT JOIN ledger l ON l.store=s.store AND l.sku=s.sku
        WHERE s.store=? GROUP BY s.sku ORDER BY p.rowid""", sid)
    errors = []
    for label, a, b in [
        ("Касса", shop["cash"], total["net"]),
        ("Прибыль", shop["earned"], total["profit"]),
        ("Кошелёк", shop["wallet"], total["withdrawals"]),
        *((r["title"], r["actual"], r["expected"]) for r in inventory),
    ]:
        if a != b:
            errors.append(f"{label} — в игре {a}, по журналу {b}")
    return dict(ok=not errors, errors=errors, totals=total, stock=inventory, store=shop,
                revision=game.revision)

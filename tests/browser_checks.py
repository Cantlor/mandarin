"""Проверки интерфейса в настоящем браузере на временных базах."""
import argparse
from contextlib import contextmanager
from pathlib import Path
import re
import socket
import sys
import tempfile
import threading
import time

import uvicorn
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app


@contextmanager
def isolated_server(database=None):
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host, port = sock.getsockname()
        api = create_app(database or Path(tmp) / "browser.sqlite3")
        # На Windows оборванное браузером соединение может навсегда остаться «открытым» в asyncio.
        config = uvicorn.Config(api, host=host, port=port, log_level="error", access_log=False,
                                timeout_graceful_shutdown=3)
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 12
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("Local Uvicorn startup failed.")
                time.sleep(0.05)
            yield f"http://{host}:{port}"
        finally:
            server.should_exit = True
            thread.join(8)
            if thread.is_alive():
                raise RuntimeError("Local test server did not stop.")


# Обучение скрывает разделы первых дней. Проверкам правил игры оно не нужно: у него проверки свои.
NO_GUIDE = "localStorage.setItem('mandarin-guide', 'off')"


def prepare(page, home, steps):
    """Создаём партию через API. Базы из комплекта и сохранение игрока не нужны."""
    state = page.request.get(home + "/api/state").json()
    for action, fields in steps:
        data = {"store": 1, "revision": state["revision"], **fields}
        response = page.request.post(home + "/api/" + action, data=data)
        if not response.ok:
            raise AssertionError((action, response.status, response.text()))
        state = response.json()["state"]
    page.goto(home)
    expect(page.locator(".order")).to_be_visible()


NETWORK = [
    ("sell", {}), ("buy", {"sku": "apple", "qty": 10}),
    ("auto", {"enabled": True, "low": 2, "target": 5}),
    ("advance", {"days": 1}), ("grow", {}),
    ("advance", {"days": 7}), ("grow", {}), ("advance", {"days": 1}),
]


def store_during_sale(page, home, out):
    prepare(page, home, NETWORK)
    sell = page.locator(".order [data-action=sell]")
    branch = page.locator('[data-action="store:2"]')
    expect(sell).to_have_text("Продать за 320 ₽")
    # Сервер уже провёл продажу. Проверяем доступность выбора до доставки ответа.
    locked = []

    def inspect_pending_sale(route):
        response = route.fetch()
        try:
            locked.append(branch.is_disabled())
        finally:
            route.fulfill(response=response)

    page.route("**/api/sell", inspect_pending_sale, times=1)
    sell.click()
    expect(page.locator(".queue b")).to_have_text("23")
    if locked != [True]:
        raise AssertionError("Смена точки доступна во время продажи")
    expect(branch).to_be_enabled()
    expect(page.locator('[data-action="store:1"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator("h1")).to_contain_text("У парка")
    expect(sell).to_have_text("Продать за 640 ₽")
    with page.expect_response("**/api/sell") as sale:
        sell.click()
    state = sale.value.json()["state"]
    row = next(r for r in state["recent"] if r["kind"] == "sale")
    if (row["store"], row["sku"], row["units"], row["amount"]) != (1, "pear", 2, 640):
        raise AssertionError("Проведён другой чек")
    expect(page.locator(".queue b")).to_have_text("22")
    branch.click()
    expect(page.locator("h1")).to_contain_text("У реки")
    expect(page.locator(".cash .amount")).to_have_text("2\u00a0060 ₽")
    expect(sell).to_have_text("Продать за 300 ₽")


def audit_after_another_tab(page, home, out):
    prepare(page, home, NETWORK)
    page.locator('[data-action="store:2"]').click()
    expect(page.locator("h1")).to_contain_text("У реки")
    page.locator('nav [data-action="tab:journal"]').click()
    count = page.locator(".figures .metric b").first
    expect(count).to_have_text("13")
    other = page.context.new_page()
    other.goto(home)
    other.locator('[data-action="store:2"]').click()
    expect(other.locator("h1")).to_contain_text("У реки")
    other.locator(".order [data-action=sell]").click()
    expect(other.locator(".queue b")).to_have_text("23")
    page.locator("[data-action=audit]").click()
    expect(page.locator("#dialogTitle")).to_have_text("Итоги сходятся")
    expect(page.locator("#dialog")).to_contain_text("Записей 14")
    page.get_by_role("button", name="Готово").click()
    expect(count).to_have_text("14")
    rows = page.locator(".transactions tbody tr")
    expect(rows).to_have_count(14)
    expect(rows.first).to_contain_text("300 ₽")
    expect(rows.first).to_contain_text("2\u00a0360 ₽")
    for width in (320, 768, 1280):
        page.set_viewport_size({"width": width, "height": 844})
        if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
            raise AssertionError(f"Журнал шире экрана при {width} px")


def purchase_input(page, home, out):
    prepare(page, home, [])
    page.locator('[data-action="buy:pear"]').click()
    qty = page.locator('[name="qty"]')
    save = page.locator("#dialog [type=submit]")
    preview = page.locator("#purchase")
    for invalid in ("-10", "1.5", "0", "201", ""):
        qty.fill(invalid)
        expect(save).to_be_disabled()
        expect(preview).to_contain_text("целое число от 1 до 200")
        expect(preview).not_to_contain_text("Касса после заказа")
    qty.fill("7")
    expect(save).to_be_enabled()
    expect(preview).to_contain_text("1\u00a0330 ₽")
    save.click()
    expect(page.locator(".cash .amount")).to_have_text("16\u00a0230 ₽")
    pears = page.locator("#products tr", has_text="Груши")
    expect(pears).to_contain_text("6 кг")
    expect(pears).to_contain_text("едет 7 кг")


def stock_shortage(page, home, out):
    prepare(page, home, [("advance", {"days": 5})])
    order = page.locator(".order")
    buy = order.get_by_role("button", name="Заказать на завтра")
    for width in (390, 320, 401, 600, 800, 1024, 1280):
        page.set_viewport_size({"width": width, "height": 844})
        expect(order.get_by_text("в наличии 0 кг")).to_be_visible()
        expect(buy).to_be_visible()
        box = buy.bounding_box()
        if box["x"] < 0 or box["x"] + box["width"] > width + 0.5:
            raise AssertionError(f"Кнопка за пределами экрана при {width} px")
        if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
            raise AssertionError(f"Страница шире экрана при {width} px")
        if out and width == 390:
            page.evaluate("document.fonts.ready")
            page.screenshot(path=str(out / "10-shortage-mobile.png"), animations="disabled")
    buy.click()
    page.locator('[name="qty"]').fill("4")
    page.locator("#dialog [type=submit]").click()
    # Товар едет до утра: сегодня продать нельзя, а срок виден рядом с заказом.
    expect(order).to_contain_text("утром приедет 4")
    expect(order.locator("[data-action=sell]")).to_have_count(0)


# Места ящиков в сцене и основной цвет товара. Верх ящика занимает 26×11 точек.
CRATES = {
    1: [(110, 72, "ff8822"), (184, 72, "f64d45"), (99, 96, "b5d545"), (192, 96, "9866d4")],
    2: [(90, 72, "ff8822"), (118, 72, "f64d45"), (176, 72, "b5d545"), (204, 72, "9866d4"),
        (88, 96, "f64d45"), (210, 96, "ffdc54")],
}


def pixels(page, areas):
    """Сколько точек заданного цвета нарисовано в каждом прямоугольнике самого Canvas."""
    return page.evaluate("""areas => {
        const c = document.querySelector(".scene canvas").getContext("2d")
        return areas.map(([x, y, w, h, color]) => {
            const data = c.getImageData(x, y, w, h).data
            let n = 0
            for (let i = 0; i < data.length; i += 4)
                n += [0, 1, 2].every(k => data[i + k] === parseInt(color.slice(2 * k, 2 * k + 2), 16))
            return n
        })
    }""", areas)


def crate_pixels(page, level):
    return pixels(page, [(x, y - 5, 26, 11, color) for x, y, color in CRATES[level]])


def stock_in_crates(page, home, out):
    prepare(page, home, [])
    canvas = page.locator(".scene canvas")
    expect(canvas).to_have_attribute(
        "aria-label", "Фруктовая лавка. В ящиках: мандарины 26, яблоки 14, груши 6, виноград 6")
    start = crate_pixels(page, 1)
    if not all(start):
        raise AssertionError(f"Товар есть на складе, но ящик пуст: {start}")
    page.locator('[data-action="buy:pear"]').click()
    page.locator('[name="qty"]').fill("7")
    page.locator("#dialog [type=submit]").click()
    expect(page.locator("#products")).to_contain_text("едет 7 кг")
    if crate_pixels(page, 1) != start:
        raise AssertionError("Товар ещё в пути, а ящики уже изменились")
    prepare(page, home, [("skip", {})] * 12 + [("advance", {"days": 1})])
    expect(canvas).to_have_attribute("aria-label", re.compile("груши 13"))
    bought = crate_pixels(page, 1)
    if bought[2] <= start[2]:
        raise AssertionError(f"Утренняя поставка должна наполнить ящик груш: {start} → {bought}")

    prepare(page, home, [("advance", {"days": 5})])
    stock = page.request.get(home + "/api/state").json()["stock"]
    shown = crate_pixels(page, 1)
    if [p["qty"] > 0 for p in stock] != [n > 0 for n in shown] or all(shown):
        raise AssertionError(f"Пустой ящик не совпал с нулевым остатком: {stock} {shown}")


def crates_after_growth(page, home, out):
    prepare(page, home, NETWORK[:5])
    stock = page.request.get(home + "/api/state").json()["stock"]
    shown = crate_pixels(page, 2)
    if len(stock) != 6 or [p["qty"] > 0 for p in stock] != [n > 0 for n in shown]:
        raise AssertionError(f"Ящики магазина не совпали со складом: {stock} {shown}")


def van_brings_goods(page, home, out):
    """Часы страницы стоят, поэтому кадры поездки не зависят от скорости компьютера."""
    def van():
        body, orange, pear, apple = pixels(page, [
            (8, 73, 80, 25, color) for color in ("fff5d3", "ff8822", "b5d545", "f64d45")])
        return body > 500, orange > 0, pear > 0, apple > 0

    def expect_van(moment, *seen):
        if van() != seen:
            raise AssertionError(f"{moment}: кузов, мандарин, груша, яблоко = {van()}, ждали {seen}")

    def buy(sku):
        page.locator(f'[data-action="buy:{sku}"]').click()
        page.locator("#dialog [type=submit]").click()
        expect(page.locator("#dialog")).not_to_be_visible()

    def next_day():
        page.locator('.controls [data-action="tomorrow"]').click()
        page.locator("#dialog [type=submit]").click()
        expect(page.locator("#dialog")).not_to_be_visible()

    page.emulate_media(reduced_motion="no-preference")
    page.clock.install()
    prepare(page, home, [])
    page.clock.pause_at(time.time() + 60)
    expect_van("До закупки", True, True, False, False)
    buy("pear")
    expect_van("Отъезжает", True, True, False, False)
    page.clock.run_for(900)
    expect_van("Уехал", False, False, False, False)
    # Продажа перерисовывает игру посреди поездки. Рейс продолжается.
    page.locator(".order [data-action=sell]").click()
    expect(page.locator(".queue b")).to_have_text("11")
    expect_van("Уехал, продан чек", False, False, False, False)
    page.clock.run_for(1200)
    expect_van("Ждём утра", False, False, False, False)
    next_day()
    page.clock.run_for(900)
    expect_van("Вернулся утром", True, False, True, False)
    # Без анимации фургон сразу уезжает и сразу возвращается.
    page.emulate_media(reduced_motion="reduce")
    buy("apple")
    expect_van("Без анимации, заказ", False, False, False, False)
    next_day()
    expect_van("Без анимации, утро", True, False, False, True)


def wait_cursor_only_when_slow(page, home, out):
    page.clock.install()
    prepare(page, home, [])
    page.clock.pause_at(time.time() + 60)
    waiting = page.locator("body.busy")
    held = []
    page.route("**/api/sell", lambda route: held.append(route), times=1)
    with page.expect_request("**/api/sell"):
        page.locator(".order [data-action=sell]").click()
    page.clock.run_for(200)
    expect(waiting).to_have_count(0)
    page.clock.run_for(200)
    expect(waiting).to_have_count(1)
    held[0].continue_()
    expect(page.locator(".queue b")).to_have_text("11")
    expect(waiting).to_have_count(0)


def town_map_and_scenes(page, home, out):
    """Обе точки видны сразу и на карте, а за прилавком у них разные места."""
    prepare(page, home, [])
    expect(page.locator(".town .future")).to_have_text("Будущий филиал")
    expect(page.locator(".stores")).to_have_count(0)
    prepare(page, home, NETWORK)
    # Фон без лавки, фургона и очереди: левый и правый край сцены.
    read = """() => {
        const c = document.querySelector(".scene canvas").getContext("2d")
        return [[0, 24, 80, 42], [262, 24, 122, 54]].flatMap(a => [...c.getImageData(...a).data])
    }"""
    park = page.evaluate(read)
    page.locator('.map [data-action="place:2"]').click()
    expect(page.locator("h1")).to_contain_text("У реки")
    expect(page.locator('.map [data-action="place:2"]:focus')).to_have_attribute("aria-pressed", "true")
    expect(page.locator('[data-action="store:2"]')).to_have_attribute("aria-pressed", "true")
    river = page.evaluate(read)
    changed = sum(park[i:i + 3] != river[i:i + 3] for i in range(0, len(park), 4)) / (len(park) / 4)
    if changed < 0.9:
        raise AssertionError(f"Фон второй точки отличается только на {changed:.0%}")
    for width in (320, 390, 768, 941, 1280):
        page.set_viewport_size({"width": width, "height": 844})
        area, first, second = (page.locator(x).bounding_box() for x in (".map", ".pin1", ".pin2"))
        for pin in (first, second):
            if pin["x"] < area["x"] or pin["x"] + pin["width"] > area["x"] + area["width"]:
                raise AssertionError(f"Отметка выходит за карту при {width} px")
        if first["x"] + first["width"] > second["x"] and first["y"] + first["height"] > second["y"]:
            raise AssertionError(f"Отметки перекрываются при {width} px")
        if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
            raise AssertionError(f"Страница шире экрана при {width} px")
    page.locator('[data-action="store:1"]').click()
    expect(page.locator("h1")).to_contain_text("У парка")


def automation_starts_from_button(page, home, out):
    """Одна кнопка включает правило в обеих точках. Раньше форма без галочки сохраняла «выключен»."""
    prepare(page, home, NETWORK + [("advance", {"days": 3}), ("auto", {"enabled": False, "low": 12, "target": 30})])
    before = page.request.get(home + "/api/state").json()["store"]["cash"]
    page.locator('main [data-action="auto"]').click()
    submit = page.locator("#dialog [type=submit]")
    expect(submit).to_contain_text("Включить и заказать на")
    expect(page.locator("#planTotal")).to_contain_text("«У реки»")
    submit.click()
    expect(page.locator("#toast")).to_contain_text("Автозаказ включён во всей сети")
    expect(page.locator('main [data-action="auto"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".branches")).not_to_contain_text("автозаказ выключен")
    for store in (1, 2):
        state = page.request.get(f"{home}/api/state?store={store}").json()
        last = page.request.get(f"{home}/api/ledger?store={store}&kind=auto").json()["rows"]
        if not state["store"]["auto"] or not last or "Цель на утро 30 кг" not in last[0]["note"]:
            raise AssertionError(f"Автозаказ точки {store} ничего не заказал")
        if store == 1 and state["store"]["cash"] >= before:
            raise AssertionError("Заказ не списал деньги")
    page.locator('main [data-action="auto"]').click()
    page.locator('#dialog [data-action="autoOff"]').click()
    expect(page.locator('main [data-action="auto"]')).to_have_attribute("aria-pressed", "false")


def order_and_day_report(page, home, out):
    """Общий заказ, итоги закрытого дня и отчёт, где числа сходятся между собой."""
    prepare(page, home, [("advance", {"days": 2})])
    page.locator('nav [data-action="tab:supply"]').click()
    button = page.locator('main [data-action="order"]')
    page.locator('.orderQty[name="grape"]').fill("200")
    expect(button).to_be_disabled()
    expect(page.locator("#orderTotal")).to_contain_text("не хватает")
    for sku, qty in (("orange", 12), ("apple", 0), ("pear", 10), ("grape", 9)):
        page.locator(f'.orderQty[name="{sku}"]').fill(str(qty))
    expect(button).to_have_text("Заказать на 5\u00a0410 ₽")
    for width in (320, 390, 768, 1280):
        page.set_viewport_size({"width": width, "height": 844})
        for part in (page.locator(".orderQty").first, button):
            box = part.bounding_box()
            if box["x"] < 0 or box["x"] + box["width"] > width:
                raise AssertionError(f"Заказ выходит за экран при {width} px")
    button.click()
    # После заказа видна сцена: фургон уехал за товаром.
    expect(page.locator("#toast")).to_contain_text("товаров 3, 31 кг за 5\u00a0410\u00a0₽")
    expect(page.locator(".scene canvas")).to_be_visible()
    page.locator('main [data-action="tomorrow"]').first.click()
    page.locator("#dialog [type=submit]").click()
    expect(page.locator(".recap h2")).to_have_text("Итоги: день 3")
    page.locator('[data-action="recapReport"]').click()
    expect(page.locator(".tiles")).to_be_visible()
    data = page.request.get(home + "/api/report?start=3&end=3").json()["totals"]
    money = lambda n: f"{n:,} ₽".replace(",", "\u00a0")
    expect(page.locator(".tile b").first).to_have_text(money(data["revenue"]))
    page.locator('[data-action="part:tables"]').click()
    expect(page.locator(".statement").nth(1)).to_contain_text(money(data["closing"]))
    page.locator('[data-action="part:main"]').click()
    page.locator('[data-action="period:all"]').click()
    expect(page.locator(".daysCard .bar")).to_have_count(4)
    page.locator(".daysCard .bar").nth(2).focus()
    expect(page.locator(".daysCard .bar").nth(2).locator(".tip")).to_contain_text(money(data["revenue"]))
    for width in (320, 390, 768, 1280):
        page.set_viewport_size({"width": width, "height": 844})
        if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
            raise AssertionError(f"Отчёт шире экрана при {width} px")
    page.locator('[data-action="reportJournal"]').click()
    expect(page.locator(".transactions")).to_be_visible()
    page.locator("#kind").select_option("supply")
    expect(page.locator(".transactions tbody")).not_to_contain_text("Продажа")


def dashboard_shows_profit(page, home, out):
    """Дашборд: порядок товаров, вклад точек, прибыль по дням и ушедшие покупатели как в ответе сервера."""
    prepare(page, home, NETWORK + [("skip", {}), ("advance", {"days": 2})])
    page.locator('nav [data-action="tab:report"]').click()
    page.locator('[data-action="period:all"]').click()
    data = page.request.get(home + "/api/report").json()
    money = lambda n: f"{n:,} ₽".replace(",", "\u00a0")
    products, parts = page.locator("#productsChart"), page.locator("#productsChart .parts li")
    stores = page.locator("#storesChart .parts li")
    expect(page.locator('[data-action="period:all"]')).to_have_attribute("aria-pressed", "true")

    def ranked(pick):
        """Список по убыванию, дуги пропорциональны числам, в центре сумма, точки в том же показателе."""
        order = sorted(data["products"], key=pick, reverse=True)
        total = sum(map(pick, order))
        expect(parts.first).to_contain_text(order[0]["title"])
        expect(parts.first).to_contain_text(money(pick(order[0])))
        expect(products.locator(".hole b")).to_have_text(money(total))
        for p in order:
            arc = products.locator(f'.arc[data-part="{p["sku"]}"]')
            if not pick(p):
                expect(arc).to_have_count(0)
                continue
            length = float(arc.get_attribute("stroke-dasharray").split()[0])
            if abs(length - pick(p) * 100 / total) > 0.6:
                raise AssertionError(f"Дуга {p['sku']}: {length}, доля {pick(p) * 100 / total}")
        for store in data["stores"]:
            mine = sum(pick(x) for x in data["mix"] if x["store"] == store["id"])
            expect(stores.filter(has_text=store["name"])).to_contain_text(money(mine))

    ranked(lambda p: p["profit"])
    page.locator('[data-action="measure:missed"]').click()
    ranked(lambda p: p["lost_profit"] + p["passed_profit"])
    expect(page.locator('[data-action="measure:missed"]:focus')).to_have_attribute("aria-pressed", "true")
    # Доля под мышью или в фокусе показана в центре, без неё возвращается сумма.
    whole = products.locator(".hole b").inner_text()
    second = parts.nth(1).get_attribute("data-value")
    parts.nth(1).hover()
    expect(products.locator(".hole b")).to_have_text(second)
    page.locator("h1").hover()
    expect(products.locator(".hole b")).to_have_text(whole)
    parts.nth(1).focus()
    page.locator("h1").hover()
    expect(products.locator(".hole b")).to_have_text(second)

    t = data["totals"]
    asked = t["sold"] + t["lost_units"] + t["passed_units"]
    page.locator('[data-action="part:buyers"]').click()
    expect(page.locator('[data-action="part:buyers"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#demandChart .lead")).to_contain_text(f"{t['sold']} из {asked} кг")
    page.locator('[data-action="part:main"]').click()
    spent = page.locator("#moneyChart .parts li")
    expect(page.locator("#moneyChart .hole b")).to_have_text(money(t["revenue"]))
    for name, key in (("Закупочная цена", "cost_of_sales"), ("Аренда", "rent"), ("Налог", "tax"),
                      ("Расширение", "fees"), ("Прибыль", "profit")):
        expect(spent.filter(has_text=name)).to_contain_text(money(t[key]))
    if sum(t[k] for k in ("cost_of_sales", "rent", "tax", "fees", "profit")) != t["revenue"]:
        raise AssertionError("Доли не складываются в выручку")
    points = page.locator("#trendChart .bar")
    expect(points).to_have_count(data["day"] - 1)
    last = {x["store"]: x["profit"] for x in data["trend"] if x["day"] == data["day"] - 1}
    points.last.focus()
    for value in (*last.values(), sum(last.values())):
        expect(points.last.locator(".tip")).to_contain_text(money(value))
    expect(points.first.locator(".tip")).to_contain_text("ещё закрыта")

    page.locator('[data-action="part:buyers"]').click()
    gone = page.locator(".goneList tbody tr")
    expect(gone).to_have_count(len(data["gone"]))
    first = data["gone"][0]
    expect(gone.first).to_contain_text(first["buyer"])
    expect(gone.first).to_contain_text(money(first["profit"]))
    expect(page.locator(".tile", has_text="Упущенная прибыль")).to_contain_text(money(t["lost_profit"] + t["passed_profit"]))
    for width in (320, 390, 768, 1024, 1280):
        page.set_viewport_size({"width": width, "height": 844})
        if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
            raise AssertionError(f"Дашборд шире экрана при {width} px")
    page.locator('[data-action="part:main"]').click()
    page.locator('[data-action="store:2"]').click()
    expect(page.locator("#productsChart .hole")).to_be_visible()
    expect(page.locator("#storesChart")).to_have_count(0)
    # День с убытком: доли прибыли нет, вместо бублика честное пояснение.
    loss = next(x for x in data["trend"] if x["store"] == 1 and x["profit"] < 0)
    page.locator('[data-action="store:1"]').click()
    expect(page.locator('[data-action="store:1"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".tiles")).to_be_visible()
    for field in ("#reportEnd", "#reportStart"):
        page.locator(field).fill(str(loss["day"]))
        page.locator(field).press("Enter")
        expect(page.locator(".tiles")).to_be_visible()
    expect(page.locator("#moneyChart")).to_contain_text("Расходы больше выручки на")
    expect(page.locator("#moneyChart .donut")).to_have_count(0)


def new_game_from_button(page, home, out):
    """Кнопка начинает партию заново из любой вкладки и точки. Отмена ничего не меняет."""
    prepare(page, home, NETWORK)
    page.locator('[data-action="store:2"]').click()
    expect(page.locator("h1")).to_contain_text("У реки")
    page.locator('nav [data-action="tab:report"]').click()
    expect(page.locator(".tiles")).to_be_visible()
    menu, button = page.locator('header [data-action="menu"]'), page.locator('#dialog [data-action="restart"]')
    before = page.request.get(home + "/api/state").json()
    menu.click()
    button.click()
    expect(page.locator("#dialog")).to_contain_text("День 10")
    page.keyboard.press("Escape")
    if page.request.get(home + "/api/state").json() != before:
        raise AssertionError("Отмена изменила партию")
    for width in (320, 390, 1280):
        page.set_viewport_size({"width": width, "height": 844})
        box = menu.bounding_box()
        if box["x"] < 0 or box["x"] + box["width"] > width:
            raise AssertionError(f"Меню за экраном при {width} px")
    menu.click()
    button.click()
    page.locator("#dialog [type=submit]").click()
    expect(page.locator("#toast")).to_contain_text("Прежняя партия сохранена в файле")
    expect(page.locator("h1")).to_contain_text("Ларёк «У парка»")
    expect(page.locator(".day")).to_contain_text("День 1")
    expect(page.locator(".cash .amount")).to_have_text("17\u00a0560 ₽")
    expect(page.locator(".stores")).to_have_count(0)
    page.locator(".order [data-action=sell]").click()
    expect(page.locator(".queue b")).to_have_text("11")
    page.locator('nav [data-action="tab:journal"]').click()
    expect(page.locator(".figures .metric b").first).to_have_text("10")


def forecast_fills_order(page, home, out):
    """Заказ заполнен по прогнозу сервера, правки игрока можно вернуть, план точки открывается из отчёта."""
    prepare(page, home, NETWORK + [("sell", {"store": 2})] * 8)
    page.locator('nav [data-action="tab:report"]').click()
    page.locator('[data-action="part:buyers"]').click()
    page.locator('[data-action="planStore:2"]').click()
    expect(page.locator("h1")).to_contain_text("Закупки")
    expect(page.locator('[data-action="store:2"]')).to_have_attribute("aria-pressed", "true")
    state = page.request.get(home + "/api/state?store=2").json()
    plan = {x["sku"]: x["units"] for x in state["plan"]["lines"]}
    price = sum(plan[p["sku"]] * p["cost"] for p in state["stock"])
    if not any(plan.values()):
        raise AssertionError(f"План не готов: {state['plan']}")

    def filled():
        for sku, units in plan.items():
            expect(page.locator(f'.orderQty[name="{sku}"]')).to_have_value(str(units))

    filled()
    for box in page.locator(".orderQty").all():
        box.fill("0")
    expect(page.locator("#orderTotal")).to_have_text("Ничего не выбрано")
    page.locator('[data-action="fill"]').click()
    filled()
    page.locator('main [data-action="order"]').click()
    expect(page.locator(".scene canvas")).to_be_visible()
    after = page.request.get(home + "/api/state?store=2").json()
    came = {p["sku"]: p["coming"] for p in after["stock"]}
    if came != plan or after["store"]["cash"] != state["store"]["cash"] - price:
        raise AssertionError(f"Заказано {came}, план {plan}")


def branch_opens_tomorrow(page, home, out):
    """Филиал сегодня закупается, а торгует с завтрашнего утра."""
    prepare(page, home, NETWORK[:7])
    page.locator('[data-action="store:2"]').click()
    expect(page.locator(".order")).to_contain_text("Открываемся завтра")
    expect(page.locator("#products")).to_contain_text("едет 16 кг")
    expect(page.locator(".branches")).to_contain_text("Откроется завтра")
    page.locator('.order [data-action="tomorrow"]').click()
    page.locator("#dialog [type=submit]").click()
    expect(page.locator(".queue b")).to_have_text("24")
    expect(page.locator("#products tr").first).to_contain_text("16 кг")
    expect(page.locator(".due")).to_contain_text("аренда 2\u00a0000 ₽")


def debt_is_visible_and_payable(page, home, out):
    """На аренду не хватило денег: виден долг, расширение закрыто, владелец может помочь."""
    prepare(page, home, [("buy", {"sku": "grape", "qty": 88}), ("buy", {"sku": "apple", "qty": 7})]
            + [("skip", {})] * 12)
    expect(page.locator(".due")).to_contain_text("800 ₽")
    page.locator('.order [data-action="tomorrow"]').click()
    page.locator("#dialog [type=submit]").click()
    expect(page.locator(".cash .amount")).to_have_text("0 ₽")
    expect(page.locator(".due")).to_contain_text("590 ₽")
    for width in (320, 390, 1280):
        page.set_viewport_size({"width": width, "height": 844})
        if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
            raise AssertionError(f"Страница шире экрана при {width} px")
    page.locator('[data-action="invest"]').click()
    page.locator('[name="amount"]').fill("2000")
    page.locator("#dialog [type=submit]").click()
    expect(page.locator(".cash .amount")).to_have_text("1\u00a0410 ₽")
    expect(page.locator('[data-action="invest"]')).to_have_count(0)


def old_server_is_named(page, home, out):
    """Файлы обновили, а процесс остался прежним. Игра говорит об этом вместо странного поведения."""
    def previous(route):
        state = route.fetch().json()
        del state["build"]
        route.fulfill(json=state)
    page.route("**/api/state*", previous)
    page.goto(home)
    expect(page.locator("main h1")).to_have_text("Перезапустите игру")
    page.unroute("**/api/state*")
    page.locator('[data-action="retry"]').click()
    expect(page.locator(".order")).to_be_visible()


def first_days_teach_step_by_step(page, home, out):
    """День 1 — только продажи, день 2 — заказ, день 3 — всё остальное. Товара первого дня хватает всем."""
    guide, queue = page.locator(".guide"), page.locator(".queue b")
    tab = lambda name: page.locator(f'nav [data-action="tab:{name}"]')

    def serve_all():
        for left in range(int(queue.inner_text()) - 1, -1, -1):
            page.locator(".order [data-action=sell]").click()
            expect(queue).to_have_text(str(left))
        page.locator(".order [data-action=tomorrow]").click()
        page.locator("#dialog [type=submit]").click()

    page.goto(home)
    expect(guide).to_contain_text("я Мандарик")
    expect(page.locator(".order [data-action=sell].spot")).to_have_count(1)
    expect(page.locator("nav")).to_have_count(0)
    for hidden in ("buy:apple", "simulate", "auto", "grow", "tab:supply"):
        expect(page.locator(f'[data-action="{hidden}"]')).to_have_count(0)
    serve_all()
    # Второй день: появилась только закупка. Помощник ведёт к ней и подсвечивает заказ.
    expect(page.locator(".recap h2")).to_have_text("Итоги: день 1")
    expect(page.locator(".recap")).to_contain_text("Никто не ушёл с пустыми руками")
    expect(page.locator("nav button")).to_have_count(2)
    expect(page.locator('[data-action="auto"]')).to_have_count(0)
    guide.locator('[data-action="tab:supply"]').click()
    expect(page.locator('main [data-action="order"].spot')).to_have_count(1)
    page.locator('main [data-action="order"]').click()
    expect(guide).to_contain_text("приедет утром")
    serve_all()
    expect(page.locator(".recap")).to_contain_text("Никто не ушёл с пустыми руками")
    # Третий день: открыто всё, помощник предлагает автозаказ.
    expect(page.locator("nav button")).to_have_count(4)
    expect(page.locator('[data-action="simulate"]')).to_be_visible()
    guide.locator('[data-action="auto"]').click()
    page.locator("#dialog [type=submit]").click()
    expect(guide).to_contain_text("заказывает сама")
    # Обучение можно пропустить, выбор переживает перезагрузку, вернуть подсказки можно из меню.
    page.locator('.guide [data-action="guideOff"]').click()
    expect(guide).to_have_count(0)
    page.reload()
    expect(tab("journal")).to_be_visible()
    expect(guide).to_have_count(0)
    page.locator('header [data-action="menu"]').click()
    page.locator('#dialog [data-action="guideOn"]').click()
    expect(guide).to_be_visible()


def lens_explains_without_acting(page, home, out):
    """Режим «Что это?» объясняет части экрана и ничего не продаёт, пока включён."""
    prepare(page, home, [("advance", {"days": 3})])
    lens, card = page.locator('header [data-action="lens"]'), page.locator("#lens")
    before = page.request.get(home + "/api/state").json()
    lens.click()
    expect(card).to_contain_text("Ничего не купится")
    page.locator(".order .orange").click()
    expect(card).to_contain_text("Берёт заказ целиком")
    page.locator('[data-action="crate:apple"]').click()
    expect(card).to_contain_text("Ящик на прилавке")
    page.locator('main [data-action="auto"]').click()
    expect(card).to_contain_text("Автозаказ")
    page.locator('main [data-action="tomorrow"]').first.click()
    page.locator(".cash").focus()
    page.keyboard.press("Enter")
    expect(card).to_contain_text("Деньги этой точки")
    expect(page.locator("#dialog")).not_to_be_visible()
    if page.request.get(home + "/api/state").json() != before:
        raise AssertionError("Режим подсказок изменил партию")
    # Каждая часть, у которой есть рамка, знает своё объяснение. Вкладки переключаются как обычно.
    for tab in ("shop", "supply", "report", "journal"):
        page.locator(f'nav [data-action="tab:{tab}"]').click()
        if tab == "report":
            expect(page.locator(".tiles")).to_be_visible()
        parts = page.locator("[data-hint]:visible")
        for i in range(parts.count()):
            parts.nth(i).focus()
            page.keyboard.press("Enter")
            expect(card.locator("b")).not_to_have_text("Что это?")
    for width in (320, 1280):
        page.set_viewport_size({"width": width, "height": 700})
        box = card.bounding_box()
        if box["x"] < 0 or box["x"] + box["width"] > width:
            raise AssertionError(f"Объяснение за экраном при {width} px")
    page.keyboard.press("Escape")
    expect(card).to_be_empty()
    expect(lens).to_have_attribute("aria-pressed", "false")
    page.locator('nav [data-action="tab:shop"]').click()
    page.locator(".order .plain").click()
    expect(page.locator(".queue b")).to_have_text("11")


def crate_fills_to_the_mark(page, home, out):
    """Ящик закупки складывается из остатка, товара в пути и заказа. Кнопки меняют число и сумму."""
    prepare(page, home, [("advance", {"days": 1}), ("buy", {"sku": "apple", "qty": 2})])
    page.locator('nav [data-action="tab:supply"]').click()
    state = page.request.get(home + "/api/state").json()
    planned = {x["sku"]: x["units"] for x in state["plan"]["lines"]}
    for p in state["stock"]:
        row = page.locator(f'tr[data-sku="{p["sku"]}"]')
        units = planned[p["sku"]]
        for name, amount in (("left", p["evening"]), ("road", p["coming"]), ("mine", units)):
            expect(row.locator(f"i.{name}")).to_have_count(1 if amount > 0 else 0)
        # План доводит ящик ровно до пунктира.
        if units and p["evening"] + p["coming"] + units != p["target"]:
            raise AssertionError(f"{p['sku']}: план не доходит до черты")
        expect(row.locator(".crateBar em")).to_have_text(str(p["target"]))
    orange, cost = page.locator('.orderQty[name="orange"]'), state["stock"][0]["cost"]
    page.locator('[data-action="more:orange"]').click()
    expect(orange).to_have_value(str(planned["orange"] + 1))
    expect(page.locator('tr[data-sku="orange"] .lineSum')).to_have_text(
        f"{(planned['orange'] + 1) * cost:,} ₽".replace(",", "\u00a0"))
    orange.fill("0")
    page.locator('[data-action="less:orange"]').click()
    expect(orange).to_have_value("0")
    expect(page.locator('tr[data-sku="orange"] i.mine')).to_have_count(0)


CHECKS = (store_during_sale, audit_after_another_tab, purchase_input, stock_shortage,
          stock_in_crates, crates_after_growth, van_brings_goods, wait_cursor_only_when_slow, town_map_and_scenes,
          automation_starts_from_button, order_and_day_report, dashboard_shows_profit, new_game_from_button, forecast_fills_order,
          branch_opens_tomorrow, debt_is_visible_and_payable, old_server_is_named,
          first_days_teach_step_by_step, lens_explains_without_acting, crate_fills_to_the_mark)
LEARNING = (first_days_teach_step_by_step, lens_explains_without_acting)


def run_checks(browser, out=None, checks=CHECKS):
    failed = []
    for check in checks:
        with isolated_server() as home:
            context = browser.new_context(locale="ru-RU", reduced_motion="reduce")
            if check not in LEARNING:
                context.add_init_script(NO_GUIDE)
            try:
                check(context.new_page(), home, out)
                print("OK", check.__name__, flush=True)
            except AssertionError as error:
                failed.append(f"{check.__name__}\n{error}")
            finally:
                context.close()
    if failed:
        raise AssertionError("\n\n".join(failed))
    print(f"Browser checks passed: {len(checks)} of {len(CHECKS)}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser", choices=("chrome", "msedge", "chromium"))
    channel = parser.parse_args().browser
    with sync_playwright() as playwright:
        engine = playwright.chromium.launch(channel=None if channel == "chromium" else channel)
        try:
            run_checks(engine)
        finally:
            engine.close()

"""Четыре проверки интерфейса в настоящем браузере на временных базах."""
import argparse
from contextlib import contextmanager
from pathlib import Path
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
    ("auto", {"enabled": True, "low": 3, "target": 10}),
    ("advance", {"days": 1}), ("grow", {}),
    ("advance", {"days": 7}), ("grow", {}),
]


def store_during_sale(page, home, out):
    prepare(page, home, NETWORK)
    sell = page.locator(".order [data-action=sell]")
    branch = page.locator("#branch")
    expect(sell).to_have_text("Продать за 260 ₽")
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
    expect(branch).to_have_value("1")
    expect(page.locator("h1")).to_contain_text("У парка")
    expect(sell).to_have_text("Продать за 130 ₽")
    with page.expect_response("**/api/sell") as sale:
        sell.click()
    state = sale.value.json()["state"]
    row = next(r for r in state["recent"] if r["kind"] == "sale")
    if (row["store"], row["sku"], row["units"], row["amount"]) != (1, "grape", 2, 130):
        raise AssertionError("Проведён другой чек")
    expect(page.locator(".queue b")).to_have_text("22")
    branch.select_option("2")
    expect(page.locator("h1")).to_contain_text("У реки")
    expect(page.locator(".cash .amount")).to_have_text("716 ₽")
    expect(sell).to_have_text("Продать за 316 ₽")


def audit_after_another_tab(page, home, out):
    prepare(page, home, NETWORK)
    page.locator("#branch").select_option("2")
    expect(page.locator("h1")).to_contain_text("У реки")
    page.locator('nav [data-action="tab:journal"]').click()
    count = page.locator(".figures .metric b").first
    expect(count).to_have_text("7")
    other = page.context.new_page()
    other.goto(home)
    other.locator("#branch").select_option("2")
    expect(other.locator("h1")).to_contain_text("У реки")
    other.locator(".order [data-action=sell]").click()
    expect(other.locator(".queue b")).to_have_text("23")
    page.locator("[data-action=audit]").click()
    expect(page.locator("#dialogTitle")).to_have_text("Итоги сходятся")
    expect(page.locator("#dialog")).to_contain_text("Записей 8")
    page.get_by_role("button", name="Готово").click()
    expect(count).to_have_text("8")
    rows = page.locator(".transactions tbody tr")
    expect(rows).to_have_count(8)
    expect(rows.first).to_contain_text("316 ₽")
    expect(rows.first).to_contain_text("1\u00a0032 ₽")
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
        expect(preview).not_to_contain_text("Касса после закупки")
    qty.fill("7")
    expect(save).to_be_enabled()
    expect(preview).to_contain_text("196 ₽")
    save.click()
    expect(page.locator(".cash .amount")).to_have_text("2\u00a0728 ₽")
    expect(page.locator("#products tr", has_text="Груши")).to_contain_text("15 шт.")


def stock_shortage(page, home, out):
    prepare(page, home, [("advance", {"days": 5})])
    order = page.locator(".order")
    buy = order.get_by_role("button", name="Докупить товар")
    for width in (390, 320, 401, 600, 800, 1024, 1280):
        page.set_viewport_size({"width": width, "height": 844})
        expect(order.get_by_text("в наличии 0 шт.")).to_be_visible()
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
    expect(order.locator("[data-action=sell]")).to_have_text("Продать за 180 ₽")


def run_checks(browser, out=None):
    failed = []
    for check in (store_during_sale, audit_after_another_tab, purchase_input, stock_shortage):
        with isolated_server() as home:
            context = browser.new_context(locale="ru-RU", reduced_motion="reduce")
            try:
                check(context.new_page(), home, out)
                print("OK", check.__name__, flush=True)
            except AssertionError as error:
                failed.append(f"{check.__name__}\n{error}")
            finally:
                context.close()
    if failed:
        raise AssertionError("\n\n".join(failed))
    print("Browser checks passed: 4 of 4.")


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

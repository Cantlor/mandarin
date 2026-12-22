"""Однопользовательский сервер. Запуск через python app.py, на своём домене — через compose.yaml."""
import base64
import binascii
from contextlib import asynccontextmanager
import hmac
import os
import sqlite3
from pathlib import Path

from typing import Annotated

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from game import Game, RuleError, initialize, keep_copy, rub, transaction
from reports import audit, overview, report, snapshot

ROOT = Path(__file__).resolve().parent
# Самая длинная команда, заказ на 20 товаров, занимает меньше килобайта.
MAX_BODY = 16 * 1024
MIN_PASSWORD = 12


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    store: int = Field(ge=1, le=2)
    revision: int = Field(ge=0)


class Purchase(Action):
    sku: str = Field(pattern="^[a-z]{1,16}$")
    qty: int = Field(ge=1, le=200)


class Order(Action):
    lines: dict[Annotated[str, Field(pattern="^[a-z]{1,16}$")],
                Annotated[int, Field(ge=1, le=200)]] = Field(min_length=1, max_length=20)


class Rule(Action):
    enabled: bool
    everywhere: bool = False
    low: int = Field(ge=0, le=199)
    target: int = Field(ge=1, le=200)


class Simulation(Action):
    days: int = Field(ge=1, le=60)


class Money(Action):
    amount: int = Field(ge=1, le=10**9)


class Capital(Action):
    amount: int = Field(ge=1, le=50000)


def automation_note(game, before):
    """Что сделал автозаказ после этой команды: коротко — списком, много — числом."""
    note = ""
    for kind, label in (("auto", "Автозаказ заказал"), ("blocked", "На автозаказ не хватило денег")):
        rows = game.rows("""SELECT p.title, SUM(l.units) units
                             FROM ledger l JOIN products p USING(sku)
                             WHERE l.id>? AND l.kind=? GROUP BY p.sku ORDER BY p.rowid""", before, kind)
        if not rows:
            continue
        if len(rows) > 3:
            note += f" {label}: товаров {len(rows)}, всего {sum(r['units'] for r in rows)} кг."
        else:
            note += f" {label}: " + ", ".join(f"{r['title'].casefold()} {r['units']} кг" for r in rows) + "."
    return note


def authorized(request, password):
    """HTTP Basic: имя пользователя любое, сравнение пароля не зависит от места ошибки."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    try:
        given = base64.b64decode(token.strip(), validate=True).partition(b":")[2]
    except (binascii.Error, ValueError):
        return False
    return scheme.lower() == "basic" and hmac.compare_digest(given, password.encode())


def refusal(request):
    """Почему команду нельзя принять. Проверяем заголовки до чтения тела."""
    headers = request.headers
    own = f"{request.url.scheme}://{headers.get('host', '')}"
    if (headers.get("content-type", "").split(";")[0] != "application/json"
            or headers.get("sec-fetch-site") in ("cross-site", "same-site")
            or headers.get("origin", own) != own):
        return JSONResponse({"detail": "Откройте игру в той же вкладке."}, 403)
    size = headers.get("content-length", "")
    if "transfer-encoding" in headers or not (size.isascii() and size.isdigit()):
        return JSONResponse({"detail": "Укажите размер запроса в Content-Length."}, 411)
    # Длину строки проверяем до int: слишком длинное число Python не преобразует.
    if len(size) > 9 or int(size) > MAX_BODY:
        return JSONResponse({"detail": "Запрос слишком большой."}, 413)
    return None


def create_app(path, domain="", password=""):
    """Без domain игра открывается только на своём компьютере. С доменом обязателен пароль."""
    if (domain or password) and len(password) < MIN_PASSWORD:
        raise RuntimeError(f"Задайте MANDARIN_PASSWORD не короче {MIN_PASSWORD} символов.")

    @asynccontextmanager
    async def lifespan(_):
        initialize(path)
        yield

    api = FastAPI(title="Мандарин", version="1.0", lifespan=lifespan, docs_url=None, redoc_url=None)
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", *filter(None, [domain])])

    @api.middleware("http")
    async def local_requests(request: Request, call_next):
        response = None
        if password and request.url.path != "/health" and not authorized(request, password):
            response = JSONResponse({"detail": "Введите пароль игры."}, 401,
                                    {"WWW-Authenticate": 'Basic realm="Mandarin", charset="UTF-8"'})
        elif request.method == "POST":
            response = refusal(request)
        if response is None:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        return response

    @api.exception_handler(sqlite3.OperationalError)
    async def database_error(_, exc):
        # Низкий байт расширенного кода содержит основной код SQLite.
        if getattr(exc, "sqlite_errorcode", 0) & 0xff in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return JSONResponse(
                {"detail": "Идёт другая запись. Повторите действие через секунду."},
                status_code=503, headers={"Retry-After": "1"},
            )
        raise exc

    @api.exception_handler(RuleError)
    async def rule_error(_, exc):
        return JSONResponse({"detail": str(exc)}, 422)

    @api.exception_handler(RequestValidationError)
    async def invalid(_, exc):
        return JSONResponse({"detail": "Проверьте поля формы и допустимый диапазон."}, 422)

    @api.get("/health", include_in_schema=False)
    def health():
        """Для проверки контейнера. Доступен без пароля, данных партии не раскрывает."""
        with transaction(path) as db:
            Game(db)
        return {"ok": True}

    @api.get("/api/state")
    def state(store: int = Query(1, ge=1, le=2)):
        with transaction(path) as db:
            return snapshot(Game(db), store)

    @api.get("/api/auto/preview")
    def preview(enabled: bool, low: int = Query(ge=0, le=199), target: int = Query(ge=1, le=200),
                store: int = Query(1, ge=1, le=2), everywhere: bool = False):
        with transaction(path) as db:
            return Game(db).preview_rule(store, enabled, low, target, everywhere)

    @api.get("/api/report")
    def summary(store: int = Query(0, ge=0, le=2), start: int = Query(1, ge=1, le=10**9),
                end: int | None = Query(None, ge=1, le=10**9)):
        """Отчёт за период. store=0 — вся сеть."""
        with transaction(path) as db:
            game = Game(db)
            if store:
                game.store(store)
            return overview(game, store, start, end or game.day)

    @api.get("/api/ledger")
    def journal(store: int = Query(1, ge=1, le=2), start: int = Query(1, ge=1, le=10**9),
                end: int | None = Query(None, ge=1, le=10**9), kind: str = "",
                q: str = Query("", max_length=70), page: int = Query(1, ge=1, le=10**9)):
        with transaction(path) as db:
            game = Game(db)
            game.store(store)
            return report(game, store, start, end or game.day, kind, q, page)

    @api.get("/api/audit")
    def reconcile(store: int = Query(1, ge=1, le=2)):
        with transaction(path) as db:
            return audit(Game(db), store)

    def apply(command, execute):
        # Две вкладки могут показать один чек. Проверяем версию под блокировкой записи.
        with transaction(path, write=True) as db:
            game = Game(db)
            if game.revision != command.revision:
                return JSONResponse({"detail": "Игра уже изменилась. Данные обновлены, повторите действие."}, 409)
            game.store(command.store)
            before = db.execute("SELECT MAX(id) FROM ledger").fetchone()[0]
            message = execute(game)
            db.execute("UPDATE game SET revision=revision+1")
            game.revision += 1
            message += automation_note(game, before)
            # Что приехало сегодняшним утром по этой команде в каждую точку.
            delivery = {}
            for row in game.rows("""SELECT DISTINCT l.store, l.sku FROM ledger l JOIN products p USING(sku)
                                    WHERE l.id>? AND l.day=? AND l.kind='delivery'
                                    ORDER BY l.store, p.rowid""", before, game.day):
                delivery.setdefault(row["store"], []).append(row["sku"])
            return {"message": message, "delivery": delivery, "state": snapshot(game, command.store if game.level == 3 else 1)}

    @api.post("/api/buy")
    def buy(body: Purchase):
        def execute(game):
            game.buy(body.store, body.sku, body.qty)
            return f"Заказано {body.qty} кг. Товар приедет завтра утром."
        return apply(body, execute)

    @api.post("/api/order")
    def order(body: Order):
        def execute(game):
            total = game.order(body.store, body.lines)
            return f"Заказ принят: товаров {len(body.lines)}, {sum(body.lines.values())} кг за {rub(total)}. Приедет завтра утром."
        return apply(body, execute)

    @api.post("/api/transfer")
    def transfer(body: Money):
        def execute(game):
            name = game.transfer(body.store, body.amount)
            return f"{rub(body.amount)} переведены в кассу «{name}»."
        return apply(body, execute)

    @api.post("/api/sell")
    def sell(body: Action):
        def execute(game):
            old = game.store(body.store)["cash"]
            game.serve(body.store)
            net = game.store(body.store)["cash"] - old
            return f"Чек закрыт. Касса +{rub(net)}."
        return apply(body, execute)

    @api.post("/api/skip")
    def skip(body: Action):
        def execute(game):
            game.serve(body.store, skip=True)
            return "Заказ пропущен. Спрос учтён, деньги и товар остались на месте."
        return apply(body, execute)

    @api.post("/api/advance")
    def advance(body: Simulation):
        return apply(body, lambda game: game.advance(body.days))

    @api.post("/api/auto")
    def automation(body: Rule):
        def execute(game):
            game.set_rule(body.store, body.enabled, body.low, body.target, body.everywhere)
            where = " во всей сети" if body.everywhere and game.level == 3 else ""
            return f"Автозаказ {'включён' if body.enabled else 'выключен'}{where}."
        return apply(body, execute)

    @api.post("/api/adaptation/reset")
    def reset(body: Action):
        def execute(game):
            game.reset_forecast(body.store)
            return "Прогноз сброшен. Склад, касса и история сохранены."
        return apply(body, execute)

    @api.post("/api/withdraw")
    def withdraw(body: Money):
        def execute(game):
            game.withdraw(body.store, body.amount)
            return f"В кошелёк поступило {rub(body.amount)}."
        return apply(body, execute)

    @api.post("/api/invest")
    def invest(body: Capital):
        def execute(game):
            game.invest(body.store, body.amount)
            return f"Вы внесли {rub(body.amount)} своих денег. Долг погашается первым."
        return apply(body, execute)

    @api.post("/api/grow")
    def grow(body: Action):
        return apply(body, lambda game: game.grow())

    @api.post("/api/restart")
    def restart(body: Action):
        def execute(game):
            kept = keep_copy(path)
            game.restart()
            return f"Новая игра началась. Прежняя партия сохранена в файле {kept}."
        return apply(body, execute)

    @api.get("/", include_in_schema=False)
    def home():
        return FileResponse(ROOT / "web" / "index.html")

    api.mount("/web", StaticFiles(directory=ROOT / "web"), name="web")
    return api


app = create_app(os.environ.get("MANDARIN_DB", str(ROOT / "mandarin.sqlite3")),
                 os.environ.get("MANDARIN_DOMAIN", ""), os.environ.get("MANDARIN_PASSWORD", ""))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)

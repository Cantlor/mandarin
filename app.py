"""Локальный однопользовательский сервер. Запуск через python app.py."""
from contextlib import asynccontextmanager
import os
import sqlite3
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from game import Game, RuleError, initialize, transaction
from reports import audit, report, snapshot

ROOT = Path(__file__).resolve().parent


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    store: int = Field(ge=1, le=2)
    revision: int = Field(ge=0)


class Purchase(Action):
    sku: str = Field(pattern="^[a-z]{1,16}$")
    qty: int = Field(ge=1, le=200)


class Rule(Action):
    enabled: bool
    low: int = Field(ge=0, le=199)
    target: int = Field(ge=1, le=200)


class Simulation(Action):
    days: int = Field(ge=1, le=60)


class Withdrawal(Action):
    amount: int = Field(ge=1, le=10**9)


def create_app(path):
    @asynccontextmanager
    async def lifespan(_):
        initialize(path)
        yield

    api = FastAPI(title="Мандарин", version="1.0", lifespan=lifespan, docs_url=None, redoc_url=None)
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @api.middleware("http")
    async def local_requests(request: Request, call_next):
        if request.method == "POST" and (
            request.headers.get("content-type", "").split(";")[0] != "application/json"
            or request.headers.get("sec-fetch-site") in ("cross-site", "same-site")
        ):
            return JSONResponse({"detail": "Откройте игру в той же вкладке."}, 403)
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

    @api.get("/api/state")
    def state(store: int = Query(1, ge=1, le=2)):
        with transaction(path) as db:
            return snapshot(Game(db), store)

    @api.get("/api/auto/preview")
    def preview(enabled: bool, low: int = Query(ge=0, le=199), target: int = Query(ge=1, le=200),
                store: int = Query(1, ge=1, le=2)):
        with transaction(path) as db:
            return Game(db).preview_rule(store, enabled, low, target)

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
            events = game.one("""SELECT COUNT(*) FILTER (WHERE kind='auto') bought,
                                COUNT(*) FILTER (WHERE kind='blocked') blocked
                                FROM ledger WHERE id>?""", before)
            if events["bought"]:
                message += f" Автопоставок: {events['bought']}."
            if events["blocked"]:
                message += f" Не хватило денег на {events['blocked']} автозаказ(ов)."
            # Что привезли по этой команде в каждую точку: вручную, автозаказом или при открытии.
            delivery = {}
            for row in game.rows("""SELECT DISTINCT l.store, l.sku FROM ledger l JOIN products p USING(sku)
                                    WHERE l.id>? AND l.kind IN ('buy','auto')
                                    ORDER BY l.store, p.rowid""", before):
                delivery.setdefault(row["store"], []).append(row["sku"])
            return {"message": message, "delivery": delivery, "state": snapshot(game, command.store)}

    @api.post("/api/buy")
    def buy(body: Purchase):
        def execute(game):
            game.buy(body.store, body.sku, body.qty)
            return f"Поставка принята. На склад добавлено {body.qty} шт."
        return apply(body, execute)

    @api.post("/api/sell")
    def sell(body: Action):
        def execute(game):
            old = game.store(body.store)["cash"]
            game.serve(body.store)
            net = game.store(body.store)["cash"] - old
            return f"Чек закрыт. Изменение кассы {net:+} ₽."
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
            game.set_rule(body.store, body.enabled, body.low, body.target)
            return "Правило сохранено." if body.enabled else "Автозаказ выключен."
        return apply(body, execute)

    @api.post("/api/adaptation/reset")
    def reset(body: Action):
        def execute(game):
            game.reset_forecast(body.store)
            return "Прогноз сброшен. Склад, касса и история сохранены."
        return apply(body, execute)

    @api.post("/api/withdraw")
    def withdraw(body: Withdrawal):
        def execute(game):
            game.withdraw(body.store, body.amount)
            return f"В кошелёк поступило {body.amount} ₽."
        return apply(body, execute)

    @api.post("/api/grow")
    def grow(body: Action):
        return apply(body, lambda game: game.grow())

    @api.get("/", include_in_schema=False)
    def home():
        return FileResponse(ROOT / "web" / "index.html")

    api.mount("/web", StaticFiles(directory=ROOT / "web"), name="web")
    return api


app = create_app(os.environ.get("MANDARIN_DB", str(ROOT / "mandarin.sqlite3")))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)

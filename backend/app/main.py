"""«Кружево» — доска объявлений мастеров в Telegram Mini App. Точка входа FastAPI."""
from __future__ import annotations

import asyncio
import logging
import shutil
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select, text

from . import bot, db, services
from .api import admin as admin_api
from .api import app as app_api
from .config import BASE, get_settings
from .twins import llm as twin_llm
from .twins import s3 as twin_s3
from .twins import telegram as twin_tg

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("main")
logging.getLogger("aiogram.event").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)


class _QuietTwins(logging.Filter):
    """Запросы приложения к своим двойникам не засоряют журнал доступа."""
    def filter(self, record: logging.LogRecord) -> bool:
        return "/twin/" not in record.getMessage()


logging.getLogger("uvicorn.access").addFilter(_QuietTwins())

_tasks: list[asyncio.Task] = []
seed_state = {"status": "idle", "error": ""}


async def wait_ready(timeout: float = 30) -> bool:
    """Ждём, пока приложение начнёт отвечать само себе (двойники работают по HTTP)."""
    s = get_settings()
    async with httpx.AsyncClient(timeout=2) as c:
        for _ in range(int(timeout * 4)):
            try:
                if (await c.get(s.internal_url + "/api/health")).status_code == 200:
                    return True
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.25)
    return False


async def seed_if_empty(force: bool = False) -> None:
    from .demo import seed
    s = get_settings()
    if not s.demo_mode:
        return
    async with db.session() as ss:
        n = await ss.scalar(select(func.count()).select_from(db.Listing))
    if n and not force:
        seed_state["status"] = "done"
        return
    if not await wait_ready():
        seed_state.update(status="error", error="приложение не ответило на /api/health")
        return
    seed_state["status"] = "running"
    try:
        await seed.run()
        seed_state["status"] = "done"
    except Exception as e:  # pragma: no cover
        log.exception("демо-данные не загрузились")
        seed_state.update(status="error", error=str(e))


async def bot_loop() -> None:
    """Поллинг бота; при сбое — запись в журнал и перезапуск через 5 секунд."""
    while True:
        try:
            await bot.run_polling()
            return
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("бот: ошибка поллинга, перезапуск через 5 с")
            await asyncio.sleep(5)


async def subscriptions_loop() -> None:
    every = get_settings().subscriptions_every_min * 60
    while True:
        await asyncio.sleep(every)
        try:
            n = await services.run_subscriptions()
            if n:
                log.info("подписки: отправлено %s", n)
        except Exception:
            log.exception("подписки: ошибка")


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    await db.init_db()
    if s.app_env == "prod" and not s.admin_token:
        log.warning("APP_ENV=prod без ADMIN_TOKEN: админка закрыта, пока не задан токен")
    _tasks.append(asyncio.create_task(bot_loop(), name="bot"))
    _tasks.append(asyncio.create_task(subscriptions_loop(), name="subs"))
    _tasks.append(asyncio.create_task(seed_if_empty(), name="seed"))
    yield
    for t in _tasks:
        t.cancel()
    await asyncio.gather(*_tasks, return_exceptions=True)
    _tasks.clear()
    await bot.close_bot()
    await db.reset_engine()


app = FastAPI(title="Кружево — доска мастеров в Telegram", version="1.0.0", lifespan=lifespan,
              description="API Mini App и админки. Mini App авторизуется заголовком `Authorization: tma <initData>`.")
app.include_router(app_api.router)
app.include_router(admin_api.router)
app.include_router(twin_tg.router)
app.include_router(twin_s3.router)
app.include_router(twin_llm.router)


@app.get("/api/health")
async def health():
    async with db.session() as s:
        await s.execute(text("SELECT 1"))
    st = get_settings()
    return {"ok": True, "db": db.engine().dialect.name, "seed": seed_state["status"],
            "twins": {"telegram": st.bot_is_twin, "s3": st.s3_is_twin, "llm": st.llm_is_twin}}


@app.post("/api/demo/reset")
async def demo_reset():
    """Сбросить демо: база, фото, чаты двойника — и загрузить заново."""
    s = get_settings()
    if not s.demo_mode:
        raise HTTPException(404)
    if seed_state["status"] == "running":
        raise HTTPException(409, "демо-данные уже загружаются")
    async with db.engine().begin() as conn:
        await conn.run_sync(db.Base.metadata.drop_all)
        if db.engine().dialect.name == "sqlite":
            await conn.execute(text("DROP TABLE IF EXISTS listings_fts"))
    await db.init_db()
    if s.s3_is_twin:
        shutil.rmtree(s.data_dir / "s3", ignore_errors=True)
    shutil.rmtree(s.data_dir / "tg_files", ignore_errors=True)
    if s.bot_is_twin:
        twin_tg.state.reset()
    seed_state["status"] = "running"
    asyncio.create_task(seed_if_empty(force=True))
    return {"ok": True}


@app.exception_handler(services.ServiceError)
async def service_error(_: Request, e: services.ServiceError):
    return JSONResponse({"detail": e.message}, e.code)


# ---------- фронтенд: собранный web/ (/ — эмулятор Telegram в демо, /app/ — Mini App, /admin/ — модерация)

STATIC = BASE / "static"
if STATIC.exists():
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    def _page(name: str) -> FileResponse:
        return FileResponse(STATIC / name, headers={"Cache-Control": "no-cache"})

    @app.get("/", include_in_schema=False)
    async def root():
        return _page("index.html") if get_settings().demo_mode else RedirectResponse("/admin/")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith(("api/", "twin/", "assets/")):
            raise HTTPException(404)
        f = (STATIC / path).resolve()
        if path and f.is_file() and STATIC.resolve() in f.parents:
            return FileResponse(f)
        if path == "app" or path.startswith("app/"):   # диплинки Mini App: /app/l/5, /app/edit/5, /app/my
            return _page("app/index.html")
        if path == "admin" or path.startswith("admin/"):
            return _page("admin/index.html")
        raise HTTPException(404)

"""
Точка входа приложения. Выполняет инициализацию FastAPI
и подключение модулей.
Таблицы базы данных создаёт Alembic: alembic upgrade head.
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.core.config import settings
from app.core.redis import check_redis_connection
from app.database import SessionLocal
from app.modules.auth.router import router as auth_router
from app.modules.users.router import router as users_router
from app.modules.menu.router import router as menu_router
from app.modules.menu.repository import get_menu_repository
from app.modules.orders.router import router as orders_router
from app.modules.delivery.router import router as delivery_router
from app.modules.tracking.router import router as tracking_router
from app.modules.tracking.hub import TrackingHub
from app.modules.search.router import router as search_router


def warm_up_menu_cache():
    """Загрузить меню в Redis при запуске приложения."""
    if not check_redis_connection():
        print("Redis недоступен, прогрев кеша меню пропущен")
        return
    db = SessionLocal()
    try:
        get_menu_repository(db).warm_up_cache()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Код до yield выполняется при старте приложения, после yield - при остановке.
    # Это замена устаревшему @app.on_event("startup").
    warm_up_menu_cache()
    app.state.tracking = TrackingHub()
    await app.state.tracking.start()
    try:
        yield
    finally:
        await app.state.tracking.stop()


app = FastAPI(
    title="Sirius.Food API",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
)

if settings.DEBUG:
    docs_dir = Path(__file__).with_name("swagger")

    @app.get("/docs", include_in_schema=False)
    def swagger():
        return FileResponse(docs_dir / "index.html", media_type="text/html")

    @app.get("/docs/streaming.js", include_in_schema=False)
    def swagger_streaming():
        return FileResponse(docs_dir / "streaming.js", media_type="text/javascript")

# В режиме разработки разрешаем браузеру запрашивать API с локальной витрины.
allowed_origins = list(settings.ALLOWED_ORIGINS)
if settings.DEBUG:
    allowed_origins.extend(["http://localhost:3109", "http://127.0.0.1:3109"])

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Authorization", "Content-Type"],
)

# Пути в auth-роутере уже начинаются с /auth (как в методичке), префикс не нужен.
app.include_router(auth_router, tags=["Авторизация"])

app.include_router(users_router, prefix="/users", tags=["Пользователи"])
app.include_router(menu_router, prefix="/menu", tags=["Меню"])
app.include_router(orders_router, prefix="/orders", tags=["Заказы"])
app.include_router(delivery_router, prefix="/delivery", tags=["Доставка"])


app.include_router(tracking_router, tags=["Отслеживание"])

app.include_router(search_router, tags=["Поиск по меню"])

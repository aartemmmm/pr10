"""
Точка входа приложения. Выполняет инициализацию FastAPI
и подключение модулей.
Таблицы базы данных создаёт Alembic: alembic upgrade head.
"""
from app.core.logging import get_logger
from app.core.correlation import CorrelationMiddleware
from app.core.metrics import instrument_metrics
from app.core.sentry import setup_sentry
from app.core.tracing import flush_traces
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
        get_logger().warning("menu_cache_warmup_skipped")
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
        flush_traces()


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
    allow_headers=["Authorization", "Content-Type", "X-Correlation-ID"],
    expose_headers=["X-Correlation-ID", "X-Trace-ID"],
)

# Пути в auth-роутере уже начинаются с /auth (как в методичке), префикс не нужен.
app.include_router(auth_router, tags=["Авторизация"])

app.include_router(users_router, prefix="/users", tags=["Пользователи"])
app.include_router(menu_router, prefix="/menu", tags=["Меню"])
app.include_router(orders_router, prefix="/orders", tags=["Заказы"])
app.include_router(delivery_router, prefix="/delivery", tags=["Доставка"])


app.include_router(tracking_router, tags=["Отслеживание"])

app.include_router(search_router, tags=["Поиск по меню"])


# Заголовок отображается в Swagger и читается middleware, а не бизнес-сервисом.
from fastapi import Header, Depends

def correlation_header(x_correlation_id: str | None = Header(None,alias="X-Correlation-ID",description="ID операции, например demo-42")):
    """Сделать необязательный заголовок доступным в интерфейсе Swagger."""
    return x_correlation_id

if settings.DEBUG:
    from app.modules.debug.router import router as debug_router
    app.include_router(debug_router,tags=["Наблюдаемость"],dependencies=[Depends(correlation_header)])

# Добавляем параметр в схему операций без повторной регистрации ручек.
original_openapi=app.openapi

def observability_openapi():
    """Описать X-Correlation-ID для запросов заказа и диагностической ошибки."""
    schema=original_openapi()
    for path,operations in schema["paths"].items():
        if path.startswith("/orders"):
            for operation in operations.values():
                if isinstance(operation,dict):
                    params=operation.setdefault("parameters",[])
                    if not any(p.get("name")=="X-Correlation-ID" for p in params):
                        params.append({"name":"X-Correlation-ID","in":"header","required":False,"schema":{"type":"string"},"description":"ID операции: demo-42"})
    return schema

app.openapi=observability_openapi
setup_sentry()
instrument_metrics(app)
if settings.OTEL_ENABLED:
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    FastAPIInstrumentor.instrument_app(app,excluded_urls="metrics")
app.add_middleware(CorrelationMiddleware)

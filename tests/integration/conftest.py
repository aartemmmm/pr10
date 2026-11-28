"""Настоящая PostgreSQL15: миграции один раз, чистые прикладные таблицы на каждый тест."""
import os
import subprocess
from contextlib import asynccontextmanager
from unittest.mock import Mock
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from testcontainers.postgres import PostgresContainer


@pytest.fixture(scope="session")
def postgres():
    """Контейнер принадлежит только тестам; context manager и Ryuk убирают его после прогона."""
    with PostgresContainer("postgres:15", dbname="lab10_tests") as container:
        url = container.get_connection_url()
        env = {**os.environ, "DATABASE_URL": url, "REPOSITORY": "postgres"}
        subprocess.run(["alembic", "upgrade", "head"], env=env, check=True)
        print("\nTestcontainers PostgreSQL15: миграции применены, временная БД lab10_tests")
        yield container


@pytest.fixture(scope="session")
def pg_engine(postgres):
    """Динамический DSN контейнера, без fallback к основной DATABASE_URL."""
    engine = create_engine(postgres.get_connection_url())
    assert engine.url.database == "lab10_tests"
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def sessions(pg_engine, monkeypatch):
    """Реальные commit разрешены; между тестами очищаем только проверенную временную БД."""
    import app.database as database
    from app.core.config import settings
    from app.database import Base
    import app.models
    assert pg_engine.url.database == "lab10_tests"
    factory = sessionmaker(bind=pg_engine, autoflush=False)
    tables = ", ".join('"'+table.name+'"' for table in Base.metadata.sorted_tables)
    def clean():
        with pg_engine.begin() as connection:
            # Список таблиц получен из доверенных ORM-моделей; alembic_version не удаляется.
            connection.execute(text("TRUNCATE "+tables+" RESTART IDENTITY CASCADE"))
    clean()
    monkeypatch.setattr(settings, "REPOSITORY", "postgres")
    monkeypatch.setattr(settings, "DATABASE_URL", pg_engine.url.render_as_string(hide_password=False))
    monkeypatch.setattr(database, "engine", pg_engine)
    monkeypatch.setattr(database, "SessionLocal", factory)
    monkeypatch.setattr("app.core.order_updates.publisher", Mock())
    try:
        yield factory
    finally:
        clean()


@pytest.fixture
def client(sessions, monkeypatch):
    """Весь HTTP/service/repository остаётся настоящим; изолированы только фоновые сети."""
    from fastapi.testclient import TestClient
    import app.main as main
    from app.database import get_db
    @asynccontextmanager
    async def quiet_lifespan(app):
        # Startup прогревает кеш и открывает WebSocket Hub: это не предмет проверки INSERT.
        yield
    monkeypatch.setattr(main, "SessionLocal", sessions)
    monkeypatch.setattr(main.app.router, "lifespan_context", quiet_lifespan)
    for task in ("generate_order_pdf", "send_order_email", "send_order_sms"):
        monkeypatch.setattr("app.modules.orders.service."+task+".delay", Mock())
    def database():
        with sessions() as db:
            yield db
    previous = dict(main.app.dependency_overrides)
    main.app.dependency_overrides[get_db] = database
    try:
        with TestClient(main.app, raise_server_exceptions=False) as http:
            yield http
    finally:
        main.app.dependency_overrides.clear()
        main.app.dependency_overrides.update(previous)


@pytest.fixture
def seed(sessions):
    """Полные обязательные поля моделей, роли и JWT производственного формата."""
    from app.models import Role, User, MenuItem
    from app.core.security import hash_password
    from app.core.jwt import create_access_token
    with sessions.begin() as db:
        db.add_all([Role(id=1,name="student"), Role(id=2,name="cook")])
        db.flush()
        for uid, role in ((1,1),(2,1),(3,2)):
            db.add(User(id=uid,email=f"it{uid}@example.com",password_hash=hash_password("testpass1234"),
                        role_id=role,balance=1000,phone=None))
        db.add_all([MenuItem(id=1,name="Сырники",price=150,is_available=True),
                    MenuItem(id=2,name="Недоступно",price=100,is_available=False)])
    return {uid:{"Authorization":"Bearer "+create_access_token(uid)} for uid in (1,2,3)}

"""
Модуль инициализации подключения к СУБД PostgreSQL.
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from app.core.config import settings

# SQL_ECHO включается отдельно: параметры SQL могут содержать хеши и личные данные.
engine = create_engine(settings.DATABASE_URL, echo=False)
# SQLAlchemy автоматически добавляет span реального SQL, без значений параметров.
from app.core.tracing import setup_tracing
setup_tracing()
if settings.OTEL_ENABLED:
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
    SQLAlchemyInstrumentor().instrument(engine=engine)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    """Генератор сессии базы данных для использования в Depends."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

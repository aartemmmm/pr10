from logging.config import fileConfig

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context

from app.core.config import settings
from app.database import Base
# Импорт нужен, чтобы модели зарегистрировались в Base.metadata.
import app.models  # noqa: F401

# Объект конфигурации Alembic даёт доступ к настройкам из alembic.ini.
config = context.config

# Настраиваем журналирование по параметрам из alembic.ini.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Адрес БД берём из .env, а не из alembic.ini, чтобы не дублировать его.
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)

# Alembic сравнивает метаданные моделей со схемой при автогенерации миграций.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Вывести SQL миграций без подключения к базе данных."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Подключиться к базе и выполнить миграции."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

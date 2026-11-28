"""
Настройки приложения. Читаются из файла .env (или переменных окружения).
Секретов в коде нет.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки приложения, загружаемые из .env."""
    # Для запуска приложения нужно явно задать SECRET_KEY и DATABASE_URL.
    SECRET_KEY: str
    DATABASE_URL: str
    REDIS_URL: str = "redis://localhost:6379"
    RABBITMQ_URL: str = "amqp://sirius:sirius@localhost:5672/"
    DELIVERY_GRPC_TARGET: str = "127.0.0.1:50051"
    DELIVERY_GRPC_BIND: str = "127.0.0.1:50051"
    ELASTICSEARCH_URL: str = "http://localhost:9200"
    SEARCH_SYNC_SECONDS: int = 60
    WS_PING_INTERVAL: float = 15
    WS_PONG_TIMEOUT: float = 10
    SENTRY_DSN: str = ""
    OTEL_ENABLED: bool = False
    OTEL_EXPORTER_OTLP_TRACES_ENDPOINT: str = "http://jaeger:4318/v1/traces"
    SQL_ECHO: bool = False
    DEBUG: bool = False
    ALLOWED_ORIGINS: list[str] = []
    # Какую реализацию репозиториев использовать (из lab2):
    # "postgres" или "memory" (данные в оперативной памяти).
    REPOSITORY: str = "postgres"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()

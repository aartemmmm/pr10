"""Настройки тестов задаются до импорта приложения и никогда не берутся из рабочей БД."""
import os

os.environ.setdefault("SECRET_KEY", "lab10-isolated-tests-key")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@invalid:5432/lab10_unbound")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ["OTEL_ENABLED"] = "false"
os.environ["SENTRY_DSN"] = ""
os.environ["DEBUG"] = "true"

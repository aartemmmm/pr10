"""Запуск API из Compose с сохранением единого JSON-логирования Uvicorn."""

import uvicorn
from app.core.logging import setup_logging

if __name__ == "__main__":
    setup_logging()
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, log_config=None)

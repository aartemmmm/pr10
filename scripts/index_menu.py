"""Первичная индексация и восстановление индекса из PostgreSQL."""
from app.modules.search.repository import sync_menu

if __name__ == "__main__":
    print(sync_menu())

"""Обновление поискового индекса раз в минуту."""
from app.core.celery_app import celery_app
from app.modules.search.repository import sync_menu


@celery_app.task
def update_menu_index():
    return sync_menu()

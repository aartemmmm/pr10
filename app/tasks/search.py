"""Обновление поискового индекса раз в минуту."""
from app.core.celery_app import celery_app
from app.modules.search.repository import sync_menu


@celery_app.task
def update_menu_index():
    """Выполнить очередную синхронизацию меню в процессе Celery worker.

    Beat раз в SEARCH_SYNC_SECONDS только ставит задачу в очередь. Сам проход
    выполняется здесь и отображается в Flower под именем этой функции.
    """
    return sync_menu()

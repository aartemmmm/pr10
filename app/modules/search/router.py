"""Публичные ручки поиска и подсказок."""
import logging
from contextlib import contextmanager

from elasticsearch import ApiError
from elastic_transport import TransportError
from fastapi import APIRouter, HTTPException, Query

from app.modules.search.repository import SearchRepository
from app.modules.search.service import SearchService

router = APIRouter()
logger = logging.getLogger(__name__)


@contextmanager
def search_service():
    """Открыть клиент поиска, перевести ошибки в HTTP-ответы и закрыть соединения.

    Ошибка параметров сервиса даёт 400. Недоступный Elasticsearch даёт 503,
    чтобы клиент получил понятный ответ вместо необработанного исключения.
    """
    repository = SearchRepository()
    try:
        yield SearchService(repository)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except (ApiError, TransportError) as error:
        logger.warning("Поиск недоступен: %s", type(error).__name__)
        raise HTTPException(503, "Поиск временно недоступен. Попробуйте позже") from error
    finally:
        repository.close()


@router.get("/search", summary="Найти блюда по тексту, категории и цене")
def search(
    q: str = Query("", max_length=200, description="Название или описание блюда"),
    category: str | None = Query(None, max_length=100, description="Название категории"),
    min_price: float | None = Query(None, ge=0, allow_inf_nan=False, description="Цена от"),
    max_price: float | None = Query(None, ge=0, allow_inf_nan=False, description="Цена до"),
    page: int = Query(1, ge=1, le=500, description="Номер страницы"),
    size: int = Query(20, ge=1, le=50, description="Размер страницы"),
):
    """Фасеты считаются по всей выборке с теми же фильтрами до пагинации."""
    with search_service() as service:
        return service.search(q, category, min_price, max_price, page, size)


@router.get("/search/suggest", summary="Получить подсказки по началу названия")
def suggest(q: str = Query("", max_length=100, description="Начало одного или нескольких слов")):
    """Публичная ручка подсказок; авторизация не требуется, как и для меню."""
    with search_service() as service:
        return service.suggest(q)

"""Индекс меню, запросы Elasticsearch и повторяемая синхронизация PostgreSQL."""
from elasticsearch import Elasticsearch, BadRequestError, helpers
from sqlalchemy import select, text

from app.core.config import settings
from app.core.practice_logging import practice_logger
from app.database import SessionLocal
from app.models import Category, MenuItem

logger = practice_logger("search")
INDEX = "menu"
# Настройки обработки слов при индексации. edge_ngram разбивает начало слова
# на префиксы: «сырники» → «с», «сы», «сыр» ... для автодополнения.
INDEX_SETTINGS = {
    "number_of_shards": 1,
    "number_of_replicas": 0,
    "max_ngram_diff": 29,
    "analysis": {
        "normalizer": {"lower": {"type": "custom", "filter": ["lowercase"]}},
        "tokenizer": {"prefix_tokens": {
            "type": "edge_ngram", "min_gram": 1, "max_gram": 30,
            "token_chars": ["letter", "digit"],
        }},
        "analyzer": {"prefix": {
            "type": "custom", "tokenizer": "prefix_tokens", "filter": ["lowercase"],
        }},
    },
}
# Маппинг задаёт типы полей. name используется сразу в трёх представлениях:
# русский текст, полное точное название и префиксы для подсказок.
PROPERTIES = {
    "id": {"type": "integer"},
    "name": {"type": "text", "analyzer": "russian", "fields": {
        "exact": {"type": "keyword", "normalizer": "lower"},
        "prefix": {"type": "text", "analyzer": "prefix", "search_analyzer": "standard"},
    }},
    "description": {"type": "text", "analyzer": "russian"},
    "category": {"type": "keyword", "normalizer": "lower"},
    "category_id": {"type": "integer"},
    "price": {"type": "double"},
    "is_available": {"type": "boolean"},
    "updated_at": {"type": "date"},
}


class SearchRepository:
    """Весь доступ к Elasticsearch: индекс, полнотекстовый запрос и подсказки."""
    def __init__(self):
        """Создать клиент с ожиданием до 3 секунд на обращение и без повторов запроса."""
        self.client = Elasticsearch(settings.ELASTICSEARCH_URL, request_timeout=3, max_retries=0)

    def close(self):
        """Закрыть соединения клиента после запроса или прохода индексации."""
        self.client.close()

    def ensure_index(self):
        """Создать menu с нужным маппингом, если индекс ещё не существует.

        Если его одновременно создал другой процесс, это допустимый результат.
        Существующий индекс повторно не очищается.
        """
        if not self.client.indices.exists(index=INDEX):
            try:
                self.client.indices.create(index=INDEX, settings=INDEX_SETTINGS, mappings={"properties": PROPERTIES})
            except BadRequestError as error:
                if error.error != "resource_already_exists_exception":
                    raise

    def search(self, q, category, minimum, maximum, page, size):
        """Запросить страницу блюд, общее число и фасеты одним обращением к ES.

        q ищется по названию и описанию. Категория и цена только отбирают
        документы, а текст определяет их релевантность — порядок по _score.
        """
        filters = []
        if category:
            filters.append({"term": {"category": category.casefold()}})
        price = {}
        if minimum is not None:
            price["gte"] = minimum
        if maximum is not None:
            price["lte"] = maximum
        if price:
            filters.append({"range": {"price": price}})
        must = {"match_all": {}}
        if q:
            # Точное название усиливаем в 30 раз, фразу — в 10, название
            # в общем текстовом поиске — в 4. AUTO допускает некоторые опечатки.
            must = {"bool": {"should": [
                {"term": {"name.exact": {"value": q.casefold(), "boost": 30}}},
                {"match_phrase": {"name": {"query": q, "boost": 10}}},
                {"multi_match": {
                    "query": q, "fields": ["name^4", "description"], "fuzziness": "AUTO",
                }},
            ], "minimum_should_match": 1}}
        result = self.client.search(
            index=INDEX, query={"bool": {"must": [must], "filter": filters}},
            from_=(page - 1) * size, size=size, track_total_hits=True,
            sort=[{"_score": "desc"}, {"id": "asc"}],
            aggs={
                # Агрегации считают категории и цены всей отфильтрованной
                # выборки, независимо от числа элементов текущей страницы.
                "categories": {"terms": {"field": "category", "size": 100}},
                "prices": {"range": {"field": "price", "ranges": [
                    {"key": "до 150", "to": 150},
                    {"key": "150–300", "from": 150, "to": 300},
                    {"key": "от 300", "from": 300},
                ]}},
            },
        )
        return {
            "items": [hit["_source"] for hit in result["hits"]["hits"]],
            "total": result["hits"]["total"]["value"], "page": page, "size": size,
            "facets": {
                name: [{"value": b["key"], "count": b["doc_count"]} for b in result["aggregations"][name]["buckets"]]
                for name in ("categories", "prices")
            },
        }

    def suggest(self, q):
        """Вернуть до 10 уникальных названий по префиксам, для пустого ввода — [].

        Агрегация name.exact возвращает полные названия в нижнем регистре.
        operator=and требует совпадения всех введённых слов запроса.
        """
        if not q:
            return []
        result = self.client.search(
            index=INDEX, size=0,
            query={"match": {"name.prefix": {"query": q, "operator": "and"}}},
            aggs={"names": {"terms": {"field": "name.exact", "size": 10, "order": {"_key": "asc"}}}},
        )
        return [item["key"] for item in result["aggregations"]["names"]["buckets"]]


def sync_menu():
    """Перенести всё меню PostgreSQL в Elasticsearch и вернуть число документов.

    Вызывается первичной командой и фоновой задачей Beat. Документ имеет ID
    блюда, поэтому повтор обновляет его вместо создания дубликата. advisory
    lock не позволяет двум проходам наложиться; данные отправляются по 500.
    """
    repository = SearchRepository()
    try:
        with SessionLocal() as db:
            # Блокировка транзакции освобождается и при ошибке SQL, и при закрытии сессии.
            locked = db.execute(text("SELECT pg_try_advisory_xact_lock(840321)")).scalar()
            if not locked:
                return "Синхронизация уже выполняется"
            repository.ensure_index()
            rows = db.execute(
                select(MenuItem, Category.name).outerjoin(Category).order_by(MenuItem.id)
            ).yield_per(500)
            def documents():
                """Преобразовывать строки БД в документы постепенно, без полной копии в памяти."""
                for item, category in rows:
                    yield {
                        "_index": INDEX, "_id": item.id,
                        "_source": {
                            "id": item.id, "name": item.name, "description": item.description,
                            "category": category, "category_id": item.category_id,
                            "price": item.price, "is_available": item.is_available,
                            "updated_at": item.updated_at.isoformat(),
                        },
                    }
            count, _ = helpers.bulk(repository.client, documents(), chunk_size=500)
            # После refresh завершённый проход сразу виден поисковым запросам.
            repository.client.indices.refresh(index=INDEX)
            logger.info("Меню синхронизировано, документов %s", count)
            return f"Проиндексировано блюд: {count}"
    finally:
        repository.close()

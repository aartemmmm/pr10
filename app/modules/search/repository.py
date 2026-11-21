"""Индекс меню, запросы Elasticsearch и повторяемая синхронизация PostgreSQL."""
import logging

from elasticsearch import Elasticsearch, BadRequestError, helpers
from sqlalchemy import select, text

from app.core.config import settings
from app.database import SessionLocal
from app.models import Category, MenuItem

logger = logging.getLogger(__name__)
INDEX = "menu"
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
    def __init__(self):
        self.client = Elasticsearch(settings.ELASTICSEARCH_URL, request_timeout=3, max_retries=0)

    def close(self):
        self.client.close()

    def ensure_index(self):
        if not self.client.indices.exists(index=INDEX):
            try:
                self.client.indices.create(index=INDEX, settings=INDEX_SETTINGS, mappings={"properties": PROPERTIES})
            except BadRequestError as error:
                if error.error != "resource_already_exists_exception":
                    raise

    def search(self, q, category, minimum, maximum, page, size):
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
        if not q:
            return []
        result = self.client.search(
            index=INDEX, size=0,
            query={"match": {"name.prefix": {"query": q, "operator": "and"}}},
            aggs={"names": {"terms": {"field": "name.exact", "size": 10, "order": {"_key": "asc"}}}},
        )
        return [item["key"] for item in result["aggregations"]["names"]["buckets"]]


def sync_menu():
    """Полный проход под блокировкой БД. Повтор безопасен по ID документов."""
    repository = SearchRepository()
    try:
        with SessionLocal() as db:
            # Блокировка соединения исключает пересечение задачи Beat и ручного запуска.
            locked = db.execute(text("SELECT pg_try_advisory_lock(840321)")).scalar()
            if not locked:
                return "Синхронизация уже выполняется"
            try:
                repository.ensure_index()
                rows = db.execute(
                    select(MenuItem, Category.name).outerjoin(Category).order_by(MenuItem.id)
                ).yield_per(500)
                def documents():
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
                repository.client.indices.refresh(index=INDEX)
                logger.info("Меню синхронизировано, документов %s", count)
                return f"Проиндексировано блюд: {count}"
            finally:
                db.execute(text("SELECT pg_advisory_unlock(840321)"))
    finally:
        repository.close()

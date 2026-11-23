"""Одинаковая выборка. SQL LIKE и Elasticsearch, страница, число и фасеты."""
import json
import statistics
import time

from sqlalchemy import case, func, or_, select

from app.database import SessionLocal
from app.models import Category, MenuItem
from app.modules.search.repository import SearchRepository
from app.modules.search.service import SearchService

repository = SearchRepository()
service = SearchService(repository)
result = {"dataset": None, "runs_per_query": 30, "results": []}


def measure(operation):
    samples = []
    for _ in range(3):
        operation()
    for _ in range(30):
        start = time.perf_counter()
        operation()
        samples.append((time.perf_counter() - start) * 1000)
    return {
        "median_ms": round(statistics.median(samples), 3),
        "p95_ms": round(sorted(samples)[28], 3),
    }


try:
    with SessionLocal() as db:
        result["dataset"] = db.query(MenuItem).count()
        for q in ("сырники", "суп", "грибы", "несуществующееблюдо"):
            condition = or_(MenuItem.name.ilike(f"%{q}%"), MenuItem.description.ilike(f"%{q}%"))
            def sql_search():
                db.execute(select(func.count()).select_from(MenuItem).where(condition)).all()
                db.execute(select(MenuItem).where(condition).order_by(MenuItem.id).limit(20)).all()
                db.execute(select(Category.name, func.count()).select_from(MenuItem).outerjoin(Category)
                           .where(condition).group_by(Category.name)).all()
                price_range = case((MenuItem.price < 150, "до 150"), (MenuItem.price < 300, "150–300"), else_="от 300")
                db.execute(select(price_range, func.count()).where(condition).group_by(price_range)).all()
            result["results"].append({
                "query": q, "sql_like": measure(sql_search),
                "elasticsearch": measure(lambda: service.search(q=q)),
            })
finally:
    repository.close()
print(json.dumps(result, ensure_ascii=False, indent=2))

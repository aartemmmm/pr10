"""Воспроизводимые блюда для сравнения SQL и Elasticsearch."""
import argparse

from app.database import SessionLocal
from app.models import Category, MenuItem

parser = argparse.ArgumentParser()
parser.add_argument("--count", type=int, default=3000)
args = parser.parse_args()
if not 1 <= args.count <= 100000:
    parser.error("Количество должно быть от 1 до 100000")
with SessionLocal.begin() as db:
    category = db.query(Category).filter_by(name="Нагрузочное меню").first()
    if category is None:
        category = Category(name="Нагрузочное меню")
        db.add(category)
        db.flush()
    existing = {name for name, in db.query(MenuItem.name).filter_by(category_id=category.id)}
    for i in range(args.count):
        base = ("Сырники", "Суп", "Паста", "Салат")[i % 4]
        name = f"{base} нагрузочный {i:05d}"
        if name not in existing:
            db.add(MenuItem(
                name=name, description="Творог ягоды" if i % 4 == 0 else "Грибы томаты зелень",
                price=100 + i % 400, category_id=category.id, is_available=True,
            ))
print(f"Подготовлены нагрузочные блюда: {args.count}")

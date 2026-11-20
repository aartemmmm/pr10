"""Локальные аккаунты и меню для показа через Swagger."""
from app.core.config import settings
from app.core.security import hash_password
from app.database import SessionLocal
from app.models import Category, MenuItem, Role, User
from app.modules.menu.repository import get_menu_repository


def main() -> None:
    if not settings.DEBUG or settings.REPOSITORY != "postgres":
        raise RuntimeError("Для демонстрации нужны DEBUG=True и REPOSITORY=postgres")

    with SessionLocal.begin() as db:
        for role_name, email, password in (
            ("student", "student@example.com", "student1234"),
            ("admin", "admin@example.com", "admin1234"),
            ("courier", "courier@example.com", "courier1234"),
            ("cook", "cook@example.com", "cook1234"),
        ):
            role = db.query(Role).filter_by(name=role_name).one()
            user = db.query(User).filter_by(email=email).one_or_none()
            if user is None:
                user = User(email=email, balance=0)
                db.add(user)
            user.role_id = role.id
            user.is_blocked = False
            user.password_hash = hash_password(password)
            if role_name == "student":
                user.balance = max(user.balance, 1000)
                user.phone = "+79990001122"
            db.flush()
            print(f"{role_name}: id={user.id}, {email} / {password}")

        for name in ("Суп", "Паста"):
            category = db.query(Category).filter_by(name=name).first()
            if category is None:
                category = Category(name=name)
                db.add(category)
                db.flush()
            if name == "Суп":
                soup_id = category.id

        for name, price in (
            ("Борщ", 100),
            ("Сырники", 150),
            ("Куриный суп", 160),
            ("Паста с томатами", 210),
            ("Овощной салат", 130),
            ("Гречка с грибами", 170),
        ):
            item = db.query(MenuItem).filter_by(name=name).first()
            if item is None:
                item = MenuItem(name=name, price=price, is_available=True)
                if name in ("Борщ", "Куриный суп"):
                    item.category_id = soup_id
                db.add(item)
                db.flush()
            print(f"{item.name}: item_id={item.id}, цена={item.price}")

    with SessionLocal() as db:
        get_menu_repository(db).invalidate_cache()


if __name__ == "__main__":
    main()

"""Демо-аккаунты и блюда для учебной практики."""
from app.core.config import settings
from app.core.security import hash_password
from app.database import SessionLocal, engine
from app.models import Category, MenuItem, Role, User
from app.modules.menu.repository import get_menu_repository


def main():
    if not settings.DEBUG:
        raise RuntimeError("Демо-данные разрешены при DEBUG=True")
    engine.echo = False
    with SessionLocal.begin() as db:
        for role_name, email, password in (
            ("student", "student@example.com", "student1234"),
            ("student", "other@example.com", "other1234"),
            ("courier", "courier@example.com", "courier1234"),
            ("admin", "admin@example.com", "admin1234"),
            ("cook", "cook@example.com", "cook1234"),
        ):
            role = db.query(Role).filter_by(name=role_name).one()
            user = db.query(User).filter_by(email=email).first()
            if user is None:
                user = User(email=email, balance=10000 if role_name == "student" else 0)
                db.add(user)
            user.password_hash = hash_password(password)
            user.role_id = role.id
            user.is_blocked = False
            if role_name == "student":
                user.balance = max(user.balance, 10000)
                user.phone = "+79990001122"
            db.flush()
            print(f"{role_name}: {email}, ID={user.id}")
        categories = {}
        for name in ("Суп", "Паста", "Десерты"):
            category = db.query(Category).filter_by(name=name).first()
            if category is None:
                category = Category(name=name)
                db.add(category)
                db.flush()
            categories[name] = category.id
        for name, category, price, description in (
            ("Борщ", "Суп", 100, "Горячий суп со свёклой и сметаной"),
            ("Сырники", "Десерты", 150, "Творожные сырники со сметаной"),
            ("Сырники с ягодами", "Десерты", 190, "Творог и свежие ягоды"),
            ("Паста с томатами", "Паста", 220, "Макароны с томатным соусом"),
            ("Суп куриный", "Суп", 140, "Куриный бульон с лапшой"),
            ("Паста с грибами", "Паста", 310, "Сливочный соус и грибы"),
        ):
            item = db.query(MenuItem).filter_by(name=name).first()
            if item is None:
                item = MenuItem(name=name)
                db.add(item)
            item.category_id = categories[category]
            item.price = price
            item.description = description
            item.is_available = True
    with SessionLocal() as db:
        get_menu_repository(db).invalidate_cache()


if __name__ == "__main__":
    main()

"""Тестовые пользователи и JWT только для отдельного локального стенда №10."""
import argparse
import json
from pathlib import Path
from app.core.config import settings
from app.core.jwt import create_access_token
from app.core.security import hash_password
from app.database import SessionLocal
from app.models import Role, User, MenuItem


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--users",type=int,default=200)
    args=parser.parse_args()
    if not settings.DEBUG or not 1<=args.users<=2000:
        raise RuntimeError("Нужен локальный DEBUG-стенд и от1 до2000 тестовых клиентов")
    records=[]
    password=hash_password("loadtest-only-password")
    with SessionLocal.begin() as db:
        role=db.query(Role).filter_by(name="student").one()
        items=[row.id for row in db.query(MenuItem).filter_by(is_available=True).order_by(MenuItem.id)]
        if not items:raise RuntimeError("Сначала подготовьте демо-меню")
        for i in range(args.users):
            email=f"lab10-load-{i}@example.com"
            user=db.query(User).filter_by(email=email).first()
            if user is None:
                user=User(email=email,password_hash=password,role_id=role.id,balance=1000,is_blocked=False)
                db.add(user);db.flush()
            records.append({"user_id":user.id,"token":create_access_token(user.id)})
    path=Path(".local/load-users.json");path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"users":records,"items":items}))
    path.chmod(0o600)
    print(f"Подготовлены {len(records)} клиентов и {len(items)} блюд; JWT сохранены локально и не выводятся")


if __name__=="__main__":main()

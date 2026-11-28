"""Проверки реальных пробелов, найденных mutmut: контактные данные и точная граница пополнения."""
from app import memory_db
from app.modules.users.repository import InMemoryUserRepository
from app.modules.users.service import UserService, MAX_TOP_UP


def test_registration_keeps_contact_and_boolean_state():
    # Прежние тесты не замечали потерю телефона и замену False на None.
    memory_db.clear()
    service=UserService(InMemoryUserRepository())
    user=service.register("boundary@example.com","testpass1234","+79991112233")
    assert user.email=="boundary@example.com"
    assert user.phone=="+79991112233"
    assert user.is_blocked is False
    assert memory_db.users[user.id] is user


def test_exact_maximum_topup_is_allowed_and_persisted():
    # amount == MAX допустимо: замена > на >= ошибочно отклоняет границу.
    # Проверяем и ответ, и сохранённый баланс: правильного return недостаточно.
    memory_db.clear()
    service=UserService(InMemoryUserRepository())
    user=service.register("limit@example.com","testpass1234",None)
    user.balance=5
    result=service.top_up(user.id,MAX_TOP_UP,user)
    assert result==50005  # Баланс5 + разрешённое граничное пополнение50000.
    assert memory_db.users[user.id].balance==result

"""HTTP → бизнес-сервис → PostgreSQL: ошибки, настоящий commit и атомарная оплата."""
import pytest
from sqlalchemy import text
from app.models import Order, User, OutboxEvent

pytestmark = pytest.mark.integration


def create(client, seed):
    response=client.post("/orders/create",headers=seed[1],json={"item_id":1,"quantity":2})
    assert response.status_code==200,response.text
    return response.json()["order_id"]


def test_create_order_saves_to_db(client,sessions,seed):
    # Независимая сессия видит настоящий COMMIT, а не только объект identity map запроса.
    oid=create(client,seed)
    with sessions() as db:
        order=db.get(Order,oid)
        assert (order.user_id,order.item_id,order.quantity,order.status)==(1,1,2,"processing")
        assert db.get(User,1).balance==1000
        assert db.query(OutboxEvent).count()==0


@pytest.mark.parametrize("quantity",[0,-1])
def test_invalid_quantity_does_not_insert(client,sessions,seed,quantity):
    response=client.post("/orders/create",headers=seed[1],json={"item_id":1,"quantity":quantity})
    assert response.status_code==400
    with sessions() as db:assert db.query(Order).count()==0


@pytest.mark.parametrize("item_id,status",[(999999,404),(2,400)])
def test_invalid_item_does_not_insert(client,sessions,seed,item_id,status):
    response=client.post("/orders/create",headers=seed[1],json={"item_id":item_id,"quantity":1})
    assert response.status_code==status
    with sessions() as db:assert db.query(Order).count()==0


def test_missing_jwt_and_wrong_role(client,sessions,seed):
    payload={"item_id":1,"quantity":1}
    assert client.post("/orders/create",json=payload).status_code==401
    assert client.post("/orders/create",headers=seed[3],json=payload).status_code==403
    with sessions() as db:assert db.query(Order).count()==0


def test_pay_writes_balance_and_outbox_once(client,sessions,seed):
    oid=create(client,seed)
    for _ in range(2):
        response=client.post(f"/orders/{oid}/pay",headers=seed[1])
        assert response.status_code==200,response.text
        assert response.json()["status"]=="paid"
    with sessions() as db:
        assert db.get(User,1).balance==700
        event=db.query(OutboxEvent).one()
        assert event.routing_key=="order.paid"
        assert event.payload["total"]==300 and event.payload["amount"]==300
        assert event.payload["currency"]=="RUB"
        assert event.headers["X-Correlation-ID"]==db.get(Order,oid).correlation_id


def test_other_student_cannot_pay(client,sessions,seed):
    oid=create(client,seed)
    assert client.post(f"/orders/{oid}/pay",headers=seed[2]).status_code==403
    with sessions() as db:
        assert db.get(User,1).balance==1000 and db.get(User,2).balance==1000
        assert db.get(Order,oid).status=="processing"
        assert db.query(OutboxEvent).count()==0


def test_not_enough_money_rolls_back(client,sessions,seed):
    oid=create(client,seed)
    with sessions.begin() as db:db.get(User,1).balance=299
    assert client.post(f"/orders/{oid}/pay",headers=seed[1]).status_code==400
    with sessions() as db:
        assert db.get(User,1).balance==299
        assert db.get(Order,oid).status=="processing"
        assert db.query(OutboxEvent).count()==0


def test_outbox_failure_rolls_back_payment(client,sessions,seed,monkeypatch):
    oid=create(client,seed)
    def broken_event(*args,**kwargs):raise RuntimeError("Проверка атомарности outbox")
    monkeypatch.setattr("app.modules.orders.repository.order_paid",broken_event)
    assert client.post(f"/orders/{oid}/pay",headers=seed[1]).status_code==500
    with sessions() as db:
        assert db.get(User,1).balance==1000
        assert db.get(Order,oid).status=="processing"
        assert db.query(OutboxEvent).count()==0


def test_real_migration_version(pg_engine):
    with pg_engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()=="ob901"

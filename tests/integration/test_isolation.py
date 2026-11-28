"""Каждый сценарий начинается с нуля, несмотря на commit предыдущего репозитория."""
import pytest
from app.models import Order

pytestmark=pytest.mark.integration


@pytest.mark.parametrize("case",["первый","второй"])
def test_committed_rows_do_not_leak(client,sessions,seed,case):
    with sessions() as db:assert db.query(Order).count()==0
    response=client.post("/orders/create",headers=seed[1],json={"item_id":1,"quantity":1})
    assert response.status_code==200
    with sessions() as db:assert db.query(Order).count()==1

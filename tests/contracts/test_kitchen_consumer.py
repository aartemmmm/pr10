"""Кухня принимает сообщения нового Pact-контракта своим настоящим валидатором."""
import json
from pathlib import Path
import pytest
from pydantic import ValidationError
from app.core.event_contracts import parse_order_paid
from app.core.events import order_paid

pytestmark=pytest.mark.contract


def test_consumer_handles_generated_contract(contract):
    pact,path=contract
    received=[]
    def handler(body,metadata):
        event=parse_order_paid(body)
        received.append(event)
    pact.verify(handler,kind="Async")
    assert len(received)==1 and received[0].total==300
    # Сохраняем проверенный контракт для показа; JSON генерирует Pact, не наш ручной словарь.
    target=Path("pacts");target.mkdir(exist_ok=True)
    pact.write_file(target,overwrite=True)


@pytest.mark.parametrize("change",["total","currency"])
def test_new_contract_requires_fields(change):
    data=order_paid(1,1,100.0);data.pop(change)
    with pytest.raises(ValidationError):parse_order_paid(data)


def test_legacy_adapter_is_explicit():
    # Старый outbox без обоих новых полей поддерживается только транспортным адаптером.
    old=order_paid(1,1,100.0);old.pop("total");old.pop("currency")
    with pytest.raises(ValidationError):parse_order_paid(old)
    assert parse_order_paid(old,allow_legacy=True).total==100


def test_total_and_amount_must_match():
    data=order_paid(1,1,100.0);data["total"]=90
    with pytest.raises(ValidationError):parse_order_paid(data)

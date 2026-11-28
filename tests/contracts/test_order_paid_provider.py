"""Pact verifier вызывает настоящий producer; копия ожидаемого словаря здесь не используется."""
import json
import pytest
from pact import Verifier
from app.core.events import order_paid
INTERACTION="Оплаченный заказ для кухни"

pytestmark=pytest.mark.contract


def verify(path,broken=None):
    def producer(name,metadata):
        event=order_paid(42,7,300.0)
        if broken=="missing_total":event.pop("total")
        if broken=="wrong_currency":event["currency"]="USD"
        if broken=="wrong_type":event["total"]="триста"
        return {"contents":json.dumps(event).encode(),"metadata":{"contentType":"application/json"}}
    return (Verifier("sirius-orders").message_handler({INTERACTION:producer})
            .add_source(path).verify())


def test_real_order_paid_satisfies_pact(contract):
    pact,path=contract
    verify(path)


@pytest.mark.parametrize("broken",["missing_total","wrong_currency","wrong_type"])
def test_verifier_detects_incompatible_producer(contract,broken):
    # Сам pytest остаётся зелёным: он ожидает настоящий отказ Pact verifier.
    pact,path=contract
    with pytest.raises(RuntimeError):verify(path,broken)

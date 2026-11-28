"""Pact JSON создаётся consumer API; provider проверяет именно этот файл."""
from pathlib import Path
import pytest
from pact import Pact, match

INTERACTION="Оплаченный заказ для кухни"


@pytest.fixture
def contract(tmp_path):
    pact=(Pact("sirius-kitchen","sirius-orders").with_specification("V4"))
    pact.upon_receiving(INTERACTION,"Async").with_body({
        "event_id":match.regex("12345678-1234-4234-8234-123456789abc",regex=r"[0-9a-f-]{36}"),
        "order_id":match.int(42),"customer_id":match.int(7),
        "amount":match.like(300.0),"total":match.like(300.0),"currency":"RUB",
    },content_type="application/json")
    pact.write_file(tmp_path,overwrite=True)
    return pact,next(tmp_path.glob("*.json"))

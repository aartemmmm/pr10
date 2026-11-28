"""Контракт нового OrderPaid и явная совместимость с ранее сохранёнными событиями."""
import json
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator


class OrderEvent(BaseModel):
    """Общие идентификаторы событий; строковые ID не принимаются вместо чисел."""
    event_id: UUID
    order_id: int=Field(strict=True,gt=0)
    customer_id: int=Field(strict=True,gt=0)


class OrderPaid(OrderEvent):
    """Новый Pact-контракт: total/currency обязательны, amount сохранён для Saga."""
    amount: float=Field(ge=0,allow_inf_nan=False)
    total: float=Field(ge=0,allow_inf_nan=False)
    currency: Literal["RUB"]

    @model_validator(mode="after")
    def consistent_total(self):
        if self.total!=self.amount:
            raise ValueError("total должен совпадать с фактически оплаченной amount")
        return self


def parse_order_paid(raw, *, allow_legacy=False):
    """Legacy разрешён только при отсутствии обоих новых полей; повреждённый новый формат не маскируется."""
    data=json.loads(raw) if isinstance(raw,(str,bytes,bytearray)) else dict(raw)
    if allow_legacy and "total" not in data and "currency" not in data:
        data={**data,"total":data.get("amount"),"currency":"RUB"}
    return OrderPaid.model_validate(data)

"""Настоящий заказ для расследования: HTTP, оплата, outbox, кухня и Jaeger.

Запуск внутри контейнера: python -m scripts.demo_observability.
Не печатаем JWT/пароли и не подменяем бизнес-статусы прямым SQL.
"""

import argparse
import json
import os
import time
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import urlencode
from sqlalchemy import exists
from app.database import SessionLocal
from app.models import User, Role, Delivery, KitchenOrder, OutboxEvent, Order

BASE = os.getenv("DEMO_API_URL", "http://api:8000")


def request(method, path, token=None, body=None, cid=None):
    """Выполнить HTTP; вернуть JSON, статус и заголовки, в том числе для 500."""
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if cid:
        headers["X-Correlation-ID"] = cid
    req = Request(
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers,
        method=method,
    )
    try:
        response = urlopen(req, timeout=20)
    except HTTPError as error:
        response = error
    with response:
        return json.load(response), response.status, dict(response.headers)


def login(role):
    """Получить access token демо-аккаунта; не выводить его в stdout."""
    body, status, _ = request(
        "POST",
        "/auth/login",
        body={"email": role + "@example.com", "password": role + "1234"},
    )
    if status != 200:
        raise RuntimeError(f"Вход {role}: HTTP {status}; после 429 подождите минуту")
    return body["access_token"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--correlation-id", default="demo-42")
    parser.add_argument(
        "--error",
        action="store_true",
        help="Вместо заказа вызвать защищённую ошибку 500",
    )
    args = parser.parse_args()
    if args.error:
        data, status, headers = request(
            "GET", "/debug/error", login("admin"), cid=args.correlation_id
        )
        assert status == 500, (status, data)
        assert headers.get("x-correlation-id") == args.correlation_id, headers
        print(
            json.dumps(
                {
                    "status": status,
                    **data,
                    "sentry_enabled": bool(data.get("sentry_event_id")),
                },
                ensure_ascii=False,
            )
        )
        return
    with SessionLocal() as db:
        busy = exists().where(
            Delivery.courier_id == User.id, Delivery.status == "in_progress"
        )
        free = (
            db.query(User)
            .join(Role)
            .filter(Role.name == "courier", User.is_blocked.is_(False), ~busy)
            .count()
        )
        if not free:
            raise RuntimeError(
                "Нет свободного курьера. Завершите его активную доставку через PATCH /delivery/{delivery_id}/complete под назначенным курьером."
            )
    token = login("student")
    menu, status, _ = request("GET", "/menu/items")
    assert status == 200 and menu
    item = next(item for item in menu if item["is_available"])
    start = datetime.now(timezone.utc)
    data, status, headers = request(
        "POST",
        "/orders/create",
        token,
        {"item_id": item["id"], "quantity": 1},
        args.correlation_id,
    )
    assert status == 200, (status, data)
    order_id = data["order_id"]
    assert headers.get("x-correlation-id") == args.correlation_id, headers
    paid, status, headers = request(
        "POST", f"/orders/{order_id}/pay", token, cid=args.correlation_id
    )
    assert status == 200 and paid["status"] == "paid", (status, paid)
    trace_id = headers.get("x-trace-id")
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        with SessionLocal() as db:
            kitchen = db.query(KitchenOrder).filter_by(order_id=order_id).first()
            delivery = db.query(Delivery).filter_by(order_id=order_id).first()
            event = (
                db.query(OutboxEvent)
                .filter(
                    OutboxEvent.routing_key == "order.paid",
                    OutboxEvent.payload["order_id"].as_integer() == order_id,
                )
                .one()
            )
            if kitchen and delivery and event.published:
                assert event.headers["X-Correlation-ID"] == args.correlation_id
                result = {
                    "order_id": order_id,
                    "correlation_id": args.correlation_id,
                    "order_status": db.get(Order, order_id).status,
                    "delivery_id": delivery.id,
                    "delivery_status": delivery.status,
                    "kitchen_status": kitchen.status,
                    "event_id": event.id,
                    "trace_id": trace_id,
                    "started_utc": start.isoformat(),
                    "finished_utc": datetime.now(timezone.utc).isoformat(),
                }
                break
        time.sleep(0.25)
    else:
        raise RuntimeError("Кухня/доставка не завершили обработку за 25 секунд")
    # Несколько интервалов scrape дают ненулевой rate и histogram на графиках.
    for _ in range(36):
        request("GET", "/menu/items")
        time.sleep(0.35)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("Jaeger: http://localhost:16689/trace/" + str(trace_id))
    print(
        "Grafana: http://localhost:3009/d/sirius-lab9 — выберите время из started_utc"
    )
    print("Завершите доставку под назначенным курьером перед повторной демонстрацией.")


if __name__ == "__main__":
    main()

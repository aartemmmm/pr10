"""100 получателей. Изменение в другой реплике, задержка и RSS процесса API."""
import asyncio
import json
import math
import os
import statistics
import time
from uuid import uuid4

import httpx
from websockets.asyncio.client import connect

from app.core.jwt import create_access_token
from app.database import SessionLocal
from app.models import MenuItem, Order, Role, User

API = os.environ.get("BENCH_API", "http://api-second:8000")
WS = os.environ.get("BENCH_WS", "ws://api:8000")
COUNT = 100


def create_order():
    with SessionLocal.begin() as db:
        role = db.query(Role).filter_by(name="student").one()
        user = User(email=f"load-{uuid4()}@example.com", password_hash="unused", role_id=role.id, balance=10000)
        db.add(user)
        db.flush()
        user_id = user.id
        token = create_access_token(user.id)
        item = db.query(MenuItem).order_by(MenuItem.id).first()
        order = Order(user_id=user.id, item_id=item.id, quantity=1, status="processing")
        db.add(order)
        db.flush()
        order_id = order.id
    return token, order_id


def rss():
    # Скрипт запускается через exec в контейнере первой реплики.
    with open("/proc/1/status") as status:
        return int(next(line.split()[1] for line in status if line.startswith("VmRSS:")))


async def main():
    token, order_id = create_order()
    before = rss()
    ready = asyncio.Event()
    connected = 0
    samples = []
    started = 0

    async def receiver():
        nonlocal connected
        async with connect(f"{WS}/ws/orders/{order_id}", open_timeout=10) as socket:
            await socket.send(json.dumps({"token": token}))
            message = json.loads(await socket.recv())
            assert message["type"] == "snapshot"
            connected += 1
            if connected == COUNT:
                ready.set()
            async for raw in socket:
                message = json.loads(raw)
                if message["type"] == "ping":
                    await socket.send(json.dumps({"type": "pong"}))
                elif message["status"] == "cancelled":
                    samples.append((time.perf_counter() - started) * 1000)
                    return

    tasks = [asyncio.create_task(receiver()) for _ in range(COUNT)]
    try:
        await asyncio.wait_for(ready.wait(), 20)
        loaded = rss()
        async with httpx.AsyncClient() as client:
            started = time.perf_counter()
            response = await client.post(
                f"{API}/orders/{order_id}/cancel", headers={"Authorization": f"Bearer {token}"}, timeout=10,
            )
            response.raise_for_status()
        await asyncio.wait_for(asyncio.gather(*tasks), 20)
        print(json.dumps({
            "connections": COUNT, "received": len(samples), "rss_before_kib": before,
            "rss_connected_kib": loaded, "median_ms": round(statistics.median(samples), 2),
            "p95_ms": round(sorted(samples)[math.ceil(.95 * COUNT) - 1], 2),
            "latency_start": "Перед HTTP-запросом к другой реплике",
        }, ensure_ascii=False, indent=2))
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())

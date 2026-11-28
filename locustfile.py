"""Нагрузка №10: список7, карточка2, создание1; реальные студенты, пауза1–3с."""
import itertools
import json
import os
import random
from pathlib import Path
from uuid import uuid4
from locust import HttpUser, task, between

_dataset=None
_numbers=itertools.count()


class SiriusUser(HttpUser):
    wait_time=between(1,3)

    def on_start(self):
        """Login не входит в нагрузку: заранее подготовленный JWT не расходует rate limit."""
        global _dataset
        if _dataset is None:
            _dataset=json.loads(Path(os.getenv("LOAD_USERS_FILE",".local/load-users.json")).read_text())
        number=next(_numbers)
        self.account=_dataset["users"][number%len(_dataset["users"])]
        self.items=_dataset["items"]
        self.client.headers.update({"Authorization":"Bearer "+self.account["token"]})

    @task(7)
    def get_menu(self):
        with self.client.get("/menu/items",name="GET список меню",catch_response=True) as response:
            if response.status_code==200 and isinstance(response.json(),list):response.success()
            else:response.failure(f"Список: HTTP{response.status_code}")

    @task(2)
    def get_menu_item(self):
        iid=random.choice(self.items)
        self.client.get(f"/menu/items/{iid}",name="GET карточка блюда")

    @task(1)
    def create_order(self):
        with self.client.post("/orders/create",name="POST создание заказа",catch_response=True,
                headers={"X-Correlation-ID":"load10-"+uuid4().hex},
                json={"item_id":random.choice(self.items),"quantity":1}) as response:
            try:body=response.json()
            except ValueError:body={}
            if response.status_code==200 and body.get("status")=="success" and body.get("order_id"):
                response.success()
            else:response.failure(f"Создание: HTTP{response.status_code}")

# Практическая работа № 7. Событийная архитектура

## Цель и результат

При оплате заказа «Сириус.Еда» сохраняет событие `OrderPaid`. Кухня и доставка получают его через свои очереди RabbitMQ. Статус заказа, списание денег и запись события в outbox фиксируются одной транзакцией PostgreSQL.

```mermaid
flowchart LR
    A["FastAPI: оплата"] -->|"Одна транзакция"| P[("PostgreSQL: заказ, баланс, outbox")]
    P --> W["Публикатор событий из outbox"]
    W -->|"order.paid / delivery.failed / order.cancelled"| X["RabbitMQ: sirius_events"]
    X --> KQ["kitchen_queue"] --> K["Кухня"]
    X --> DQ["delivery_queue"] --> D["Доставка"]
    X --> OQ["orders_queue"] --> O["Компенсация оплаты"]
    D -->|"delivery.failed"| P
    O -->|"order.cancelled"| P
    KQ & DQ & OQ -.->|"reject без requeue"| E["dlx_exchange → DLQ"]
```

## Что добавилось по сравнению с № 6

| Название файла | Описание |
| --- | --- |
| [app/core/events.py](app/core/events.py) | Формирование событий оплаты, ошибки доставки и отмены. |
| [app/core/rabbitmq.py](app/core/rabbitmq.py) | Обменники, правила привязки очередей, маршрутизация ошибок и подтверждение публикации. |
| [app/core/config.py](app/core/config.py) | Настройка адреса RabbitMQ. |
| [.env.example](.env.example) | Пример адреса RabbitMQ. |
| [app/modules/orders/router.py](app/modules/orders/router.py) | Ручка «Оплатить заказ» в Swagger (`POST /orders/{order_id}/pay`). |
| [app/modules/orders/service.py](app/modules/orders/service.py) | Раздельное создание и оплата, проверки владельца и состояния. |
| [app/modules/orders/repository.py](app/modules/orders/repository.py) | Блокировка строк при оплате. Списание, изменение статуса и запись события в одной транзакции. |
| [app/modules/delivery/repository.py](app/modules/delivery/repository.py) | Согласование автоматического назначения с ручным вызовом gRPC. |
| [app/modules/delivery/grpc_client.py](app/modules/delivery/grpc_client.py) | Преобразование отсутствующего ID курьера в `None`. |
| [delivery_server.py](delivery_server.py) | Ответ gRPC для доставки без курьера. |
| [app/schemas.py](app/schemas.py) | Ответ API допускает отсутствие курьера. |
| [app/models.py](app/models.py) | Модели кухни, обработанных событий и outbox. |
| [alembic/versions/5d7e91a0c234_add_event_driven_tables.py](alembic/versions/5d7e91a0c234_add_event_driven_tables.py) | Миграция для трёх таблиц. |
| [app/workers/consumer.py](app/workers/consumer.py) | Обработка, назначение курьера, идемпотентность и компенсация. |
| [app/workers/kitchen_consumer.py](app/workers/kitchen_consumer.py) | Запуск потребителя кухни. |
| [delivery_worker.py](delivery_worker.py) | Запуск потребителя доставки. |
| [app/workers/orders_consumer.py](app/workers/orders_consumer.py) | Запуск потребителя компенсаций. |
| [app/workers/outbox_worker.py](app/workers/outbox_worker.py) | Читает неопубликованные события, отправляет их в RabbitMQ и повторяет попытки после сбоев. |
| [app/workers/dlq_setup.py](app/workers/dlq_setup.py) | Отдельная команда объявления топологии RabbitMQ. |
| [docker-compose.yml](docker-compose.yml) | RabbitMQ, потребители и outbox в OrbStack. |
| [requirements.txt](requirements.txt) | Добавлен клиент `aio-pika`. |
| [tests/test_saga.py](tests/test_saga.py) | Проверки назначения, однократного возврата, отката и порядка событий. |
| [tests/test_services.py](tests/test_services.py) | Проверки оплаты и статусов заказа. |
| [tests/test_security.py](tests/test_security.py) | Проверки доступа к оплате. |

## Как работает обработка

- **Создание и оплата.** Новый заказ имеет статус `processing`, баланс остаётся прежним. Отдельный запрос оплаты меняет статус на `paid`, списывает деньги и записывает событие. После публикации кухня создаёт запись `pending`, а обработчик доставки назначает свободного курьера. Потребитель подтверждает сообщение после коммита.
- **Повтор.** Ключ `(consumer, event_id)` даёт каждому потребителю свою отметку об обработке. Повтор события пропускается.
- **DLQ.** При ошибке обработки сообщение отклоняется без повторной постановки. RabbitMQ через DLX помещает его в DLQ потребителя.
- **Saga, задание на 9 баллов.** Если курьера нет, доставка сохраняет `DeliveryFailed`. Потребитель заказов возвращает списанную сумму, отменяет заказ и сохраняет `OrderCancelled`. Кухня получает отмену.
- **Transactional Outbox, вариант задания на 10 баллов.** Событие хранится в PostgreSQL, пока RabbitMQ недоступен. Воркер отмечает публикацию после подтверждения брокера. При повторной отправке сохраняется прежний `event_id`.

Проверено в OrbStack. В контрольном прогоне кухня и доставка обработали оплату за 1,97 с, компенсация с отменой на кухне заняла 4,06 с. Повтор события не создал дубликатов. Некорректное сообщение попало в обе очереди ошибок. При остановленном RabbitMQ оплата сохранилась в базе, а после запуска брокера событие дошло до обработчиков примерно за 7,4 с. Все 52 теста прошли.

[Запуск в OrbStack и шпаргалка для защиты](LAB7-GUIDE.md)

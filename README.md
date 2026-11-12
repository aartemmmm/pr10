# Практическая работа № 6. Вынос доставки в gRPC-сервис

## Цель и результат

Модуль доставки «Сириус.Еда» выделен в отдельный процесс. Пользователь по-прежнему работает с FastAPI через Swagger. HTTP-маршруты доставки проверяют JWT и роль, затем вызывают gRPC-сервис через `DeliveryGrpcClient`. На стороне сервера `DeliveryService` проверяет правила назначения и завершения доставки. Оба процесса используют общую PostgreSQL.

```mermaid
flowchart LR
    U["Swagger / клиент"] -->|"HTTP + JWT"| A["FastAPI"]
    A --> C["DeliveryGrpcClient"]
    C -->|"gRPC / HTTP/2, protobuf"| D["Сервис доставки"]
    A -->|"Заказы и пользователи"| P[("PostgreSQL")]
    D -->|"Назначение, чтение и завершение"| P
    T["Консольный клиент"] -->|"Трекинг и чат"| D
```

## Что добавилось по сравнению с № 5

| Название файла | Описание |
| --- | --- |
| [proto/delivery.proto](proto/delivery.proto) | Описаны сообщения и пять RPC: назначение, чтение, завершение, трекинг, чат. |
| [delivery_pb2.py](delivery_pb2.py) | Сгенерированы классы сообщений Protocol Buffers. |
| [delivery_pb2_grpc.py](delivery_pb2_grpc.py) | Сгенерированы клиентский Stub и интерфейс Servicer. |
| [delivery_server.py](delivery_server.py) | Отдельный сервер доставки, обработка бизнес-ошибок, поток статусов и демонстрационный чат. |
| [app/modules/delivery/grpc_client.py](app/modules/delivery/grpc_client.py) | Адаптер запросов, дедлайны, преобразование ошибок и вывод статусов в лог. |
| [app/modules/delivery/router.py](app/modules/delivery/router.py) | HTTP-маршруты доставки направлены в gRPC. После назначения запускается подписка на статусы. |
| [app/modules/delivery/repository.py](app/modules/delivery/repository.py) | Добавлен поиск доставки по заказу для RPC чтения. |
| [app/modules/orders/service.py](app/modules/orders/service.py) | После списания баланса новый заказ сразу сохраняется как `paid`, чтобы его можно было передать курьеру. |
| [delivery_stream_client.py](delivery_stream_client.py) | Консольные команды для трекинга и чата. |
| [app/core/config.py](app/core/config.py) | Настройки адреса клиента и адреса прослушивания сервера. |
| [docker-compose.yml](docker-compose.yml) | Запуск API, доставки, миграций, БД, Redis и компонентов Celery в OrbStack. |
| [Dockerfile](Dockerfile) | Общий образ для процессов приложения. |
| [requirements.txt](requirements.txt) | Зависимости gRPC и совместимая версия клиента Redis. |
| [scripts/seed_demo.py](scripts/seed_demo.py) | Демо-аккаунты, категории и борщ для сценария в Swagger. |
| [tests/test_services.py](tests/test_services.py) | Проверки нового статуса заказа и работы доставки. |
| [tests/test_security.py](tests/test_security.py) | Проверки ролей, доступа к доставке и создания категорий. |

## Как работает демонстрация

- **Unary.** Администратор назначает курьера для оплаченного заказа. Студент или назначенный курьер читает доставку. Завершить её может назначенный курьер. Завершение сохраняет `completed` у доставки и `delivered` у заказа.
- **Server streaming.** `TrackDelivery` отдаёт первый статус сразу, второй примерно через 2 секунды, третий примерно через 4 секунды от начала. Это демонстрационный поток. Постоянный статус меняется при отдельном запросе завершения.
- **Bidirectional streaming.** Консольный клиент держит один RPC открытым и получает ответ сервера на каждое сообщение. Ответ курьера имитируется.
- **Сетевые ошибки.** Недоступность gRPC возвращается как HTTP 503. Дедлайн одного unary-вызова — 5 секунд, после него API возвращает HTTP 504.

Проверено в OrbStack: назначение, чтение и завершение доставки, запрет просмотра чужой доставки, трекинг и чат. Статусы получены через 0,00, 2,00 и 4,01 с, HTTP 504 — через 5,01 с. Все 47 тестов прошли.

[Запуск в OrbStack и шпаргалка для защиты](LAB6-GUIDE.md)

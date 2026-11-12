# Практическая № 7. Запуск и защита

## Запуск в OrbStack

```bash
test -f .env || cp .env.example .env
docker compose up --build -d
docker compose ps
docker compose exec api python -m scripts.seed_demo
```

При первом запуске задай свой `SECRET_KEY` в `.env`. Для Swagger и демо-данных нужны `DEBUG=True` и `REPOSITORY=postgres` (по умолчанию). Compose сам применяет миграции. [Swagger](http://127.0.0.1:8000/docs), [RabbitMQ Management](http://127.0.0.1:15672) (логин и пароль `sirius`), [Flower](http://127.0.0.1:5555/tasks) для Celery.

| Роль | Логин | Пароль |
| --- | --- | --- |
| Студент | `student@example.com` | `student1234` |
| Курьер | `courier@example.com` | `courier1234` |
| Администратор | `admin@example.com` | `admin1234` |
| Повар | `cook@example.com` | `cook1234` |

Скрипт печатает ID борща и пользователей. Борщ стоит 100, студенческий демо-баланс пополняется до 1000 при запуске скрипта. В Swagger открой **Авторизация → Войти и получить токены** (`POST /auth/login`). Скопируй `access_token` в **Authorize** без слова `Bearer`. При смене роли замени токен через **Authorize → Logout → Authorize**.

Для остановки стенда выполни `docker compose down`. База и данные RabbitMQ сохраняются в томах.

## Что показать

| Шаг | Действие | Что увидишь |
| --- | --- | --- |
| 1 | Студентом открой **Заказы → Создать заказ** и отправь `{"item_id": 1, "quantity": 1}`. Если скрипт показал другой ID борща, подставь его. Запомни `order_id` и открой **Оплатить заказ** (`POST /orders/{order_id}/pay`) с этим ID. | При создании статус `processing` в БД и прежний баланс. Ручка оплаты возвращает `"status": "paid"`. В БД видны списание 100 и событие в outbox. |
| 2 | Открой `docker compose logs -f outbox kitchen delivery-consumer orders-consumer` | Outbox публикует `order.paid`. Кухня принимает заказ, доставка назначает курьера. |
| 3 | В RabbitMQ открой **Exchanges → sirius_events → Publish message**. Отправь JSON из строки оплаты в outbox с прежним `event_id` и routing key `order.paid` | Кухня и доставка выводят «Повтор … пропущен». Число строк кухни и доставки не меняется. |
| 4 | Там же отправь текст `not-json` с ключом `order.paid` | Копии попадут в `kitchen_dlq` и `delivery_dlq`. |
| 5 | Оставь единственного демо-курьера занятым первой доставкой. Создай и оплати новый заказ | Доставка создаёт `delivery.failed`, обработчик возвращает 100 и отменяет заказ, кухня получает `order.cancelled`. |
| 6 | Освободи курьера. Выполни `docker compose stop rabbitmq`, создай и оплати новый заказ. Покажи его запись outbox, затем выполни `docker compose start rabbitmq` | При выключенном брокере в outbox виден `published = false`. После запуска запись становится `true`, кухня принимает заказ, доставка назначает курьера. |

Проверь данные в PostgreSQL:

```bash
docker compose exec -T db psql -U sirius -d sirius_food <<'SQL'
SELECT id, routing_key, published, payload FROM outbox ORDER BY created_at;
SELECT id, status FROM orders ORDER BY id;
SELECT order_id, status FROM kitchen_orders ORDER BY id;
SELECT id, order_id, courier_id, status FROM deliveries ORDER BY id;
SELECT email, balance FROM users WHERE email = 'student@example.com';
SQL
```

В первой успешной доставке возьми её ID из запроса к PostgreSQL. Для освобождения курьера войди как `courier@example.com` и открой **Доставка → Завершить доставку** (`PATCH /delivery/{delivery_id}/complete`). Подставь ID доставки. После завершения в БД доставка станет `completed`, а заказ — `delivered`.

Тесты запускаются командой `docker compose exec api python -m unittest discover -s tests -q`.

## Короткие ответы на защите

| Вопрос | Ответ |
| --- | --- |
| Сколько ждать после оплаты? | При пустой таблице неопубликованных событий воркер повторяет проверку через 2 секунды. В контрольном прогоне оба обработчика закончили примерно за 2 секунды после оплаты. |
| Сколько ждать при сбое RabbitMQ? | Оплата фиксируется в БД. Попытка отправки ограничена 15 секундами, после ошибки воркер ждёт 2 секунды. В контрольном прогоне после запуска брокера обработка заняла около 7,4 секунды. |
| Сколько занимает Saga? | Через outbox проходят оплата, ошибка доставки и отмена. В контрольном прогоне возврат и отмена на кухне заняли около 4 секунд. |
| Зачем RabbitMQ, если есть gRPC? | При оплате система сохраняет событие, а кухня и доставка обрабатывают его независимо. gRPC по-прежнему используется для прямых запросов к доставке, например для чтения и завершения. |
| Чем обменник отличается от очереди? | Обменник направляет событие по ключу маршрутизации и правилам привязки. Очередь хранит свою копию до обработки. |
| Почему событие может прийти дважды? | Если потребитель успел сохранить результат, но не подтвердил сообщение, брокер может доставить его повторно. Уникальная пара `(consumer, event_id)` позволяет пропустить уже обработанную копию. |
| Где смотреть очередь ошибок? | В RabbitMQ Management открой **Queues and Streams** и смотри число сообщений в `kitchen_dlq` и `delivery_dlq`. После шага 4 оно увеличится в обеих очередях. |
| Что будет, если consumer упадёт? | RabbitMQ может доставить неподтверждённое сообщение снова. Если коммит уже прошёл, `processed_events` защитит от дубля. Явный отказ без requeue отправляет сообщение в DLQ. |
| Событие и команда — в чём разница? | `OrderPaid` сообщает о факте оплаты. `AssignCourier` запрашивает действие. |
| Зачем Saga? | Если доставка не нашла курьера, отдельный обработчик возвращает списанную сумму и сообщает кухне об отмене. |
| Где смотреть события и Beat? | События № 7 видны в RabbitMQ и логах consumer. В Flower видны PDF, email, SMS и `update_orders_stats` от Beat каждые 60 секунд. |

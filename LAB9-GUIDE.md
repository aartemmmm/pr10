# Практическая № 9: что делать и показывать

Все команды выполняйте в терминале папки `/Users/artemka/Documents/college/lab_rpm_9`. Запустите OrbStack. Данные этого стенда отдельные.

| № | Этап / баллы | Где и роль | Точное действие | Что увидеть и сказать |
| --- | --- | --- | --- | --- |
| 1 | Запуск | Терминал | `docker compose up -d --build`, затем `docker compose ps -a` | API и api-second — healthy; db/redis/rabbitmq/elasticsearch — healthy; migrate и search-index завершаются с кодом 0 — это нормально. Кухня, outbox, consumers, мониторинг работают. Первый запуск с загрузкой образов и сборкой витрины занимает несколько минут. |
| 2 | Адреса | Браузер | Swagger: http://localhost:8009/docs; Prometheus: http://localhost:9099/targets; Grafana: http://localhost:3009/d/sirius-lab9; Jaeger: http://localhost:16689 | Grafana: логин `admin`, пароль — значение `GRAFANA_ADMIN_PASSWORD` в локальном `.env`. Дашборд и datasource уже созданы автоматически. |
| 3 | Вход студента | Swagger → Авторизация | `POST /auth/login`, тело `{"email":"student@example.com","password":"student1234"}`. Нажмите Try it out → Execute. Скопируйте только значение `access_token`. Вверху Authorize → вставьте токен → Authorize → Close. | Студент создаёт и оплачивает свои заказы. В поле Swagger с HTTPBearer вставляют сам токен. Не refresh_token. |
| 4 | Готовность заказа | Swagger | `GET /menu/items`: выберите доступное блюдо, выпишите его `id` и цену. Для демонстрационных данных Борщ стоит 100. Баланс и свободных курьеров покажет SQL-команда из блока ниже. | Нужны достаточный баланс и свободный курьер. Если курьер занят, завершите его доставку, как в строке 16. Без свободного курьера сработает компенсация, а не нормальная доставка. |
| 5 | Создание / 6–7 | Swagger → Заказы | `POST /orders/create`: заголовок `X-Correlation-ID` = `demo-42`, тело `{"item_id":1,"quantity":1}`. Замените 1 на реальный ID блюда из строки 4. | HTTP 200; из ответа выпишите `order_id`. В Response headers есть `x-correlation-id: demo-42` и `x-trace-id`. Заказ сначала `processing`. |
| 6 | Оплата / 6–7 | Swagger, тот же студент | `POST /orders/{order_id}/pay`: введите полученный ID заказа и `X-Correlation-ID: demo-42`, Execute. | Ответ со статусом `paid`. Именно здесь сохраняется OrderPaid в outbox. Через outbox → RabbitMQ событие получают кухня и доставка. Сохраните `x-trace-id` из ответа оплаты. |
| 7 | JSON и общий ID / 6–7 | Терминал | Выполните готовую команду фильтрации JSON-логов из блока ниже. | Найдите `order_created`, `order_paid`, `event_published`, `kitchen_order_received`. У всех correlation_id = demo-42 и ваш order_id. У оплаты, публикации и кухни совпадает trace_id. `event` — имя произошедшего действия, `service` — процесс, `timestamp` — UTC. |
| 8 | Метрики / 6–7 | Браузер | http://localhost:8009/metrics — найдите `http_requests_total` и `http_request_duration_seconds_bucket`. Откройте http://localhost:9099/targets. | Четыре цели UP: api:8000, api-second:8000, rabbitmq:15692, redis-exporter:9121. Prometheus опрашивает их каждые 5 секунд. Сами `/metrics` в RED-метрики не включены. |
| 9 | Дашборд / 8 | Grafana | Откройте «Сириус.Еда — наблюдаемость». Выберите время заказа или Last 15 minutes, refresh 5s. Для трафика используйте скрипт ниже либо несколько раз вызовите GET /menu/items. | Пять панелей: создание заказов в секунду, p95 меню, 5xx в секунду, сообщения kitchen_queue, общий Redis hit ratio. После трафика подождите 10–15 секунд: rate требует минимум двух scrape. Для видимого прироста 5xx вызовите debug-ошибку дважды с паузой 10 секунд, чтобы Prometheus успел увидеть счётчик между ошибками. |
| 10 | Очередь / 8 | Терминал + Swagger | Выполните `docker compose stop kitchen`. Создайте и оплатите **новый** заказ по строкам 5–6, например с ID `queue-demo-42`. Через 10–15 секунд посмотрите панель очереди. Затем **обязательно** `docker compose start kitchen`. | Число сообщений становится минимум 1, после обработки возвращается к 0. В RabbitMQ http://localhost:15679 → Queues and Streams → kitchen_queue виден Ready=1, Consumers=0 до запуска кухни. Вход — RABBITMQ_USER / RABBITMQ_PASSWORD из `.env`. |
| 11 | Кеш / 8 | Терминал | Выполните команду сравнения Redis из блока ниже. Она удаляет только штатные ключи кеша меню и делает два GET меню. | Первый GET даёт промах и загрузку из PostgreSQL, повторный — попадание. Сравнивайте приращения hits/misses, а не абсолютные значения. Панель — глобальный Redis: туда входят также Celery и другие клиенты. |
| 12 | Расследование / 8 | Логи + Grafana | Возьмите один order_id из строк 5–6, найдите его в событиях строки 7, выпишите UTC-время. В Grafana поставьте интервал вокруг него. | Покажите последовательность создания, оплаты, подтверждённой публикации и приёма кухней; сопоставьте время с RPS/p95. Метрики агрегированы по времени, фильтра correlation_id в них нет. Один запрос может дать маленький пик. |
| 13 | Sentry / 9 | Swagger, администратор | Сначала настройте DSN по блоку ниже. Войдите `admin@example.com` / `admin1234`, замените токен в Authorize. `GET /debug/error` с `X-Correlation-ID: sentry-demo-42`. | Настоящий HTTP 500 с тем же ID, в теле — sentry_event_id. В Sentry → Issues найдите ошибку, откройте stacktrace, URL `/debug/error`, tag correlation_id и user.id. Пока DSN пуст, sentry_event_id=null: облачная часть ещё не показана. |
| 14 | Jaeger / 10 | Jaeger | После оплаты подождите примерно 5–10 секунд и откройте `http://localhost:16689/trace/ВАШ_TRACE_ID_ИЗ_ОПЛАТЫ`. Можно вставить ID в поиск trace интерфейса Jaeger. | В одном trace: HTTP POST оплаты → OrderService.pay_order → RabbitMQ.publish (сервис sirius-outbox) → kitchen.consume (sirius-kitchen). Раскройте spans и сравните Duration. SQL spans раскрываются внутри соответствующего шага. |
| 15 | Автоматический пример | Терминал | `docker compose exec -T api python -m scripts.demo_observability` | Скрипт проверяет свободного курьера, создаёт и оплачивает заказ, ждёт кухню, делает 36 GET меню и печатает реальные order_id, delivery_id, trace_id, время и ссылку Jaeger. Работает около 15–20 секунд при исправном стенде, JWT не печатает. |
| 16 | Освободить курьера | Swagger, назначенный курьер | Войдите `courier@example.com` / `courier1234`, смените Authorize. `PATCH /delivery/{delivery_id}/complete` с ID доставки из скрипта. При ручном сценарии ID можно взять из отслеживания заказа `/tracking` или выборки ниже. | Доставка `completed`, заказ `delivered`; курьер снова свободен. Администратор не может завершить чужую доставку за курьера. Повторный показ начинайте с новым заказом. |
| 17 | Проверки | Терминал | `docker compose run --rm --no-deps -e OTEL_ENABLED=false api python -m unittest discover -s tests`; `FRONT_URL=http://localhost:3109 API_URL=http://localhost:8009 bash frontend/check.sh` | 68 unit-тестов и 7 проверок витрины. Для полного интеграционного сценария нужен свободный демо-курьер: `docker compose exec -T api python -m scripts.check_practice`. |

## Команды, которые можно копировать

Фильтрация логов: без префиксов `api-1 |`, иначе строки перестанут быть JSON. Фильтр сообщает о неправильном формате и не скрывает ошибки.

```bash
docker compose logs --no-log-prefix api api-second outbox kitchen delivery-consumer orders-consumer | python3 scripts/filter_logs.py demo-42
```

Для наблюдения за новыми сообщениями в обычном читаемом виде:

```bash
docker compose logs -f api outbox kitchen
```

`-f` продолжает показ до Ctrl+C; Ctrl+C останавливает просмотр, контейнеры продолжают работать. `kitchen-1` — первый экземпляр сервиса kitchen в Compose, это нормально.

Эквивалент через curl, который просит преподаватель. Токен сохраняется в переменную текущего терминала; не публикуйте его. В начале используйте свободного курьера. Из первого ответа вручную перепишите **реальный** order_id в ORDER_ID:

```bash
STUDENT_TOKEN=$(curl -fsS http://localhost:8009/auth/login -H 'Content-Type: application/json' -d '{"email":"student@example.com","password":"student1234"}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
curl -i http://localhost:8009/orders/create -H "Authorization: Bearer $STUDENT_TOKEN" -H 'Content-Type: application/json' -H 'X-Correlation-ID: demo-42' -d '{"item_id":1,"quantity":1}'
# Замените 123 на order_id из предыдущего ответа:
ORDER_ID=123
curl -i -X POST "http://localhost:8009/orders/$ORDER_ID/pay" -H "Authorization: Bearer $STUDENT_TOKEN" -H 'X-Correlation-ID: demo-42'
```

Посмотреть баланс, свободных курьеров и последние доставки без изменения данных:

```bash
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
SELECT id, email, balance FROM users WHERE email='student@example.com';
SELECT u.id AS courier_id, u.email,
       NOT EXISTS(SELECT 1 FROM deliveries d WHERE d.courier_id=u.id AND d.status='in_progress') AS is_free
FROM users u JOIN roles r ON r.id=u.role_id WHERE r.name='courier';
SELECT id, order_id, courier_id, status FROM deliveries ORDER BY id DESC LIMIT 10;
SQL
```

Проверка кеша без FLUSHALL:

```bash
docker compose exec -T api python - <<'PYTHON'
from app.database import SessionLocal
from app.modules.menu.repository import get_menu_repository
from app.core.redis import redis_client
from scripts.demo_observability import request
with SessionLocal() as db:
    get_menu_repository(db).invalidate_cache()
for label in ('до чтения', 'первый GET', 'повторный GET'):
    if label != 'до чтения':
        request('GET', '/menu/items')
    info = redis_client.info('stats')
    print(label, 'hits=', info['keyspace_hits'], 'misses=', info['keyspace_misses'])
PYTHON
```

Фоновые обращения и healthcheck тоже меняют счётчики, поэтому возможны дополнительные попадания. Redis hit ratio вычисляется по окну 5 минут; он не обязан моментально стать 100% после двух GET.

## Подключение Sentry один раз

Код интеграции готов, но для реального облачного события нужен ваш проект.

1. Войдите в https://sentry.io, создайте проект платформы Python / FastAPI, если его ещё нет.
2. В настройках проекта найдите Client Keys (DSN), скопируйте DSN.
3. Откройте локальный `.env`, заполните `SENTRY_DSN=...`. Не добавляйте DSN в Git.
4. Примените переменную: `docker compose up -d --no-deps --force-recreate api api-second`.
5. Подождите готовности API, затем выполните строку 13. Или: `docker compose exec -T api python -m scripts.demo_observability --error --correlation-id sentry-demo-42`.
6. Откройте Issues проекта, отфильтруйте `correlation_id:sentry-demo-42`, найдите event_id из HTTP-ответа. Отправка SDK асинхронная: обычно несколько секунд, но фиксированного срока доставки в облако нет. Если события нет, смотрите логи API и настройки DSN/сети.

Локальный тест SDK проверяет поля события и stacktrace через in-memory transport. Это **не** доказательство появления Issue в Sentry.

## Что помнить про время и ошибки

- Outbox проверяет БД каждые 2 секунды при отсутствии событий; подтверждение публикации ограничено 15 секундами. В исправном стенде кухня обычно отвечает через доли секунды — несколько секунд после оплаты; фиксированного SLA нет.
- Prometheus scrape 5 секунд, Grafana refresh 5 секунд. Для rate нужно хотя бы 10–15 секунд, окно панели RPS/p95 — 1 минута.
- OTel отправляет spans пакетами, обычно до 5 секунд после их завершения. Если trace ещё неполный, обновите его через 5–10 секунд. Jaeger хранит данные в памяти и теряет их при пересоздании: повторите сценарий.
- Создание и оплата — разные HTTP trace, общий correlation_id связывает заказ. Нужная межсервисная цепочка находится в **trace оплаты**. Изменить ID созданного заказа новым заголовком нельзя: сервер возвращает сохранённый ID.
- `401` — нет/истёк токен; `403` — неподходящая роль/владелец; `429` на login — больше пяти входов за минуту с IP, подождите 60 секунд. `400` при оплате может означать недостаток баланса или неверный статус. Для демонстрации 500 используйте только защищённую debug-ручку.
- Нулевая очередь после обработки и 0 ошибок в секунду при исправной работе — правильные значения. При нулевых hits+misses rate панель кеша может быть N/A; сначала создайте обращения.

# Практическая № 9. Наблюдаемость «Сириус.Еды»

Цель — проследить заказ от HTTP-запроса до кухни по correlation ID, увидеть состояние системы в метриках и путь операции в распределённом trace.

**Подтверждён уровень 8 и техническая часть OpenTelemetry/Jaeger уровня 10.** Интеграция Sentry реализована и проверена локальным transport-тестом, но реальный Issue в облаке пока не проверен: `SENTRY_DSN` не задан. По накопительной шкале преподавателя полные 9/10 до этой проверки не заявляются.

Порядок сдачи: [LAB9-GUIDE.md](LAB9-GUIDE.md). Теория и ответы преподавателю: [LAB9-THEORY.md](LAB9-THEORY.md). [План реализации](LAB9-AGENT-PLAN.md) сохранён отдельно; это исходный план, фактический результат описан здесь.

## Запуск

Откройте OrbStack, затем:

```bash
cd /Users/artemka/Documents/college/lab_rpm_9
docker compose up -d --build
docker compose ps -a
```

Локальный `.env` уже подготовлен и исключён из Git. При новом клонировании скопируйте `.env.example` в `.env`, замените `SECRET_KEY`, `POSTGRES_PASSWORD`, `RABBITMQ_PASSWORD`, `GRAFANA_ADMIN_PASSWORD` своими значениями. Compose сам выполняет миграции и готовит демо-данные; у migrate/search-index ожидается Exited (0). `up` не означает, что уже завершилась первоначальная сборка витрины — дождитесь healthy.

| Компонент | Адрес / доступ |
| --- | --- |
| Swagger API | http://localhost:8009/docs |
| Вторая реплика | http://localhost:8019/docs |
| Витрина | http://localhost:3109/menu |
| Prometheus targets | http://localhost:9099/targets |
| Grafana, пять панелей | http://localhost:3009/d/sirius-lab9 — admin / GRAFANA_ADMIN_PASSWORD из `.env` |
| Jaeger | http://localhost:16689 |
| RabbitMQ | http://localhost:15679 — RABBITMQ_USER / RABBITMQ_PASSWORD из `.env` |
| Flower | http://localhost:5559 |
| Elasticsearch | http://localhost:9209 |

Compose-проект `lab-rpm-9`, образ `lab-rpm-9-app`, свои volumes и порты. Остальные рабочие папки не изменяются. Ветка реализации — `codex/lab9-ready`.

| Роль | Email | Пароль демо-аккаунта | Назначение |
| --- | --- | --- | --- |
| Студент | student@example.com | student1234 | Создать и оплатить заказ |
| Повар | cook@example.com | cook1234 | Просмотреть оплаченные заказы, изменить меню |
| Курьер | courier@example.com | courier1234 | Завершить назначенную ему доставку |
| Администратор | admin@example.com | admin1234 | Пополнить баланс, вызвать учебную 500 |

## Соответствие критериям преподавателя

| Баллы | Требование преподавателя | Что сделано | Файл и функция | Как проверить | Фактический результат |
| --- | --- | --- | --- | --- | --- |
| 4–5 | ID в HTTP и структурированные логи | Проверка входного X-Correlation-ID или UUID; ID возвращается в ответе, включая 500; единый structlog/stdlib JSON stdout | `app/core/correlation.py`: CorrelationMiddleware; `app/core/logging.py`: setup_logging | Создание заказа с demo-42; curl -i; строгий JSON-фильтр | Проверено на HTTP и параллельных контекстах, 500 сохраняет ID |
| 6–7 | ID проходит через сервисы | Канонический ID хранится у заказа; headers сохраняются с outbox, передаются в AMQP и восстанавливаются у кухни, доставки, компенсации | `app/core/observability_events.py`: attach_headers; `app/workers/outbox_worker.py`: publish_next; `app/workers/consumer.py`: process_message | Создать **и оплатить** заказ, найти ID в API/outbox/кухне | Заказ № 9: demo-42 во всех трёх процессах; event_id одинаковый |
| 6–7 | Prometheus собирает метрики | RED обеих реплик API, RabbitMQ per-object metrics, Redis exporter; scrape 5s | `app/core/metrics.py`: instrument_metrics; `prometheus/prometheus.yml`; `rabbitmq/` | /metrics; Prometheus → targets | Все четыре цели UP; фактические ряды очереди и Redis существуют |
| 8 | Grafana и расследование | Автоподключение Prometheus, пять панелей, реальные запросы и фильтрация JSON | `grafana/dashboards/sirius.json`; `scripts/demo_observability.py`; `scripts/filter_logs.py` | Открыть дашборд, сопоставить UTC-время заказа и графики | Provisioning проверен API Grafana, пять панелей получают данные; очередь реально возрастала до 1 |
| 9 | Sentry с ошибкой и correlation_id | SDK из .env, изолированный scope, stacktrace, URL, user.id и tags; защищённый debug GET только при DEBUG | `app/core/sentry.py`: setup_sentry/capture_error; `app/modules/debug/router.py`: demonstration_error | Подключить DSN, вызвать /debug/error под admin, открыть Issue | HTTP 500 и локальный SDK-тест проверены; **облачное событие не проверено — нужен DSN** |
| 10 | Всё из 9 + распределённый trace | OTel HTTP/SQL, OrderService spans, сохранённый W3C carrier, producer/consumer spans, OTLP в Jaeger | `app/core/tracing.py`; `app/main.py`; `app/database.py`; outbox/consumer | Открыть trace оплаты, увидеть API → Service → publisher → Kitchen | Один реальный trace с 34 spans и общими trace_id/родительскими связями; полный уровень 10 зависит от внешней проверки строки 9 |

## Что добавилось в файлах

| Название файла | Что добавлено | Для чего |
| --- | --- | --- |
| `app/core/correlation.py` | ContextVar, request.state, проверка ID, канонический ID заказа, ASGI middleware | Связать HTTP-запросы и события, не смешивать параллельные операции |
| `app/core/logging.py` | structlog + ProcessorFormatter для logging/Uvicorn, JSON stdout, поля контекста | Единый машинно читаемый журнал |
| `app/core/practice_logging.py` | Старые логгеры направлены в общий root handler | Логи трекинга тоже проходят JSON-парсер |
| `app/api_server.py` | Запуск Uvicorn без сброса нашей настройки логов | Сохранить JSON и для серверных сообщений |
| `app/core/metrics.py` | Instrumentator, histogram buckets, /metrics без самого scrape | RED без уникальных ID в labels |
| `app/core/tracing.py` | OTel provider, OTLP exporter, inject/extract, сервисные spans | Общий trace в разных процессах |
| `app/core/sentry.py` | SDK, очистка контекста, изолированный scope, ручной capture | Отправлять одну ошибку с ID и stacktrace без JWT и тел запросов |
| `app/modules/debug/router.py` | Защищённый GET /debug/error | Воспроизводимая настоящая 500 для сдачи |
| `app/core/dependencies.py` | user.id в request.state после JWT-проверки | Контекст пользователя для Sentry без email/токена |
| `app/core/observability_events.py` | SQLAlchemy before_flush для headers outbox | Сохранить carrier во всех точках записи, в том числе Saga |
| `app/models.py` | Order.correlation_id, OutboxEvent.headers | Долговременный контекст операции |
| `alembic/versions/ob901_observability_context.py` | Совместимая миграция от cb001 | Старые события получают headers={}, старые заказы допускают NULL |
| `app/modules/orders/repository.py` | ID при создании/оплате/отмене, order_created/order_paid | Реальные ID и результаты коммитов в логах |
| `app/modules/orders/service.py` | Spans create/pay/cancel, восстановление ID заказа | Бизнес-шаг внутри HTTP trace |
| `app/core/rabbitmq.py` | AMQP Message.headers | Передача контекста через настоящий брокер |
| `app/workers/outbox_worker.py` | Извлечение сохранённого контекста, producer span и event_published после commit | Отложенная публикация остаётся частью trace оплаты |
| `app/workers/consumer.py` | Контекст сообщения, consumer span, JSON результата/ошибки/повтора | Найти заказ на кухне и в шагах Saga; ACK остаётся после commit |
| `app/database.py` | SQL echo выключен, SQLAlchemy OTel | Убрать SQL-шум, видеть длительность запросов в trace |
| `app/main.py` | Middleware, Swagger header, метрики, OTel и Sentry | Подключение наблюдаемости к API |
| `delivery_server.py`, `app/core/celery_app.py` | Совместимость логов с общим JSON formatter | Согласованный формат прикладных процессов |
| `docker-compose.yml` | Мониторинг, exporters, свои порты, имена сервисов OTel, healthcheck API | Воспроизводимый самостоятельный стенд OrbStack |
| `rabbitmq/enabled_plugins`, `rabbitmq/rabbitmq.conf` | Постоянное включение management/prometheus, per-object queue metrics | Метрика kitchen_queue после перезапуска |
| `prometheus/prometheus.yml` | Scrape API, RabbitMQ, Redis | Реальный сбор четырёх targets |
| `grafana/provisioning/datasources/prometheus.yml`, `grafana/provisioning/dashboards/sirius.yml` | Автоматическое создание datasource и dashboard provider | Не настраивать вручную перед сдачей |
| `grafana/dashboards/sirius.json` | RPS, p95, 5xx, очередь, общий Redis hit ratio | Пять панелей из задания |
| `app/core/config.py`, `.env.example`, `requirements.txt` | Настройки DSN/OTel и закреплённые зависимости | Повторяемая установка без секретов в Git |
| `scripts/demo_observability.py` | Создание/оплата заказа, ожидание кухни, трафик меню, вывод ID и времени | Готовый сценарий расследования без печати JWT |
| `scripts/filter_logs.py` | Строгий JSON-парсер с фильтром correlation_id | Замена jq, ошибочные строки не скрываются |
| `tests/test_observability.py` | HTTP/500/context isolation, сохранённый carrier, Sentry payload, outbox commit/rollback | Проверить именно межслойные границы и найденные ошибки |
| `README.md`, `LAB9-GUIDE.md`, `LAB9-THEORY.md`, `task.md` | Отчёт, таблица сдачи, теория и указатель файлов | Подготовка устной защиты |

## Схема реализации

```text
HTTP create → OrderService → PostgreSQL: order + correlation_id
HTTP pay    → OrderService → PostgreSQL: paid + списание + outbox(payload,headers)
                                               ↓ отдельный процесс
                                         outbox worker
                                               ↓ AMQP headers
                       RabbitMQ sirius_events → kitchen_queue → consumer кухни
                                               → delivery_queue → доставка

JSON stdout → docker compose logs → фильтр correlation_id
API /metrics + RabbitMQ plugin + Redis exporter → Prometheus → Grafana
HTTP/Service/SQL/publisher/consumer spans → OTLP → Jaeger
Необработанная HTTP-ошибка → Sentry SDK → внешний проект при заданном DSN
```

OrderPaid возникает после оплаты, поэтому одного /orders/create недостаточно для появления события кухни. Изменения владельца/ролей, списание, Saga, идемпотентность и ACK после коммита сохранены. После публикации возможна повторная доставка при сбое до фиксации published; защита `(consumer,event_id)` остаётся необходимой.

## Фактическое расследование

Проверка: **24.11.2026, 00:46:57–00:47:11 МСК**, время JSON-логов — **23.11.2026 21:46:57–21:47:11 UTC**. Скрипт создал заказ № **9**, student user_id=1, блюдо Борщ за 100, доставка № 9, курьер № 3. При проверке кухня получила pending, доставка in_progress, заказ paid. После фиксации результатов доставка штатно завершена курьером через API, чтобы оставить его свободным.

| Этап | UTC-время лога | Результат |
| --- | --- | --- |
| order_created | 21:46:57.376292 | order_id=9, status=processing, correlation_id=demo-42 |
| order_paid | 21:46:57.386149 | Списано 100; event_id=1acfe9d7-bd6a-4bc7-a7bd-3bd8ee314208 |
| kitchen_order_received | 21:46:58.289740 | «Принят заказ 9», тот же correlation_id, event_id и trace_id оплаты |
| event_published | 21:46:58.291290 | Подтверждена публикация и зафиксирован published=true |

Лог publisher записывается после commit, поэтому кухня может успеть завершить обработку раньше появления этого лога. Глобального порядка stdout разных процессов Compose не гарантирует. От лога оплаты до приёма кухней здесь прошло примерно **0,904 с**; это единичный замер локального стенда, а не гарантия задержки.

Пример настоящего JSON:

```json
{"order_id":9,"user_id":1,"event_id":"1acfe9d7-bd6a-4bc7-a7bd-3bd8ee314208","routing_key":"order.paid","result":"Принят заказ 9","event":"kitchen_order_received","level":"info","timestamp":"2026-11-23T21:46:58.289740Z","service":"sirius-kitchen","correlation_id":"demo-42","trace_id":"d505993b3da73edcb8f1cf1048a76ff0","span_id":"9e6afacbb6f4c95d"}
```

Сохранённые outbox.headers содержат `X-Correlation-ID: demo-42` и `traceparent` формата `00-<trace_id>-<parent_span_id>-01`. Publisher извлекает старого родителя и передаёт в AMQP carrier уже своего producer span. Тело события содержит фактические event_id/order_id/customer_id/amount; технические заголовки не подменяют бизнес-контракт.

Trace оплаты: [d505993b3da73edcb8f1cf1048a76ff0](http://localhost:16689/trace/d505993b3da73edcb8f1cf1048a76ff0), **34 spans**. Проверены связи HTTP → OrderService.pay_order → RabbitMQ.publish → kitchen.consume. У этих шагов нет признака ошибки.

| Span | Длительность |
| --- | --- |
| HTTP POST /orders/{order_id}/pay | 7,072 мс |
| OrderService.pay_order | 4,975 мс |
| RabbitMQ.publish | **19,987 мс — максимальный span этого trace** |
| kitchen.consume | 10,678 мс |

Ожидание очередного опроса outbox находится между spans и объясняет, почему доставка события заняла около секунды при миллисекундной активной обработке. Trace создания другой: `154f36a87d3129f4a10a1fe1e3caeb4b`; его связывает с оплатой correlation_id.

Все пять запросов Grafana проверены напрямую в Prometheus. Во время локальных сценариев наблюдались RPS создания около **0,0214 запросов/с** в минутном окне и p95 меню до **0,0048 с**. Для очереди проверен переход **0 → 1 → 0** при остановке/возобновлении кухни. Redis после штатной инвалидации меню: до GET hits=426/misses=467, после первого GET 427/469, после повторного 428/469; дополнительные обращения дают блокировки кеша, healthchecks и фоновые процессы. Панель использует глобальный rate hits/(hits+misses) за 5 минут, поэтому это не изолированный hit ratio меню.

Защищённый /debug/error действительно возвращает **500**, correlation_id=sentry-demo-42, счётчик `http_requests_total{handler="/debug/error",status="500"}` увеличивается. После второй ошибки с промежуточным scrape панель показала пик около **0,0187 ошибок/с** в минутном окне. Без DSN `sentry_event_id=null`. Реальный Sentry event_id пока отсутствует; тест SDK подтверждает stacktrace, URL, ID, user.id, удаление чувствительных полей, но не появление Issue в облаке.

## Проверки и ограничения

```bash
docker compose run --rm --no-deps -e OTEL_ENABLED=false api python -m unittest discover -s tests
docker compose exec -T api python -m scripts.check_practice
FRONT_URL=http://localhost:3109 API_URL=http://localhost:8009 bash frontend/check.sh
docker compose exec -T api python -m scripts.demo_observability
docker compose logs --no-log-prefix api api-second outbox kitchen delivery-consumer orders-consumer | python3 scripts/filter_logs.py demo-42
```

Результаты: **68 unit-тестов пройдены**; проверены оплата, Saga, завершение доставки gRPC, JWT/доступ, WebSocket между репликами и восстановление снимка, поиск; **7 проверок SSR/CSR пройдены**; JSON-фильтр обработал журналы без неверных строк; Grafana health database=ok, datasource и пять панелей доступны. Повторный Compose up сохраняет данные и provisioning.

- Метрики агрегируются по шаблонам путей, method/status и экземпляру, а не по уникальным заказам. Сопоставление с логами делается по времени. p95 объединяет bucket обеих реплик, не усредняет их готовые p95.
- Корреляция не является авторизацией: владелец и роль по-прежнему определяются JWT. Чужой заказ не становится доступным при знании его ID операции.
- При пустом входном ID генерируется UUID, неподходящие символы/длина заменяются UUID. У старых записей без carrier нет прежнего trace, который можно восстановить.
- PostgreSQL/RabbitMQ/Prometheus/Grafana сохраняются в volumes. Jaeger использует учебное хранение в памяти: после пересоздания повторите расследование.
- Sentry захватывает непредвиденные HTTP-исключения вручную, в одном месте. Default integrations и Sentry tracing отключены, чтобы не дублировать события и OTel spans. Локальные переменные стека, тела, cookies, Authorization и JWT не отправляются; остаются stacktrace, URL-путь и технические ID.
- Outbox polling — 2 секунды, scrape и refresh — 5 секунд. Это интервалы, а не обещание фиксированного времени end-to-end. Время облачной доставки Sentry зависит от сети/сервиса.

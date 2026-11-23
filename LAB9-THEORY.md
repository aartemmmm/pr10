# Теория практической № 9

## Что происходит с заказом

1. Студент отправляет POST /orders/create с X-Correlation-ID. Middleware проверяет ID или генерирует UUID, сохраняет контекст. OrderService создаёт `processing` и сохраняет ID операции в `orders.correlation_id`.
2. Студент отдельно оплачивает заказ. Бизнес-сервис восстанавливает сохранённый ID. PostgreSQL одной транзакцией сохраняет списание, `paid` и OutboxEvent с payload и headers.
3. Перед flush ORM заполняет headers: X-Correlation-ID и W3C traceparent текущего span оплаты. Контекст остаётся в БД, даже когда HTTP-запрос завершён.
4. Outbox worker выбирает неопубликованную запись, извлекает родителя trace, открывает producer span, публикует сообщение с headers и ждёт RabbitMQ confirm. После коммита published=true пишет `event_published`.
5. RabbitMQ exchange sirius_events направляет order.paid в очереди кухни и доставки. Consumer извлекает контекст и открывает дочерний span. После успешной транзакции обработки пишет JSON и подтверждает ACK.
6. Prometheus отдельно опрашивает метрики API и exporters; Grafana строит пять графиков. OTel SDK отправляет spans в Jaeger. Ошибки HTTP 500 отправляются в Sentry, если настроен DSN.

## Основные понятия

| Понятие | Простое объяснение | Где у нас |
| --- | --- | --- |
| Observability | Возможность понять внутреннее поведение системы по её выходным данным, включая незапланированные вопросы о конкретном сбое. | Логи, метрики, trace и сценарий расследования. |
| Мониторинг | Проверка заранее известных показателей и условий: доступен ли сервис, сколько ошибок. | Prometheus targets и панели Grafana. |
| Лог | Запись конкретного события: что случилось, когда, с каким заказом. | JSON в stdout; app/core/logging.py. |
| Структурированный лог | Объект с постоянными полями; его можно разобрать JSON-парсером. | timestamp, level, event, service, correlation_id; order_id/user_id/trace_id/span_id — при наличии контекста. |
| stdout | Стандартный поток вывода процесса; Docker собирает его в журнал. | docker compose logs. Отдельные файлы внутри контейнеров не нужны. |
| Correlation ID | Бизнес-ID, объединяющий создание, оплату и последующие события заказа. | app/core/correlation.py, orders.correlation_id, outbox.headers, AMQP headers. |
| ContextVar | Контекст текущей async-задачи вместо общей глобальной переменной. finally сбрасывает значение, чтобы соседние операции не смешивались. | operation_context и CorrelationMiddleware. В threadpool передаётся ссылка на словарь request.state. |
| Метрика | Числовой ряд во времени: сколько запросов, сколько ошибок, как долго выполняются запросы. | /metrics и Prometheus. Метрики не заменяют историю одного заказа. |
| RED | Rate, Errors, Duration — частота запросов, ошибки и длительность. | Три панели HTTP. |
| USE | Utilization, Saturation, Errors — загрузка, насыщение и ошибки ресурсов. | Длина очереди показывает насыщение, но полного USE-дашборда задание не требует. |
| Counter | Накопительный счётчик; после рестарта процесса может сброситься. | http_requests_total, Redis hits/misses. rate учитывает сброс счётчика. |
| Gauge | Текущее значение, которое может увеличиваться и уменьшаться. | rabbitmq_queue_messages. |
| Histogram | Количество наблюдений в интервалах длительности (bucket), сумма и количество измерений. | http_request_duration_seconds_bucket, _sum, _count. |
| p95 | Приблизительная граница, быстрее которой выполнено 95% запросов в выбранном окне. Это не средняя и не максимальная длительность. | histogram_quantile(0.95,…). Точность ограничена границами bucket. |
| RPS | Requests per second: запросы в секунду. Это скорость изменения counter. | sum(rate(http_requests_total{handler="/orders/create"}[1m])). |
| Prometheus | Сам забирает /metrics каждые 5 секунд, сохраняет временные ряды и выполняет PromQL. | prometheus/prometheus.yml. |
| Grafana | Показывает графики по данным Prometheus, сама запросы API не считает. | grafana/provisioning и grafana/dashboards/sirius.json. |
| Exporter | Переводит показатели инфраструктуры в формат Prometheus. | RabbitMQ prometheus plugin и redis-exporter. |
| Cache hit ratio | Доля попаданий: hits / (hits + misses), у нас по скорости приращения за 5 минут. | Глобальные Redis keyspace counters; затрагивают не только меню. |
| Trace | Связанный набор spans одной технической операции, в том числе в разных процессах. | Trace оплаты в Jaeger. |
| Span | Один измеренный шаг: имя, начало/конец, длительность, родитель, атрибуты, статус ошибки. | HTTP, OrderService.pay_order, RabbitMQ.publish, kitchen.consume, SQL. |
| Trace ID | OTel-ID всего trace, 32 шестнадцатеричных символа. | Заголовок X-Trace-ID, поле trace_id и Jaeger. |
| Span ID | ID конкретного шага внутри trace. | span_id и родительские связи Jaeger. |
| Context propagation | Передача технического контекста между процессами через стандартный carrier. | inject в outbox, extract у publisher/consumer; traceparent содержит version, trace_id, parent_span_id, flags. |
| OTLP | Протокол экспорта телеметрии. | SDK отправляет trace в http://jaeger:4318/v1/traces внутри Docker-сети. |
| Sampling | Выбор, какие traces записывать. | ParentBased(ALWAYS_ON): учебный стенд сохраняет все новые traces и уважает решение родителя. В production обычно ограничивают объём. |
| Sentry | Сборщик исключений: группирует ошибки в Issues, показывает stacktrace и контекст. | app/core/sentry.py; DSN подключает конкретный внешний проект. |
| Кардинальность | Количество уникальных сочетаний labels метрики. | method/handler/status ограничены; order_id, JWT, correlation_id и trace_id в labels не добавляются. |

## Почему outbox важен и для trace

Вызов HTTP не публикует OrderPaid напрямую. Если хранить traceparent только в памяти запроса, отдельный процесс outbox его не узнает и создаст несвязанный trace. Поэтому payload и headers сохраняются вместе в транзакции. В Saga новые события наследуют активный контекст consumer. Старые строки без headers допускаются: получают ID legacy-… и новый trace, потому что восстановить отсутствовавшего родителя невозможно.

RabbitMQ confirm — подтверждение публикации брокером. ACK — подтверждение обработки потребителем. Это разные этапы. Возможен сбой после публикации до записи published=true: outbox повторит сообщение. Идемпотентность по (consumer,event_id) предотвращает повторный бизнес-результат. Если consumer не смог обработать событие, reject без requeue переводит его в DLQ по настроенной топологии.

В Jaeger producer может начать работу после окончания HTTP-span: отложенный дочерний span допустим. Пауза между HTTP и publisher/consumer показывает ожидание outbox или очереди; она не включена в Duration активной работы consumer. Общая длительность trace и максимальная длительность отдельного span — разные показатели.

## Ответы на контрольные вопросы преподавателя

| Вопрос | Ответ по нашему коду |
| --- | --- |
| Чем observability отличается от мониторинга? | Мониторинг заранее проверяет известные показатели. Observability позволяет расследовать новый вопрос: почему конкретный заказ дошёл до кухни с задержкой. |
| Зачем correlation_id, что без него? | Он связывает записи разных процессов и HTTP-операций заказа. Без него пришлось бы ненадёжно сопоставлять время, пользователя и похожие сообщения. Без входного ID middleware генерирует UUID. |
| Почему stdout, а не файл? | Docker собирает stdout и управляет его хранением. Локальные файлы контейнера потребовали бы отдельных volumes, ротации и сбора для каждой реплики. |
| Чем correlation_id отличается от trace_id? | Первый — бизнес-связь заказа, второй — техническая связь spans. Создание и оплата могут иметь разные trace_id при одном correlation_id. Внутри оплаты HTTP/outbox/кухня должны иметь один trace_id. |
| Что такое RED-метрики? | Частота, ошибки, длительность запросов. У нас counter HTTP, status=5xx и histogram длительности с p95. |
| Что такое span и trace? | Span — шаг с длительностью и родителем, trace — дерево связанных шагов. Смотрите OrderService.pay_order → RabbitMQ.publish → kitchen.consume. |
| Что такое context propagation? | inject записывает контекст активного span в headers, extract восстанавливает его на другой стороне; так consumer продолжает trace вместо создания независимого корня. |
| Чем Sentry отличается от логов? | Логи описывают и нормальную работу, и ошибки; Sentry выделяет и группирует исключения с stacktrace и тегами. В Sentry мы отправляем 500 из одного места, чтобы не получить дубль от автоинтеграции. |
| Что такое кардинальность и почему опасна? | Каждый уникальный набор labels — отдельный временной ряд. Миллион order_id создал бы миллион рядов и большой расход памяти/диска. Уникальные ID оставлены в логах и trace. |
| Зачем request.state и call_next? | request.state хранит контекст конкретного запроса. В обычном HTTP middleware call_next вызывает следующий слой. У нас чистый ASGI middleware вызывает await self.app(scope,receive,send_with_id); send_with_id добавляет заголовок, включая ответ 500, без ограничений BaseHTTPMiddleware. |

## Частые уточнения на защите

- **Где смотреть ошибку?** JSON stdout — подробная история; Grafana — частота 5xx; Sentry — исключение и stacktrace; Jaeger — шаги и статус span. Один инструмент не заменяет остальные.
- **Почему 404 не отправился в Sentry?** Это обработанный HTTPException, не непредвиденный сбой. Для демонстрации специально есть защищённый GET /debug/error, включённый только при DEBUG.
- **Почему очередь нулевая?** Consumer быстро забрал и обработал сообщение. Для измеримой очереди остановите кухню, оплатите новый заказ, дождитесь scrape, потом запустите кухню.
- **Где берётся ID заказа?** PostgreSQL назначает реальный ID при INSERT. demo-42 — только произвольный correlation ID, это не требование иметь order_id=42.
- **Как найти самый долгий span?** Откройте trace оплаты, раскройте строки и сравните Duration. HTTP включает дочерние шаги, поэтому его полная длительность может быть больше собственного времени работы. SQL spans позволяют найти медленный запрос.
- **Что сохраняется при рестарте?** PostgreSQL, RabbitMQ, Prometheus и Grafana используют отдельные volumes. Jaeger в этой учебной конфигурации хранит traces в памяти: после пересоздания повторите сценарий.
- **Почему null у startup-лога?** При запуске ещё нет запроса/заказа. Для бизнес-событий оплаты и кухни correlation_id обязателен; отсутствие его у startup не означает потерю контекста.
- **Можно найти график только по correlation_id?** Нет: ID не label. Найдите время операции в логе и выберите этот период в Grafana. Для индивидуального времени используйте trace.
- **Зачем try/finally?** Для гарантированного сброса ContextVar после успеха и ошибки. Иначе следующая задача могла бы получить чужой контекст.
- **Почему Sentry без автоматической FastAPI-интеграции?** Мы явно перехватываем непредвиденное исключение в middleware, пока доступен контекст, и вызываем SDK один раз. Отключены default_integrations и Sentry tracing; трассировкой управляет OTel, а не второй независимый инструментарий.

В Sentry SDK 3 параметры send_default_pii/include_local_variables удалены. Наша функция sdk_options использует data_collection: отключает автоматический сбор user info, headers, cookies, query params, тел и локальных переменных. Технический user.id задаётся вручную. Этот же набор опций проверяется настоящим SDK в тесте.

## Первичные источники

- [Prometheus Instrumentator](https://github.com/trallnag/prometheus-fastapi-instrumentator).
- [RabbitMQ Prometheus](https://www.rabbitmq.com/docs/prometheus), [Redis exporter](https://github.com/oliver006/redis_exporter).
- [OpenTelemetry Python propagation](https://opentelemetry.io/docs/languages/python/propagation/).
- [Sentry Python](https://docs.sentry.io/platforms/python/), [настройки SDK 3](https://docs.sentry.io/platforms/python/migration/2.x-to-3.x/).
- [Jaeger 2.23: запуск](https://www.jaegertracing.io/docs/2.23/getting-started/), [API](https://www.jaegertracing.io/docs/2.23/architecture/apis/).

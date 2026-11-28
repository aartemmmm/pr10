# Практическая №10 — пункт задания → файл и строка → результат

Основание: «Практическая работа №10.docx». Рабочая папка `/Users/artemka/Documents/college/lab_rpm_10`, ветка codex/lab10-ready. Ссылки относительные для VS Code. Фактические результаты локальных прогонов и внешнего GitHub разделены; текущий статус CI — reports/ci.json.

| Пункт / баллы | Требование | Файл и строка | Что выполнено | Проверка / результат |
| --- | --- | --- | --- | --- |
| 4.1;6–7 | PostgreSQL Testcontainers и Alembic | [tests/integration/conftest.py:13](./tests/integration/conftest.py#L13) | Настоящая PostgreSQL15, динамический порт, миграция всей цепочки; контейнер удаляется после pytest. | 13 интеграций прошли |
| 4.1 | Изолировать данные после commit | [tests/integration/conftest.py:35](./tests/integration/conftest.py#L35) | TRUNCATE только в подтверждённой lab10_tests; отдельные данные на каждый тест. | Параметризованный тест изоляции |
| 4.1 | Подменить БД TestClient, сохранить API/Service/Repository | [tests/integration/conftest.py:61](./tests/integration/conftest.py#L61) | Реальный HTTP и SQL, выключены только непричастные фоновые сети/lifespan. | Своя временная БД, без памяти вместо PostgreSQL |
| 4.1 | Полные модели пользователя/блюда и JWT | [tests/integration/conftest.py:88](./tests/integration/conftest.py#L88) | Роль, пароль, доступное блюдо, настоящий access-токен. | Проверены401/403 и владелец |
| 4.1 | Создание действительно сохранено | [tests/integration/test_orders.py:15](./tests/integration/test_orders.py#L15) | Новая независимая SQL-сессия видит commit, quantity2 и processing; деньги не списаны. | HTTP200 по реальному контракту проекта |
| 4.1 | Ошибочные запросы не оставляют заказ | [tests/integration/test_orders.py:26](./tests/integration/test_orders.py#L26) | Нулевое/отрицательное количество, неизвестное/недоступное блюдо. | 400/404 и пустая таблица заказов |
| 4.1 | Оплата, повтор и атомарность | [tests/integration/test_orders.py:46](./tests/integration/test_orders.py#L46) | Деньги/paid/outbox фиксируются вместе; повтор безопасен; сбой outbox откатывает списание. | Проверено отдельной сессией |
| 4.1 | Тесты не зависят от порядка | [tests/integration/test_isolation.py:9](./tests/integration/test_isolation.py#L9) | Каждый сценарий начинает с0 записей, несмотря на commit предыдущего. | Два независимых случая |
| 4.2;6–7 | Locust: список, карточка, создание | [locustfile.py:14](./locustfile.py#L14) | Три настоящих маршрута с весами7/2/1, пауза1–3с, роли и проверка ответа. | 50/100/200, RPS/p95/ошибки |
| 4.2 | Реальные подготовленные студенты | [scripts/seed_load.py:12](./scripts/seed_load.py#L12) | До2000 уникальных тестовых студентов, токены только в игнорируемой .local. | Login rate limit не отключён |
| 4.2 | Ступени50→100→200 и артефакты | [scripts/run_load.py:14](./scripts/run_load.py#L14) | 120с на ступень,10 клиентов/с, CSV/HTML/JSON и временные метки. | Фактические данные в loadtest/results |
| 4.2 | Найти узкое место по метрикам | [app/core/metrics.py:41](./app/core/metrics.py#L41) | Длина очереди default, занятые соединения; CPU/RSS встроенного exporter. | Графики и вывод в README |
| 4.2 | Связать нагрузку с Grafana | [grafana/dashboards/sirius.json:151](./grafana/dashboards/sirius.json#L151) | Добавлены CPU, пул PostgreSQL и очередь Celery; старые5 панелей сохранены. | Grafana3010, период UTC прогона |
| 4.3;8 | CI на push/PR | [.github/workflows/tests.yml:2](./.github/workflows/tests.yml#L2) | Регрессии, интеграции Testcontainers и Pact, артефакты отчётов. | Внешние URL в reports/ci.json |
| 4.3;8 | Красный CI действительно блокирует merge | [.github/workflows/tests.yml:82](./.github/workflows/tests.yml#L82) | Общий job не проходит при failed/skipped обязательном дочернем; в GitHub надо сделать его required. | Статус реальной настройки в reports/ci.json |
| 5А;9–10 | Сгенерировать message Pact V4 | [tests/contracts/conftest.py:10](./tests/contracts/conftest.py#L10) | Consumer sirius-kitchen, provider sirius-orders; matchers и настоящий Pact JSON. | pacts/sirius-kitchen-sirius-orders.json |
| 5А | Consumer использует настоящий валидатор | [tests/contracts/test_kitchen_consumer.py:12](./tests/contracts/test_kitchen_consumer.py#L12) | Pact.verify передаёт тело в parse_order_paid, применяемый кухней. | Положительная проверка прошла |
| 5А | Provider проверяет реальный OrderPaid | [tests/contracts/test_order_paid_provider.py:11](./tests/contracts/test_order_paid_provider.py#L11) | Verifier.message_handler вызывает app.core.events.order_paid, а не копию ожидаемого словаря. | Provider verification прошла |
| 5А | Несовместимость обнаруживается | [tests/contracts/test_order_paid_provider.py:28](./tests/contracts/test_order_paid_provider.py#L28) | Без total, USD вместо RUB, строка вместо суммы: настоящий отказ verifier. | 3 отрицательных случая,9 контрактных тестов всего |
| 5А | Поля total/currency, совместимость со старым amount | [app/core/event_contracts.py:15](./app/core/event_contracts.py#L15) | Строгий новый формат, total==amount; legacy разрешён отдельно только при отсутствии обоих новых полей. | Старый outbox/Saga не сломаны |
| 5Б;9–10 | Настроить mutmut | [pyproject.toml:12](./pyproject.toml#L12) | mutmut3.8.1, исходники двух сервисов, все существующие регрессии без интеграций/Pact. | 74 сгенерированных мутанта |
| 5Б | Отчёты до/после с тем же кодом | [scripts/run_mutations.py:12](./scripts/run_mutations.py#L12) | Хеши исходников/тестов, статусы каждого мутанта, один процесс для изоляции Redis. | 41→45 killed,32→28 survived,1 no_tests |
| 5Б | Усилить тесты найденных пробелов | [tests/unit/test_user_invariants.py:7](./tests/unit/test_user_invariants.py#L7) | Контакты/boolean при регистрации, граница50000 и сохранённый баланс. | 4 настоящих выживших мутанта теперь обнаруживаются |
| 10 | Оба бонуса | [reports/mutation-comparison.json:2](./reports/mutation-comparison.json#L2) | Pact и mutmut выполнены вместе; внешняя часть уровня8 отслеживается отдельно. | Не считать файл workflow доказательством GitHub |
| Прил.А | Покрытие | [pyproject.toml:8](./pyproject.toml#L8) | pytest-cov, отчёт coverage; число не подменяет качество assert. | Команда в GUIDE |
| 8;сдача | README, теория, пошаговый показ | [LAB10-THEORY.md:1](./LAB10-THEORY.md#L1) | Свои документы №10, таблицы файлов/строк и ответы на все вопросы. | Открыть GUIDE/IMPLEMENTATION/README |

## Важные уточнения

- create в нашем проекте возвращает200/processing и не списывает деньги; пользователь определяется по JWT. Вымышленное order.total из образца DOCX не добавлялось.
- Pact проверяет новый total/currency и сохраняет amount для старой Saga. Проверка legacy не заменяет проверку строгого нового контракта.
- Mutmut ограничен двумя указанными файлами, а не всем приложением. Декорированные методы OrderService инструмент мутирует не полностью: фактический набор74 зафиксирован отчётом. Оставшиеся28 survivors включают изменения текстов ошибок;1 мутант не покрыт тестом. Это не100% mutation score.
- Локальные зелёные проверки не доказывают GitHub Actions и branch protection. Для полной оценки8–10 открыть фактические URL из reports/ci.json и показать required check/отрицательный PR.

GitHub: реальные green/red/fix runs подтверждены, но все имеют event=workflow_dispatch. Автоматические push/PR и снятие блокировки после исправления остаются неподтверждёнными; актуальные детали — reports/ci.json.

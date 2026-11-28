# Практическая №10 — что делать и показывать по шагам

Рабочая папка `/Users/artemka/Documents/college/lab_rpm_10`. Окно №9 можно держать открытым одновременно: порты и тома отдельные. Сначала включи OrbStack. Все команды ниже выполняй в терминале **№10**.

## 1. Запуск и адреса

```bash
cd /Users/artemka/Documents/college/lab_rpm_10
docker compose up -d --build
docker compose ps -a
```

Дождись healthy у API/БД/Redis/RabbitMQ; migrate/search-index с Exited(0) — успешная подготовка. При первом запуске скачиваются образы. Витрина собирается отдельно внутри frontend, это может занять несколько минут.

| Что открыть | Адрес |
| --- | --- |
| Swagger №10 | http://localhost:8010/docs |
| Вторая реплика №10 | http://localhost:8020/docs |
| Grafana | http://localhost:3010/d/sirius-lab10 |
| Prometheus targets | http://localhost:9010/targets |
| RabbitMQ | http://localhost:15680 |
| Flower | http://localhost:5560 |
| Jaeger | http://localhost:16690 |
| Унаследованная витрина | http://localhost:3110/menu |
| Locust после запуска profile load | http://localhost:8090 |

Grafana: admin и пароль GRAFANA_ADMIN_PASSWORD из локального .env. В тестах/нагрузке пароли и JWT не выводятся в отчёты. Нагрузка использует собственных lab10-load-* студентов; роли/пароли обычных демо-аккаунтов сохранены.

## 2. Основной показ по баллам

| № | Требование | Точное действие | Что должно быть видно / что сказать |
| --- | --- | --- | --- |
|1 | Базовое API | Swagger: GET /menu/items, GET /menu/items/реальный_ID | Реальные список и карточка. Эти же маршруты нагружает Locust |
|2 | Testcontainers /6–7 | Команда интеграций ниже | Временная PostgreSQL15 появляется, Alembic накатывает схему,13 проверок проходят |
|3 | Сохранение заказа | Открыть tests/integration/test_orders.py, test_create_order_saves_to_db | Запрос с JWT создаёт processing; **новая SQL-сессия** видит владельца, блюдо и quantity2 |
|4 | Изоляция | Открыть conftest.py/sessions и test_isolation.py | Commit не очищается простым rollback; TRUNCATE применяется только к lab10_tests, не к общему db |
|5 | Нагрузка /6–7 | Подготовить пользователей и запустить UI Locust командами ниже |50 клиентов, spawn10; затем100/200. RPS, p95, ошибки по трём маршрутам |
|6 | Причина ограничения | Grafana на период прогона: очередь Celery, CPU, пул БД | Связать реальный результат Locust с ресурсом. kitchen_queue и Celery default — разные очереди |
|7 | Отчёт нагрузки | README и loadtest/results/summary.json | Числа получены замером; users/spawn/duration заданы настройками. Не называть200 максимальной ёмкостью API |
|8 | CI /8 | GitHub Actions указанного репозитория; reports/ci.json | Настоящие green/red runs и PR с required check. Локальный YAML не заменяет GitHub |
|9 | Pact /9 | Команда контрактов; открыть pacts/*.json | Кухня описала total/currency/order_id, provider verifier вызывает настоящий order_paid |
|10 | Отрицательный Pact | Показать test_verifier_detects_incompatible_producer | Verifier отказывает без total/при USD/при строке суммы. Pytest ожидает отказ и остаётся зелёным |
|11 | mutmut /9 | Открыть reports/mutation-before.json, after.json, comparison.json |74 мутанта;41→45 killed,32→28 survived,1 no_tests; хеши сервисов одинаковые |
|12 | Усиление тестов | tests/unit/test_user_invariants.py | Показать границу50000, сохранённый баланс, телефон и False вместо None |
|13 | Полные10 | Показать пункты8–12 вместе | Нужны оба бонуса — Pact и mutmut, плюс реально подтверждённая часть CI |
|14 | Документы | README, IMPLEMENTATION, THEORY | Каждый пункт задания связан с файлом/строкой; есть ответы на контрольные вопросы |

## 3. Интеграционные тесты

```bash
docker compose --profile test build tests
docker compose --profile test run --rm tests pytest tests/integration -v
```

Тестовый профиль сам поднимает test-redis. PostgreSQL создаёт именно Testcontainers через Docker socket, а не основной Compose-сервис db.13 проверок занимали примерно21с при первом локальном прогоне с готовыми образами; скачивание образов/сеть может увеличить время. При выключенном OrbStack тест честно упадёт, а не заменит PostgreSQL памятью.

Полная suite и покрытие:

```bash
docker compose --profile test run --rm tests pytest tests -v --cov=app --cov-report=html:reports/coverage --junitxml=reports/all-tests.xml
```

Последний полный локальный прогон:92 passed,0 failures/errors; покрытие строк73,09%.

Покрытие говорит о выполненных строках, а не гарантирует правильность всех assert. Не подключать эти тесты к рабочей DATABASE_URL вручную.

## 4. Нагрузка: что именно вводить

Подготовь JWT и тестовых студентов:

```bash
docker compose exec -T api python -m scripts.seed_load --users 200
docker compose --profile load up -d locust
```

Открой http://localhost:8090. Host для контейнерного Locust — **http://api:8000**. Введи Number of users=50, Spawn rate=10. После набора всех клиентов наблюдай устойчивый режим минимум60с, затем повтори100 и200. Веса выбора задач7/2/1 и пауза1–3с заданы в locustfile.py.

Автоматические сопоставимые ступени с CSV/HTML/JSON и Prometheus:

```bash
python3 scripts/run_load.py
```

По умолчанию50/100/200,10 клиентов/с и120с на каждую ступень. Вся серия занимает примерно6мин плюс запуск контейнеров.200 клиентов набираются примерно20с; статистика сбрасывается после разгона. Для иной нагрузки меняй параметры, например:

```bash
python3 scripts/run_load.py --users 50 100 200 --duration 120s --spawn-rate 10
```

Проверь срок токенов перед ручным длительным запуском: seed обновляет их, login rate limit отключать не нужно. После показа UI остановить только генератор: `docker compose --profile load stop locust`.

В Grafana выбирай время прогона. JSON хранит UTC; браузер может отображать московское время UTC+3. Prometheus scrape5с: изменения графика не обязаны быть видны мгновенно. Очередь default растёт из-за фоновых PDF/email; HTTP ответ не ждёт их завершения. Фактические числа и ограничения записаны в README.

Если после нагрузки очередь PDF/email долго разгружается, можно убрать только её синтетические задачи:

```bash
docker compose exec -T api python scripts/clean_load_queue.py --apply
```

Скрипт сначала сохраняет резервную копию в приватную .local/load-queue-backup.json, затем удаляет только задачи app.tasks.orders.* заказов lab10-load-* студентов. Остальные очереди и обычные заказы сохраняются. В выполненной очистке удалено3287 сообщений,12 остальных оставлены; отчёт — reports/load-queue-cleanup.json.

## 5. Pact

```bash
docker compose --profile test run --rm tests pytest tests/contracts -v
```

Открыть pacts/sirius-kitchen-sirius-orders.json. Это JSON, сгенерированный Pact V4 после consumer-проверки. Затем открыть test_order_paid_provider.py: функция producer вызывает настоящий order_paid. Не путать успешный отрицательный pytest с отсутствием проверки: он специально ожидает RuntimeError настоящего verifier.

Отрицательные случаи безопасны для готового приложения: меняется только тестовый payload. Рабочий publisher после показа остаётся исправным.

## 6. mutmut

Сохранённые отчёты можно показать без повторного ожидания. Для нового прогона:

```bash
docker compose --profile test run --rm tests python scripts/run_mutations.py --label latest
```

Wrapper использует один процесс, чтобы параллельные тесты rate limit не мешали друг другу в test-redis. Прогон двух сервисов занимал около минуты после подготовки, но время зависит от машины/кеша. Команда не доказывает, что промутирован весь app: область указана в pyproject.toml,74 сгенерированных варианта зафиксированы в отчёте.

Просмотр конкретного изменения:

```bash
docker compose --profile test run --rm tests mutmut show 'app.modules.users.service.xǁUserServiceǁtop_up__mutmut_17'
```

Этот мутант меняет `>` на `>=` и запрещает разрешённое пополнение ровно50000. Он выжил до нового теста и обнаруживается после него. Другие примеры: потеря телефона и сохранение None вместо рассчитанного баланса. Не применять mutants в готовый рабочий код для обычной сдачи.

## 7. CI и вопросы

Открыть https://github.com/aartemmmm/pr10/actions. Фактические SHA/URL и статус required check сохраняются в reports/ci.json. Для8баллов покажи не только красный run, но и обязательность check на целевой ветке. Не сливать намеренно сломанный PR.

| Вопрос | Ответ |
| --- | --- |
| Сколько пользователей тестируется? | В Locust ступени50/100/200; параметр --users либо UI. Это реальные виртуальные клиенты с JWT отдельных тестовых студентов |
| Где менять число тестов? | Это не users: проверки определяются функциями tests/. Добавление клиентов не создаёт новые тестовые функции |
| Зачем новые тесты после mutmut? | Они закрывают реальные пропуски утверждений, а не увеличивают счётчик ради отчёта |
| Где увидеть временную PostgreSQL? | В выводе Testcontainers и Docker во время прогона; после выхода контейнер удаляется |
| Зачем запускать create без pay в нагрузке? | Именно такие3 маршрута заданы в работе. Оплата/курьеры здесь не обязательны; фоновые задачи создания всё равно выполняются |
| Что означает0 ошибок при200? | При данных условиях API справился; это не доказательство бесконечной ёмкости или отсутствия отставания фоновых задач |
| Есть ли промокоды в задании10? | Нет, тест1000 применений из учебной практики — отдельный сценарий |

Точные файлы/строки: [LAB10-IMPLEMENTATION.md](./LAB10-IMPLEMENTATION.md). Теория: [LAB10-THEORY.md](./LAB10-THEORY.md).

## Подтверждённые запуски GitHub Actions

| Проверка | Фактический результат | Ссылка |
| --- | --- | --- |
| Исправная версия | Все4 jobs успешно | [Зелёный CI](https://github.com/aartemmmm/pr10/actions/runs/46131448092) |
| Намеренная ошибка assert50006 вместо50005 | regressions и required завершились failure; PR имел blocked, но причинность блокировки не подтверждена | [Красный CI](https://github.com/aartemmmm/pr10/actions/runs/46131514858) |
| Исправление того же теста | Все4 jobs снова успешно | [Повторный зелёный CI](https://github.com/aartemmmm/pr10/actions/runs/46131709056) |
| Отрицательный опыт | Ошибка исправлена в отдельной ветке, в main не попадала | [Демонстрационный PR №1](https://github.com/aartemmmm/pr10/pull/1) |
| Итоговые материалы | Подготовлены в codex/lab10-ready | [PR №2](https://github.com/aartemmmm/pr10/pull/2) |

Защита main требует check required от GitHub Actions (app15368), действует и для администратора. Все перечисленные прогоны запущены через workflow_dispatch. Автозапуск на push/PR настроен в YAML, но при проверке не сработал: после исправления PR всё ещё blocked. Поэтому полный пункт8 пока не подтверждён; для оценки10 нужно дополнительно проверить автоматический запуск и разрешённое слияние исправного PR. Ручные успешные прогоны не подменяют эту проверку.

Уточнение проверки защиты: GitHub вернул405 Required status check "required" is expected даже после зелёного ручного CI. Значит красный run доказал обнаружение ошибки тестом, но не доказал блокировку именно из-за этой ошибки: ручные runs вообще не учитываются для PR. [Официальное правило GitHub](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks). Требуется обычный автоматический push/PR run; защита main сохранена.

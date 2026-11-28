# Практическая №10. Тестирование, нагрузка и CI «Сириус.Еды»

Основание: «Практическая работа №10.docx». Реализация в отдельной папке `/Users/artemka/Documents/college/lab_rpm_10`, ветка `codex/lab10-ready`, основа — существующая №9. Дата локальных проверок:28.11.2026. Репозиторий для CI: https://github.com/aartemmmm/pr10.

## Запуск через OrbStack

```bash
cd /Users/artemka/Documents/college/lab_rpm_10
docker compose up -d --build
docker compose ps -a
```

Локальный .env подготовлен с отдельными секретами и исключён из Git. При новом клонировании скопировать .env.example в .env и задать собственные SECRET_KEY/пароли. Не публиковать токены из .local. У проекта sirius-lab10 свои volumes и порты: №9 можно держать открытой/запущенной одновременно.

| Сервис | Адрес |
| --- | --- |
| API и Swagger | http://localhost:8010/docs |
| Вторая реплика | http://localhost:8020/docs |
| Grafana | http://localhost:3010/d/sirius-lab10 |
| Prometheus | http://localhost:9010/targets |
| Locust после profile load | http://localhost:8090 |
| RabbitMQ / Flower / Jaeger |15680 /5560 /16690 |
| Витрина | http://localhost:3110/menu |

## Выполнение по критериям

| Баллы / пункт | Что реализовано | Доказательство |
| --- | --- | --- |
|6–7: интеграции | Настоящая PostgreSQL15 в Testcontainers, Alembic, реальные commit и независимое чтение; очистка между тестами |13 проверок, reports/integration.xml |
|6–7: нагрузка | Locust:3 маршрута, веса7/2/1,50/100/200 клиентов, CSV/HTML/метрики ресурсов | loadtest/results/summary.json и файлы ступеней |
|8: CI | Workflow regressions/integration/contracts и итоговый required; блокировка merge требует настройки GitHub | Актуальная внешняя проверка: reports/ci.json |
|9: Pact | Message V4, consumer вызывает настоящий валидатор кухни, verifier вызывает реальный producer, несовместимость обнаруживается |9 проверок, reports/contracts.xml и pacts/ |
|9: mutmut | Реальный baseline и повтор после усиления suite при одинаковых хешах сервисов |74 мутанта; survivors32→28, killed41→45, no_tests1 |
|10 | Выполнены оба бонуса, не один на выбор; полная оценка зависит также от подтверждённой внешней части8 | Сверять reports/ci.json, не принимать один YAML за доказательство |

[Пошаговая сдача](./LAB10-GUIDE.md) · [Каждый пункт → файл и строка](./LAB10-IMPLEMENTATION.md) · [Теория](./LAB10-THEORY.md).

## Что добавилось в файлах

| Файл | Что реализовано |
| --- | --- |
| tests/integration/conftest.py | PostgreSQL Testcontainers, миграции, проверенный DSN, очистка, фикстуры и настоящая авторизация |
| tests/integration/test_orders.py | HTTP→Service→Repository→PostgreSQL, валидация, владелец, атомарность оплаты/outbox |
| tests/integration/test_isolation.py | Независимость после commit и повторного запуска |
| tests/conftest.py, tests/test_security.py | Тестовые настройки до импортов, устранена утечка REPOSITORY=memory между suites |
| tests/unit/test_user_invariants.py | Два новых содержательных теста для4 найденных выживших мутантов |
| locustfile.py | Настоящие GET списка/карточки и POST create, веса/паузы/проверка ответа |
| scripts/seed_load.py | Свои тестовые студенты и JWT, приватный игнорируемый файл |
| scripts/clean_load_queue.py | Удаление только синтетических PDF/email задач нагрузочных студентов с предварительной резервной копией |
| scripts/run_load.py | Ступени нагрузки, CSV/HTML/JSON, capture Prometheus по времени |
| app/core/metrics.py, grafana/dashboards/sirius.json | CPU, пул PostgreSQL и очередь Celery для объяснения ограничений |
| app/core/events.py, app/core/event_contracts.py | Аддитивные total/currency, строгий новый контракт и отдельная совместимость со старым amount |
| app/workers/consumer.py | Тот же валидатор нового/legacy OrderPaid в реальном транспортном обработчике |
| tests/contracts/conftest.py, test_kitchen_consumer.py | Consumer-driven Pact V4, JSON генерируется библиотекой |
| tests/contracts/test_order_paid_provider.py | Настоящий provider verifier и3 несовместимых payload |
| scripts/run_mutations.py, pyproject.toml | Ограниченная честно указанная область mutmut, хеши/статусы, pytest/coverage |
| .github/workflows/tests.yml | Unit/regression, Testcontainers integration, Pact, артефакты, стабильный required |
| Dockerfile.test, requirements-dev.txt | Закреплённые совместимые тестовые зависимости Python3.12 |
| docker-compose.yml, .env.example | Изолированные порты/volumes №10, профили test/load, test-redis и Docker socket для Testcontainers |
| reports/, loadtest/results/, pacts/ | Фактические результаты, а не заранее заполненные числа |
| README.md, LAB10-GUIDE.md, LAB10-IMPLEMENTATION.md, LAB10-THEORY.md, task.md | Отчёт, сдача, построчная карта и ответы |

Локальный план агента LAB10-AGENT-PLAN.md сохранён в папке проекта; временный рабочий план не включается в коммиты.

## Проверки, которые можно повторить

```bash
docker compose --profile test build tests
docker compose --profile test run --rm tests pytest tests/integration -v
docker compose --profile test run --rm tests pytest tests/contracts -v
docker compose --profile test run --rm tests pytest tests -v --cov=app --cov-report=html:reports/coverage --junitxml=reports/all-tests.xml
python3 scripts/run_load.py
docker compose --profile test run --rm tests python scripts/run_mutations.py --label latest
```

Сервис tests не наследует рабочую DATABASE_URL. PostgreSQL15 создаётся/удаляется самим Testcontainers. Параметр session.rollback после repo.commit не очищает данные, поэтому используются проверенная временная БД и TRUNCATE между тестами. JWT/роли остаются настоящими; изолированы только непричастные к тесту фоновые сети.

Полный локальный прогон: **92 passed**, 0 failures/errors; покрытие строк **73,09%** (reports/coverage.xml). Через Swagger проверен GET /menu/items: HTTP200, список из6 блюд. Интерфейс Locust доступен на8090.

## Фактическая нагрузка

Настройки:10 клиентов/с,120с на ступень, пауза1–3с. Статистика сбрасывается после разгона; рабочее окно не менее100с. Измерения на локальном OrbStack, данные не являются универсальным пределом сервера. RPS/p50/p95/errors ниже — замеры, users/spawn/duration — настройки. p50/p95 в миллисекундах.

| Клиенты | Запросы | RPS | p50, мс | p95, мс | Ошибки |
| --- | --- | --- | --- | --- | --- |
| 50 | 2879 | 24.97 | 3 | 16 | 0 |
| 100 | 5506 | 49.93 | 2 | 16 | 0 |
| 200 | 9995 | 99.72 | 2 | 14 | 0 |

CSV/HTML ступеней и исходные временные ряды Prometheus лежат в loadtest/results. Показатели очереди/пула сохраняются по экземплярам; нельзя суммировать одинаковую общую очередь двух реплик как две разные очереди.

Основное выявленное ограничение — отставание Celery worker: создание заказа быстро ставит PDF/email в Redis, но worker имеет2 процесса, PDF имитирует2с работы, email1с и ретраи. Генерация задач превышает скорость обработки, очередь default растёт: измеренный максимум3488 сообщений. При200 клиентах HTTP p95 оставался14мс и ошибок не было; предел HTTPAPI этим прогоном не найден. Это не kitchen_queue: нагрузочный сценарий create не выполняет pay. HTTP p95 и ресурсные значения нужно читать вместе с отчётом конкретных ступеней; не объявлять200 максимальной ёмкостью API.

## Мутационное тестирование

До:41 killed,32 survived,1 no_tests. После двух новых unit-проверок:45/28/1. Количество74 и хеши двух исходных сервисов одинаковы. В JSON сохранены хеши набора тестов и статус каждого мутанта. Исправлено качество проверок, бизнес-код ради этого не менялся.

| Реальная выжившая мутация | Добавленное доказательство |
| --- | --- |
| amount > MAX → amount >= MAX | Ровно50000 разрешено |
| Сохранить None вместо нового баланса, но вернуть правильное число | Проверить и return, и сохранённый balance |
| phone=phone → phone=None | Регистрация сохраняет переданный телефон |
| is_blocked=False → None | Новый пользователь имеет именно boolean False |

Область: app/modules/orders/service.py и app/modules/users/service.py, не весь app. Декораторы ограничивают набор генерируемых изменений методов OrderService.28 survivors и1 no_tests остаются видимыми:100% mutation score не заявляется. Многие остаточные изменения затрагивают тексты ошибок; это не основание скрыть их из статистики.

## CI и сдача

Источник: .github/workflows/tests.yml. Репозиторий: https://github.com/aartemmmm/pr10. Статус внешних запусков/required checks и ссылки: reports/ci.json. До появления реальных green/red URLs локальная suite не заменяет CI. Намеренно сломанный тест демонстрируется в отдельной ветке, готовое приложение после опыта должно остаться зелёным.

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

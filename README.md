# Практическая работа № 8. SSR-витрина «Сириус.Еды» на Next.js

Использован вариант А с шаблоном преподавателя. Витрина содержит список `/menu` и карточку `/menu/[id]`. Next.js получает блюда через REST API FastAPI и отдаёт готовый HTML. Для списка настроен ISR с периодом 60 секунд. У карточки есть метатеги, а страница `/menu-csr` показывает ту же сетку после запроса из браузера.

```mermaid
flowchart LR
    B["Браузер"] -->|"/menu и /menu/ID"| N["Next.js"]
    N -->|"Название и цена в HTML"| B
    N -->|"Серверный запрос меню или блюда"| A["FastAPI"]
    B -->|"REST-запрос из браузера на /menu-csr"| A
    A --> D[("PostgreSQL")]
    A --> R[("Redis: кеш данных меню")]
```

## Что изменилось после работы № 7

| Название файла | Описание |
| --- | --- |
| [frontend/src/app/menu/(list)/page.tsx](frontend/src/app/menu/%28list%29/page.tsx) | Серверный список блюд. Next.js обновляет кешированный HTML по правилам ISR. |
| [frontend/src/app/menu/(list)/loading.tsx](frontend/src/app/menu/%28list%29/loading.tsx) | Скелеты карточек при ожидании серверного списка. |
| [frontend/src/app/menu/[id]/page.tsx](frontend/src/app/menu/%5Bid%5D/page.tsx) | Серверная карточка, разбор ID, обработка 404 и генерация SEO-метатегов блюда. |
| [frontend/src/app/menu/[id]/not-found.tsx](frontend/src/app/menu/%5Bid%5D/not-found.tsx) | Русская страница для отсутствующего блюда. |
| [frontend/src/app/menu/error.tsx](frontend/src/app/menu/error.tsx) | Сообщение при сбое API и кнопка повторного запроса. |
| [frontend/src/app/menu-csr/page.tsx](frontend/src/app/menu-csr/page.tsx) | Клиентская версия с `useEffect` и `fetch` без кеша для сравнения. |
| [frontend/src/components/MenuGrid.tsx](frontend/src/components/MenuGrid.tsx) | Общая сетка для двух реализаций с готовыми карточками из архива. |
| [frontend/src/lib/api.ts](frontend/src/lib/api.ts) | REST-клиент шаблона. Серверные запросы получили срок обновления 60 секунд. |
| [frontend/next.config.ts](frontend/next.config.ts) | Настройки Next.js и Tailwind CSS из шаблона. |
| [frontend/check.sh](frontend/check.sh) | Проверка REST, наличия карточек в исходном HTML и кодов 404. |
| [app/modules/menu/router.py](app/modules/menu/router.py) | Публичная ручка `GET /menu/items/{item_id}` со статусом 404, если блюда нет. |
| [app/modules/menu/service.py](app/modules/menu/service.py) | Чтение блюда из существующего репозитория и преобразование в ответ. |
| [app/main.py](app/main.py) | CORS для локальной CSR-страницы в режиме разработки API. |
| [scripts/seed_demo.py](scripts/seed_demo.py) | Шесть блюд для демонстрации и изменения цены. |
| [docker-compose.yml](docker-compose.yml) | Отдельный проект и тома OrbStack для работы № 8. |

## Сравнение SSR и CSR

Три замера на локальном стенде через Chrome 157.0.8103.79 в режиме сборки `npm run build` и запуска `npm start`. Браузерный кеш отключён через Chrome DevTools Protocol (`Network.setCacheDisabled`), сеть без искусственного замедления. FCP — время первого видимого контента. Появление карточки в DOM измерено отдельно от FCP, который может зафиксировать шапку или заголовок страницы.

| Метрика | SSR с ISR, `/menu` | CSR, `/menu-csr` |
| --- | --- | --- |
| Блюда в исходном HTML | Есть | Нет |
| Запрос меню из браузера | Нет | Есть |
| FCP за 3 прогона, мс | 484, 52, 64 | 44, 48, 40 |
| Медиана FCP, мс | 64 | 44 |
| Первая карточка в DOM за 3 прогона, мс | 14,4 / 7,1 / 5,8 | 63,9 / 61,9 / 59,9 |
| Медиана появления карточки в DOM, мс | 7,1 | 61,9 |

CSR быстрее показал первый видимый элемент по медиане FCP. При этом карточки на серверной странице попадали в DOM раньше, а первый замер FCP у неё оказался заметно выше двух следующих. В исходном HTML поисковый робот сразу получает блюда и цены серверной витрины. Для публичного меню подходит серверный HTML с периодическим обновлением, а CSR подходит для экранов, где данные нужны после действий пользователя.

Проверены сборка Next.js, 7 проверок из `check.sh` и 52 теста бэкенда. В Chrome также проверены показ загрузки, экран ошибки при остановке API, восстановление кнопкой «Попробовать снова» и метатеги блюда. При проверке ISR цена в API изменилась со 100 до 113 ₽ сразу после PATCH. HTML ещё показывал 100 ₽. В контрольном прогоне новый HTML появился через 56,4 секунды после правки, когда истекли 60 секунд с момента предыдущей генерации. После проверки тестовая цена восстановлена.

[Запуск и защита](LAB8-GUIDE.md) · [Подробный план для агента](LAB8-PLAN.md) · [Критерии задания](task.md)

## Одновременный запуск работ

Окно № 8 открывает папку `/Users/artemka/Documents/college/lab_rpm_8`. Выполни `docker compose up -d --build`: API будет на http://localhost:8008/docs, витрина — http://localhost:3008/menu, Flower — http://localhost:5558, RabbitMQ — http://localhost:15678. Этот стенд имеет отдельные тома и работает одновременно с № 7 и учебной практикой.

| Файл | Настройка запуска |
| --- | --- |
| `docker-compose.yml` | Отдельные порты, сервис подготовки демо-данных и контейнер витрины; worker использует 2 процесса. |
| `frontend/Dockerfile`, `frontend/.dockerignore` | Установка зависимостей и production-сборка Next.js после старта API; локальные env-файлы не копируются в образ. |
| `.env.example`, `frontend/.env.example` | Адреса API и витрины для этой работы. |
| `.vscode/settings.json` | Название окна и интерпретатор Python. |

Проверка витрины из каталога `frontend`: `FRONT_URL=http://localhost:3008 API_URL=http://localhost:8008 bash check.sh`.

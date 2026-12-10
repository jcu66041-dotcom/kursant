# DutyNotify (KURSANT BOT)

Модульная Telegram-платформа для курсантов и сотрудников ГМУ им. адм. Ф. Ф. Ушакова
(Новороссийск): наряды, расписание, столовая, бюро находок, мероприятия — и новые
сервисы в будущем.

Система построена как **модульный монолит**: ядро (`app/core`) предоставляет
пользователей, группы, роли и права, систему модулей, шину событий и единую
систему уведомлений, а функциональные модули (`app/modules/*`) подключаются через
один интерфейс `BaseModule` без переписывания ядра.

---

## 1. Архитектура

```
app/
├── core/          # ядро: config, database, permissions, authorization, modules,
│                  #       events (EventBus + Outbox), notifications, audit,
│                  #       bootstrap, celery_app/tasks, container
├── bot/           # aiogram: dispatcher, middlewares (session/user/errors), меню
├── users/         # пользователи, роли, приглашения, CSV-импорт
├── groups/        # учебные группы и состав
├── admin/         # админ-панель
├── modules/       # функциональные модули
│   ├── duties/  schedule/  schedule_changes/
│   ├── canteen/  lost_found/  events/
│   └── study_materials/       # демонстрационный модуль (пример расширения)
├── shared/        # общие хелперы
└── db/            # миксины, перечисления, агрегация моделей
```

### Ключевые механизмы

- **Установка ≠ включение.** Код модуля обнаруживается при старте
  (`ModuleRegistry.discover`), а его доступность хранится в таблице `modules` и
  управляется админом. Отключение не удаляет данные.
- **События** — `EventBus` + Transactional Outbox (`outbox_events`): событие
  пишется в той же транзакции, что и изменение данных, доставляется воркером с
  ретраями и дедупликацией `(event_id, consumer)`.
- **Уведомления** — единый `NotificationService`: личные, групповые рассылки
  (`notification_batches`), срочные/отложенные, rate-limit, ретраи, обработка
  `TelegramRetryAfter`, журнал доставки, повторная отправка неудачных.
- **Права** — серверная проверка через роли → права; `SUPERADMIN` обходит всё;
  `ADMIN` получает все права, `MODERATOR` — права `.manage`/`.view`.

### Функциональные модули

| Модуль | Возможности |
|---|---|
| 📋 `duties` | наряды: FSM-создание, редактирование, отмена, назначение по группам, подтверждение ознакомления, напоминания 24ч/1ч |
| 📚 `schedule` | расписание занятий, публикация, конфликт-проверка |
| 🔔 `schedule_changes` | изменения расписания, срочные оповещения |
| 🍽 `canteen` | меню на день (завтрак/обед/ужин), публикация на несколько дней, срочные объявления |
| 🔎 `lost_found` | находки/потери, модерация, безопасный контакт, автоархивация |
| 🎯 `events` | мероприятия, регистрация с лимитом и листом ожидания, напоминания |
| 📚 `study_materials` | **демонстрационный** модуль — доказывает расширяемость |

---

## 2. Технологический стек

Python 3.12+ · aiogram 3 · PostgreSQL 16 · SQLAlchemy 2 (async) · Alembic ·
Redis 7 · Celery + Celery Beat · Pydantic v2 / pydantic-settings · Docker Compose ·
pytest (+ pytest-asyncio, aiosqlite).

---

## 3. Требования к серверу

- ОС: Linux (рекомендуется) или Windows для разработки.
- Docker + Docker Compose v2.
- 1 ГБ RAM (минимум), 2 ГБ рекомендовано (PostgreSQL + 3 процесса Celery/бот).
- Диск: 5 ГБ (PostgreSQL данные + образы Docker). Файлы/фото хранятся как
  Telegram `file_id` (не в БД), поэтому рост диска от загрузок минимален.

---

## 4. Установка зависимостей

Локально (без Docker):

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows  (source .venv/bin/activate — Linux)
pip install -r requirements.txt
```

---

## 5. Настройка Telegram Bot Token

1. Создайте бота через [@BotFather](https://t.me/BotFather) → `/newbot`.
2. Скопируйте токен.
3. Скопируйте `.env.example` в `.env` и заполните:

```ini
BOT_TOKEN=123456789:AA...          # токен бота
SUPERADMIN_IDS=111222333           # ваш Telegram ID (станет супер-админом)
APP_TIMEZONE=Europe/Moscow
```

Никогда не коммитьте `.env` — он в `.gitignore`.

---

## 6. Настройка PostgreSQL

Переменные в `.env`:

```ini
POSTGRES_DB=dutynotify
POSTGRES_USER=dutynotify
POSTGRES_PASSWORD=<сильный пароль>
POSTGRES_PORT=5432
DATABASE_URL=postgresql+asyncpg://dutynotify:<пароль>@localhost:5432/dutynotify
DATABASE_URL_SYNC=postgresql+psycopg://dutynotify:<пароль>@localhost:5432/dutynotify
```

`DATABASE_URL` (asyncpg) используется приложением, `DATABASE_URL_SYNC` (psycopg) —
Alembic-миграциями. В Docker Compose эти URL подставляются автоматически.

---

## 7. Настройка Redis

```ini
REDIS_URL=redis://localhost:6379/0             # кэш
CELERY_BROKER_URL=redis://localhost:6379/1     # очередь задач
CELERY_RESULT_BACKEND=redis://localhost:6379/2 # результаты
```

Redis используется как брокер Celery и для дедупликации событий в многопроцессном
режиме.

---

## 8. Запуск через Docker Compose

```bash
cp .env.example .env    # заполните токены/пароли
docker compose up -d --build
```

Поднимаются сервисы:

| Сервис | Назначение |
|---|---|
| `postgres` | база данных (volume + healthcheck) |
| `redis` | брокер/кэш (AOF-персистентность) |
| `bot` | Telegram-бот (применяет миграции перед стартом) |
| `worker` | Celery-воркер (доставка уведомлений, outbox) |
| `beat` | Celery Beat (напоминания, автоархивация) |
| `migrate` | одноразовый запуск миграций (`docker compose run --rm migrate`) |

Остановка: `docker compose down`. Перезапуск после сбоя — автоматический
(`restart: unless-stopped` + healthcheck).

---

## 9. Выполнение миграций

```bash
# Автоматически при старте bot, либо вручную:
docker compose run --rm migrate          # применить
alembic upgrade head                     # локально
alembic revision --autogenerate -m "..." # создать новую
alembic downgrade -1                     # откат на одну
```

---

## 10. Создание первого администратора

1. Укажите свой Telegram ID в `SUPERADMIN_IDS`.
2. Напишите боту `/start` — вы получите роль `SUPERADMIN`.
3. Админ-панель: `/admin` (модули, приглашения, группы, пользователи, импорт).

---

## 11. Добавление пользователей и групп

- **Приглашение**: `/invite [роль]` → выдаёт одноразовый код/ссылку. Пользователь
  вводит `/start invite_<код>`.
- **Группы**: `/addgroup <имя>`; `/addmember <group_id> <tg_id>`.
- **CSV-импорт**: отправьте боту CSV-файл (колонки: `telegram_id`, `first_name`,
  `last_name`, `username`, `group`, `role`).
- Пользователь **обязан** запустить бота `/start` — иначе Telegram не даст писать
  ему личные сообщения.

---

## 12. Управление модулями

`/admin → 🧩 Модули` — включение/отключение модулей. Отключённый модуль исчезает
из меню и прав, но его данные сохраняются.

---

## 13. Резервное копирование

PostgreSQL (внутри контейнера):

```bash
docker compose exec postgres sh /backup.sh
```

Скрипт создаёт `pg_dump` в `/backups` и хранит 14 последних копий. Для хранения
вне контейнера смонтируйте том на `/backups` и настройте cron на хосте:

```cron
0 3 * * * docker compose exec -T postgres sh /backup.sh
```

Восстановление:

```bash
docker compose exec -T postgres pg_restore -U dutynotify -d dutynotify --clean /backups/<файл>.dump
```

---

## 14. Обновление проекта

```bash
git pull
docker compose build
docker compose run --rm migrate     # применить новые миграции
docker compose up -d                # перезапустить
```

---

## 15. Решение типовых проблем

- **Бот не отвечает**: проверьте `docker compose logs bot`; убедитесь, что
  `BOT_TOKEN` корректен и не используется другим процессом (long polling).
- **Ошибка подключения к БД**: дождитесь healthcheck `postgres`; проверьте
  `POSTGRES_PASSWORD` и `DATABASE_URL`.
- **Уведомления не уходят**: проверьте `docker compose logs worker`; Redis должен
  быть доступен (`docker compose logs redis`).
- **`TelegramRetryAfter`/429**: воркер сам соблюдает rate-limit и делает ретраи;
  при устойчивых 429 уменьшите `TELEGRAM_RATE_LIMIT` в `.env`.
- **Тесты**: `pytest -q` (работают на in-memory SQLite, без внешних сервисов).

---

## Тесты

```bash
.venv\Scripts\python -m pytest -q
```

Покрывают: конфигурацию, модели, права/авторизацию, `ModuleRegistry`,
`EventBus`+Outbox, `NotificationService` (личные/групповые/ретраи/дедуп), все
модули (наряды, расписание, изменения, столовая, бюро находок, мероприятия),
подключение демо-модуля `study_materials`, безопасность и меню.

## Как добавить новый модуль

См. [ADDING_MODULES.md](ADDING_MODULES.md).

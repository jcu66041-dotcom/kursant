# Инструкция: подключение нового функционального модуля

Эта инструкция описывает, как добавить новый независимый модуль в KURSANT BOT, не
затрагивая ядро и существующие модули. Весь интерфейс расширения сводится к
одному классу — `BaseModule`.

## 1. Структура модуля

Каждый модуль — это пакет `app/modules/<имя>/`:

```
app/modules/my_module/
├── __init__.py     # экспортирует module = MyModule()
├── module.py       # класс модуля (интерфейс)
├── models.py       # (опционально) ORM-модели
├── repositories.py # (опционально) доступ к данным
├── services.py     # (опционально) бизнес-логика
├── handlers.py     # (опционально) aiogram Router + обработчики
├── keyboards.py    # (опционально) клавиатуры
└── tests/…         # тесты (или в tests/)
```

Соглашение по слоям: **handlers не содержат бизнес-логики**, сервисы не знают про
aiogram, репозитории содержат только SQL.

## 2. Минимальный класс модуля

`app/modules/my_module/module.py`:

```python
from app.core.modules.base import BaseModule, MenuItem
from app.core.permissions.registry import Permission

class MyModule(BaseModule):
    name = "my_module"          # уникальный slug
    title = "Мой модуль"        # человекочитаемое название
    version = "0.1.0"
    description = "Короткое описание"
    dependencies = ()           # имена модулей, от которых зависит

    def register_menu_items(self) -> list[MenuItem]:
        return [
            MenuItem(
                key=self.name,
                title="🚀 Мой модуль",
                callback="my_module:menu",   # обрабатывается в register_handlers
                module=self.name,
                permission=None,             # None = виден всем; иначе код права
                order=100,
            )
        ]

    def register_permissions(self) -> list[Permission]:
        return [
            Permission(code="my_module.view", title="Просмотр", module=self.name),
            Permission(code="my_module.manage", title="Управление", module=self.name),
        ]

    def register_commands(self) -> list[CommandSpec]:
        from app.core.modules.base import CommandSpec
        return [CommandSpec(command="my_module", description="Мой модуль")]
```

`app/modules/my_module/__init__.py`:

```python
from app.modules.my_module.module import MyModule

module = MyModule()

__all__ = ["module"]
```

Это всё, что нужно для автообнаружения: `ModuleRegistry.discover()` импортирует
пакет и читает атрибут `module`. Модуль сразу появится в главном меню (если
включён), его права зарегистрируются, команда `/my_module` добавится в список
команд бота.

## 3. Обработчики

Зарегистрируйте aiogram Router в `register_handlers`:

```python
def register_handlers(self, dispatcher) -> None:
    from app.modules.my_module.handlers import router
    dispatcher.include_router(router)
```

В обработчиках получайте зависимости из middleware (`session`, `user`), например:

```python
@router.callback_query(F.data == "my_module:menu")
async def on_menu(query: CallbackQuery, session: AsyncSession, user: User) -> None:
    await query.message.answer("Привет из модуля!")
    await query.answer()
```

## 4. Жизненный цикл и общие сервисы

`initialize(ctx)` вызывается при старте (и в боте, и в воркере). Здесь модуль
подписывается на события и использует общую инфраструктуру **только через
`ModuleContext`**, не импортируя другие модули:

```python
async def initialize(self, ctx) -> None:
    # подписка на внутренние события
    ctx.event_bus.subscribe("duty.created", self._on_duty_created)

async def shutdown(self, ctx) -> None:
    pass  # освобождение ресурсов

async def _on_duty_created(self, event) -> None:
    user_id = event.payload["user_id"]
    async with ctx.session_factory() as session:
        await ctx.notifications.enqueue(
            session, recipient_id=user_id, type="my_module.info", body="Новый наряд!"
        )
        await session.commit()
```

`ModuleContext` предоставляет: `bot`, `dispatcher`, `registry`, `event_bus`,
`notifications`, `session_factory`, `settings`.

## 5. Настройки модуля

Опишите JSON-схему для будущего редактора настроек:

```python
def get_settings_schema(self) -> dict:
    return {
        "type": "object",
        "title": self.title,
        "properties": {
            "notify_enabled": {"type": "boolean", "default": True},
        },
        "additionalProperties": False,
    }
```

Сами значения хранятся в таблице `module_settings` (ключ/значение, JSON).

## 6. База данных (если модулю нужны таблицы)

1. Создайте модели в `models.py`, наследуясь от `app.core.database.Base` и миксинов
   `IntPrimaryKeyMixin` / `TimestampMixin` из `app.db.mixins`.
2. Зарегистрируйте модели в `app/db/models.py` (импортируйте их там), чтобы Alembic
   и тесты видели полную схему.
3. Сгенерируйте миграцию:

```bash
alembic revision --autogenerate -m "add my_module tables"
alembic upgrade head
```

## 7. Права доступа

Проверяйте права на сервере, не в обработчиках. В обработчике достаточно:

```python
from app.core.exceptions import PermissionDeniedError
from app.core.authorization import has_permission

if not (user.is_superadmin or await has_permission(session, user, "my_module.manage")):
    raise PermissionDeniedError()
```

(ошибку превратит в сообщение `ErrorHandlerMiddleware`).

## 8. Тесты

Добавьте `tests/test_my_module.py`. Фикстуры `session` и `seeded` из `tests/conftest.py`
дают изолированную SQLite-базу и посеянные роли/права/модули.

```python
async def test_my_module_menu(seeded):
    from app.core.modules.registry import module_registry
    assert "my_module" in module_registry.installed_names()
```

## 9. Включение/отключение

После первого старта модуль появляется в таблице `modules` (по умолчанию включён).
Админ управляет им в Telegram через `/admin → 🧩 Модули`. Отключение скрывает пункт
меню и права, но **не удаляет данные модуля**.

---

### Чек-лист нового модуля

- [ ] пакет `app/modules/<name>/` с `module.py` и `__init__.py` (атрибут `module`);
- [ ] `name`, `title`, `version` заполнены;
- [ ] `register_menu_items` / `register_permissions` / `register_commands`;
- [ ] `register_handlers` подключает Router;
- [ ] (если нужно) `initialize`/`shutdown` используют `ctx`, а не чужие импорты;
- [ ] (если нужно) модели в `models.py` + импорт в `app/db/models.py` + миграция;
- [ ] сервисы/репозитории отделены от обработчиков;
- [ ] проверка прав серверная;
- [ ] тесты в `tests/`.

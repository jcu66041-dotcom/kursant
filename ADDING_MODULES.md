# ADDING_MODULES — как добавить новый функциональный модуль

DutyNotify построен так, чтобы добавление новой функции не требовало переписывания
ядра. Единственный интерфейс расширения — класс `BaseModule` и автообнаружение
через `ModuleRegistry`. В этом руководстве — пошаговый процесс на примере
демонстрационного модуля `study_materials` (реализован в репозитории).

---

## Принцип

1. **Установка ≠ включение.** Код модуля обнаруживается при старте и регистрируется
   автоматически; «включение» для пользователей хранится в таблице `modules` и
   управляется админом.
2. **Модуль не импортирует другие модули.** Вся общая инфраструктура доступна через
   `ModuleContext` (event bus, уведомления, session factory) — а не через импорт
   чужих внутренностей.
3. **Модуль не трогает ядро.** Ни `Dispatcher`, ни главное меню, ни
   `NotificationService`, ни систему прав менять не нужно.

---

## Шаги

### 1. Создайте пакет `app/modules/<имя>/`

```
app/modules/my_module/
├── __init__.py       # экспортирует module = MyModule()
├── module.py         # класс модуля (интерфейс)
├── models.py         # (опционально) ORM-модели
├── repositories.py   # (опционально) доступ к данным
├── services.py       # (опционально) бизнес-логика
├── handlers.py       # (опционально) aiogram Router
├── keyboards.py      # (опционально) клавиатуры
└── texts.py          # (опционально) форматирование
```

Слои: **handlers не содержат бизнес-логику**, сервисы не знают про aiogram,
репозитории содержат только SQL.

### 2. Реализуйте `BaseModule` (`module.py`)

```python
from app.core.modules.base import BaseModule, CommandSpec, MenuItem
from app.core.permissions.registry import Permission


class MyModule(BaseModule):
    name = "my_module"          # уникальный slug
    title = "Мой модуль"
    version = "1.0.0"
    description = "…"
    dependencies = ()           # имена модулей-зависимостей

    def register_menu_items(self) -> list[MenuItem]:
        return [MenuItem(key="my_module", title="🚀 Мой модуль",
                         callback="my_module:menu", module="my_module",
                         permission=None, order=100)]

    def register_permissions(self) -> list[Permission]:
        return [
            Permission(code="my_module.view", title="Просмотр", module="my_module"),
            Permission(code="my_module.manage", title="Управление", module="my_module"),
        ]

    def register_commands(self) -> list[CommandSpec]:
        return [CommandSpec(command="my_module", description="Мой модуль")]

    def register_handlers(self, dispatcher) -> None:
        from app.modules.my_module.handlers import router
        dispatcher.include_router(router)
```

`app/modules/my_module/__init__.py`:

```python
from app.modules.my_module.module import MyModule

module = MyModule()
__all__ = ["module"]
```

**Всё.** `ModuleRegistry.discover()` найдёт модуль, зарегистрирует его права,
добавит пункт меню и команду. Ядро менять не нужно.

### 3. Обработчики

В `handlers.py` создайте `Router` и зарегистрируйте его в `register_handlers`.
Зависимости (`session`, `user`) приходят из middleware:

```python
@router.callback_query(F.data == "my_module:menu")
async def on_menu(query: CallbackQuery, session: AsyncSession, user: User) -> None:
    ...
```

Проверка прав — серверная:

```python
async def _require_manage(session, user):
    if user.is_superadmin or await has_permission(session, user, "my_module.manage"):
        return
    raise PermissionDeniedError()
```

### 4. Сервис: события и уведомления

Сервис использует **только** общую инфраструктуру:

```python
from app.core.container import event_bus, notification_service

async def create_x(session, ...):
    obj = X(...)
    session.add(obj)
    await session.flush()
    # доменное событие -> transactional outbox (та же транзакция)
    await event_bus.publish(
        DomainEvent(type="my_module.x_created", aggregate_type="x",
                    aggregate_id=str(obj.id), payload={...}),
        session=session,
    )
    # уведомление -> общий NotificationService
    await notification_service.enqueue(
        session, recipient_id=..., type="my_module.created",
        title="...", body="...", payload={...},
    )
    await session.commit()
```

Для групповой рассылки используйте `enqueue_batch` (расширяется воркером, не
блокирует обработчик Telegram):

```python
await notification_service.enqueue_batch(
    session, type="...", title="...", body="...",
    target_type="groups", target_ids=group_ids, dedup_key="...",
)
```

### 5. База данных

Если модулю нужны таблицы — модели в `models.py` (наследуйте
`IntPrimaryKeyMixin`/`TimestampMixin` из `app.db.mixins`), затем зарегистрируйте
их в `app/db/models.py` и создайте миграцию:

```bash
alembic revision --autogenerate -m "add my_module"
alembic upgrade head
```

**Важно при написании моделей (async SQLAlchemy):** не присваивайте
`relationship`-коллекции напрямую (`obj.groups = [...]` вызывает ленивую загрузку);
манипулируйте ассоциативной таблицей через `insert/delete` или явные запросы, а в
репозиториях используйте `selectinload` и `populate_existing=True`.

### 6. Админ-панель

Добавьте пункт в `app/admin/keyboards.py` (ADMIN_MENU), указав callback вашего
админ-обработчика (например `"my_module:admin:menu"`).

### 7. Тесты

Добавьте `tests/test_my_module.py` (фикстуры `session`/`seeded` из
`tests/conftest.py`):

```python
def test_registered():
    from app.core.modules.registry import module_registry
    assert "my_module" in module_registry.installed_names()

async def test_create(seeded):
    ...
```

Обязательно проверьте: регистрацию, включение/отключение, права, пункт меню,
основную бизнес-логику, событие и уведомление.

---

## Чек-лист

- [ ] пакет `app/modules/<name>/` + атрибут `module` в `__init__.py`;
- [ ] `name`, `title`, `version`, `dependencies`;
- [ ] `register_menu_items` / `register_permissions` / `register_commands`;
- [ ] `register_handlers` подключает Router;
- [ ] сервисы используют `ctx`/`container` (event bus, notifications), а не чужие импорты;
- [ ] проверка прав серверная (`has_permission`);
- [ ] (если нужно) модели + регистрация в `app/db/models.py` + миграция;
- [ ] (если нужно) пункт админ-меню в `app/admin/keyboards.py`;
- [ ] тесты в `tests/`.

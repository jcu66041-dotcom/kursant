@echo off
set PATH=C:\Program Files\Git\bin;%PATH%
git add .
git commit -m "Реализация модулей schedule и schedule_changes (Промпт 3)

- schedule: добавлена публикация занятий,批量создание на период,
  копирование между датами, удаление, свободные слоты, расширенное меню
  (Сегодня, Завтра, На неделю)
- schedule_changes: новый модуль изменений расписания (отмена, перенос,
  замена преподавателя/аудитории, внеплановые занятия, срочные изменения,
  история изменений, уведомления)
- Новые модели: ScheduleChange, ScheduleChangeHistory
- Миграции: 4_add_schedule_publish_fields, 5_add_schedule_changes_tables
- Тесты: 15 новых тестов (всего 82 passed)"
git push origin main

---
name: devices-ui
description: Реализация страницы «Справочник приборов» в веб-интерфейсе (app/templates/devices.html и app/static/js/devices.js) — добавление, редактирование, удаление счётчиков через REST API /api/devices.
license: MIT
---

# Задача

Замени заготовки двух файлов:

1. `app/templates/devices.html` — Jinja2-шаблон, `{% extends "base.html" %}`, блоки `title`, `content`, `scripts`.
2. `app/static/js/devices.js` — логика страницы (без фреймворков, обычный JS).

Маршрут `/devices` уже есть, в шаблон передаются `user` (`user.is_admin`) и `users` (список пользователей,
только для администратора: `u.id`, `u.username`, `u.full_name`).

## Обязательная разметка (проверяется тестами)

- `<form id="device-form">` с полями (атрибут `name` обязателен):
  - `type` — `<select>`: `water` («Вода»), `electricity` («Электроэнергия»);
  - `serial_number` — заводской номер (обязательный);
  - `location` — место установки;
  - `digits_int` — разрядность целой части (число 1–9, по умолчанию 5);
  - `digits_frac` — разрядность дробной части (число 0–4, по умолчанию 3);
  - скрытое поле `id` (пусто — добавление, иначе — редактирование);
  - только если `user.is_admin`: `<select name="owner_id">` по списку `users` (выбор обходчика).
- `<table id="devices-table">` с `<tbody>`: тип, заводской №, место, разрядность, (обходчик — для админа),
  последнее показание, кнопки «Показания» (ссылка `/devices/{id}`), «Изменить», «Удалить».
- В блоке `scripts`: `<script>window.IS_ADMIN = {{ user.is_admin|tojson }};</script>` и
  `<script src="/static/js/devices.js"></script>`.

## REST API (уже реализован)

| Действие | Запрос |
|---|---|
| Список | `GET /api/devices` → `[{id, type, type_title, serial_number, location, digits_int, digits_frac, unit, owner_id, owner, last_value, last_date}]` |
| Добавить | `POST /api/devices` JSON `{type, serial_number, location, digits_int, digits_frac, owner_id?}` |
| Изменить | `PUT /api/devices/{id}` тот же JSON |
| Удалить | `DELETE /api/devices/{id}` |

Ошибки (дубликат номера — 409, неверные данные — 422) приходят как исключение из `api()` — показать через `toast(e.message, true)`.

## Поведение

- `api()` из `app.js`: `api("/api/devices", {method: "POST", json: body})`, `api(url, {method: "PUT", json: body})`,
  `api(url, {method: "DELETE"})`.
- После добавления/сохранения/удаления — перезагрузить таблицу и очистить форму.
- «Изменить» заполняет форму данными прибора, кнопка становится «Сохранить», появляется «Отмена».
- Удаление — с подтверждением без `confirm()`: первое нажатие меняет текст кнопки на «Точно удалить?», второе удаляет.
- Экранировать данные через `esc()`, числа — `fmtNum()`. Верстка адаптивная (классы `row`, `table-wrap`).

# Проверка

```bash
.venv/bin/python -m pytest tests/test_agent_modules.py -q -k devices
```

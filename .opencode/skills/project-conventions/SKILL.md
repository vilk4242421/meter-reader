---
name: project-conventions
description: Устройство проекта «Оцифровка показаний счётчиков» (FastAPI + SQLite + Jinja2), правила правок и проверки. Загружай перед любой правкой кода в этом репозитории.
license: MIT
---

# Устройство проекта

- `app/main.py` — FastAPI-приложение, сессии в cookie.
- `app/models.py` — ORM-модели: User, Device, Reading, Anomaly, Setting. **Не меняй.**
- `app/routers/api.py` — REST API `/api/...`. **Не меняй.**
- `app/routers/pages.py` — HTML-страницы. **Не меняй.**
- `app/services/contracts.py` — dataclass-контракты для модулей агента. **Не меняй.**
- `app/templates/base.html` — общий макет; в шаблонах доступны `user` (`user.is_admin`) и блоки `title`, `content`, `scripts`.
- `app/static/js/app.js` — уже подключён в base.html, даёт глобальные функции:
  `api(url, {method, json, body})` (возвращает JSON, бросает Error с текстом ошибки сервера),
  `toast(msg, isError)`, `esc(str)`, `fmtNum(v, digits)`, `fmtDate(iso)`.
- `app/static/css/style.css` — готовые классы: `card`, `row`, `btn`, `btn secondary`, `btn danger`, `btn small`,
  `actions`, `table-wrap`, `tag water`, `tag electricity`, `muted`, `num`.

# Правила

1. Меняй **только** файлы, перечисленные в задаче. Никаких новых зависимостей.
2. Python 3.11+, стандартная библиотека и `openpyxl` (уже установлен).
3. Тексты интерфейса и сообщения — на русском.
4. Без `alert()`/`confirm()`/`prompt()` в JS — используй `toast()`.
5. После правок обязательно запусти проверку и исправляй, пока все тесты не пройдут:

```bash
.venv/bin/python -m pytest tests/test_agent_modules.py -q
```

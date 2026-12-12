---
name: readings-export
description: Реализация экспорта истории показаний прибора в CSV и Excel (xlsx) в app/services/export.py.
license: MIT
---

# Задача

Реализуй две функции в `app/services/export.py` (замени заготовки с `NotImplementedError`):

```python
from .contracts import EXPORT_COLUMNS, DeviceInfo, ExportRow

def export_csv(device: DeviceInfo, rows: list[ExportRow]) -> bytes: ...
def export_xlsx(device: DeviceInfo, rows: list[ExportRow]) -> bytes: ...
```

`ExportRow`: `taken_at: datetime`, `value: float`, `recognized_value: float | None`, `is_manual: bool`,
`consumption: float | None`, `anomalies: list[str]`.

## Колонки (строго `EXPORT_COLUMNS`, в этом порядке)

| Колонка | Значение |
|---|---|
| Дата снятия | `taken_at` в формате `ДД.ММ.ГГГГ ЧЧ:ММ` |
| Показание | `value` |
| Распознанное значение | `recognized_value` (пусто, если None) |
| Ручная правка | «да» / «нет» |
| Расход | `consumption` (пусто, если None) |
| Аномалии | тексты через «; » |

## CSV
- Модуль `csv`, разделитель `;`, кодировка UTF-8 **с BOM** (`"﻿" + текст`), чтобы Excel открыл кириллицу.
- Первая строка — заголовок `EXPORT_COLUMNS`, далее по строке на показание.
- Числа можно писать с десятичной запятой.

## Excel
- Библиотека `openpyxl`: `Workbook()`, лист «Показания», первая строка — `EXPORT_COLUMNS` (жирным),
  далее строки; числа — числами (float), не строками. Строки с аномалиями можно подсветить.
- Дополнительный лист «Прибор» с типом, заводским номером, местом установки и единицей (`device.unit`).
- Вернуть байты: `io.BytesIO()` → `wb.save(buf)` → `buf.getvalue()`.

# Проверка

```bash
.venv/bin/python -m pytest tests/test_agent_modules.py -q -k export
```

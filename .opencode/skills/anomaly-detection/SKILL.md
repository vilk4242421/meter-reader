---
name: anomaly-detection
description: Реализация модуля выявления аномалий показаний счётчиков в app/services/anomalies.py (резкий рост потребления, несоответствие интервала между снятиями, показание меньше предыдущего).
license: MIT
---

# Задача

Реализуй функцию в `app/services/anomalies.py` (замени заготовку с `NotImplementedError`):

```python
from .contracts import AnomalyResult, AnomalySettings, ReadingPoint

def detect_anomalies(history: list[ReadingPoint], new: ReadingPoint,
                     settings: AnomalySettings) -> list[AnomalyResult]:
```

- `history` — подтверждённые показания прибора **до** нового (порядок не гарантирован — отсортируй по `taken_at`;
  учитывай только точки с `taken_at <= new.taken_at`).
- `new` — проверяемое показание. `ReadingPoint(value: float, taken_at: datetime)`.
- `settings`: `growth_percent`, `min_interval_days`, `max_interval_days` (float).
- Возвращает список `AnomalyResult(kind, message, value, threshold)`; пустой список — аномалий нет.
- Если истории нет — вернуть `[]`.

# Правила (prev — последнее показание из истории, before — предпоследнее)

1. **decrease**: `new.value < prev.value`. `value` = разница, `threshold` = 0.
2. **interval**: `days = (new.taken_at - prev.taken_at).total_seconds() / 86400`.
   Если `days < min_interval_days` или `days > max_interval_days` — одна аномалия `interval`,
   `value` = days, `threshold` = нарушенная граница.
3. **growth** (нужны prev и before, `days > 0`, `new.value >= prev.value`):
   `prev_rate = (prev.value - before.value) / prev_days`, `new_rate = (new.value - prev.value) / days`
   (расход в сутки). Если `prev_rate > 0` и `(new_rate / prev_rate - 1) * 100 > growth_percent` — аномалия
   `growth`, `value` = процент роста, `threshold` = `growth_percent`.

`message` — понятный обходчику русский текст с числами, например
«Резкий рост потребления: +100% к предыдущему периоду (2 против 1 в сутки; порог 50%)».

# Проверка

```bash
.venv/bin/python -m pytest tests/test_agent_modules.py -q -k anomaly
```

"""Модуль выявления аномалий в показаниях приборов учёта.

Правила (пороги настраивает администратор):
  * decrease — новое показание меньше предыдущего (счётчик не может «откручиваться»);
  * interval — интервал между снятиями вне [min_interval_days; max_interval_days];
  * growth   — среднесуточный расход за новый период больше расхода за предыдущий период
               более чем на growth_percent процентов.
"""
from .contracts import AnomalyResult, AnomalySettings, ReadingPoint

SECONDS_IN_DAY = 86400.0


def _days(a, b) -> float:
    return (b - a).total_seconds() / SECONDS_IN_DAY


def _fmt(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def detect_anomalies(history: list[ReadingPoint], new: ReadingPoint,
                     settings: AnomalySettings) -> list[AnomalyResult]:
    """history — подтверждённые показания до нового (в любом порядке), new — проверяемое показание."""
    result: list[AnomalyResult] = []
    prev_list = sorted((h for h in history if h.taken_at <= new.taken_at), key=lambda h: h.taken_at)
    if not prev_list:
        return result
    prev = prev_list[-1]

    # 1. Показание меньше предыдущего
    if new.value < prev.value:
        diff = prev.value - new.value
        result.append(AnomalyResult(
            kind="decrease",
            message=f"Показание меньше предыдущего на {_fmt(diff)} (было {prev.value:g}, стало {new.value:g})",
            value=round(diff, 6), threshold=0.0))

    # 2. Несоответствие периода между снятиями
    days = _days(prev.taken_at, new.taken_at)
    if days < settings.min_interval_days:
        result.append(AnomalyResult(
            kind="interval",
            message=f"Слишком короткий интервал между снятиями: {_fmt(days)} дн. "
                    f"(допустимо от {_fmt(settings.min_interval_days)} дн.)",
            value=round(days, 3), threshold=settings.min_interval_days))
    elif days > settings.max_interval_days:
        result.append(AnomalyResult(
            kind="interval",
            message=f"Пропуск в снятии показаний: {_fmt(days)} дн. "
                    f"(допустимо до {_fmt(settings.max_interval_days)} дн.)",
            value=round(days, 3), threshold=settings.max_interval_days))

    # 3. Резкий рост потребления относительно предыдущего периода
    if len(prev_list) >= 2 and new.value >= prev.value and days > 0:
        before = prev_list[-2]
        prev_days = _days(before.taken_at, prev.taken_at)
        if prev_days > 0:
            prev_rate = (prev.value - before.value) / prev_days
            new_rate = (new.value - prev.value) / days
            if prev_rate > 0:
                growth = (new_rate / prev_rate - 1.0) * 100.0
                if growth > settings.growth_percent:
                    result.append(AnomalyResult(
                        kind="growth",
                        message=f"Резкий рост потребления: +{_fmt(growth)}% к предыдущему периоду "
                                f"({_fmt(new_rate)} против {_fmt(prev_rate)} в сутки; порог {_fmt(settings.growth_percent)}%)",
                        value=round(growth, 2), threshold=settings.growth_percent))
    return result

"""Контракты (структуры данных) между ядром приложения и модулями,
которые реализует ИИ-агент opencode при установке:
  * app/services/anomalies.py — выявление аномалий;
  * app/services/export.py    — экспорт истории в CSV/Excel.

Этот файл агент НЕ меняет.
"""
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class ReadingPoint:
    """Подтверждённое показание прибора."""
    value: float
    taken_at: datetime


@dataclass
class AnomalySettings:
    growth_percent: float = 50.0     # допустимый рост суточного потребления, %
    min_interval_days: float = 20.0  # минимальный интервал между снятиями, дней
    max_interval_days: float = 35.0  # максимальный интервал между снятиями, дней


@dataclass
class AnomalyResult:
    kind: str                 # "growth" | "interval" | "decrease"
    message: str              # понятное обходчику сообщение на русском
    value: float | None = None      # фактическое значение (процент роста / дни / разница)
    threshold: float | None = None  # порог, с которым сравнивали


@dataclass
class DeviceInfo:
    id: int
    type: str            # "water" | "electricity"
    serial_number: str
    location: str
    unit: str            # "м³" | "кВт·ч"


@dataclass
class ExportRow:
    taken_at: datetime
    value: float
    recognized_value: float | None
    is_manual: bool
    consumption: float | None          # расход относительно предыдущего показания
    anomalies: list[str] = field(default_factory=list)  # тексты аномалий


# Порядок и названия колонок экспорта (одинаковые для CSV и Excel)
EXPORT_COLUMNS = [
    "Дата снятия",
    "Показание",
    "Распознанное значение",
    "Ручная правка",
    "Расход",
    "Аномалии",
]

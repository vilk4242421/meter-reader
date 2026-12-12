"""Модуль выявления аномалий.

ЗАГОТОВКА: реализуется ИИ-агентом opencode при установке
(см. .opencode/skills/anomaly-detection/SKILL.md).
"""
from .contracts import AnomalyResult, AnomalySettings, ReadingPoint


def detect_anomalies(history: list[ReadingPoint], new: ReadingPoint,
                     settings: AnomalySettings) -> list[AnomalyResult]:
    raise NotImplementedError("Модуль аномалий ещё не реализован агентом")

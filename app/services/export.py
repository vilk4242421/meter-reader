"""Экспорт истории показаний прибора в CSV и Excel.

ЗАГОТОВКА: реализуется ИИ-агентом opencode при установке
(см. .opencode/skills/readings-export/SKILL.md).
"""
from .contracts import DeviceInfo, ExportRow


def export_csv(device: DeviceInfo, rows: list[ExportRow]) -> bytes:
    raise NotImplementedError("Экспорт CSV ещё не реализован агентом")


def export_xlsx(device: DeviceInfo, rows: list[ExportRow]) -> bytes:
    raise NotImplementedError("Экспорт Excel ещё не реализован агентом")

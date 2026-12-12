"""Экспорт истории показаний прибора в CSV и Excel (.xlsx)."""
import csv
import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .contracts import EXPORT_COLUMNS, DeviceInfo, ExportRow


def _cells(r: ExportRow) -> list:
    return [
        r.taken_at.strftime("%d.%m.%Y %H:%M"),
        r.value,
        r.recognized_value,
        "да" if r.is_manual else "нет",
        r.consumption,
        "; ".join(r.anomalies),
    ]


def export_csv(device: DeviceInfo, rows: list[ExportRow]) -> bytes:
    """CSV для Excel: UTF-8 с BOM, разделитель «;», десятичная запятая."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(EXPORT_COLUMNS)
    for r in rows:
        vals = _cells(r)
        w.writerow(["" if v is None else (f"{v:g}".replace(".", ",") if isinstance(v, float) else v) for v in vals])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def export_xlsx(device: DeviceInfo, rows: list[ExportRow]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Показания"
    ws.append(EXPORT_COLUMNS)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="14213D")
        c.alignment = Alignment(vertical="center")
    red = PatternFill("solid", fgColor="FDE3E3")
    for r in rows:
        ws.append(_cells(r))
        if r.anomalies:
            for c in ws[ws.max_row]:
                c.fill = red
    for col in ("B", "C", "E"):
        for c in ws[col][1:]:
            c.number_format = "0.000"
    widths = [18, 14, 22, 14, 12, 70]
    for i, w_ in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = w_
    ws.freeze_panes = "A2"
    info = wb.create_sheet("Прибор")
    for k, v in [("Тип", "Вода" if device.type == "water" else "Электроэнергия"),
                 ("Заводской номер", device.serial_number), ("Место установки", device.location),
                 ("Единица измерения", device.unit), ("Записей", len(rows))]:
        info.append([k, v])
    info.column_dimensions["A"].width = 20
    info.column_dimensions["B"].width = 40
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

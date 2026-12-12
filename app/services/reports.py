"""Сводные отчёты администратора по показаниям и аномалиям + экспорт."""
import csv
import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy.orm import Session

from ..models import Anomaly, Device, Reading

KIND_TITLES = {"growth": "Резкий рост", "interval": "Интервал снятия", "decrease": "Показание меньше предыдущего"}

SUMMARY_COLUMNS = ["Прибор (№)", "Тип", "Место установки", "Обходчик", "Показаний за период",
                   "Первое", "Последнее", "Расход", "Ед.", "Аномалий", "Последнее снятие"]
ANOMALY_COLUMNS = ["Дата снятия", "Прибор (№)", "Место установки", "Вид", "Описание", "Показание"]


def build(db: Session, date_from: datetime | None, date_to: datetime | None) -> dict:
    summary, anomaly_rows = [], []
    totals = {"devices": 0, "readings": 0, "anomalies": 0, "manual": 0}
    for d in db.query(Device).order_by(Device.id):
        q = db.query(Reading).filter(Reading.device_id == d.id, Reading.status == "confirmed")
        if date_from:
            q = q.filter(Reading.taken_at >= date_from)
        if date_to:
            q = q.filter(Reading.taken_at <= date_to)
        rs = q.order_by(Reading.taken_at).all()
        ids = [r.id for r in rs]
        an = db.query(Anomaly).filter(Anomaly.reading_id.in_(ids)).all() if ids else []
        totals["devices"] += 1
        totals["readings"] += len(rs)
        totals["anomalies"] += len(an)
        totals["manual"] += sum(1 for r in rs if r.is_manual)
        summary.append({
            "device_id": d.id, "serial": d.serial_number, "type": d.type_title, "location": d.location,
            "owner": d.owner.full_name or d.owner.username, "count": len(rs),
            "first": rs[0].value if rs else None, "last": rs[-1].value if rs else None,
            "consumption": round(rs[-1].value - rs[0].value, 3) if len(rs) >= 2 else None,
            "unit": d.unit, "anomalies": len(an),
            "last_date": rs[-1].taken_at.strftime("%d.%m.%Y") if rs else "",
        })
        by_id = {r.id: r for r in rs}
        for a in an:
            r = by_id[a.reading_id]
            anomaly_rows.append({
                "date": r.taken_at.strftime("%d.%m.%Y %H:%M"), "serial": d.serial_number, "location": d.location,
                "kind": KIND_TITLES.get(a.kind, a.kind), "message": a.message, "value": r.value,
            })
    anomaly_rows.sort(key=lambda x: datetime.strptime(x["date"], "%d.%m.%Y %H:%M"), reverse=True)
    return {"summary": summary, "anomalies": anomaly_rows, "totals": totals}


def _summary_values(s):
    return [s["serial"], s["type"], s["location"], s["owner"], s["count"], s["first"], s["last"],
            s["consumption"], s["unit"], s["anomalies"], s["last_date"]]


def _anomaly_values(a):
    return [a["date"], a["serial"], a["location"], a["kind"], a["message"], a["value"]]


def to_csv(report: dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Сводка по приборам"])
    w.writerow(SUMMARY_COLUMNS)
    for s in report["summary"]:
        w.writerow(["" if v is None else v for v in _summary_values(s)])
    w.writerow([])
    w.writerow(["Аномалии"])
    w.writerow(ANOMALY_COLUMNS)
    for a in report["anomalies"]:
        w.writerow(_anomaly_values(a))
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx(report: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Сводка"
    ws.append(SUMMARY_COLUMNS)
    for s in report["summary"]:
        ws.append(_summary_values(s))
    ws2 = wb.create_sheet("Аномалии")
    ws2.append(ANOMALY_COLUMNS)
    for a in report["anomalies"]:
        ws2.append(_anomaly_values(a))
    for sh in (ws, ws2):
        for c in sh[1]:
            c.font = Font(bold=True)
        for col in sh.columns:
            width = max(len(str(c.value or "")) for c in col)
            sh.column_dimensions[col[0].column_letter].width = min(60, max(10, width + 2))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

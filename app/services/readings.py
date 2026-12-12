"""Бизнес-логика показаний: пересчёт аномалий, строки истории, передача в биллинг."""
import json
import logging
import threading
import urllib.request

from sqlalchemy.orm import Session

from ..models import Anomaly, Device, Reading
from . import anomalies as anomaly_module
from . import settings_store
from .contracts import DeviceInfo, ExportRow, ReadingPoint

log = logging.getLogger(__name__)


def confirmed(db: Session, device_id: int) -> list[Reading]:
    return (db.query(Reading)
            .filter(Reading.device_id == device_id, Reading.status == "confirmed")
            .order_by(Reading.taken_at, Reading.id).all())


def recompute_anomalies(db: Session, device: Device) -> int:
    """Пересчитывает аномалии по всей истории прибора (после добавления/правки/удаления).
    Отметки «прочитано» сохраняются для совпадающих аномалий."""
    settings = settings_store.anomaly_settings(db)
    history = confirmed(db, device.id)
    old = {(a.reading_id, a.kind): a.is_read for a in db.query(Anomaly).filter(Anomaly.device_id == device.id)}
    db.query(Anomaly).filter(Anomaly.device_id == device.id).delete()
    count = 0
    for i, r in enumerate(history):
        if i == 0:
            continue
        prev = [ReadingPoint(h.value, h.taken_at) for h in history[:i]]
        try:
            found = anomaly_module.detect_anomalies(prev, ReadingPoint(r.value, r.taken_at), settings)
        except NotImplementedError:
            found = []
        for a in found:
            db.add(Anomaly(reading_id=r.id, device_id=device.id, kind=a.kind, message=a.message,
                           value=a.value, threshold=a.threshold, is_read=old.get((r.id, a.kind), False)))
            count += 1
    db.commit()
    return count


def device_info(d: Device) -> DeviceInfo:
    return DeviceInfo(id=d.id, type=d.type, serial_number=d.serial_number, location=d.location, unit=d.unit)


def history_rows(db: Session, device: Device) -> list[ExportRow]:
    rows, prev = [], None
    anomalies = {}
    for a in db.query(Anomaly).filter(Anomaly.device_id == device.id):
        anomalies.setdefault(a.reading_id, []).append(a.message)
    for r in confirmed(db, device.id):
        rows.append(ExportRow(
            taken_at=r.taken_at, value=r.value, recognized_value=r.recognized_value, is_manual=r.is_manual,
            consumption=None if prev is None else round(r.value - prev, 6),
            anomalies=anomalies.get(r.id, []),
        ))
        prev = r.value
    return rows


def reading_dict(r: Reading, anomalies: list[Anomaly] | None = None) -> dict:
    return {
        "id": r.id, "device_id": r.device_id, "status": r.status, "value": r.value,
        "recognized_value": r.recognized_value, "recognized_digits": r.recognized_digits,
        "confidence": r.confidence, "is_manual": r.is_manual, "recognition_error": r.recognition_error,
        "taken_at": r.taken_at.isoformat(timespec="minutes"), "created_at": r.created_at.isoformat(timespec="minutes"),
        "photo_url": f"/api/readings/{r.id}/photo" if r.photo_path else None,
        "sent_to_billing": r.sent_to_billing,
        "boxes": json.loads(r.recognition_boxes or "[]"), "uncertain": json.loads(r.uncertain_digits or "[]"),
        "anomalies": [{"kind": a.kind, "message": a.message} for a in (anomalies if anomalies is not None else r.anomalies)],
    }


def send_to_billing(db_factory, reading_id: int, url: str) -> None:
    """Дополнительная функция: передача подтверждённого показания во внешнюю систему (POST JSON)."""
    if not url:
        return

    def worker():
        db = db_factory()
        try:
            r = db.get(Reading, reading_id)
            if r is None:
                return
            payload = {
                "device_serial": r.device.serial_number, "device_type": r.device.type,
                "location": r.device.location, "value": r.value, "unit": r.device.unit,
                "taken_at": r.taken_at.isoformat(), "manual": r.is_manual,
            }
            req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                if 200 <= resp.status < 300:
                    r.sent_to_billing = True
                    db.commit()
        except Exception as e:
            log.warning("billing webhook failed: %s", e)
        finally:
            db.close()

    threading.Thread(target=worker, daemon=True).start()

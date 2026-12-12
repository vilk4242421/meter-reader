"""REST API (JSON). Используется страницами интерфейса и может использоваться внешними системами."""
import json
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from ..config import ALLOWED_IMAGE_TYPES, MAX_UPLOAD_MB, UPLOAD_DIR
from ..db import SessionLocal, get_db
from ..models import Anomaly, Device, Reading, User
from ..security import api_admin, api_user
from ..services import export as export_module
from ..services import readings as rsvc
from ..services import recognition, reports, settings_store

router = APIRouter(prefix="/api")


# ---------- приборы ----------

class DeviceIn(BaseModel):
    type: str
    serial_number: str = Field(min_length=1, max_length=64)
    location: str = Field(default="", max_length=256)
    digits_int: int = Field(default=5, ge=1, le=9)
    digits_frac: int = Field(default=3, ge=0, le=4)
    owner_id: int | None = None  # только для администратора

    @field_validator("type")
    @classmethod
    def _type(cls, v):
        if v not in ("water", "electricity"):
            raise ValueError("тип должен быть water или electricity")
        return v

    @field_validator("serial_number", "location")
    @classmethod
    def _strip(cls, v):
        return v.strip()


def device_dict(d: Device, db: Session) -> dict:
    last = (db.query(Reading).filter(Reading.device_id == d.id, Reading.status == "confirmed")
            .order_by(Reading.taken_at.desc(), Reading.id.desc()).first())
    unread = db.query(Anomaly).filter(Anomaly.device_id == d.id, Anomaly.is_read.is_(False)).count()
    return {
        "id": d.id, "type": d.type, "type_title": d.type_title, "serial_number": d.serial_number,
        "location": d.location, "digits_int": d.digits_int, "digits_frac": d.digits_frac, "unit": d.unit,
        "owner_id": d.owner_id, "owner": d.owner.full_name or d.owner.username,
        "last_value": last.value if last else None,
        "last_date": last.taken_at.isoformat(timespec="minutes") if last else None,
        "unread_anomalies": unread,
    }


def get_device(db: Session, device_id: int, user: User) -> Device:
    d = db.get(Device, device_id)
    if d is None or (d.owner_id != user.id and not user.is_admin):
        raise HTTPException(404, "Прибор не найден")
    return d


@router.get("/devices")
def list_devices(user: User = Depends(api_user), db: Session = Depends(get_db)):
    q = db.query(Device)
    if not user.is_admin:
        q = q.filter(Device.owner_id == user.id)
    return [device_dict(d, db) for d in q.order_by(Device.id)]


@router.post("/devices", status_code=201)
def create_device(data: DeviceIn, user: User = Depends(api_user), db: Session = Depends(get_db)):
    owner_id = user.id
    if data.owner_id and user.is_admin:
        if db.get(User, data.owner_id) is None:
            raise HTTPException(400, "Владелец не найден")
        owner_id = data.owner_id
    dup = db.query(Device).filter(Device.serial_number == data.serial_number, Device.type == data.type).first()
    if dup:
        raise HTTPException(409, "Прибор с таким заводским номером уже есть")
    d = Device(owner_id=owner_id, **data.model_dump(exclude={"owner_id"}))
    db.add(d)
    db.commit()
    return device_dict(d, db)


@router.get("/devices/{device_id}")
def read_device(device_id: int, user: User = Depends(api_user), db: Session = Depends(get_db)):
    return device_dict(get_device(db, device_id, user), db)


@router.put("/devices/{device_id}")
def update_device(device_id: int, data: DeviceIn, user: User = Depends(api_user), db: Session = Depends(get_db)):
    d = get_device(db, device_id, user)
    dup = db.query(Device).filter(Device.serial_number == data.serial_number, Device.type == data.type,
                                  Device.id != d.id).first()
    if dup:
        raise HTTPException(409, "Прибор с таким заводским номером уже есть")
    for k, v in data.model_dump(exclude={"owner_id"}).items():
        setattr(d, k, v)
    if data.owner_id and user.is_admin and db.get(User, data.owner_id):
        d.owner_id = data.owner_id
    db.commit()
    return device_dict(d, db)


@router.delete("/devices/{device_id}", status_code=204)
def delete_device(device_id: int, user: User = Depends(api_user), db: Session = Depends(get_db)):
    d = get_device(db, device_id, user)
    for r in d.readings:
        if r.photo_path:
            Path(r.photo_path).unlink(missing_ok=True)
    db.delete(d)
    db.commit()
    return Response(status_code=204)


# ---------- фотографии и распознавание ----------

def _exif_date(path: Path) -> datetime | None:
    try:
        with Image.open(path) as im:
            exif = im.getexif()
            raw = exif.get_ifd(0x8769).get(36867) or exif.get(306)
            if raw:
                return datetime.strptime(str(raw), "%Y:%m:%d %H:%M:%S")
    except Exception:
        return None
    return None


@router.post("/devices/{device_id}/photos")
async def upload_photos(device_id: int, files: list[UploadFile] = File(...),
                        taken_at: str | None = Form(None),
                        user: User = Depends(api_user), db: Session = Depends(get_db)):
    """Загрузка одной или нескольких фотографий. Для каждой создаётся черновик показания
    с автоматически распознанным значением."""
    d = get_device(db, device_id, user)
    if not files:
        raise HTTPException(400, "Не выбраны файлы")
    if len(files) > 20:
        raise HTTPException(400, "Не более 20 фотографий за раз")
    folder = UPLOAD_DIR / str(d.id)
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    for f in files:
        data = await f.read()
        if f.content_type and f.content_type not in ALLOWED_IMAGE_TYPES and not f.content_type.startswith("image/"):
            results.append({"file": f.filename, "error": "Файл не является изображением"})
            continue
        if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
            results.append({"file": f.filename, "error": f"Файл больше {MAX_UPLOAD_MB} МБ"})
            continue
        ext = Path(f.filename or "").suffix.lower() or ".jpg"
        path = folder / f"{uuid.uuid4().hex}{ext}"
        path.write_bytes(data)
        res = recognition.recognize_file(str(path), d.digits_int, d.digits_frac)
        when = None
        if taken_at:
            try:
                when = datetime.fromisoformat(taken_at)
            except ValueError:
                raise HTTPException(400, "Неверная дата снятия")
        when = when or _exif_date(path) or datetime.now()
        r = Reading(device_id=d.id, user_id=user.id, status="draft", recognized_value=res.value,
                    recognized_digits=res.digits, confidence=res.confidence, recognition_error=res.error,
                    recognition_boxes=json.dumps(res.boxes), uncertain_digits=json.dumps(res.uncertain),
                    photo_path=str(path), taken_at=when)
        db.add(r)
        db.commit()
        item = rsvc.reading_dict(r, [])
        item["file"] = f.filename
        results.append(item)
    return results


class RoiIn(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)
    h: float = Field(gt=0, le=1)


def _own_reading(db: Session, reading_id: int, user: User) -> Reading:
    r = db.get(Reading, reading_id)
    if r is None or (r.device.owner_id != user.id and not user.is_admin):
        raise HTTPException(404, "Показание не найдено")
    return r


@router.post("/readings/{reading_id}/recognize")
def rerecognize(reading_id: int, roi: RoiIn, user: User = Depends(api_user), db: Session = Depends(get_db)):
    """Повторное распознавание по выделенной пользователем области."""
    r = _own_reading(db, reading_id, user)
    res = recognition.recognize_file(r.photo_path, r.device.digits_int, r.device.digits_frac,
                                     roi=(roi.x, roi.y, roi.w, roi.h))
    r.recognized_value, r.recognized_digits = res.value, res.digits
    r.confidence, r.recognition_error = res.confidence, res.error
    r.recognition_boxes, r.uncertain_digits = json.dumps(res.boxes), json.dumps(res.uncertain)
    db.commit()
    return rsvc.reading_dict(r)


class ConfirmIn(BaseModel):
    value: float = Field(ge=0)
    taken_at: datetime | None = None
    force: bool = False  # подтвердить, даже если показание меньше предыдущего


def _check_value(db: Session, r: Reading, value: float, when: datetime, force: bool):
    d = r.device
    if value >= 10 ** d.digits_int:
        raise HTTPException(422, f"Значение не помещается в разрядность прибора ({d.digits_int} цел.)")
    prev = (db.query(Reading).filter(Reading.device_id == d.id, Reading.status == "confirmed",
                                     Reading.id != r.id, Reading.taken_at <= when)
            .order_by(Reading.taken_at.desc(), Reading.id.desc()).first())
    if prev and value < prev.value and not force:
        raise HTTPException(409, {
            "code": "less_than_previous",
            "message": f"Показание {value:g} меньше предыдущего ({prev.value:g} от "
                       f"{prev.taken_at:%d.%m.%Y}). Проверьте значение. Если всё верно "
                       f"(например, счётчик заменён), подтвердите ещё раз — будет зафиксирована аномалия.",
        })


@router.post("/readings/{reading_id}/confirm")
def confirm_reading(reading_id: int, data: ConfirmIn, user: User = Depends(api_user), db: Session = Depends(get_db)):
    r = _own_reading(db, reading_id, user)
    when = data.taken_at or r.taken_at
    if when > datetime.now() + timedelta(days=1):
        raise HTTPException(422, "Дата снятия не может быть в будущем")
    _check_value(db, r, data.value, when, data.force)
    r.value = data.value
    r.taken_at = when
    r.status = "confirmed"
    r.is_manual = r.recognized_value is None or abs(r.recognized_value - data.value) > 1e-9
    db.commit()
    rsvc.recompute_anomalies(db, r.device)
    db.refresh(r)
    url = settings_store.get_all(db).get("billing_webhook_url", "")
    rsvc.send_to_billing(SessionLocal, r.id, url)
    return rsvc.reading_dict(r)


class CorrectIn(BaseModel):
    value: float = Field(ge=0)
    taken_at: datetime | None = None
    force: bool = False


@router.patch("/readings/{reading_id}")
def correct_reading(reading_id: int, data: CorrectIn, user: User = Depends(api_user), db: Session = Depends(get_db)):
    """Ручная корректировка: исходное (распознанное) значение сохраняется, ставится признак правки."""
    r = _own_reading(db, reading_id, user)
    when = data.taken_at or r.taken_at
    _check_value(db, r, data.value, when, data.force)
    if abs((r.value or 0) - data.value) > 1e-9 or r.value is None:
        r.is_manual = True
    r.value = data.value
    r.taken_at = when
    if r.status == "draft":
        r.status = "confirmed"
    db.commit()
    rsvc.recompute_anomalies(db, r.device)
    db.refresh(r)
    return rsvc.reading_dict(r)


@router.delete("/readings/{reading_id}", status_code=204)
def delete_reading(reading_id: int, user: User = Depends(api_user), db: Session = Depends(get_db)):
    r = _own_reading(db, reading_id, user)
    device = r.device
    if r.photo_path:
        Path(r.photo_path).unlink(missing_ok=True)
    db.delete(r)
    db.commit()
    rsvc.recompute_anomalies(db, device)
    return Response(status_code=204)


@router.get("/readings/{reading_id}/photo")
def reading_photo(reading_id: int, user: User = Depends(api_user), db: Session = Depends(get_db)):
    r = _own_reading(db, reading_id, user)
    if not r.photo_path or not Path(r.photo_path).exists():
        raise HTTPException(404, "Фото не найдено")
    return FileResponse(r.photo_path)


@router.get("/devices/{device_id}/readings")
def device_readings(device_id: int, status: str = "confirmed", user: User = Depends(api_user),
                    db: Session = Depends(get_db)):
    d = get_device(db, device_id, user)
    q = db.query(Reading).filter(Reading.device_id == d.id)
    if status in ("draft", "confirmed"):
        q = q.filter(Reading.status == status)
    rows = q.order_by(Reading.taken_at, Reading.id).all()
    out, prev = [], None
    for r in rows:
        item = rsvc.reading_dict(r)
        if r.status == "confirmed":
            item["consumption"] = None if prev is None else round(r.value - prev, 6)
            prev = r.value
        out.append(item)
    return out


@router.get("/devices/{device_id}/export")
def export_device(device_id: int, format: str = Query("csv", pattern="^(csv|xlsx)$"),
                  user: User = Depends(api_user), db: Session = Depends(get_db)):
    d = get_device(db, device_id, user)
    rows = rsvc.history_rows(db, d)
    info = rsvc.device_info(d)
    try:
        if format == "csv":
            data, mt = export_module.export_csv(info, rows), "text/csv; charset=utf-8"
        else:
            data, mt = export_module.export_xlsx(info, rows), \
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    except NotImplementedError as e:
        raise HTTPException(501, str(e))
    name = f"readings_{d.serial_number}_{datetime.now():%Y%m%d}.{format}"
    return Response(data, media_type=mt, headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------- уведомления об аномалиях ----------

@router.get("/notifications")
def notifications(user: User = Depends(api_user), db: Session = Depends(get_db)):
    q = db.query(Anomaly).join(Device, Device.id == Anomaly.device_id)
    if not user.is_admin:
        q = q.filter(Device.owner_id == user.id)
    items = q.order_by(Anomaly.created_at.desc(), Anomaly.id.desc()).limit(100).all()
    return {
        "unread": sum(1 for a in items if not a.is_read),
        "items": [{
            "id": a.id, "kind": a.kind, "message": a.message, "is_read": a.is_read,
            "device_id": a.device_id, "device": db.get(Device, a.device_id).serial_number,
            "taken_at": a.reading.taken_at.isoformat(timespec="minutes"),
        } for a in items],
    }


@router.post("/notifications/read")
def notifications_read(user: User = Depends(api_user), db: Session = Depends(get_db)):
    q = db.query(Anomaly).join(Device, Device.id == Anomaly.device_id)
    if not user.is_admin:
        q = q.filter(Device.owner_id == user.id)
    for a in q.filter(Anomaly.is_read.is_(False)):
        a.is_read = True
    db.commit()
    return {"ok": True}


# ---------- администрирование ----------

@router.get("/admin/users")
def admin_users(admin: User = Depends(api_admin), db: Session = Depends(get_db)):
    return [{
        "id": u.id, "username": u.username, "full_name": u.full_name, "email": u.email, "role": u.role,
        "is_blocked": u.is_blocked, "devices": len(u.devices), "created_at": u.created_at.isoformat(timespec="minutes"),
    } for u in db.query(User).order_by(User.id)]


class UserPatch(BaseModel):
    role: str | None = None
    is_blocked: bool | None = None


@router.patch("/admin/users/{user_id}")
def admin_patch_user(user_id: int, data: UserPatch, admin: User = Depends(api_admin), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "Пользователь не найден")
    if u.id == admin.id and (data.is_blocked or (data.role and data.role != "admin")):
        raise HTTPException(400, "Нельзя заблокировать себя или снять с себя роль администратора")
    if data.role is not None:
        if data.role not in ("user", "admin"):
            raise HTTPException(400, "Неизвестная роль")
        u.role = data.role
    if data.is_blocked is not None:
        u.is_blocked = data.is_blocked
    db.commit()
    return {"ok": True}


class SettingsIn(BaseModel):
    growth_percent: float = Field(gt=0, le=10000)
    min_interval_days: float = Field(ge=0, le=3650)
    max_interval_days: float = Field(gt=0, le=3650)
    billing_webhook_url: str = ""

    @field_validator("billing_webhook_url")
    @classmethod
    def _url(cls, v):
        v = v.strip()
        if v and not v.startswith(("http://", "https://")):
            raise ValueError("адрес должен начинаться с http:// или https://")
        return v


@router.get("/admin/settings")
def admin_get_settings(admin: User = Depends(api_admin), db: Session = Depends(get_db)):
    return settings_store.get_all(db)


@router.put("/admin/settings")
def admin_put_settings(data: SettingsIn, admin: User = Depends(api_admin), db: Session = Depends(get_db)):
    if data.min_interval_days >= data.max_interval_days:
        raise HTTPException(422, "Минимальный интервал должен быть меньше максимального")
    settings_store.set_many(db, {k: (f"{v:g}" if isinstance(v, float) else v) for k, v in data.model_dump().items()})
    # пороги изменились — пересчитываем аномалии по всем приборам
    for d in db.query(Device):
        rsvc.recompute_anomalies(db, d)
    return settings_store.get_all(db)


def _parse_date(s: str | None, end=False):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        raise HTTPException(400, "Неверный формат даты")
    return d.replace(hour=23, minute=59, second=59) if end and len(s) <= 10 else d


@router.get("/admin/report")
def admin_report(date_from: str | None = None, date_to: str | None = None,
                 admin: User = Depends(api_admin), db: Session = Depends(get_db)):
    return reports.build(db, _parse_date(date_from), _parse_date(date_to, end=True))


@router.get("/admin/report/export")
def admin_report_export(format: str = Query("xlsx", pattern="^(csv|xlsx)$"), date_from: str | None = None,
                        date_to: str | None = None, admin: User = Depends(api_admin), db: Session = Depends(get_db)):
    rep = reports.build(db, _parse_date(date_from), _parse_date(date_to, end=True))
    if format == "csv":
        data, mt = reports.to_csv(rep), "text/csv; charset=utf-8"
    else:
        data, mt = reports.to_xlsx(rep), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    name = f"report_{datetime.now():%Y%m%d}.{format}"
    return Response(data, media_type=mt, headers={"Content-Disposition": f'attachment; filename="{name}"'})

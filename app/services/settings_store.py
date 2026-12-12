from sqlalchemy.orm import Session

from ..config import DEFAULT_SETTINGS
from ..models import Setting
from .contracts import AnomalySettings


def get_all(db: Session) -> dict[str, str]:
    data = dict(DEFAULT_SETTINGS)
    for s in db.query(Setting).all():
        data[s.key] = s.value
    return data


def set_many(db: Session, values: dict[str, str]) -> None:
    for k, v in values.items():
        if k not in DEFAULT_SETTINGS:
            continue
        row = db.get(Setting, k)
        if row is None:
            db.add(Setting(key=k, value=str(v)))
        else:
            row.value = str(v)
    db.commit()


def anomaly_settings(db: Session) -> AnomalySettings:
    s = get_all(db)
    return AnomalySettings(
        growth_percent=float(s["growth_percent"]),
        min_interval_days=float(s["min_interval_days"]),
        max_interval_days=float(s["max_interval_days"]),
    )

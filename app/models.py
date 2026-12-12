"""Модель данных (ORM). Схема БД описана в docs/database.md."""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(128), default="")
    email: Mapped[str | None] = mapped_column(String(128), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16), default="user")  # user | admin
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    devices: Mapped[list["Device"]] = relationship(back_populates="owner", cascade="all, delete-orphan")

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


class Device(Base):
    """Прибор учёта (счётчик)."""
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(16))  # water | electricity
    serial_number: Mapped[str] = mapped_column(String(64))
    location: Mapped[str] = mapped_column(String(256), default="")
    digits_int: Mapped[int] = mapped_column(Integer, default=5)   # разрядность целой части
    digits_frac: Mapped[int] = mapped_column(Integer, default=3)  # разрядность дробной части
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    owner: Mapped[User] = relationship(back_populates="devices")
    readings: Mapped[list["Reading"]] = relationship(back_populates="device", cascade="all, delete-orphan")

    @property
    def unit(self) -> str:
        return "м³" if self.type == "water" else "кВт·ч"

    @property
    def type_title(self) -> str:
        return "Вода" if self.type == "water" else "Электроэнергия"


class Reading(Base):
    """Показание прибора. draft — распознано, но ещё не подтверждено обходчиком."""
    __tablename__ = "readings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft | confirmed
    value: Mapped[float | None] = mapped_column(Float, nullable=True)            # итоговое значение
    recognized_value: Mapped[float | None] = mapped_column(Float, nullable=True)  # исходное (автомат)
    recognized_digits: Mapped[str] = mapped_column(String(32), default="")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False)  # признак ручной правки
    recognition_error: Mapped[str] = mapped_column(Text, default="")
    recognition_boxes: Mapped[str] = mapped_column(Text, default="[]")   # JSON: рамки разрядов на фото
    uncertain_digits: Mapped[str] = mapped_column(String(64), default="[]")  # JSON: индексы неуверенных
    photo_path: Mapped[str] = mapped_column(String(256), default="")
    taken_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    sent_to_billing: Mapped[bool] = mapped_column(Boolean, default=False)

    device: Mapped[Device] = relationship(back_populates="readings")
    anomalies: Mapped[list["Anomaly"]] = relationship(back_populates="reading", cascade="all, delete-orphan")


class Anomaly(Base):
    __tablename__ = "anomalies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reading_id: Mapped[int] = mapped_column(ForeignKey("readings.id", ondelete="CASCADE"), index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # growth | interval | decrease
    message: Mapped[str] = mapped_column(Text)
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    reading: Mapped[Reading] = relationship(back_populates="anomalies")


class Setting(Base):
    """Параметры системы (пороги аномалий и т.п.) в виде ключ-значение."""
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")

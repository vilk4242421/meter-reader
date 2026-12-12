"""Настройки приложения. Все пути можно переопределить переменными окружения."""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
APP_DIR = BASE_DIR / "app"
DATA_DIR = Path(os.environ.get("METER_DATA_DIR", BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
DB_URL = os.environ.get("METER_DB_URL", f"sqlite:///{DATA_DIR / 'app.db'}")
MODEL_PATH = Path(os.environ.get("METER_MODEL_PATH", APP_DIR / "ml" / "digits.onnx"))

MAX_UPLOAD_MB = 15
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/bmp", "image/heic", "image/heif"}

# Значения порогов по умолчанию (администратор меняет их в интерфейсе)
DEFAULT_SETTINGS = {
    "growth_percent": "50",        # допустимый рост суточного потребления, %
    "min_interval_days": "20",     # минимальный интервал между снятиями, дней
    "max_interval_days": "35",     # максимальный интервал между снятиями, дней
    "billing_webhook_url": "",     # адрес внешней системы (биллинга), пусто — выключено
}

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _secret_key() -> str:
    env = os.environ.get("METER_SECRET_KEY")
    if env:
        return env
    path = DATA_DIR / "secret.key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        path.chmod(0o600)
    return path.read_text().strip()


SECRET_KEY = _secret_key()

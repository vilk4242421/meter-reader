"""Пароли (PBKDF2-SHA256) и проверка прав доступа."""
import hashlib
import hmac
import secrets

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .db import get_db
from .models import User

_ITER = 240_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), _ITER)
    return f"pbkdf2_sha256${_ITER}${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, it, salt, h = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(it))
        return hmac.compare_digest(dk.hex(), h)
    except ValueError:
        return False


class NotAuthenticated(Exception):
    """Для HTML-страниц: перенаправление на страницу входа."""


def _user_from_session(request: Request, db: Session) -> User | None:
    uid = request.session.get("user_id")
    if not uid:
        return None
    user = db.get(User, uid)
    if user is None or user.is_blocked:
        request.session.clear()
        return None
    return user


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    return _user_from_session(request, db)


def page_user(request: Request, db: Session = Depends(get_db)) -> User:
    user = _user_from_session(request, db)
    if user is None:
        raise NotAuthenticated()
    return user


def page_admin(user: User = Depends(page_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Доступ только для администратора")
    return user


def api_user(request: Request, db: Session = Depends(get_db)) -> User:
    user = _user_from_session(request, db)
    if user is None:
        raise HTTPException(401, "Требуется авторизация")
    return user


def api_admin(user: User = Depends(api_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Доступ только для администратора")
    return user

"""HTML-страницы интерфейса (серверный рендеринг Jinja2 + JS для интерактивности)."""
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from ..config import APP_DIR
from ..db import get_db
from ..models import Device, User
from ..security import hash_password, optional_user, page_admin, page_user, verify_password

router = APIRouter()
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))


def render(request: Request, name: str, user: User | None, **ctx):
    return templates.TemplateResponse(request, name, {"user": user, **ctx})


# ---------- вход / регистрация ----------

@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, user: User | None = Depends(optional_user)):
    if user:
        return RedirectResponse("/", 303)
    return render(request, "login.html", None)


@router.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    u = db.query(User).filter(User.username == username.strip()).first()
    if u is None or not verify_password(password, u.password_hash):
        return render(request, "login.html", None, error="Неверный логин или пароль", username=username)
    if u.is_blocked:
        return render(request, "login.html", None, error="Учётная запись заблокирована администратором",
                      username=username)
    request.session["user_id"] = u.id
    return RedirectResponse("/", 303)


@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    return render(request, "register.html", None)


@router.post("/register")
def register(request: Request, username: str = Form(...), full_name: str = Form(""), email: str = Form(""),
             password: str = Form(...), password2: str = Form(...), db: Session = Depends(get_db)):
    username = username.strip()
    form = {"username": username, "full_name": full_name, "email": email}
    err = None
    if not (3 <= len(username) <= 64) or not username.replace("_", "").replace(".", "").isalnum():
        err = "Логин: 3–64 символа, буквы, цифры, «_» и «.»"
    elif len(password) < 6:
        err = "Пароль должен быть не короче 6 символов"
    elif password != password2:
        err = "Пароли не совпадают"
    elif db.query(User).filter(User.username == username).first():
        err = "Такой логин уже занят"
    if err:
        return render(request, "register.html", None, error=err, **form)
    u = User(username=username, full_name=full_name.strip(), email=email.strip() or None,
             password_hash=hash_password(password), role="user")
    db.add(u)
    db.commit()
    request.session["user_id"] = u.id
    return RedirectResponse("/", 303)


@router.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", 303)


# ---------- обходчик ----------

@router.get("/", response_class=HTMLResponse)
def index(request: Request, user: User = Depends(page_user)):
    return render(request, "index.html", user)


@router.get("/devices", response_class=HTMLResponse)
def devices_page(request: Request, user: User = Depends(page_user), db: Session = Depends(get_db)):
    """Справочник приборов (страницу реализует ИИ-агент: templates/devices.html, static/js/devices.js)."""
    users = db.query(User).order_by(User.username).all() if user.is_admin else []
    return render(request, "devices.html", user, users=users)


@router.get("/devices/{device_id}", response_class=HTMLResponse)
def device_page(device_id: int, request: Request, user: User = Depends(page_user), db: Session = Depends(get_db)):
    d = db.get(Device, device_id)
    if d is None or (d.owner_id != user.id and not user.is_admin):
        raise HTTPException(404, "Прибор не найден")
    return render(request, "device.html", user, device=d)


@router.get("/notifications", response_class=HTMLResponse)
def notifications_page(request: Request, user: User = Depends(page_user)):
    return render(request, "notifications.html", user)


# ---------- администратор ----------

@router.get("/admin/users", response_class=HTMLResponse)
def admin_users(request: Request, user: User = Depends(page_admin)):
    return render(request, "admin/users.html", user)


@router.get("/admin/settings", response_class=HTMLResponse)
def admin_settings(request: Request, user: User = Depends(page_admin)):
    return render(request, "admin/settings.html", user)


@router.get("/admin/reports", response_class=HTMLResponse)
def admin_reports(request: Request, user: User = Depends(page_admin)):
    return render(request, "admin/reports.html", user)

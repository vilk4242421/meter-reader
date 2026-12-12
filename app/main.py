"""Точка входа веб-приложения «Оцифровка показаний аналоговых счётчиков»."""
import logging
import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from .config import APP_DIR, SECRET_KEY
from .db import Base, SessionLocal, engine
from .models import User
from .routers import api, pages
from .security import NotAuthenticated, hash_password

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("meter")

app = FastAPI(title="Оцифровка показаний счётчиков", version="1.0")
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, session_cookie="meter_session",
                   max_age=14 * 24 * 3600, same_site="lax")
app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")
app.include_router(api.router)
app.include_router(pages.router)


@app.exception_handler(NotAuthenticated)
async def _redirect_login(request: Request, exc: NotAuthenticated):
    return RedirectResponse("/login", 303)


@app.exception_handler(HTTPException)
async def _http_error(request: Request, exc: HTTPException):
    if request.url.path.startswith("/api/"):
        detail = exc.detail
        if isinstance(detail, dict):
            return JSONResponse({"detail": detail.get("message", ""), "code": detail.get("code")},
                                status_code=exc.status_code)
        return JSONResponse({"detail": detail}, status_code=exc.status_code)
    return pages.templates.TemplateResponse(request, "error.html",
                                            {"user": None, "code": exc.status_code, "message": exc.detail},
                                            status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    msgs = []
    for e in exc.errors():
        field = ".".join(str(p) for p in e.get("loc", [])[1:])
        msgs.append(f"{field}: {e.get('msg', '')}".replace("Value error, ", ""))
    return JSONResponse({"detail": "; ".join(msgs) or "Неверные данные"}, status_code=422)


@app.on_event("startup")
def _startup():
    Base.metadata.create_all(engine)
    ensure_admin()


def ensure_admin():
    """Создаёт администратора по умолчанию, если в системе нет ни одного."""
    db = SessionLocal()
    try:
        if db.query(User).filter(User.role == "admin").first() is None:
            login = os.environ.get("METER_ADMIN_LOGIN", "admin")
            password = os.environ.get("METER_ADMIN_PASSWORD", "admin12345")
            u = db.query(User).filter(User.username == login).first()
            if u is None:
                db.add(User(username=login, full_name="Администратор", role="admin",
                            password_hash=hash_password(password)))
            else:
                u.role = "admin"
            db.commit()
            log.info("Создан администратор %s", login)
    finally:
        db.close()


@app.get("/health", response_class=HTMLResponse)
def health():
    return "ok"

"""Сквозные тесты приложения: роли, приборы, загрузка фото, распознавание, правка, история,
исключительные ситуации, администрирование."""
import io
from pathlib import Path

from openpyxl import load_workbook

from conftest import login, register

DATA = Path(__file__).parent / "data"


def test_pages_require_login(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert client.get("/api/devices").status_code == 401


def test_register_validation(client):
    r = client.post("/register", data={"username": "ab", "password": "123", "password2": "123"})
    assert "Логин" in r.text or "Пароль" in r.text


def test_user_cannot_open_admin(client):
    register(client, "walker1")
    assert client.get("/api/admin/users").status_code == 403
    assert client.get("/admin/users").status_code == 403


def test_full_flow(client):
    register(client, "walker2", full_name="Иван Обходчиков")
    # три прибора, правка одного, удаление одного
    ids = []
    for t, sn, loc, di, df in [("water", "W-001", "кв. 1, ГВС", 5, 3), ("water", "W-002", "кв. 1, ХВС", 5, 3),
                               ("electricity", "E-001", "щиток, 2 этаж", 6, 1)]:
        r = client.post("/api/devices", json={"type": t, "serial_number": sn, "location": loc,
                                              "digits_int": di, "digits_frac": df})
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    assert client.post("/api/devices", json={"type": "water", "serial_number": "W-001"}).status_code == 409
    assert client.post("/api/devices", json={"type": "gas", "serial_number": "X"}).status_code == 422
    r = client.put(f"/api/devices/{ids[1]}", json={"type": "water", "serial_number": "W-002", "location": "кухня",
                                                   "digits_int": 5, "digits_frac": 3})
    assert r.json()["location"] == "кухня"
    assert client.delete(f"/api/devices/{ids[1]}").status_code == 204
    assert len(client.get("/api/devices").json()) == 2

    # загрузка фото и распознавание
    dev = ids[0]
    photo = (DATA / "water_demo.jpg").read_bytes()
    r = client.post(f"/api/devices/{dev}/photos", files=[("files", ("m.jpg", photo, "image/jpeg"))],
                    data={"taken_at": "2026-01-10T10:00"})
    assert r.status_code == 200, r.text
    draft = r.json()[0]
    assert draft["status"] == "draft"
    assert draft["recognized_digits"] == "00123.456", draft
    assert draft["recognized_value"] == 123.456
    assert len(draft["boxes"]) == 8

    # ручное выделение области с цифрами (ROI) — по рамкам найденных разрядов
    bx = draft["boxes"]
    x0 = min(b[0] - b[2] / 2 for b in bx)
    x1 = max(b[0] + b[2] / 2 for b in bx)
    y0 = min(b[1] - b[3] / 2 for b in bx)
    y1 = max(b[1] + b[3] / 2 for b in bx)
    r = client.post(f"/api/readings/{draft['id']}/recognize", json={"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0})
    assert r.status_code == 200 and r.json()["recognized_digits"] == "00123.456", r.json()

    # подтверждение с ручной правкой: исходное значение сохраняется
    r = client.post(f"/api/readings/{draft['id']}/confirm", json={"value": 123.5})
    assert r.status_code == 200, r.text
    rd = r.json()
    assert rd["is_manual"] is True and rd["recognized_value"] == 123.456 and rd["value"] == 123.5

    # ещё показания с разными датами
    def add(value, date):
        rr = client.post(f"/api/devices/{dev}/photos", files=[("files", ("m.jpg", photo, "image/jpeg"))],
                         data={"taken_at": date}).json()[0]
        return client.post(f"/api/readings/{rr['id']}/confirm", json={"value": value})

    assert add(133.5, "2026-02-09T10:00").status_code == 200     # 10 за 30 дней
    r = add(163.5, "2026-03-11T10:00")                           # 30 за 30 дней: рост +200%
    assert "growth" in [a["kind"] for a in r.json()["anomalies"]]
    r = add(170.0, "2026-05-20T10:00")                           # пропуск 70 дней
    assert "interval" in [a["kind"] for a in r.json()["anomalies"]]

    # показание меньше предыдущего — сначала предупреждение, потом подтверждение с аномалией
    rr = client.post(f"/api/devices/{dev}/photos", files=[("files", ("m.jpg", photo, "image/jpeg"))],
                     data={"taken_at": "2026-06-15T10:00"}).json()[0]
    r = client.post(f"/api/readings/{rr['id']}/confirm", json={"value": 150.0})
    assert r.status_code == 409 and r.json()["code"] == "less_than_previous"
    r = client.post(f"/api/readings/{rr['id']}/confirm", json={"value": 150.0, "force": True})
    assert "decrease" in [a["kind"] for a in r.json()["anomalies"]]

    hist = client.get(f"/api/devices/{dev}/readings").json()
    assert len(hist) == 5
    assert hist[1]["consumption"] == 10.0

    # ручная корректировка уже сохранённого показания
    r = client.patch(f"/api/readings/{hist[1]['id']}", json={"value": 134.0})
    assert r.json()["is_manual"] is True and r.json()["recognized_value"] == 123.456

    # экспорт
    r = client.get(f"/api/devices/{dev}/export?format=csv")
    assert r.status_code == 200 and "Дата снятия" in r.content.decode("utf-8-sig")
    r = client.get(f"/api/devices/{dev}/export?format=xlsx")
    assert r.status_code == 200
    assert load_workbook(io.BytesIO(r.content)).worksheets[0].max_row >= 6

    # уведомления
    n = client.get("/api/notifications").json()
    assert n["unread"] >= 3
    client.post("/api/notifications/read")
    assert client.get("/api/notifications").json()["unread"] == 0

    # страница прибора и главная открываются
    assert client.get(f"/devices/{dev}").status_code == 200
    assert client.get("/").status_code == 200


def test_unreadable_photo(client):
    register(client, "walker3")
    dev = client.post("/api/devices", json={"type": "water", "serial_number": "Z-1"}).json()["id"]
    # не изображение
    r = client.post(f"/api/devices/{dev}/photos", files=[("files", ("a.jpg", b"not an image", "image/jpeg"))])
    assert r.status_code == 200
    assert r.json()[0]["recognition_error"]
    # изображение без счётчика
    blank = (DATA / "no_meter.jpg").read_bytes()
    r = client.post(f"/api/devices/{dev}/photos", files=[("files", ("b.jpg", blank, "image/jpeg"))])
    item = r.json()[0]
    assert item["recognized_value"] is None and "Не удалось" in item["recognition_error"]
    # ручной ввод при нераспознанном фото -> ручная правка
    r = client.post(f"/api/readings/{item['id']}/confirm", json={"value": 12.0})
    assert r.json()["is_manual"] is True


def test_admin(client):
    register(client, "victim")
    client.get("/logout")
    login(client, "admin", "admin12345")
    users = client.get("/api/admin/users").json()
    victim = [u for u in users if u["username"] == "victim"][0]
    assert client.patch(f"/api/admin/users/{victim['id']}", json={"is_blocked": True}).status_code == 200
    me = [u for u in users if u["username"] == "admin"][0]
    assert client.patch(f"/api/admin/users/{me['id']}", json={"is_blocked": True}).status_code == 400
    s = client.put("/api/admin/settings", json={"growth_percent": 80, "min_interval_days": 25,
                                                "max_interval_days": 40, "billing_webhook_url": ""})
    assert s.status_code == 200 and s.json()["growth_percent"] == "80"
    bad = client.put("/api/admin/settings", json={"growth_percent": 80, "min_interval_days": 50,
                                                  "max_interval_days": 40, "billing_webhook_url": ""})
    assert bad.status_code == 422
    rep = client.get("/api/admin/report").json()
    assert rep["totals"]["devices"] >= 1
    for fmt in ("csv", "xlsx"):
        assert client.get(f"/api/admin/report/export?format={fmt}").status_code == 200
    # админ видит все приборы
    assert len(client.get("/api/devices").json()) >= 3
    client.get("/logout")
    r = client.post("/login", data={"username": "victim", "password": "secret123"})
    assert "заблокирована" in r.text

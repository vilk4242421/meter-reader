"""Приёмочные тесты модулей, которые реализует ИИ-агент opencode при установке.
Запуск: python -m pytest tests/test_agent_modules.py -q
"""
import csv
import io
from datetime import datetime, timedelta

from openpyxl import load_workbook

from app.services.contracts import (EXPORT_COLUMNS, AnomalySettings, DeviceInfo, ExportRow,
                                    ReadingPoint)

T0 = datetime(2026, 1, 1, 10, 0)
S = AnomalySettings(growth_percent=50, min_interval_days=20, max_interval_days=35)


def pts(*pairs):
    return [ReadingPoint(v, T0 + timedelta(days=d)) for d, v in pairs]


# ---------- модуль аномалий ----------

def test_anomaly_none_for_normal_reading():
    from app.services.anomalies import detect_anomalies
    hist = pts((0, 100.0), (30, 110.0))
    assert detect_anomalies(hist, ReadingPoint(120.0, T0 + timedelta(days=60)), S) == []


def test_anomaly_first_reading_has_no_anomalies():
    from app.services.anomalies import detect_anomalies
    assert detect_anomalies([], ReadingPoint(5.0, T0), S) == []


def test_anomaly_decrease():
    from app.services.anomalies import detect_anomalies
    res = detect_anomalies(pts((0, 100.0)), ReadingPoint(90.0, T0 + timedelta(days=30)), S)
    kinds = [a.kind for a in res]
    assert "decrease" in kinds
    assert all(isinstance(a.message, str) and a.message for a in res)


def test_anomaly_interval_too_long_and_too_short():
    from app.services.anomalies import detect_anomalies
    long_ = detect_anomalies(pts((0, 100.0)), ReadingPoint(110.0, T0 + timedelta(days=50)), S)
    short = detect_anomalies(pts((0, 100.0)), ReadingPoint(101.0, T0 + timedelta(days=3)), S)
    assert [a.kind for a in long_] == ["interval"]
    assert [a.kind for a in short] == ["interval"]


def test_anomaly_growth_uses_daily_rate_and_threshold():
    from app.services.anomalies import detect_anomalies
    hist = pts((0, 100.0), (30, 130.0))            # 1.0 в сутки
    big = detect_anomalies(hist, ReadingPoint(190.0, T0 + timedelta(days=60)), S)    # 2.0 в сутки: +100%
    small = detect_anomalies(hist, ReadingPoint(170.0, T0 + timedelta(days=60)), S)  # 1.33 в сутки: +33%
    assert "growth" in [a.kind for a in big]
    assert "growth" not in [a.kind for a in small]
    g = [a for a in big if a.kind == "growth"][0]
    assert g.threshold == 50


def test_anomaly_threshold_is_configurable():
    from app.services.anomalies import detect_anomalies
    hist = pts((0, 100.0), (30, 130.0))
    loose = AnomalySettings(growth_percent=150, min_interval_days=20, max_interval_days=35)
    assert detect_anomalies(hist, ReadingPoint(190.0, T0 + timedelta(days=60)), loose) == []


# ---------- экспорт ----------

DEV = DeviceInfo(id=1, type="water", serial_number="A-123", location="кв. 1", unit="м³")
ROWS = [
    ExportRow(T0, 100.5, 100.5, False, None, []),
    ExportRow(T0 + timedelta(days=30), 110.25, 118.25, True, 9.75, ["Резкий рост потребления"]),
]


def test_export_csv():
    from app.services.export import export_csv
    data = export_csv(DEV, ROWS)
    assert isinstance(data, bytes)
    text = data.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    assert rows[0] == EXPORT_COLUMNS
    assert len([r for r in rows[1:] if any(r)]) == 2
    assert "Резкий рост потребления" in text


def test_export_xlsx():
    from app.services.export import export_xlsx
    data = export_xlsx(DEV, ROWS)
    wb = load_workbook(io.BytesIO(data))
    ws = wb.worksheets[0]
    header = [c.value for c in ws[1]][:len(EXPORT_COLUMNS)]
    assert header == EXPORT_COLUMNS
    values = [[c.value for c in row] for row in ws.iter_rows(min_row=2) if any(c.value is not None for c in row)]
    assert len(values) == 2
    assert float(str(values[1][1]).replace(",", ".")) == 110.25


# ---------- справочник приборов (UI) ----------

def test_devices_page(client):
    from conftest import login
    login(client, "admin", "admin12345")
    r = client.get("/devices")
    assert r.status_code == 200
    html = r.text
    for marker in ['id="device-form"', 'id="devices-table"', 'name="type"', 'name="serial_number"',
                   'name="location"', 'name="digits_int"', 'name="digits_frac"', "/static/js/devices.js"]:
        assert marker in html, marker
    assert "ЗАГОТОВКА" not in html


def test_devices_js(client):
    js = client.get("/static/js/devices.js").text
    assert "ЗАГОТОВКА" not in js
    assert "/api/devices" in js
    for method in ("POST", "PUT", "DELETE"):
        assert method in js, method

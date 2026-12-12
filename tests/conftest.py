import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_tmp = tempfile.mkdtemp(prefix="meter-test-")
os.environ.setdefault("METER_DATA_DIR", _tmp)
os.environ.setdefault("METER_ADMIN_PASSWORD", "admin12345")


@pytest.fixture(scope="session")
def app():
    from app.main import app as fastapi_app
    return fastapi_app


@pytest.fixture()
def client(app):
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        yield c


def login(client, username, password):
    r = client.post("/login", data={"username": username, "password": password}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client


def register(client, username, password="secret123", full_name="Тест"):
    r = client.post("/register", data={"username": username, "password": password, "password2": password,
                                        "full_name": full_name, "email": ""}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client

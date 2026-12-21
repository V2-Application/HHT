"""Shared pytest setup: never touch backend/hht.db; use a fresh temp DB per test."""
import os
import sys
import tempfile
from datetime import datetime

import pytest

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

# Must be set before app/database are imported (load_dotenv never overrides these).
os.environ["JWT_SECRET"] = "test-secret-0123456789-abcdefghijklmnopqrstuvwxyz"
os.environ["HHT_DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="hht_test_"), "session.db")
os.environ.setdefault("APP_TZ", "Asia/Kolkata")
os.environ.pop("FLASK_ENV", None)
os.environ.pop("APP_ENV", None)

import database  # noqa: E402
import app as app_module  # noqa: E402


@pytest.fixture()
def db_file(tmp_path, monkeypatch):
    path = str(tmp_path / "hht_test.db")
    monkeypatch.setenv("HHT_DB_PATH", path)
    monkeypatch.setattr(database, "DB_PATH", path)
    database.init_db(verbose=False)
    return path


@pytest.fixture()
def clock(monkeypatch):
    """Controllable business-time clock: clock.set('2026-01-05 10:00:00')."""
    class Clock:
        now = datetime(2026, 1, 5, 10, 0, 0)

        def set(self, value):
            self.now = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")

    c = Clock()
    monkeypatch.setattr(app_module, "now_local", lambda: c.now)
    return c


@pytest.fixture()
def client(db_file, clock):
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as c:
        yield c


def do_login(client, username, password):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.get_json()
    return {"Authorization": f"Bearer {r.get_json()['data']['token']}"}


@pytest.fixture()
def infra(client):
    return do_login(client, "INFRA_MGR_01", "infra123")


@pytest.fixture()
def tl(client):
    """Team Lead of SEC001 (MSA), user USR002."""
    return do_login(client, "TL_MSA_001", "tl123")


@pytest.fixture()
def tl_floor(client):
    """Team Lead of SEC002 (Floor), user USR003."""
    return do_login(client, "TL_FLOOR_001", "tl123")

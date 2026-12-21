"""Tests for admin_api.py (web dashboard API). Run: .venv/Scripts/python -m pytest tests/test_admin_api.py -q

Relies on tests/conftest.py for: JWT_SECRET / HHT_DB_PATH env, `db_file` (fresh temp DB with
database.DB_PATH monkeypatched + init_db) and `clock` (monkeypatches app.now_local).
"""
import io
import os
import sys

import pytest

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

import database  # noqa: E402
from app import app as flask_app  # noqa: E402
from admin_api import register_admin  # noqa: E402

# Register at import (collection) time: Flask refuses new blueprints once the shared app
# has served a request, and other test modules may use the same app first.
register_admin(flask_app)

TODAY = "2026-01-05"   # conftest clock default: 2026-01-05 10:00 (MO shift)


@pytest.fixture()
def client(db_file, clock):
    assert database.DB_PATH == db_file
    register_admin(flask_app)  # idempotent - no double registration
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as c:
        yield c


def _allocate(client, infra, device_ids, section_id="SEC001", tl_id="USR002", shift="MO"):
    r = client.post("/api/allocations", headers=infra, json={
        "section_id": section_id, "team_lead_id": tl_id, "shift": shift,
        "qty": len(device_ids), "device_ids": device_ids})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def _login(client, username, password):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.get_json()
    return {"Authorization": f"Bearer {r.get_json()['data']['token']}"}


@pytest.fixture()
def infra(client):
    return _login(client, "INFRA_MGR_01", "infra123")


@pytest.fixture()
def tl(client):
    return _login(client, "TL_MSA_001", "tl123")


# ── Access control ──────────────────────────────────────────────────────────
ADMIN_GETS = ["/api/admin/sections", "/api/admin/employees", "/api/admin/users", "/api/admin/devices",
              "/api/admin/devices/DEV001/history", "/api/admin/reports/summary",
              "/api/admin/reports/daily.xlsx"]


@pytest.mark.parametrize("url", ADMIN_GETS)
def test_team_lead_forbidden(client, tl, url):
    r = client.get(url, headers=tl)
    assert r.status_code == 403
    assert r.get_json() == {"success": False, "message": "Unauthorized"}


def test_team_lead_forbidden_on_writes(client, tl):
    assert client.post("/api/admin/employees", json={"emp_code": "X", "name": "X", "section_id": "SEC001"},
                       headers=tl).status_code == 403
    assert client.patch("/api/admin/devices/DEV001/status", json={"status": "LOST"}, headers=tl).status_code == 403
    assert client.post("/api/admin/users/USR002/reset-password", json={"password": "hacked1"},
                       headers=tl).status_code == 403


def test_no_token_401(client):
    assert client.get("/api/admin/devices").status_code == 401


# ── Sections ────────────────────────────────────────────────────────────────
def test_section_crud_and_soft_delete(client, infra):
    r = client.post("/api/admin/sections", json={"name": "Returns Bay", "floor": "GF", "team_lead_id": "USR002"},
                    headers=infra)
    assert r.status_code == 201
    sec = r.get_json()["data"]
    assert sec["id"] == "SEC005" and sec["active"] == 1

    r = client.put(f"/api/admin/sections/{sec['id']}", json={"floor": "Mezzanine"}, headers=infra)
    assert r.get_json()["data"]["floor"] == "Mezzanine"
    assert r.get_json()["data"]["name"] == "Returns Bay"

    bad = client.put(f"/api/admin/sections/{sec['id']}", json={"team_lead_id": "USR001"}, headers=infra)
    assert bad.status_code == 400  # infra manager is not a team lead

    assert client.delete(f"/api/admin/sections/{sec['id']}", headers=infra).status_code == 200
    ids = [s["id"] for s in client.get("/api/admin/sections", headers=infra).get_json()["data"]]
    assert sec["id"] not in ids
    all_ids = [s["id"] for s in client.get("/api/admin/sections?include_inactive=1", headers=infra).get_json()["data"]]
    assert sec["id"] in all_ids
    # existing mobile endpoint hides it too
    assert sec["id"] not in [s["id"] for s in client.get("/api/sections", headers=infra).get_json()["data"]]


# ── Employees ───────────────────────────────────────────────────────────────
def test_employee_crud_and_soft_delete(client, infra):
    r = client.post("/api/admin/employees", json={"emp_code": "EMP2001", "name": "Test Person", "section_id": "SEC002"},
                    headers=infra)
    assert r.status_code == 201
    emp = r.get_json()["data"]
    assert emp["id"] == "EMP011"

    dup = client.post("/api/admin/employees", json={"emp_code": "EMP2001", "name": "Dup", "section_id": "SEC002"},
                      headers=infra)
    assert dup.status_code == 409 and dup.get_json()["success"] is False

    assert client.post("/api/admin/employees", json={"emp_code": "E9", "name": "N", "section_id": "NOPE"},
                       headers=infra).status_code == 400

    r = client.put(f"/api/admin/employees/{emp['id']}", json={"name": "Renamed", "section_id": "SEC003"}, headers=infra)
    assert r.get_json()["data"]["name"] == "Renamed" and r.get_json()["data"]["section_id"] == "SEC003"

    found = client.get("/api/admin/employees?q=Renamed", headers=infra).get_json()["data"]
    assert [e["id"] for e in found] == [emp["id"]]

    assert client.delete(f"/api/admin/employees/{emp['id']}", headers=infra).status_code == 200
    active = client.get("/api/admin/employees", headers=infra).get_json()["data"]
    assert emp["id"] not in [e["id"] for e in active]
    db = database.get_db()
    assert db.execute("SELECT active FROM employees WHERE id=?", (emp["id"],)).fetchone()[0] == 0
    db.close()


def test_cannot_deactivate_employee_holding_device(client, infra, tl):
    _allocate(client, infra, ["DEV006"])
    r = client.post("/api/transactions/issue", headers=tl,
                    json={"device_id": "DEV006", "employee_id": "EMP001", "section_id": "SEC001", "shift": "MO"})
    assert r.status_code == 200, r.get_json()
    r = client.delete("/api/admin/employees/EMP001", headers=infra)
    assert r.status_code == 409 and "HHT-0006" in r.get_json()["message"]


# ── Users / team leads ──────────────────────────────────────────────────────
def test_team_lead_user_crud_password_reset(client, infra):
    r = client.post("/api/admin/users", headers=infra, json={
        "username": "TL_NEW_001", "password": "secret1", "name": "New Lead", "section_id": "SEC004",
        "set_section_lead": True})
    assert r.status_code == 201
    u = r.get_json()["data"]
    assert u["role"] == "TEAM_LEAD" and "password" not in u

    sec = [s for s in client.get("/api/admin/sections", headers=infra).get_json()["data"] if s["id"] == "SEC004"][0]
    assert sec["team_lead_id"] == u["id"]

    assert client.post("/api/admin/users", headers=infra, json={
        "username": "TL_NEW_001", "password": "secret1", "name": "Dup"}).status_code == 409
    assert client.post("/api/admin/users", headers=infra, json={
        "username": "X1", "password": "123", "name": "Short"}).status_code == 400

    users = client.get("/api/admin/users?role=TEAM_LEAD", headers=infra).get_json()["data"]
    assert all("password" not in x for x in users)
    assert u["id"] in [x["id"] for x in users]

    _login(client, "TL_NEW_001", "secret1")
    assert client.post(f"/api/admin/users/{u['id']}/reset-password", json={"password": "newpass9"},
                       headers=infra).status_code == 200
    assert client.post("/api/auth/login", json={"username": "TL_NEW_001", "password": "secret1"}).status_code == 401
    _login(client, "TL_NEW_001", "newpass9")

    r = client.put(f"/api/admin/users/{u['id']}", json={"name": "Lead Renamed"}, headers=infra)
    assert r.get_json()["data"]["name"] == "Lead Renamed"

    assert client.delete(f"/api/admin/users/{u['id']}", headers=infra).status_code == 200
    assert client.post("/api/auth/login", json={"username": "TL_NEW_001", "password": "newpass9"}).status_code == 401


def test_cannot_deactivate_self(client, infra):
    assert client.delete("/api/admin/users/USR001", headers=infra).status_code == 409


# ── Devices ─────────────────────────────────────────────────────────────────
def test_device_search(client, infra):
    d = client.get("/api/admin/devices", headers=infra).get_json()["data"]
    assert d["total"] == 48 and d["status_counts"]["REPAIR"] == 2
    d = client.get("/api/admin/devices?q=HHT-001", headers=infra).get_json()["data"]
    assert {x["device_no"] for x in d["items"]} == {f"HHT-{i:04d}" for i in range(10, 20)}
    d = client.get("/api/admin/devices?q=BAR00000007", headers=infra).get_json()["data"]
    assert [x["id"] for x in d["items"]] == ["DEV007"]
    d = client.get("/api/admin/devices?status=REPAIR,FAULTY", headers=infra).get_json()["data"]
    assert d["total"] == 4
    assert client.get("/api/admin/devices?status=BROKEN", headers=infra).status_code == 400


def test_device_crud_and_status(client, infra):
    r = client.post("/api/admin/devices", json={"device_no": "HHT-0100", "barcode": "BAR00000100"}, headers=infra)
    assert r.status_code == 201 and r.get_json()["data"]["id"] == "DEV049"
    assert client.post("/api/admin/devices", json={"device_no": "HHT-0100", "barcode": "X"},
                       headers=infra).status_code == 409

    r = client.put("/api/admin/devices/DEV049", json={"barcode": "BAR00000101"}, headers=infra)
    assert r.get_json()["data"]["barcode"] == "BAR00000101"

    r = client.patch("/api/admin/devices/DEV049/status", json={"status": "REPAIR"}, headers=infra)
    assert r.status_code == 200 and r.get_json()["data"]["status"] == "REPAIR"
    assert r.get_json()["data"]["previous_status"] == "AVAILABLE"
    assert client.patch("/api/admin/devices/DEV049/status", json={"status": "ISSUED"}, headers=infra).status_code == 400

    # no history -> can be removed
    assert client.delete("/api/admin/devices/DEV049", headers=infra).status_code == 200
    assert client.get("/api/admin/devices/DEV049", headers=infra).status_code == 404


def test_status_change_blocked_while_issued_but_lost_allowed(client, infra, tl):
    alloc = _allocate(client, infra, ["DEV010"])
    # in the TL pool: only LOST may be set
    r = client.patch("/api/admin/devices/DEV010/status", json={"status": "REPAIR"}, headers=infra)
    assert r.status_code == 409 and "pool" in r.get_json()["message"]
    d = client.get("/api/admin/devices/DEV010", headers=infra).get_json()["data"]
    assert d["location"] == "TL_POOL" and d["pool_tl_name"] == "Rajesh Kumar"

    assert client.post("/api/transactions/issue", headers=tl, json={
        "device_id": "DEV010", "employee_id": "EMP002", "section_id": "SEC001", "shift": "MO"}).status_code == 200
    r = client.patch("/api/admin/devices/DEV010/status", json={"status": "AVAILABLE"}, headers=infra)
    assert r.status_code == 409 and "Anitha Devi" in r.get_json()["message"]
    assert client.get("/api/admin/devices?location=WITH_EMPLOYEE", headers=infra).get_json()["data"]["total"] == 1

    r = client.patch("/api/admin/devices/DEV010/status", json={"status": "LOST", "remarks": "not found"},
                     headers=infra)
    assert r.status_code == 200
    assert r.get_json()["data"]["previous_location"] == "WITH_EMPLOYEE"
    db = database.get_db()
    tx = db.execute("SELECT status, exception_flag, remarks FROM transactions WHERE device_id='DEV010'").fetchone()
    pool = db.execute("SELECT returned_at FROM allocation_devices WHERE device_id='DEV010'").fetchone()
    al = db.execute("SELECT status FROM allocations WHERE id=?", (alloc["allocation_id"],)).fetchone()
    dev = db.execute("SELECT status, section_id FROM devices WHERE id='DEV010'").fetchone()
    db.close()
    assert tx["status"] == "MISSING" and tx["exception_flag"] == 1 and "not found" in tx["remarks"]
    assert pool["returned_at"] is not None and al["status"] == "CLOSED"
    assert dev["status"] == "LOST" and dev["section_id"] is None
    # device with history cannot be hard-deleted
    assert client.delete("/api/admin/devices/DEV010", headers=infra).status_code == 409


def test_device_history(client, infra, tl, clock):
    _allocate(client, infra, ["DEV020"])
    clock.set("2026-01-05 10:30:00")
    assert client.post("/api/transactions/issue", headers=tl, json={
        "device_id": "DEV020", "employee_id": "EMP003", "section_id": "SEC001", "shift": "MO"}).status_code == 200
    clock.set("2026-01-05 12:00:00")
    assert client.post("/api/transactions/return", headers=tl, json={
        "device_no": "HHT-0020", "condition": "OK"}).status_code == 200
    clock.set("2026-01-05 14:30:00")
    assert client.post("/api/tl-returns", headers=infra, json={
        "device_no": "HHT-0020", "condition": "OK", "shift": "MO"}).status_code == 200

    h = client.get("/api/admin/devices/DEV020/history", headers=infra).get_json()["data"]
    assert h["device"]["device_no"] == "HHT-0020"
    assert len(h["transactions"]) == 1 and len(h["allocations"]) == 1 and len(h["tl_returns"]) == 1
    kinds = [e["kind"] for e in h["events"]]
    assert sorted(kinds) == sorted(["ALLOCATED", "ISSUED", "RETURNED", "TL_RETURN"])
    ats = [e["at"] for e in h["events"]]
    assert ats == sorted(ats, reverse=True)
    assert kinds[0] == "TL_RETURN" and kinds[-1] == "ALLOCATED"

    assert client.get("/api/admin/devices/NOPE/history", headers=infra).status_code == 404


# ── Reports ─────────────────────────────────────────────────────────────────
def test_xlsx_export(client, infra, tl, clock):
    from openpyxl import load_workbook

    _allocate(client, infra, ["DEV030", "DEV031"])
    assert client.post("/api/transactions/issue", headers=tl, json={
        "device_id": "DEV030", "employee_id": "EMP004", "section_id": "SEC001", "shift": "MO"}).status_code == 200
    clock.set("2026-01-05 15:00:00")          # after the MO shift end (14:00) -> overdue
    r = client.post("/api/alerts/generate", headers=infra)
    assert r.get_json()["data"]["alerts_created"] == 1

    today = TODAY
    r = client.get(f"/api/admin/reports/daily.xlsx?from={today}&to={today}", headers=infra)
    assert r.status_code == 200
    assert r.mimetype == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert "attachment" in r.headers["Content-Disposition"]
    wb = load_workbook(io.BytesIO(r.data))
    assert wb.sheetnames == ["Summary", "Allocations", "Transactions", "TL Returns", "Alerts"]
    assert wb["Allocations"].max_row == 2 and wb["Allocations"]["G2"].value in ("HHT-0030, HHT-0031", "HHT-0031, HHT-0030")
    assert wb["Transactions"]["D2"].value == "HHT-0030" and wb["Transactions"]["L2"].value == "MISSING"
    assert wb["Alerts"].max_row == 2

    s = client.get(f"/api/admin/reports/summary?from={today}", headers=infra).get_json()["data"]
    assert s["allocations"] == 1 and s["devices_allocated"] == 2 and s["missing"] == 1 and s["alerts_open"] == 1


def test_report_validation(client, infra):
    assert client.get("/api/admin/reports/daily.xlsx?from=2026-13-01", headers=infra).status_code == 400
    assert client.get("/api/admin/reports/daily.xlsx?from=2026-02-02&to=2026-02-01", headers=infra).status_code == 400
    assert client.get("/api/admin/reports/daily.xlsx?from=2020-01-01&to=2026-01-01", headers=infra).status_code == 400
    r = client.get("/api/admin/reports/daily.xlsx?from=2001-01-01&to=2001-01-02", headers=infra)
    assert r.status_code == 200  # empty range still yields a workbook


# ── Static dashboard ────────────────────────────────────────────────────────
@pytest.mark.parametrize("url", ["/admin", "/admin/"])
def test_admin_serves_index(client, url):
    r = client.get(url)
    assert r.status_code == 200
    assert b"<!DOCTYPE html>" in r.data[:200] and b"HHT" in r.data
    r.close()


def test_admin_static_assets_and_traversal(client):
    r = client.get("/admin/js/app.js")
    assert r.status_code == 200 and "javascript" in r.mimetype
    r.close()
    assert client.get("/admin/../backend/app.py").status_code == 404
    assert client.get("/admin/nope.css").status_code == 404

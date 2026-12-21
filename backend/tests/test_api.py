"""API tests for app.py. Run: .venv/Scripts/python -m pytest tests/test_api.py -q"""
import json
import sqlite3
from datetime import timedelta

import pytest
from flask_jwt_extended import create_access_token

import app as app_module
import database
from conftest import do_login


def q(db_file, sql, params=()):
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def device_status(db_file, did):
    return q(db_file, "SELECT status FROM devices WHERE id=?", (did,))[0]["status"]


def allocate(client, infra, devices, tl_id="USR002", section="SEC001", shift="MO"):
    r = client.post("/api/allocations", headers=infra, json={
        "section_id": section, "team_lead_id": tl_id, "shift": shift,
        "qty": len(devices), "device_ids": devices})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]["allocation_id"]


def issue(client, hdr, device, emp, section="SEC001", shift="MO"):
    return client.post("/api/transactions/issue", headers=hdr, json={
        "device_id": device, "employee_id": emp, "section_id": section, "shift": shift})


# ── Auth ─────────────────────────────────────────────────────────────────────
def test_login_does_not_leak_password_hash(client):
    r = client.post("/api/auth/login", json={"username": "TL_MSA_001", "password": "tl123"})
    body = r.get_json()
    assert r.status_code == 200 and body["success"]
    user = body["data"]["user"]
    assert "password" not in user
    assert "$2b$" not in json.dumps(body)
    assert user == {"id": "USR002", "username": "TL_MSA_001", "role": "TEAM_LEAD",
                    "name": "Rajesh Kumar", "section_id": "SEC001", "section_name": "MSA Section"}


def test_login_bad_password(client):
    r = client.post("/api/auth/login", json={"username": "TL_MSA_001", "password": "nope"})
    assert r.status_code == 401
    assert r.get_json() == {"success": False, "message": "Invalid credentials"}


def test_jwt_claims_kept(client, tl):
    from flask_jwt_extended import decode_token
    token = tl["Authorization"].split()[1]
    with app_module.app.app_context():
        claims = decode_token(token)
    assert claims["sub"] == "USR002"
    for k in ("role", "name", "section_id", "section_name"):
        assert k in claims


def test_me_and_me_404(client, tl):
    r = client.get("/api/auth/me", headers=tl)
    assert r.status_code == 200 and r.get_json()["data"]["id"] == "USR002"
    with app_module.app.app_context():
        ghost = create_access_token(identity="NOPE", additional_claims={"role": "TEAM_LEAD"})
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {ghost}"})
    assert r.status_code == 404 and r.get_json()["success"] is False


def test_expired_and_invalid_token_401(client):
    with app_module.app.app_context():
        expired = create_access_token(identity="USR001", additional_claims={"role": "INFRA_MANAGER"},
                                      expires_delta=timedelta(seconds=-10))
    r = client.get("/api/sections", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401
    body = r.get_json()
    assert body["success"] is False and "expired" in body["message"].lower()

    r = client.get("/api/sections", headers={"Authorization": "Bearer garbage.token.here"})
    assert r.status_code == 401 and r.get_json()["success"] is False

    r = client.get("/api/sections")
    assert r.status_code == 401 and r.get_json()["success"] is False


def test_token_has_expiry(client, tl):
    from flask_jwt_extended import decode_token
    with app_module.app.app_context():
        claims = decode_token(tl["Authorization"].split()[1])
    assert claims["exp"] - claims["iat"] == 12 * 3600


# ── Role checks ──────────────────────────────────────────────────────────────
def test_role_checks(client, tl, infra):
    r = client.post("/api/allocations", headers=tl, json={})
    assert r.status_code == 403 and r.get_json() == {"success": False, "message": "Unauthorized"}
    assert client.post("/api/tl-returns", headers=tl, json={"device_no": "HHT-0001"}).status_code == 403
    assert client.get("/api/tl-returns/overview", headers=tl).status_code == 403
    assert client.get("/api/dashboard/infra", headers=tl).status_code == 403
    assert client.get("/api/dashboard/tl", headers=infra).status_code == 403
    assert client.post("/api/alerts/generate", headers=tl).status_code == 403


def test_bad_int_is_400(client, infra):
    r = client.get("/api/alerts?resolved=abc", headers=infra)
    assert r.status_code == 400 and r.get_json()["success"] is False
    r = client.post("/api/allocations", headers=infra, json={
        "section_id": "SEC001", "team_lead_id": "USR002", "shift": "MO", "qty": "x", "device_ids": ["DEV001"]})
    assert r.status_code == 400


def test_resolve_unknown_alert_404(client, infra):
    r = client.patch("/api/alerts/does-not-exist/resolve", headers=infra)
    assert r.status_code == 404 and r.get_json()["success"] is False


# ── Full flow ────────────────────────────────────────────────────────────────
def test_allocation_issue_return_tlreturn_closes_allocation(client, infra, tl, db_file):
    alloc_id = allocate(client, infra, ["DEV006", "DEV007"])
    assert device_status(db_file, "DEV006") == "ISSUED"

    # TL dashboard shows both as free in the pool
    d = client.get("/api/dashboard/tl", headers=tl).get_json()["data"]
    assert d["allocated"] == 2 and d["free"] == 2

    r = issue(client, tl, "DEV006", "EMP001")
    assert r.status_code == 200, r.get_json()
    data = r.get_json()["data"]
    assert data["device_no"] == "HHT-0006" and data["emp_code"] == "EMP1042"
    assert data["issue_time"] == "2026-01-05 10:00:00"   # business-time clock

    lookup = client.get("/api/devices/lookup/HHT-0006", headers=tl).get_json()["data"]
    assert lookup["location"] == "WITH_EMPLOYEE"

    # employee return OK -> back into the TL pool, still allocated
    r = client.post("/api/transactions/return", headers=tl, json={"device_no": "HHT-0006", "condition": "OK"})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["data"]["returned_to"] == "TL_POOL"
    assert device_status(db_file, "DEV006") == "ISSUED"
    assert client.get("/api/devices/lookup/HHT-0006", headers=tl).get_json()["data"]["location"] == "TL_POOL"

    # the same device can be issued again from the pool
    assert issue(client, tl, "DEV006", "EMP002").status_code == 200
    # TL return to infra rejected while it is with an employee
    r = client.post("/api/tl-returns", headers=infra, json={"device_no": "HHT-0006"})
    assert r.status_code == 400 and "still issued" in r.get_json()["message"]
    assert client.post("/api/transactions/return", headers=tl,
                       json={"device_no": "HHT-0006", "condition": "FAULTY"}).status_code == 200
    assert device_status(db_file, "DEV006") == "FAULTY"
    # faulty device in pool cannot be issued
    r = issue(client, tl, "DEV006", "EMP003")
    assert r.status_code == 400 and "FAULTY" in r.get_json()["message"]

    # Infra receives both back
    r = client.post("/api/tl-returns", headers=infra, json={"device_no": "HHT-0006", "condition": "FAULTY"})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["data"]["allocation_closed"] is False
    assert r.get_json()["data"]["tl_name"] == "Rajesh Kumar"
    assert q(db_file, "SELECT status FROM allocations WHERE id=?", (alloc_id,))[0]["status"] == "ACTIVE"

    r = client.post("/api/tl-returns", headers=infra, json={"device_no": "HHT-0007", "condition": "OK", "shift": "AF"})
    assert r.status_code == 200
    assert r.get_json()["data"]["allocation_closed"] is True
    assert r.get_json()["data"]["shift"] == "MO"   # allocation shift wins
    assert device_status(db_file, "DEV007") == "AVAILABLE"
    assert device_status(db_file, "DEV006") == "FAULTY"
    a = q(db_file, "SELECT status, closed_at FROM allocations WHERE id=?", (alloc_id,))[0]
    assert a["status"] == "CLOSED" and a["closed_at"]
    tr = q(db_file, "SELECT allocation_id, team_lead_id FROM tl_returns")
    assert {r["allocation_id"] for r in tr} == {alloc_id} and {r["team_lead_id"] for r in tr} == {"USR002"}

    # a returned device is no longer out
    r = client.post("/api/tl-returns", headers=infra, json={"device_no": "HHT-0007"})
    assert r.status_code == 400 and "not out" in r.get_json()["message"]
    # and the TL can no longer issue it
    assert issue(client, tl, "DEV007", "EMP003").status_code == 400


def test_tl_cannot_issue_unallocated_or_other_tls_device(client, infra, tl, tl_floor):
    # store device, not allocated
    r = issue(client, tl, "DEV010", "EMP001")
    assert r.status_code == 400 and "pool" in r.get_json()["message"]
    # device allocated to the Floor TL
    allocate(client, infra, ["DEV011"], tl_id="USR003", section="SEC002")
    r = issue(client, tl, "DEV011", "EMP001")
    assert r.status_code == 400
    # infra may issue straight from store; return OK sends it back to store
    r = issue(client, infra, "DEV010", "EMP001")
    assert r.status_code == 200, r.get_json()
    r = client.post("/api/transactions/return", headers=infra, json={"device_no": "HHT-0010"})
    assert r.get_json()["data"]["returned_to"] == "STORE"
    assert r.get_json()["data"]["device_status"] == "AVAILABLE"


def test_tl_cross_section_rejected(client, infra, tl, tl_floor, db_file):
    allocate(client, infra, ["DEV012"])
    # TL MSA asks for another section in the body
    r = issue(client, tl, "DEV012", "EMP007", section="SEC002")
    assert r.status_code == 403
    # employee from another section even if section_id omitted/own
    r = issue(client, tl, "DEV012", "EMP007", section="SEC001")
    assert r.status_code == 403 and "section" in r.get_json()["message"]
    # body without section_id -> uses TL's own section from the token
    r = client.post("/api/transactions/issue", headers=tl,
                    json={"device_id": "DEV012", "employee_id": "EMP001", "shift": "MO"})
    assert r.status_code == 200, r.get_json()
    # Floor TL cannot return MSA's device
    r = client.post("/api/transactions/return", headers=tl_floor, json={"device_no": "HHT-0012"})
    assert r.status_code == 403
    # Floor TL sees no MSA transactions / employees
    assert client.get("/api/transactions", headers=tl_floor).get_json()["data"] == []
    emps = client.get("/api/employees?section_id=SEC001", headers=tl_floor).get_json()["data"]
    assert emps and all(e["section_id"] == "SEC002" for e in emps)
    txs = client.get("/api/transactions", headers=tl).get_json()["data"]
    assert len(txs) == 1
    tx_id = txs[0]["id"]
    assert client.get(f"/api/transactions/{tx_id}", headers=tl_floor).status_code == 404


def test_duplicate_issue_rejected(client, infra, tl):
    allocate(client, infra, ["DEV020", "DEV021"])
    assert issue(client, tl, "DEV020", "EMP001").status_code == 200
    r = issue(client, tl, "DEV020", "EMP002")
    assert r.status_code == 400 and "already issued" in r.get_json()["message"]
    r = issue(client, tl, "DEV021", "EMP001")
    assert r.status_code == 400 and "already has" in r.get_json()["message"]


def test_issue_validation(client, infra, tl):
    allocate(client, infra, ["DEV022"])
    r = issue(client, tl, "DEV022", "EMP001", shift="XX")
    assert r.status_code == 400
    r = issue(client, tl, "DEV999", "EMP001")
    assert r.status_code == 404
    r = client.post("/api/transactions/issue", headers=tl, data="not json", content_type="application/json")
    assert r.status_code == 400 and r.get_json()["success"] is False


def test_allocation_validation(client, infra):
    # repair device not available
    r = client.post("/api/allocations", headers=infra, json={
        "section_id": "SEC001", "team_lead_id": "USR002", "shift": "MO", "qty": 1, "device_ids": ["DEV002"]})
    assert r.status_code == 400
    # TL of another section
    r = client.post("/api/allocations", headers=infra, json={
        "section_id": "SEC001", "team_lead_id": "USR003", "shift": "MO", "qty": 1, "device_ids": ["DEV030"]})
    assert r.status_code == 400
    # already allocated device; nothing partially written
    allocate(client, infra, ["DEV030"])
    r = client.post("/api/allocations", headers=infra, json={
        "section_id": "SEC001", "team_lead_id": "USR002", "shift": "AF", "qty": 2,
        "device_ids": ["DEV031", "DEV030"]})
    assert r.status_code == 400
    assert client.get("/api/devices/lookup/HHT-0031", headers=infra).get_json()["data"]["status"] == "AVAILABLE"


def test_tl_return_rejects_device_in_store(client, infra, db_file):
    r = client.post("/api/tl-returns", headers=infra, json={"device_no": "HHT-0040"})
    assert r.status_code == 400
    assert q(db_file, "SELECT COUNT(*) c FROM tl_returns")[0]["c"] == 0
    r = client.post("/api/tl-returns", headers=infra, json={"device_no": "HHT-0040", "condition": "BROKEN"})
    assert r.status_code == 400
    allocate(client, infra, ["DEV040"])
    r = client.post("/api/tl-returns", headers=infra, json={"device_no": "HHT-0040", "shift": "ZZ"})
    assert r.status_code == 400


# ── Overview per allocation ──────────────────────────────────────────────────
def test_overview_counts_per_allocation(client, infra):
    a1 = allocate(client, infra, ["DEV013", "DEV014"], shift="MO")
    a2 = allocate(client, infra, ["DEV015", "DEV016", "DEV017"], shift="MO")   # same TL, same day
    for dno in ("HHT-0013", "HHT-0014", "HHT-0015"):
        assert client.post("/api/tl-returns", headers=infra, json={"device_no": dno}).status_code == 200
    rows = {r["allocation_id"]: r for r in
            client.get("/api/tl-returns/overview", headers=infra).get_json()["data"]}
    assert rows[a1]["returned"] == 2 and rows[a1]["pending"] == 0 and rows[a1]["status"] == "DONE"
    assert rows[a1]["allocation_status"] == "CLOSED"
    assert rows[a2]["returned"] == 1 and rows[a2]["pending"] == 2 and rows[a2]["status"] == "ALERT"
    assert set(rows[a2]) >= {"allocation_id", "tl_name", "section_name", "shift", "qty", "returned",
                             "pending", "status"}


# ── Sync ─────────────────────────────────────────────────────────────────────
def test_sync_persists_and_reports_per_item(client, infra, tl, db_file):
    allocate(client, infra, ["DEV018", "DEV019"])
    items = [
        {"type": "ISSUE", "payload": json.dumps({"device_id": "DEV018", "employee_id": "EMP001",
                                                 "section_id": "SEC001", "shift": "MO"})},
        {"type": "ISSUE", "payload": {"device_id": "DEV018", "employee_id": "EMP002",
                                      "section_id": "SEC001", "shift": "MO"}},           # duplicate
        {"type": "RETURN", "payload": {"device_no": "HHT-0018", "condition": "OK"}},
        {"type": "TL_RETURN", "payload": {"device_no": "HHT-0019"}},                     # TL not allowed
        {"type": "BOGUS", "payload": {}},
    ]
    r = client.post("/api/sync", headers=tl, json=items)
    assert r.status_code == 200
    body = r.get_json()
    res = body["data"]
    assert [x["success"] for x in res] == [True, False, True, False, False]
    assert body["synced"] == 2 and body["failed"] == 3
    assert "already issued" in res[1]["message"]
    assert res[3]["code"] == 403
    tx = q(db_file, "SELECT status, employee_id FROM transactions")
    assert len(tx) == 1 and tx[0]["status"] == "RETURNED" and tx[0]["employee_id"] == "EMP001"

    # infra may TL_RETURN via sync; persisted
    r = client.post("/api/sync", headers=infra, json={"items": [
        {"type": "TL_RETURN", "payload": {"device_no": "HHT-0019"}}]})
    assert r.get_json()["data"][0]["success"] is True
    assert device_status(db_file, "DEV019") == "AVAILABLE"

    assert client.post("/api/sync", headers=tl, json={"x": 1}).status_code == 400


# ── Alerts ───────────────────────────────────────────────────────────────────
def test_alerts_only_after_shift_end(client, infra, tl, clock, db_file):
    clock.set("2026-01-05 09:00:00")
    allocate(client, infra, ["DEV025", "DEV026"])
    assert issue(client, tl, "DEV025", "EMP001", shift="MO").status_code == 200

    clock.set("2026-01-05 13:59:00")
    r = client.post("/api/alerts/generate", headers=infra)
    assert r.get_json()["data"]["alerts_created"] == 0

    clock.set("2026-01-05 14:00:00")
    r = client.post("/api/alerts/generate", headers=infra)
    assert r.get_json()["data"]["alerts_created"] == 1
    # no duplicates
    r = client.post("/api/alerts/generate", headers=infra)
    assert r.get_json()["data"]["alerts_created"] == 0
    assert q(db_file, "SELECT status FROM transactions")[0]["status"] == "MISSING"
    alerts = client.get("/api/alerts", headers=tl).get_json()["data"]
    assert len(alerts) == 1 and alerts[0]["created_at"] == "2026-01-05 14:00:00"
    assert client.get("/api/alerts/summary", headers=tl).get_json()["data"]["critical"] == 1

    # MISSING device still counts as out: can't be re-issued
    assert issue(client, tl, "DEV025", "EMP002").status_code == 400
    # late return closes the transaction and resolves the alert
    r = client.post("/api/transactions/return", headers=tl, json={"device_no": "HHT-0025"})
    assert r.status_code == 200
    t = q(db_file, "SELECT status, exception_flag FROM transactions")[0]
    assert t["status"] == "RETURNED" and t["exception_flag"] == 1
    assert client.get("/api/alerts/summary", headers=infra).get_json()["data"]["critical"] == 0


def test_alerts_scoped_for_other_tl(client, infra, tl, tl_floor, clock):
    clock.set("2026-01-05 09:00:00")
    allocate(client, infra, ["DEV027"])
    issue(client, tl, "DEV027", "EMP001")
    clock.set("2026-01-06 09:00:00")      # previous date -> overdue
    assert client.post("/api/alerts/generate", headers=infra).get_json()["data"]["alerts_created"] == 1
    assert client.get("/api/alerts", headers=tl_floor).get_json()["data"] == []


def test_night_shift_crosses_midnight(client, infra, tl, clock, db_file):
    clock.set("2026-01-05 22:30:00")
    allocate(client, infra, ["DEV028", "DEV029"], shift="NT")
    assert issue(client, tl, "DEV028", "EMP001", shift="NT").status_code == 200
    clock.set("2026-01-06 01:00:00")          # after midnight: still the 5th's night shift
    assert issue(client, tl, "DEV029", "EMP002", shift="NT").status_code == 200
    dates = {r["date"] for r in q(db_file, "SELECT date FROM transactions")}
    assert dates == {"2026-01-05"}
    # default date filter after midnight still shows the night shift
    assert len(client.get("/api/transactions", headers=tl).get_json()["data"]) == 2
    assert client.post("/api/alerts/generate", headers=infra).get_json()["data"]["alerts_created"] == 0
    clock.set("2026-01-06 05:59:59")
    assert client.post("/api/alerts/generate", headers=infra).get_json()["data"]["alerts_created"] == 0
    clock.set("2026-01-06 06:00:00")
    assert client.post("/api/alerts/generate", headers=infra).get_json()["data"]["alerts_created"] == 2


def test_shift_end_configurable(monkeypatch):
    from datetime import datetime, time
    monkeypatch.setitem(app_module.SHIFT_END, "MO", time(15, 30))
    assert app_module.shift_deadline("2026-01-05", "MO") == datetime(2026, 1, 5, 15, 30)
    assert app_module.shift_deadline("2026-01-05", "NT") == datetime(2026, 1, 6, 6, 0)
    assert app_module.shift_deadline("2026-01-05", "AF") == datetime(2026, 1, 5, 22, 0)


def test_business_timezone_is_used(monkeypatch):
    from datetime import datetime, timezone
    # real clock: now_local must be IST wall time (UTC+5:30)
    utc = datetime.now(timezone.utc).replace(tzinfo=None)
    diff = app_module.now_local() - utc
    assert abs(diff.total_seconds() - 5.5 * 3600) < 120


# ── DB path / migration ──────────────────────────────────────────────────────
def test_db_path_is_temp(db_file):
    assert database.DB_PATH == db_file
    assert not database.DB_PATH.endswith(("backend\\hht.db", "backend/hht.db"))


OLD_SCHEMA = """
CREATE TABLE users (id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
  role TEXT NOT NULL, name TEXT NOT NULL, section_id TEXT, active INTEGER DEFAULT 1, created_at TEXT);
CREATE TABLE sections (id TEXT PRIMARY KEY, name TEXT NOT NULL, floor TEXT, team_lead_id TEXT, active INTEGER DEFAULT 1);
CREATE TABLE employees (id TEXT PRIMARY KEY, emp_code TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  section_id TEXT NOT NULL, active INTEGER DEFAULT 1);
CREATE TABLE devices (id TEXT PRIMARY KEY, device_no TEXT UNIQUE NOT NULL, barcode TEXT UNIQUE NOT NULL,
  status TEXT NOT NULL DEFAULT 'AVAILABLE', section_id TEXT, created_at TEXT);
CREATE TABLE allocations (id TEXT PRIMARY KEY, doc_no TEXT UNIQUE NOT NULL, date TEXT NOT NULL,
  shift TEXT NOT NULL, section_id TEXT NOT NULL, team_lead_id TEXT NOT NULL, qty INTEGER NOT NULL,
  allocated_by TEXT NOT NULL, allocated_at TEXT NOT NULL, status TEXT DEFAULT 'ACTIVE');
CREATE TABLE allocation_devices (allocation_id TEXT NOT NULL, device_id TEXT NOT NULL,
  PRIMARY KEY(allocation_id, device_id));
CREATE TABLE transactions (id TEXT PRIMARY KEY, doc_no TEXT UNIQUE NOT NULL, date TEXT NOT NULL,
  shift TEXT NOT NULL, device_id TEXT NOT NULL, employee_id TEXT NOT NULL, section_id TEXT NOT NULL,
  issued_by TEXT NOT NULL, issue_time TEXT NOT NULL, return_time TEXT, return_by TEXT,
  status TEXT DEFAULT 'ISSUED', condition TEXT, remarks TEXT, exception_flag INTEGER DEFAULT 0);
CREATE TABLE tl_returns (id TEXT PRIMARY KEY, doc_no TEXT UNIQUE NOT NULL, date TEXT NOT NULL,
  shift TEXT NOT NULL, device_id TEXT NOT NULL, team_lead_id TEXT NOT NULL, section_id TEXT NOT NULL,
  received_by TEXT NOT NULL, return_time TEXT NOT NULL, condition TEXT DEFAULT 'OK');
CREATE TABLE alerts (id TEXT PRIMARY KEY, type TEXT NOT NULL, title TEXT NOT NULL, message TEXT NOT NULL,
  entity_id TEXT, section_id TEXT, resolved INTEGER DEFAULT 0, created_at TEXT, resolved_at TEXT);
INSERT INTO users VALUES('USR001','INFRA_MGR_01','x','INFRA_MANAGER','Infra',NULL,1,NULL);
INSERT INTO users VALUES('USR002','TL_MSA_001','x','TEAM_LEAD','TL',  'SEC001',1,NULL);
INSERT INTO sections VALUES('SEC001','MSA',NULL,'USR002',1);
INSERT INTO devices VALUES('D1','HHT-1','B1','AVAILABLE',NULL,NULL);
INSERT INTO devices VALUES('D2','HHT-2','B2','ISSUED','SEC001',NULL);
INSERT INTO devices VALUES('D3','HHT-3','B3','AVAILABLE',NULL,NULL);
INSERT INTO allocations VALUES('A1','DOC1','2026-01-01','MO','SEC001','USR002',2,'USR001','2026-01-01 03:00:00','ACTIVE');
INSERT INTO allocation_devices VALUES('A1','D1');
INSERT INTO allocation_devices VALUES('A1','D3');
INSERT INTO tl_returns VALUES('R1','RDOC1','2026-01-01','MO','D1','USR002','SEC001','USR001','2026-01-01 10:00:00','OK');
INSERT INTO allocations VALUES('A2','DOC2','2026-01-02','MO','SEC001','USR002',1,'USR001','2026-01-02 03:00:00','ACTIVE');
INSERT INTO allocation_devices VALUES('A2','D2');
"""


def test_migration_on_old_schema(tmp_path, monkeypatch):
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.executescript(OLD_SCHEMA)
    conn.commit(); conn.close()
    monkeypatch.setattr(database, "DB_PATH", path)
    database.init_db(verbose=False)
    database.init_db(verbose=False)       # idempotent

    cols = {r["name"] for r in q(path, "PRAGMA table_info(allocation_devices)")}
    assert "returned_at" in cols
    assert "allocation_id" in {r["name"] for r in q(path, "PRAGMA table_info(tl_returns)")}
    ad = {(r["allocation_id"], r["device_id"]): r["returned_at"] for r in q(path, "SELECT * FROM allocation_devices")}
    assert ad[("A1", "D1")] == "2026-01-01 10:00:00"     # linked to its TL return
    assert ad[("A1", "D3")] is not None                  # already back in store (old behaviour)
    assert ad[("A2", "D2")] is None                      # still out with TL
    assert q(path, "SELECT allocation_id FROM tl_returns WHERE id='R1'")[0]["allocation_id"] == "A1"
    st = {r["id"]: r["status"] for r in q(path, "SELECT id, status FROM allocations")}
    assert st == {"A1": "CLOSED", "A2": "ACTIVE"}
    # existing users kept, no re-seed
    assert q(path, "SELECT COUNT(*) c FROM users")[0]["c"] == 2

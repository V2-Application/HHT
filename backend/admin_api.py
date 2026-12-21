"""
HHT — Admin API + web dashboard host (DC IT Infra Manager only)

Adds what the mobile API in app.py lacks for a desktop dashboard:
  * master data CRUD (sections, employees, users / team leads, devices) with soft delete
  * device status changes (AVAILABLE / REPAIR / FAULTY / LOST)
  * device register search and per-device history
  * Excel (.xlsx) export of a date range
  * static hosting of the web/ dashboard at /admin

Wire it in app.py with:   from admin_api import register_admin; register_admin(app)
"""

import io
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from functools import wraps

import bcrypt
from flask import Blueprint, jsonify, request, send_file, send_from_directory, abort
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required

import database

admin_bp = Blueprint("admin", __name__)

WEB_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))

DEVICE_STATUSES = ("AVAILABLE", "ISSUED", "REPAIR", "FAULTY", "LOST")
SETTABLE_STATUSES = ("AVAILABLE", "REPAIR", "FAULTY", "LOST")   # ISSUED only via allocation/issue flows
ROLES = ("INFRA_MANAGER", "TEAM_LEAD")
MIN_PASSWORD_LEN = 6
MAX_REPORT_DAYS = 366


# ─── Helpers ─────────────────────────────────────────────────────────────────
def _db():
    # Resolved at call time so tests can monkeypatch database.DB_PATH / database.get_db.
    return database.get_db()


def _app_attr(name):
    """Late-bound helper from app.py (business time zone etc.) without importing it at load time."""
    mod = sys.modules.get("app") or sys.modules.get("__main__")
    return getattr(mod, name, None)


def _now_local():
    """Naive wall-clock time in the business zone - same convention as app.py's stored timestamps."""
    fn = _app_attr("now_local")
    if callable(fn):
        return fn()
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(os.getenv("APP_TZ", "Asia/Kolkata"))
    except Exception:
        tz = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(tz).replace(tzinfo=None)


def _now():
    return _now_local().strftime("%Y-%m-%d %H:%M:%S")


def _business_today():
    fn = _app_attr("today")
    return fn() if callable(fn) else _now_local().date().isoformat()


def _has_column(db, table, col):
    return any(r["name"] == col for r in db.execute(f"PRAGMA table_info({table})"))


def _rows(rows):
    return [dict(r) for r in rows]


def ok(data=None, message="Success", code=200):
    r = {"success": True, "message": message}
    if data is not None:
        r["data"] = data
    return jsonify(r), code


def err(message, code=400):
    return jsonify({"success": False, "message": message}), code


def infra_required(fn):
    @wraps(fn)
    @jwt_required()
    def wrapper(*args, **kwargs):
        if get_jwt().get("role") != "INFRA_MANAGER":
            return err("Unauthorized", 403)
        return fn(*args, **kwargs)
    return wrapper


def _body():
    return request.get_json(silent=True) or {}


def _str(v):
    return v.strip() if isinstance(v, str) else v


def _flag(name):
    return request.args.get(name, "").lower() in ("1", "true", "yes")


def _next_id(db, table, prefix, width=3):
    """Next sequential id in the seed style (SEC005, EMP011, USR006, DEV049)."""
    rows = db.execute(f"SELECT id FROM {table} WHERE id LIKE ?", (prefix + "%",)).fetchall()
    nums = [int(m.group(1)) for r in rows if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", r["id"]))]
    return f"{prefix}{(max(nums) + 1 if nums else 1):0{width}d}"


def _exists(db, table, id_, active_only=False):
    q = f"SELECT 1 FROM {table} WHERE id=?" + (" AND active=1" if active_only else "")
    return db.execute(q, (id_,)).fetchone() is not None


def _parse_date(s, name):
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a date in YYYY-MM-DD format")


# ─────────────────────────────────────────────────────────────────────────────
# SECTIONS
# ─────────────────────────────────────────────────────────────────────────────
@admin_bp.route("/api/admin/sections", methods=["GET"])
@infra_required
def list_sections():
    db = _db()
    q = ("SELECT s.*, u.name AS tl_name, u.username AS tl_username, "
         "(SELECT COUNT(*) FROM employees e WHERE e.section_id=s.id AND e.active=1) AS employee_count, "
         "(SELECT COUNT(*) FROM devices d WHERE d.section_id=s.id) AS device_count "
         "FROM sections s LEFT JOIN users u ON u.id=s.team_lead_id")
    if not _flag("include_inactive"):
        q += " WHERE s.active=1"
    rows = db.execute(q + " ORDER BY s.active DESC, s.name").fetchall()
    db.close()
    return ok(_rows(rows))


def _validate_tl(db, tl_id):
    if not tl_id:
        return None
    row = db.execute("SELECT role FROM users WHERE id=?", (tl_id,)).fetchone()
    if not row:
        return "Team lead not found"
    if row["role"] != "TEAM_LEAD":
        return "team_lead_id must refer to a TEAM_LEAD user"
    return None


@admin_bp.route("/api/admin/sections", methods=["POST"])
@infra_required
def create_section():
    b = _body()
    name, floor, tl_id = _str(b.get("name")), _str(b.get("floor")), _str(b.get("team_lead_id")) or None
    if not name:
        return err("name is required")
    db = _db()
    try:
        problem = _validate_tl(db, tl_id)
        if problem:
            return err(problem)
        sid = _str(b.get("id")) or _next_id(db, "sections", "SEC")
        db.execute("INSERT INTO sections(id,name,floor,team_lead_id,active) VALUES(?,?,?,?,1)",
                   (sid, name, floor, tl_id))
        db.commit()
        row = db.execute("SELECT * FROM sections WHERE id=?", (sid,)).fetchone()
        return ok(dict(row), "Section created", 201)
    except sqlite3.IntegrityError as e:
        return err(f"Could not create section: {e}", 409)
    finally:
        db.close()


@admin_bp.route("/api/admin/sections/<sid>", methods=["PUT", "PATCH"])
@infra_required
def update_section(sid):
    b = _body()
    db = _db()
    try:
        cur = db.execute("SELECT * FROM sections WHERE id=?", (sid,)).fetchone()
        if not cur:
            return err("Section not found", 404)
        name = _str(b.get("name", cur["name"]))
        if not name:
            return err("name cannot be empty")
        floor = _str(b.get("floor", cur["floor"]))
        tl_id = _str(b.get("team_lead_id", cur["team_lead_id"])) or None
        active = 1 if b.get("active", cur["active"]) in (1, True, "1", "true") else 0
        problem = _validate_tl(db, tl_id)
        if problem:
            return err(problem)
        db.execute("UPDATE sections SET name=?, floor=?, team_lead_id=?, active=? WHERE id=?",
                   (name, floor, tl_id, active, sid))
        db.commit()
        return ok(dict(db.execute("SELECT * FROM sections WHERE id=?", (sid,)).fetchone()), "Section updated")
    finally:
        db.close()


@admin_bp.route("/api/admin/sections/<sid>", methods=["DELETE"])
@infra_required
def deactivate_section(sid):
    db = _db()
    try:
        if not _exists(db, "sections", sid):
            return err("Section not found", 404)
        db.execute("UPDATE sections SET active=0 WHERE id=?", (sid,))
        db.commit()
        return ok({"id": sid, "active": 0}, "Section deactivated")
    finally:
        db.close()


# ─────────────────────────────────────────────────────────────────────────────
# EMPLOYEES
# ─────────────────────────────────────────────────────────────────────────────
@admin_bp.route("/api/admin/employees", methods=["GET"])
@infra_required
def list_employees():
    q = ("SELECT e.*, s.name AS section_name, "
         "(SELECT d.device_no FROM transactions t JOIN devices d ON d.id=t.device_id "
         " WHERE t.employee_id=e.id AND t.status IN ('ISSUED','MISSING') ORDER BY t.issue_time DESC LIMIT 1) AS holding_device "
         "FROM employees e LEFT JOIN sections s ON s.id=e.section_id WHERE 1=1")
    params = []
    if not _flag("include_inactive"):
        q += " AND e.active=1"
    if request.args.get("section_id"):
        q += " AND e.section_id=?"; params.append(request.args["section_id"])
    if request.args.get("q"):
        like = f"%{request.args['q'].strip()}%"
        q += " AND (e.name LIKE ? OR e.emp_code LIKE ?)"; params += [like, like]
    db = _db()
    rows = db.execute(q + " ORDER BY e.active DESC, e.name", params).fetchall()
    db.close()
    return ok(_rows(rows))


@admin_bp.route("/api/admin/employees", methods=["POST"])
@infra_required
def create_employee():
    b = _body()
    code, name, sec = _str(b.get("emp_code")), _str(b.get("name")), _str(b.get("section_id"))
    if not all([code, name, sec]):
        return err("emp_code, name and section_id are required")
    db = _db()
    try:
        if not _exists(db, "sections", sec):
            return err("Section not found")
        if db.execute("SELECT 1 FROM employees WHERE emp_code=?", (code,)).fetchone():
            return err(f"Employee code {code} already exists", 409)
        eid = _str(b.get("id")) or _next_id(db, "employees", "EMP")
        db.execute("INSERT INTO employees(id,emp_code,name,section_id,active) VALUES(?,?,?,?,1)",
                   (eid, code, name, sec))
        db.commit()
        return ok(dict(db.execute("SELECT * FROM employees WHERE id=?", (eid,)).fetchone()),
                  "Employee created", 201)
    except sqlite3.IntegrityError as e:
        return err(f"Could not create employee: {e}", 409)
    finally:
        db.close()


@admin_bp.route("/api/admin/employees/<eid>", methods=["PUT", "PATCH"])
@infra_required
def update_employee(eid):
    b = _body()
    db = _db()
    try:
        cur = db.execute("SELECT * FROM employees WHERE id=?", (eid,)).fetchone()
        if not cur:
            return err("Employee not found", 404)
        code = _str(b.get("emp_code", cur["emp_code"]))
        name = _str(b.get("name", cur["name"]))
        sec = _str(b.get("section_id", cur["section_id"]))
        active = 1 if b.get("active", cur["active"]) in (1, True, "1", "true") else 0
        if not all([code, name, sec]):
            return err("emp_code, name and section_id cannot be empty")
        if not _exists(db, "sections", sec):
            return err("Section not found")
        dup = db.execute("SELECT 1 FROM employees WHERE emp_code=? AND id<>?", (code, eid)).fetchone()
        if dup:
            return err(f"Employee code {code} already exists", 409)
        db.execute("UPDATE employees SET emp_code=?, name=?, section_id=?, active=? WHERE id=?",
                   (code, name, sec, active, eid))
        db.commit()
        return ok(dict(db.execute("SELECT * FROM employees WHERE id=?", (eid,)).fetchone()), "Employee updated")
    finally:
        db.close()


@admin_bp.route("/api/admin/employees/<eid>", methods=["DELETE"])
@infra_required
def deactivate_employee(eid):
    db = _db()
    try:
        if not _exists(db, "employees", eid):
            return err("Employee not found", 404)
        holding = db.execute(
            "SELECT d.device_no FROM transactions t JOIN devices d ON d.id=t.device_id "
            "WHERE t.employee_id=? AND t.status IN ('ISSUED','MISSING') LIMIT 1", (eid,)).fetchone()
        if holding:
            return err(f"Employee still holds {holding['device_no']}; return it first", 409)
        db.execute("UPDATE employees SET active=0 WHERE id=?", (eid,))
        db.commit()
        return ok({"id": eid, "active": 0}, "Employee deactivated")
    finally:
        db.close()


# ─────────────────────────────────────────────────────────────────────────────
# USERS (team leads and infra managers)
# ─────────────────────────────────────────────────────────────────────────────
USER_COLS = "u.id, u.username, u.role, u.name, u.section_id, u.active, u.created_at"


def _get_user(db, uid):
    row = db.execute(f"SELECT {USER_COLS}, s.name AS section_name FROM users u "
                     "LEFT JOIN sections s ON s.id=u.section_id WHERE u.id=?", (uid,)).fetchone()
    return dict(row) if row else None


def _hash(pw):
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


@admin_bp.route("/api/admin/users", methods=["GET"])
@infra_required
def list_users():
    q = (f"SELECT {USER_COLS}, s.name AS section_name, "
         "(SELECT GROUP_CONCAT(s2.name, ', ') FROM sections s2 WHERE s2.team_lead_id=u.id AND s2.active=1) AS leads_sections "
         "FROM users u LEFT JOIN sections s ON s.id=u.section_id WHERE 1=1")
    params = []
    role = request.args.get("role")
    if role:
        q += " AND u.role=?"; params.append(role)
    if not _flag("include_inactive"):
        q += " AND u.active=1"
    if request.args.get("section_id"):
        q += " AND u.section_id=?"; params.append(request.args["section_id"])
    db = _db()
    rows = db.execute(q + " ORDER BY u.active DESC, u.role, u.name", params).fetchall()
    db.close()
    return ok(_rows(rows))


@admin_bp.route("/api/admin/users", methods=["POST"])
@infra_required
def create_user():
    b = _body()
    username, name = _str(b.get("username")), _str(b.get("name"))
    password = b.get("password") or ""
    role = _str(b.get("role")) or "TEAM_LEAD"
    sec = _str(b.get("section_id")) or None
    if not all([username, name, password]):
        return err("username, name and password are required")
    if role not in ROLES:
        return err("role must be INFRA_MANAGER or TEAM_LEAD")
    if len(password) < MIN_PASSWORD_LEN:
        return err(f"password must be at least {MIN_PASSWORD_LEN} characters")
    db = _db()
    try:
        if sec and not _exists(db, "sections", sec):
            return err("Section not found")
        if db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            return err(f"Username {username} already exists", 409)
        uid = _next_id(db, "users", "USR")
        db.execute("INSERT INTO users(id,username,password,role,name,section_id,active) VALUES(?,?,?,?,?,?,1)",
                   (uid, username, _hash(password), role, name, sec))
        if role == "TEAM_LEAD" and sec and b.get("set_section_lead"):
            db.execute("UPDATE sections SET team_lead_id=? WHERE id=?", (uid, sec))
        db.commit()
        return ok(_get_user(db, uid), "User created", 201)
    except sqlite3.IntegrityError as e:
        return err(f"Could not create user: {e}", 409)
    finally:
        db.close()


@admin_bp.route("/api/admin/users/<uid>", methods=["PUT", "PATCH"])
@infra_required
def update_user(uid):
    b = _body()
    db = _db()
    try:
        cur = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not cur:
            return err("User not found", 404)
        name = _str(b.get("name", cur["name"]))
        sec = _str(b.get("section_id", cur["section_id"])) or None
        active = 1 if b.get("active", cur["active"]) in (1, True, "1", "true") else 0
        if not name:
            return err("name cannot be empty")
        if sec and not _exists(db, "sections", sec):
            return err("Section not found")
        if uid == get_jwt_identity() and not active:
            return err("You cannot deactivate your own account", 409)
        db.execute("UPDATE users SET name=?, section_id=?, active=? WHERE id=?", (name, sec, active, uid))
        if cur["role"] == "TEAM_LEAD" and sec and b.get("set_section_lead"):
            db.execute("UPDATE sections SET team_lead_id=? WHERE id=?", (uid, sec))
        db.commit()
        return ok(_get_user(db, uid), "User updated")
    finally:
        db.close()


@admin_bp.route("/api/admin/users/<uid>", methods=["DELETE"])
@infra_required
def deactivate_user(uid):
    if uid == get_jwt_identity():
        return err("You cannot deactivate your own account", 409)
    db = _db()
    try:
        if not _exists(db, "users", uid):
            return err("User not found", 404)
        db.execute("UPDATE users SET active=0 WHERE id=?", (uid,))
        db.commit()
        return ok({"id": uid, "active": 0}, "User deactivated")
    finally:
        db.close()


@admin_bp.route("/api/admin/users/<uid>/reset-password", methods=["POST"])
@infra_required
def reset_password(uid):
    pw = _body().get("password") or ""
    if len(pw) < MIN_PASSWORD_LEN:
        return err(f"password must be at least {MIN_PASSWORD_LEN} characters")
    db = _db()
    try:
        if not _exists(db, "users", uid):
            return err("User not found", 404)
        db.execute("UPDATE users SET password=? WHERE id=?", (_hash(pw), uid))
        db.commit()
        return ok({"id": uid}, "Password reset")
    finally:
        db.close()


# ─────────────────────────────────────────────────────────────────────────────
# DEVICES
# ─────────────────────────────────────────────────────────────────────────────
# One row per device with where it physically is (same model as app.py):
#   WITH_EMPLOYEE  open transaction (ISSUED or MISSING)
#   TL_POOL        open allocation_devices row (returned_at IS NULL)
#   STORE          otherwise
_DEVICE_INNER = (
    "SELECT d.*, s.name AS section_name, "
    "ot.id AS open_tx_id, ot.status AS open_tx_status, "
    "ot.employee_id AS holder_employee_id, e.name AS holder_name, e.emp_code AS holder_emp_code, "
    "ot.issue_time AS holder_since, "
    "pa.id AS pool_allocation_id, pa.doc_no AS pool_doc_no, pa.team_lead_id AS pool_tl_id, ptl.name AS pool_tl_name, "
    "CASE WHEN ot.id IS NOT NULL THEN 'WITH_EMPLOYEE' WHEN pa.id IS NOT NULL THEN 'TL_POOL' ELSE 'STORE' END AS location, "
    "(SELECT MAX(x) FROM (SELECT MAX(COALESCE(t2.return_time, t2.issue_time)) AS x FROM transactions t2 WHERE t2.device_id=d.id "
    "  UNION ALL SELECT MAX(a2.allocated_at) FROM allocations a2 JOIN allocation_devices ad2 ON ad2.allocation_id=a2.id WHERE ad2.device_id=d.id "
    "  UNION ALL SELECT MAX(r2.return_time) FROM tl_returns r2 WHERE r2.device_id=d.id)) AS last_activity "
    "FROM devices d LEFT JOIN sections s ON s.id=d.section_id "
    "LEFT JOIN transactions ot ON ot.id=(SELECT t.id FROM transactions t WHERE t.device_id=d.id "
    "  AND t.status IN ('ISSUED','MISSING') ORDER BY t.issue_time DESC LIMIT 1) "
    "LEFT JOIN employees e ON e.id=ot.employee_id "
    "LEFT JOIN allocations pa ON pa.id=(SELECT a.id FROM allocation_devices ad JOIN allocations a ON a.id=ad.allocation_id "
    "  WHERE ad.device_id=d.id AND ad.returned_at IS NULL ORDER BY a.allocated_at DESC LIMIT 1) "
    "LEFT JOIN users ptl ON ptl.id=pa.team_lead_id"
)
DEVICE_SELECT = f"SELECT * FROM ({_DEVICE_INNER}) d"
LOCATIONS = ("STORE", "TL_POOL", "WITH_EMPLOYEE")


@admin_bp.route("/api/admin/devices", methods=["GET"])
@infra_required
def search_devices():
    where, params = ["1=1"], []
    q = (request.args.get("q") or "").strip()
    if q:
        like = f"%{q}%"
        where.append("(d.device_no LIKE ? OR d.barcode LIKE ? OR d.id LIKE ?)"); params += [like, like, like]
    status = request.args.get("status")
    if status:
        statuses = [s for s in status.upper().split(",") if s]
        bad = [s for s in statuses if s not in DEVICE_STATUSES]
        if bad:
            return err(f"Unknown status: {', '.join(bad)}")
        where.append(f"d.status IN ({','.join('?' * len(statuses))})"); params += statuses
    loc = (request.args.get("location") or "").upper()
    if loc:
        if loc not in LOCATIONS:
            return err(f"location must be one of {', '.join(LOCATIONS)}")
        where.append("d.location=?"); params.append(loc)
    sec = request.args.get("section_id")
    if sec == "NONE":
        where.append("d.section_id IS NULL")
    elif sec:
        where.append("d.section_id=?"); params.append(sec)
    try:
        limit = max(1, min(int(request.args.get("limit", 500)), 2000))
        offset = max(0, int(request.args.get("offset", 0)))
    except ValueError:
        return err("limit and offset must be integers")

    db = _db()
    w = " WHERE " + " AND ".join(where)
    total = db.execute(f"SELECT COUNT(*) FROM ({DEVICE_SELECT}{w})", params).fetchone()[0]
    rows = db.execute(DEVICE_SELECT + w + " ORDER BY d.device_no LIMIT ? OFFSET ?", params + [limit, offset]).fetchall()
    counts = {s: 0 for s in DEVICE_STATUSES}
    for r in db.execute("SELECT status, COUNT(*) c FROM devices GROUP BY status"):
        counts[r["status"]] = r["c"]
    loc_counts = {l: 0 for l in LOCATIONS}
    for r in db.execute(f"SELECT location, COUNT(*) c FROM ({DEVICE_SELECT}) GROUP BY location"):
        loc_counts[r["location"]] = r["c"]
    db.close()
    return ok({"items": _rows(rows), "total": total, "limit": limit, "offset": offset,
               "status_counts": counts, "location_counts": loc_counts})


@admin_bp.route("/api/admin/devices/<did>", methods=["GET"])
@infra_required
def get_device(did):
    db = _db()
    row = db.execute(DEVICE_SELECT + " WHERE d.id=?", (did,)).fetchone()
    db.close()
    if not row:
        return err("Device not found", 404)
    return ok(dict(row))


@admin_bp.route("/api/admin/devices", methods=["POST"])
@infra_required
def create_device():
    b = _body()
    dno, bar = _str(b.get("device_no")), _str(b.get("barcode"))
    status = (_str(b.get("status")) or "AVAILABLE").upper()
    if not dno or not bar:
        return err("device_no and barcode are required")
    if status not in SETTABLE_STATUSES:
        return err(f"status must be one of {', '.join(SETTABLE_STATUSES)}")
    db = _db()
    try:
        dup = db.execute("SELECT device_no, barcode FROM devices WHERE device_no=? OR barcode=?", (dno, bar)).fetchone()
        if dup:
            field = "Device number" if dup["device_no"] == dno else "Barcode"
            return err(f"{field} already registered", 409)
        did = _str(b.get("id")) or _next_id(db, "devices", "DEV")
        db.execute("INSERT INTO devices(id,device_no,barcode,status) VALUES(?,?,?,?)", (did, dno, bar, status))
        db.commit()
        return ok(dict(db.execute("SELECT * FROM devices WHERE id=?", (did,)).fetchone()), "Device registered", 201)
    except sqlite3.IntegrityError as e:
        return err(f"Could not register device: {e}", 409)
    finally:
        db.close()


@admin_bp.route("/api/admin/devices/<did>", methods=["PUT", "PATCH"])
@infra_required
def update_device(did):
    """Edit identifiers. Status is changed via /status so its rules apply."""
    b = _body()
    db = _db()
    try:
        cur = db.execute("SELECT * FROM devices WHERE id=?", (did,)).fetchone()
        if not cur:
            return err("Device not found", 404)
        dno = _str(b.get("device_no", cur["device_no"]))
        bar = _str(b.get("barcode", cur["barcode"]))
        if not dno or not bar:
            return err("device_no and barcode cannot be empty")
        dup = db.execute("SELECT device_no FROM devices WHERE (device_no=? OR barcode=?) AND id<>?",
                         (dno, bar, did)).fetchone()
        if dup:
            return err("Device number or barcode already used by another device", 409)
        db.execute("UPDATE devices SET device_no=?, barcode=? WHERE id=?", (dno, bar, did))
        db.commit()
        return ok(dict(db.execute("SELECT * FROM devices WHERE id=?", (did,)).fetchone()), "Device updated")
    finally:
        db.close()


@admin_bp.route("/api/admin/devices/<did>/status", methods=["PATCH", "POST"])
@infra_required
def change_device_status(did):
    """
    Manual status override by the Infra Manager, consistent with app.py's location model.

    STORE (in the store)        : any of AVAILABLE / REPAIR / FAULTY / LOST.
    TL_POOL / WITH_EMPLOYEE     : only LOST. Use the normal flows (employee return,
                                  "Return HHT from TL") for anything else.
    LOST while out              : an open employee transaction becomes MISSING
                                  (exception_flag=1, remark added); an open TL-pool row is
                                  closed (returned_at=now) and the allocation is CLOSED when
                                  nothing else is outstanding, so the TL is not chased for it.
    """
    b = _body()
    new = (_str(b.get("status")) or "").upper()
    remarks = _str(b.get("remarks")) or ""
    if new not in SETTABLE_STATUSES:
        return err(f"status must be one of {', '.join(SETTABLE_STATUSES)}")
    db = _db()
    try:
        db.execute("BEGIN IMMEDIATE")
        dev = db.execute(DEVICE_SELECT + " WHERE d.id=?", (did,)).fetchone()
        if not dev:
            db.rollback()
            return err("Device not found", 404)
        if dev["location"] != "STORE" and new != "LOST":
            db.rollback()
            if dev["location"] == "WITH_EMPLOYEE":
                return err(f"{dev['device_no']} is with {dev['holder_name']} ({dev['holder_emp_code']}); "
                           "record the employee return first, or mark it LOST", 409)
            return err(f"{dev['device_no']} is in {dev['pool_tl_name'] or 'a team lead'}'s pool; "
                       "receive it back from the team lead first, or mark it LOST", 409)
        now = _now()
        if dev["open_tx_id"]:
            note = f"Marked LOST by infra manager{': ' + remarks if remarks else ''}"
            db.execute("UPDATE transactions SET status='MISSING', exception_flag=1, "
                       "remarks=TRIM(COALESCE(remarks,'') || ' ' || ?) WHERE id=?", (note, dev["open_tx_id"]))
        if dev["pool_allocation_id"]:
            aid = dev["pool_allocation_id"]
            db.execute("UPDATE allocation_devices SET returned_at=? WHERE allocation_id=? AND device_id=? "
                       "AND returned_at IS NULL", (now, aid, did))
            left = db.execute("SELECT COUNT(*) FROM allocation_devices WHERE allocation_id=? AND returned_at IS NULL",
                              (aid,)).fetchone()[0]
            if left == 0:
                if _has_column(db, "allocations", "closed_at"):
                    db.execute("UPDATE allocations SET status='CLOSED', closed_at=? WHERE id=?", (now, aid))
                else:
                    db.execute("UPDATE allocations SET status='CLOSED' WHERE id=?", (aid,))
        db.execute("UPDATE devices SET status=?, section_id=NULL WHERE id=?", (new, did))
        db.commit()
        row = dict(db.execute(DEVICE_SELECT + " WHERE d.id=?", (did,)).fetchone())
        row["previous_status"] = dev["status"]
        row["previous_location"] = dev["location"]
        return ok(row, f"{dev['device_no']} marked {new}")
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


@admin_bp.route("/api/admin/devices/<did>", methods=["DELETE"])
@infra_required
def delete_device(did):
    """The devices table has no 'active' column, so a device with history is retired by
    marking it LOST/FAULTY. Only a device with no history at all (e.g. a mistyped
    registration) can be removed."""
    db = _db()
    try:
        if not _exists(db, "devices", did):
            return err("Device not found", 404)
        used = sum(db.execute(q, (did,)).fetchone()[0] for q in (
            "SELECT COUNT(*) FROM transactions WHERE device_id=?",
            "SELECT COUNT(*) FROM allocation_devices WHERE device_id=?",
            "SELECT COUNT(*) FROM tl_returns WHERE device_id=?"))
        if used:
            return err("Device has history and cannot be removed; mark it LOST or FAULTY instead", 409)
        db.execute("DELETE FROM devices WHERE id=?", (did,))
        db.commit()
        return ok({"id": did}, "Device removed")
    finally:
        db.close()


@admin_bp.route("/api/admin/devices/<did>/history", methods=["GET"])
@infra_required
def device_history(did):
    db = _db()
    try:
        dev = db.execute(DEVICE_SELECT + " WHERE d.id=?", (did,)).fetchone()
        if not dev:
            return err("Device not found", 404)
        txs = _rows(db.execute(
            "SELECT t.*, e.name AS emp_name, e.emp_code, s.name AS section_name, "
            "ui.name AS issued_by_name, ur.name AS return_by_name "
            "FROM transactions t LEFT JOIN employees e ON e.id=t.employee_id "
            "LEFT JOIN sections s ON s.id=t.section_id "
            "LEFT JOIN users ui ON ui.id=t.issued_by LEFT JOIN users ur ON ur.id=t.return_by "
            "WHERE t.device_id=? ORDER BY t.issue_time DESC", (did,)))
        allocs = _rows(db.execute(
            "SELECT a.*, ad.returned_at AS device_returned_at, s.name AS section_name, u.name AS tl_name, "
            "ub.name AS allocated_by_name "
            "FROM allocations a JOIN allocation_devices ad ON ad.allocation_id=a.id "
            "LEFT JOIN sections s ON s.id=a.section_id LEFT JOIN users u ON u.id=a.team_lead_id "
            "LEFT JOIN users ub ON ub.id=a.allocated_by "
            "WHERE ad.device_id=? ORDER BY a.allocated_at DESC", (did,)))
        rets = _rows(db.execute(
            "SELECT r.*, s.name AS section_name, u.name AS tl_name, ur.name AS received_by_name "
            "FROM tl_returns r LEFT JOIN sections s ON s.id=r.section_id "
            "LEFT JOIN users u ON u.id=r.team_lead_id LEFT JOIN users ur ON ur.id=r.received_by "
            "WHERE r.device_id=? ORDER BY r.return_time DESC", (did,)))
    finally:
        db.close()

    events = []
    for a in allocs:
        events.append({"kind": "ALLOCATED", "at": a["allocated_at"], "doc_no": a["doc_no"],
                       "section_name": a["section_name"], "shift": a["shift"],
                       "detail": f"Allocated to {a['tl_name'] or a['team_lead_id']} ({a['section_name'] or a['section_id']})",
                       "by": a["allocated_by_name"]})
    for t in txs:
        events.append({"kind": "ISSUED", "at": t["issue_time"], "doc_no": t["doc_no"],
                       "section_name": t["section_name"], "shift": t["shift"],
                       "detail": f"Issued to {t['emp_name']} ({t['emp_code']})", "by": t["issued_by_name"],
                       "status": t["status"]})
        if t["return_time"]:
            events.append({"kind": "RETURNED", "at": t["return_time"], "doc_no": t["doc_no"],
                           "section_name": t["section_name"], "shift": t["shift"],
                           "detail": f"Returned by {t['emp_name']} - condition {t['condition'] or 'OK'}"
                                     + (f" - {t['remarks']}" if t["remarks"] else ""),
                           "by": t["return_by_name"], "condition": t["condition"]})
        elif t["status"] == "MISSING":
            events.append({"kind": "MISSING", "at": t["issue_time"], "doc_no": t["doc_no"],
                           "section_name": t["section_name"], "shift": t["shift"],
                           "detail": f"Not returned by {t['emp_name']}" + (f" - {t['remarks']}" if t["remarks"] else ""),
                           "by": None})
    for r in rets:
        events.append({"kind": "TL_RETURN", "at": r["return_time"], "doc_no": r["doc_no"],
                       "section_name": r["section_name"], "shift": r["shift"],
                       "detail": f"Received back from {r['tl_name'] or 'unknown TL'} - condition {r['condition']}",
                       "by": r["received_by_name"], "condition": r["condition"]})
    # Newest first; on equal timestamps keep a sensible lifecycle order.
    order = {"TL_RETURN": 5, "MISSING": 4, "RETURNED": 3, "ISSUED": 2, "ALLOCATED": 1}
    events.sort(key=lambda e: (e["at"] or "", order[e["kind"]]), reverse=True)

    return ok({"device": dict(dev), "events": events,
               "transactions": txs, "allocations": allocs, "tl_returns": rets})


# ─────────────────────────────────────────────────────────────────────────────
# REPORTS
# ─────────────────────────────────────────────────────────────────────────────
def _report_range():
    today = _business_today()
    d_from = _parse_date(request.args.get("from") or request.args.get("date") or today, "from")
    d_to = _parse_date(request.args.get("to") or d_from.isoformat(), "to")
    if d_to < d_from:
        raise ValueError("'to' must be on or after 'from'")
    if (d_to - d_from).days + 1 > MAX_REPORT_DAYS:
        raise ValueError(f"Date range is limited to {MAX_REPORT_DAYS} days")
    return d_from.isoformat(), d_to.isoformat()


REPORT_SHEETS = [
    ("Allocations",
     ["Date", "Doc No", "Shift", "Section", "Team Lead", "Qty", "Devices", "Allocated By", "Allocated At", "Status"],
     "SELECT a.date, a.doc_no, a.shift, s.name, u.name, a.qty, "
     "(SELECT GROUP_CONCAT(d.device_no, ', ') FROM allocation_devices ad JOIN devices d ON d.id=ad.device_id "
     " WHERE ad.allocation_id=a.id), ub.name, a.allocated_at, a.status "
     "FROM allocations a LEFT JOIN sections s ON s.id=a.section_id LEFT JOIN users u ON u.id=a.team_lead_id "
     "LEFT JOIN users ub ON ub.id=a.allocated_by WHERE a.date BETWEEN ? AND ? ORDER BY a.date, a.allocated_at"),
    ("Transactions",
     ["Date", "Doc No", "Shift", "Device", "Emp Code", "Employee", "Section", "Issued By", "Issue Time",
      "Return Time", "Returned By", "Status", "Condition", "Remarks", "Exception"],
     "SELECT t.date, t.doc_no, t.shift, d.device_no, e.emp_code, e.name, s.name, ui.name, t.issue_time, "
     "t.return_time, ur.name, t.status, t.condition, t.remarks, CASE WHEN t.exception_flag THEN 'YES' ELSE '' END "
     "FROM transactions t LEFT JOIN devices d ON d.id=t.device_id LEFT JOIN employees e ON e.id=t.employee_id "
     "LEFT JOIN sections s ON s.id=t.section_id LEFT JOIN users ui ON ui.id=t.issued_by "
     "LEFT JOIN users ur ON ur.id=t.return_by WHERE t.date BETWEEN ? AND ? ORDER BY t.date, t.issue_time"),
    ("TL Returns",
     ["Date", "Doc No", "Shift", "Device", "Section", "Team Lead", "Received By", "Return Time", "Condition"],
     "SELECT r.date, r.doc_no, r.shift, d.device_no, s.name, u.name, ur.name, r.return_time, r.condition "
     "FROM tl_returns r LEFT JOIN devices d ON d.id=r.device_id LEFT JOIN sections s ON s.id=r.section_id "
     "LEFT JOIN users u ON u.id=r.team_lead_id LEFT JOIN users ur ON ur.id=r.received_by "
     "WHERE r.date BETWEEN ? AND ? ORDER BY r.date, r.return_time"),
    ("Alerts",
     ["Created At", "Type", "Title", "Message", "Section", "Resolved", "Resolved At"],
     "SELECT al.created_at, al.type, al.title, al.message, s.name, CASE WHEN al.resolved THEN 'YES' ELSE 'NO' END, "
     "al.resolved_at FROM alerts al LEFT JOIN sections s ON s.id=al.section_id "
     "WHERE substr(al.created_at,1,10) BETWEEN ? AND ? ORDER BY al.created_at"),
]


def _report_data(d_from, d_to):
    db = _db()
    try:
        sheets = [(name, headers, [tuple(r) for r in db.execute(sql, (d_from, d_to))])
                  for name, headers, sql in REPORT_SHEETS]
        fleet = {r["status"]: r["c"] for r in db.execute("SELECT status, COUNT(*) c FROM devices GROUP BY status")}
    finally:
        db.close()
    return sheets, fleet


def _summary(sheets, fleet):
    by = {name: rows for name, _, rows in sheets}
    tx = by["Transactions"]
    return {
        "allocations": len(by["Allocations"]),
        "devices_allocated": sum(r[5] or 0 for r in by["Allocations"]),
        "transactions": len(tx),
        "returned": sum(1 for r in tx if r[11] == "RETURNED"),
        "still_issued": sum(1 for r in tx if r[11] == "ISSUED"),
        "missing": sum(1 for r in tx if r[11] == "MISSING"),
        "tl_returns": len(by["TL Returns"]),
        "alerts": len(by["Alerts"]),
        "alerts_open": sum(1 for r in by["Alerts"] if r[5] == "NO"),
        "fleet": {s: fleet.get(s, 0) for s in DEVICE_STATUSES},
    }


@admin_bp.route("/api/admin/reports/summary", methods=["GET"])
@infra_required
def report_summary():
    try:
        d_from, d_to = _report_range()
    except ValueError as e:
        return err(str(e))
    sheets, fleet = _report_data(d_from, d_to)
    return ok({"from": d_from, "to": d_to, **_summary(sheets, fleet)})


@admin_bp.route("/api/admin/reports/daily.xlsx", methods=["GET"])
@infra_required
def report_xlsx():
    try:
        d_from, d_to = _report_range()
    except ValueError as e:
        return err(str(e))
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    sheets, fleet = _report_data(d_from, d_to)
    s = _summary(sheets, fleet)

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="4C1D95")
    ws["A1"] = "HHT Daily Report"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"Period: {d_from} to {d_to}"
    ws["A3"] = f"Generated: {_now_local().strftime('%Y-%m-%d %H:%M')} by {get_jwt().get('name', '')}"
    summary_rows = [
        ("Allocations", s["allocations"]), ("Devices allocated", s["devices_allocated"]),
        ("Employee transactions", s["transactions"]), ("Returned", s["returned"]),
        ("Still issued", s["still_issued"]), ("Missing", s["missing"]),
        ("Returns received from TLs", s["tl_returns"]), ("Alerts raised", s["alerts"]),
        ("Alerts open", s["alerts_open"]), ("", ""),
        ("Fleet status (now)", ""),
    ] + [(f"  {k}", v) for k, v in s["fleet"].items()]
    ws.append([])
    ws.append(["Metric", "Value"])
    for c in ws[5]:
        c.font, c.fill = head_font, head_fill
    for row in summary_rows:
        ws.append(list(row))
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 14

    for name, headers, rows in sheets:
        sh = wb.create_sheet(name)
        sh.append(headers)
        for c in sh[1]:
            c.font, c.fill = head_font, head_fill
            c.alignment = Alignment(vertical="center")
        for r in rows:
            sh.append(list(r))
        sh.freeze_panes = "A2"
        if rows:
            sh.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"
        for i, h in enumerate(headers, start=1):
            longest = max([len(str(h))] + [len(str(r[i - 1])) for r in rows[:500] if r[i - 1] is not None])
            sh.column_dimensions[get_column_letter(i)].width = min(max(10, longest + 2), 60)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    fname = f"HHT_Report_{d_from}" + (f"_to_{d_to}" if d_to != d_from else "") + ".xlsx"
    return send_file(buf, as_attachment=True, download_name=fname,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ─────────────────────────────────────────────────────────────────────────────
# WEB DASHBOARD (static files from ../web)
# ─────────────────────────────────────────────────────────────────────────────
def _static(path):
    if not os.path.isdir(WEB_DIR):
        abort(404)
    resp = send_from_directory(WEB_DIR, path)
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@admin_bp.route("/admin", methods=["GET"])
@admin_bp.route("/admin/", methods=["GET"])
def admin_index():
    return _static("index.html")


@admin_bp.route("/admin/<path:path>", methods=["GET"])
def admin_static(path):
    return _static(path)


def register_admin(app):
    """Register the admin blueprint once (safe to call repeatedly)."""
    if admin_bp.name not in app.blueprints:
        app.register_blueprint(admin_bp)
    return app

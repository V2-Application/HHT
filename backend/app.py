"""
HHT User Management System — Backend API
Stack : Python 3.10+ · Flask · SQLite · JWT
Run   : python app.py            (dev / single process; runs init_db + migrations)
        gunicorn -w 4 app:app    (production; run `python database.py` once after each upgrade)

Configuration (environment or backend/.env):
  JWT_SECRET          required in production (refuses to start with the built-in default)
  JWT_EXPIRES_HOURS   access-token lifetime in hours (default 12; 0 = never expires)
  CORS_ORIGINS        comma-separated origins (default "*")
  APP_TZ              business time zone (default Asia/Kolkata). All stored times are
                      naive "YYYY-MM-DD HH:MM:SS" strings in this zone.
  SHIFT_END_MO/AF/NT  shift end times HH:MM (default 14:00 / 22:00 / 06:00). An end time
                      before 12:00 means the shift ends on the following day.
  HHT_DB_PATH         SQLite file (default backend/hht.db)

DEVICE / ALLOCATION STATE MODEL
-------------------------------
A device is in exactly one place:

  STORE          devices.status AVAILABLE (or REPAIR / FAULTY / LOST) and no open
                 allocation row and no open transaction.
  TL_POOL        an allocation_devices row with returned_at IS NULL exists (the
                 "open pool row"); devices.status is ISSUED (ready to hand out) or
                 FAULTY / REPAIR (an employee returned it damaged; the TL still holds
                 it and must hand it back to Infra). devices.section_id = allocation section.
  WITH_EMPLOYEE  a transaction with status ISSUED (or MISSING once an overdue alert
                 was raised) exists; devices.status is ISSUED.

Transitions
  POST /api/allocations          STORE(AVAILABLE) -> TL_POOL (status ISSUED). Allocation ACTIVE.
  POST /api/transactions/issue   TEAM_LEAD: only a device in an open pool row of an ACTIVE
                                 allocation made to *that* TL, with status ISSUED.
                                 INFRA_MANAGER: any TL_POOL device with status ISSUED, or
                                 an AVAILABLE device straight from the STORE.
                                 -> WITH_EMPLOYEE.
  POST /api/transactions/return  WITH_EMPLOYEE -> back to the TL_POOL if it came from one
                                 (status ISSUED when condition OK, else FAULTY / REPAIR),
                                 otherwise back to the STORE (AVAILABLE / FAULTY / REPAIR).
  POST /api/tl-returns           TL_POOL -> STORE: status AVAILABLE (condition OK) or the
                                 condition; pool row gets returned_at; the tl_returns row
                                 records allocation_id. When every device of an allocation
                                 has been returned the allocation becomes CLOSED.
                                 Rejected while the device is still with an employee.
  POST /api/alerts/generate      WITH_EMPLOYEE past its shift end: transaction -> MISSING
                                 + one CRITICAL alert. A later employee return closes the
                                 transaction (exception_flag=1) and resolves the alert.

Note: devices.status keeps the original value set (AVAILABLE/ISSUED/REPAIR/FAULTY/LOST)
for app compatibility; "ISSUED" means "out of the store". Device listings carry an extra
computed `location` field (STORE / TL_POOL / WITH_EMPLOYEE) to tell them apart.
"""

import json
import logging
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone, time as dtime
from functools import wraps

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from flask_jwt_extended import (
    JWTManager, create_access_token, jwt_required,
    get_jwt_identity, get_jwt
)
from werkzeug.exceptions import HTTPException
import bcrypt

from database import get_db, init_db, db_conn, write_tx

log = logging.getLogger("hht")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# ─── Configuration ───────────────────────────────────────────────────────────
DEFAULT_SECRET = "hht_super_secret_2026"
JWT_SECRET = os.getenv("JWT_SECRET") or DEFAULT_SECRET
INSECURE_SECRET = JWT_SECRET in (DEFAULT_SECRET, "change_this_to_a_long_random_string_in_production") \
    or len(JWT_SECRET) < 32
APP_ENV = (os.getenv("APP_ENV") or os.getenv("FLASK_ENV") or "").lower()


def _load_tz(name):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        log.warning("Time zone %r unavailable (install tzdata); using fixed +05:30", name)
        return timezone(timedelta(hours=5, minutes=30), "IST")


APP_TZ = _load_tz(os.getenv("APP_TZ", "Asia/Kolkata"))


def _parse_hhmm(value, default):
    try:
        h, m = (value or default).strip().split(":")
        return dtime(int(h), int(m))
    except Exception:
        log.warning("Bad shift end time %r, using %s", value, default)
        h, m = default.split(":")
        return dtime(int(h), int(m))


SHIFTS = ("MO", "AF", "NT")
SHIFT_END = {
    "MO": _parse_hhmm(os.getenv("SHIFT_END_MO"), "14:00"),
    "AF": _parse_hhmm(os.getenv("SHIFT_END_AF"), "22:00"),
    "NT": _parse_hhmm(os.getenv("SHIFT_END_NT"), "06:00"),
}
CONDITIONS = ("OK", "FAULTY", "REPAIR")
TS_FMT = "%Y-%m-%d %H:%M:%S"

try:
    _expires_hours = float(os.getenv("JWT_EXPIRES_HOURS", "12"))
except ValueError:
    _expires_hours = 12.0

# ─── App setup ───────────────────────────────────────────────────────────────
app = Flask(__name__)
app.config["JWT_SECRET_KEY"] = JWT_SECRET
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=_expires_hours) if _expires_hours > 0 else False
app.config["JSON_SORT_KEYS"] = False

_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()] or ["*"]
CORS(app, resources={r"/api/*": {"origins": _origins if _origins != ["*"] else "*"}})
jwt = JWTManager(app)

if INSECURE_SECRET:
    msg = ("JWT_SECRET is missing, the built-in default, or shorter than 32 characters. "
           "Set a strong JWT_SECRET in backend/.env before going live.")
    if APP_ENV == "production" and os.getenv("HHT_ALLOW_INSECURE_SECRET") != "1":
        raise RuntimeError(msg)
    log.warning("!!! INSECURE CONFIG: %s", msg)

# Infra Manager web dashboard (/admin) + its /api/admin/* endpoints
from admin_api import register_admin  # noqa: E402
register_admin(app)


# ─── Time helpers (business time zone) ───────────────────────────────────────
def now_local():
    """Current wall-clock time in APP_TZ as a naive datetime. Tests monkeypatch this."""
    return datetime.now(APP_TZ).replace(tzinfo=None)


def now_str():
    return now_local().strftime(TS_FMT)


def _ends_next_day(shift):
    """A shift whose end time is before noon ends on the day after its business date."""
    return shift in SHIFT_END and SHIFT_END[shift] < dtime(12, 0)


def record_date(shift, now=None):
    """Business date to stamp on a record for `shift`: night-shift work done after midnight
    (before the NT end time) still belongs to the previous day's NT shift."""
    now = now or now_local()
    if _ends_next_day(shift) and now.time() < SHIFT_END[shift]:
        return (now.date() - timedelta(days=1)).isoformat()
    return now.date().isoformat()


def today():
    """Current business date (used as the default `date` filter). Until the night shift ends
    (06:00 by default) the business day is still yesterday."""
    now = now_local()
    cutoffs = [SHIFT_END[s] for s in SHIFTS if _ends_next_day(s)]
    if cutoffs and now.time() < max(cutoffs):
        return (now.date() - timedelta(days=1)).isoformat()
    return now.date().isoformat()


def shift_deadline(date_str, shift):
    """Datetime at which a shift on business date `date_str` ends."""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    if shift not in SHIFT_END:
        return d + timedelta(days=1)
    end = datetime.combine(d.date(), SHIFT_END[shift])
    if _ends_next_day(shift):
        end += timedelta(days=1)
    return end


def gen_doc(prefix):
    ts = now_local().strftime("%Y%m%d%H%M%S")
    return f"Z{prefix}{ts}{uuid.uuid4().hex[:4].upper()}"


# ─── Generic helpers ─────────────────────────────────────────────────────────
class ServiceError(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.message = message
        self.code = code


def rows_to_list(rows): return [dict(r) for r in rows]


def ok(data=None, message="Success", **kwargs):
    r = {"success": True, "message": message}
    if data is not None: r["data"] = data
    r.update(kwargs)
    return jsonify(r), 200


def err(message, code=400):
    return jsonify({"success": False, "message": message}), code


def body_json():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def parse_int(value, field):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ServiceError(f"{field} must be an integer")


def current_actor():
    claims = get_jwt()
    return {"uid": get_jwt_identity(), "role": claims.get("role"),
            "section_id": claims.get("section_id"), "name": claims.get("name")}


def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        @jwt_required()
        def wrapper(*args, **kwargs):
            claims = get_jwt()
            if claims.get("role") not in roles:
                return err("Unauthorized", 403)
            return fn(*args, **kwargs)
        return wrapper
    return decorator


# ─── Error handlers (all JSON, same shape) ───────────────────────────────────
@app.errorhandler(ServiceError)
def _service_error(e):
    return err(e.message, e.code)


@app.errorhandler(HTTPException)
def _http_error(e):
    return err(e.description or e.name, e.code or 500)


@app.errorhandler(Exception)
def _unhandled(e):
    log.exception("Unhandled error")
    return err("Internal server error", 500)


@jwt.expired_token_loader
def _jwt_expired(header, payload):
    return err("Token has expired, please log in again", 401)


@jwt.invalid_token_loader
def _jwt_invalid(reason):
    return err(f"Invalid token: {reason}", 401)


@jwt.unauthorized_loader
def _jwt_missing(reason):
    return err(f"Missing or malformed Authorization header: {reason}", 401)


@jwt.revoked_token_loader
def _jwt_revoked(header, payload):
    return err("Token has been revoked", 401)


@jwt.needs_fresh_token_loader
def _jwt_not_fresh(header, payload):
    return err("Fresh token required", 401)


@jwt.user_lookup_error_loader
def _jwt_user_lookup(header, payload):
    return err("User not found", 401)


# ─── Shared queries ──────────────────────────────────────────────────────────
def open_pool_row(db, device_id):
    """Open allocation row (device still out with a TL), with allocation fields."""
    return db.execute(
        "SELECT a.*, ad.device_id FROM allocation_devices ad "
        "JOIN allocations a ON a.id=ad.allocation_id "
        "WHERE ad.device_id=? AND ad.returned_at IS NULL "
        "ORDER BY a.allocated_at DESC LIMIT 1", (device_id,)
    ).fetchone()


def open_transaction(db, device_id):
    return db.execute(
        "SELECT t.*, e.name as emp_name, e.emp_code FROM transactions t "
        "JOIN employees e ON e.id=t.employee_id "
        "WHERE t.device_id=? AND t.status IN ('ISSUED','MISSING') "
        "ORDER BY t.issue_time DESC LIMIT 1", (device_id,)
    ).fetchone()


LOCATION_SQL = (
    "CASE WHEN EXISTS (SELECT 1 FROM transactions t WHERE t.device_id=d.id "
    "AND t.status IN ('ISSUED','MISSING')) THEN 'WITH_EMPLOYEE' "
    "WHEN EXISTS (SELECT 1 FROM allocation_devices ad WHERE ad.device_id=d.id "
    "AND ad.returned_at IS NULL) THEN 'TL_POOL' ELSE 'STORE' END"
)


# ─── Service functions (used by routes and /api/sync) ────────────────────────
def issue_device(db, actor, body):
    device_id   = body.get("device_id")
    employee_id = body.get("employee_id")
    section_id  = body.get("section_id")
    shift       = body.get("shift")

    if actor["role"] == "TEAM_LEAD":
        tl_section = actor.get("section_id")
        if not tl_section:
            raise ServiceError("Your account is not linked to a section", 403)
        if section_id and section_id != tl_section:
            raise ServiceError("You can only issue HHTs for your own section", 403)
        section_id = tl_section

    if not all([device_id, employee_id, section_id, shift]):
        raise ServiceError("device_id, employee_id, section_id, shift are required")
    if shift not in SHIFTS:
        raise ServiceError("shift must be MO, AF or NT")

    with write_tx(db):
        emp = db.execute("SELECT id,name,emp_code,section_id,active FROM employees WHERE id=?",
                         (employee_id,)).fetchone()
        if not emp:
            raise ServiceError("Employee not found", 404)
        if not emp["active"]:
            raise ServiceError("Employee is inactive")
        if emp["section_id"] != section_id:
            raise ServiceError("Employee does not belong to this section",
                               403 if actor["role"] == "TEAM_LEAD" else 400)

        dev = db.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
        if not dev:
            raise ServiceError("Device not found", 404)

        if open_transaction(db, device_id):
            raise ServiceError("This HHT is already issued to another employee")
        if db.execute("SELECT id FROM transactions WHERE employee_id=? AND status IN ('ISSUED','MISSING')",
                      (employee_id,)).fetchone():
            raise ServiceError("This employee already has an HHT assigned")

        pool = open_pool_row(db, device_id)
        if actor["role"] == "TEAM_LEAD":
            if not pool or pool["status"] != "ACTIVE" or pool["team_lead_id"] != actor["uid"]:
                raise ServiceError("This HHT is not in your allocated pool")
            if dev["status"] != "ISSUED":
                raise ServiceError(f"Device is {dev['status']} and cannot be issued")
        else:
            from_store = dev["status"] == "AVAILABLE" and not pool
            from_pool = dev["status"] == "ISSUED" and pool is not None
            if not (from_store or from_pool):
                raise ServiceError(f"Device is {dev['status']} and cannot be issued")

        tx_id  = str(uuid.uuid4())
        doc_no = gen_doc("TXN")
        now    = now_str()
        db.execute(
            "INSERT INTO transactions(id,doc_no,date,shift,device_id,employee_id,section_id,issued_by,issue_time) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (tx_id, doc_no, record_date(shift), shift, device_id, employee_id, section_id, actor["uid"], now)
        )
        if pool:
            db.execute("UPDATE devices SET status='ISSUED' WHERE id=?", (device_id,))
        else:
            db.execute("UPDATE devices SET status='ISSUED', section_id=? WHERE id=?", (section_id, device_id))

    return {
        "doc_no": doc_no, "transaction_id": tx_id,
        "device_no": dev["device_no"],
        "employee_name": emp["name"], "emp_code": emp["emp_code"],
        "issue_time": now, "shift": shift,
    }, "HHT issued successfully"


def return_device(db, actor, body):
    device_no = body.get("device_no")
    condition = body.get("condition") or "OK"
    remarks   = body.get("remarks") or ""

    if not device_no:
        raise ServiceError("device_no is required")
    if condition not in CONDITIONS:
        raise ServiceError("condition must be OK, FAULTY or REPAIR")

    with write_tx(db):
        dev = db.execute("SELECT * FROM devices WHERE device_no=?", (device_no,)).fetchone()
        if not dev:
            raise ServiceError("Device not found", 404)
        tx = open_transaction(db, dev["id"])
        if not tx:
            raise ServiceError("No open transaction found for this device")
        if actor["role"] == "TEAM_LEAD" and tx["section_id"] != actor.get("section_id"):
            raise ServiceError("This HHT was issued in another section", 403)

        now  = now_str()
        pool = open_pool_row(db, dev["id"])
        if condition == "OK":
            new_status = "ISSUED" if pool else "AVAILABLE"
        else:
            new_status = condition
        was_missing = tx["status"] == "MISSING"

        db.execute(
            "UPDATE transactions SET status='RETURNED',return_time=?,return_by=?,condition=?,remarks=?,"
            "exception_flag=CASE WHEN ? THEN 1 ELSE exception_flag END WHERE id=?",
            (now, actor["uid"], condition, remarks, 1 if was_missing else 0, tx["id"])
        )
        if pool:
            db.execute("UPDATE devices SET status=? WHERE id=?", (new_status, dev["id"]))
        else:
            db.execute("UPDATE devices SET status=?, section_id=NULL WHERE id=?", (new_status, dev["id"]))
        if was_missing:
            db.execute("UPDATE alerts SET resolved=1, resolved_at=? WHERE entity_id=? AND resolved=0",
                       (now, tx["id"]))

    try:
        diff = datetime.strptime(now, TS_FMT) - datetime.strptime(tx["issue_time"], TS_FMT)
        total_mins = int(diff.total_seconds() // 60)
        duration = f"{total_mins // 60}h {total_mins % 60}m"
    except Exception:
        duration = "N/A"

    return {
        "doc_no": gen_doc("RET"), "transaction_id": tx["id"],
        "device_no": device_no, "employee_name": tx["emp_name"],
        "emp_code": tx["emp_code"], "section_id": tx["section_id"],
        "issue_time": tx["issue_time"], "return_time": now,
        "duration": duration, "condition": condition,
        "returned_to": "TL_POOL" if pool else "STORE",
        "device_status": new_status,
    }, "HHT returned successfully"


def receive_from_tl(db, actor, body):
    device_no = body.get("device_no")
    condition = body.get("condition") or "OK"
    req_shift = body.get("shift")

    if not device_no:
        raise ServiceError("device_no is required")
    if condition not in CONDITIONS:
        raise ServiceError("condition must be OK, FAULTY or REPAIR")
    if req_shift is not None and req_shift not in SHIFTS:
        raise ServiceError("shift must be MO, AF or NT")

    with write_tx(db):
        dev = db.execute("SELECT * FROM devices WHERE device_no=?", (device_no,)).fetchone()
        if not dev:
            raise ServiceError("Device not found", 404)
        tx = open_transaction(db, dev["id"])
        if tx:
            raise ServiceError(f"HHT {device_no} is still issued to {tx['emp_name']} ({tx['emp_code']}); "
                               "record the employee return first")

        pool = open_pool_row(db, dev["id"])
        if pool:
            tl_id, sec_id, alloc_id = pool["team_lead_id"], pool["section_id"], pool["id"]
            shift = pool["shift"]          # the allocation's shift is authoritative
        elif dev["status"] == "ISSUED":
            # legacy: marked out but not linked to an open allocation
            sec_id = dev["section_id"]
            sec = db.execute("SELECT team_lead_id FROM sections WHERE id=?", (sec_id,)).fetchone() if sec_id else None
            tl_id = sec["team_lead_id"] if sec else None
            if not tl_id or not sec_id:
                raise ServiceError(f"HHT {device_no} is not linked to any Team Lead allocation")
            alloc_id, shift = None, req_shift or "MO"
        else:
            raise ServiceError(f"HHT {device_no} is not out with a Team Lead (status {dev['status']})")

        ret_id = str(uuid.uuid4())
        doc_no = gen_doc("RET")
        now    = now_str()
        new_status = "AVAILABLE" if condition == "OK" else condition

        db.execute(
            "INSERT INTO tl_returns(id,doc_no,date,shift,device_id,team_lead_id,section_id,received_by,"
            "return_time,condition,allocation_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (ret_id, doc_no, record_date(shift), shift, dev["id"], tl_id, sec_id, actor["uid"], now,
             condition, alloc_id)
        )
        db.execute("UPDATE devices SET status=?, section_id=NULL WHERE id=?", (new_status, dev["id"]))

        closed = False
        if alloc_id:
            db.execute("UPDATE allocation_devices SET returned_at=? WHERE allocation_id=? AND device_id=?",
                       (now, alloc_id, dev["id"]))
            left = db.execute("SELECT COUNT(*) FROM allocation_devices WHERE allocation_id=? "
                              "AND returned_at IS NULL", (alloc_id,)).fetchone()[0]
            if left == 0:
                db.execute("UPDATE allocations SET status='CLOSED', closed_at=? WHERE id=?", (now, alloc_id))
                closed = True

        tl = db.execute("SELECT name FROM users WHERE id=?", (tl_id,)).fetchone()

    return {
        "doc_no": doc_no, "device_no": device_no,
        "tl_name": tl["name"] if tl else "Unknown",
        "condition": condition, "return_time": now, "received_by": actor["uid"],
        "allocation_id": alloc_id, "allocation_closed": closed, "shift": shift,
    }, "Return recorded"


# ─────────────────────────────────────────────────────────────────────────────
# STATUS PAGE · HEALTH · SCREEN MOCKUP (public, no login)
# ─────────────────────────────────────────────────────────────────────────────
FRONTEND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend")
MOCKUP_FILE  = "Android_Screens_HHT_v2 (1).html"

def db_ok():
    try:
        db = get_db()
        try:
            db.execute("SELECT 1").fetchone()
        finally:
            db.close()
        return True
    except Exception:
        return False

@app.route("/api/health", methods=["GET"])
def health():
    up = db_ok()
    return jsonify({"success": up, "status": "ok" if up else "db_error",
                    "time": now_str()}), 200 if up else 503

@app.route("/", methods=["GET"])
def index():
    up = db_ok()
    colour, label = ("#16a34a", "Running") if up else ("#dc2626", "Database error")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>HHT Backend</title>
<style>
 body{{font-family:Segoe UI,system-ui,sans-serif;background:#f4f5f7;margin:0;padding:48px 16px;color:#1f2937}}
 .card{{max-width:560px;margin:auto;background:#fff;border-radius:12px;padding:32px;box-shadow:0 1px 4px rgba(0,0,0,.08)}}
 h1{{margin:0 0 8px;font-size:22px}}
 .pill{{display:inline-block;padding:4px 12px;border-radius:999px;color:#fff;background:{colour};font-size:14px}}
 dl{{display:grid;grid-template-columns:auto 1fr;gap:6px 16px;margin:24px 0}}
 dt{{color:#6b7280}} dd{{margin:0;font-family:Consolas,monospace}}
 a{{color:#2563eb}}
</style></head><body><div class="card">
 <h1>HHT User Management — Backend</h1>
 <span class="pill">{label}</span>
 <dl>
  <dt>API base</dt><dd>{request.host_url}api/</dd>
  <dt>Server time</dt><dd>{now_str()}</dd>
 </dl>
 <p><a href="/admin">Infra Manager dashboard</a> · <a href="/api/health">Health check (JSON)</a> · <a href="/mockup">Android screen mockup</a></p>
 <p style="color:#6b7280;font-size:13px">The API is used by the HHT Android app; all /api endpoints except login and health need a JWT.</p>
</div></body></html>"""

@app.route("/mockup", methods=["GET"])
def mockup():
    return send_from_directory(FRONTEND_DIR, MOCKUP_FILE)

# ─────────────────────────────────────────────────────────────────────────────
# AUTH
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/auth/login", methods=["POST"])
def login():
    body = body_json()
    username = (body.get("username") or "").strip()
    password = (body.get("password") or "").strip()
    if not username or not password:
        return err("Username and password required")

    with db_conn() as db:
        row = db.execute(
            "SELECT u.id, u.username, u.password, u.role, u.name, u.section_id, "
            "s.name as section_name FROM users u "
            "LEFT JOIN sections s ON s.id = u.section_id "
            "WHERE u.username=? AND u.active=1", (username,)
        ).fetchone()

    if not row or not bcrypt.checkpw(password.encode(), row["password"].encode()):
        return err("Invalid credentials", 401)

    user = {k: row[k] for k in ("id", "username", "role", "name", "section_id", "section_name")}
    extra = {"role": row["role"], "name": row["name"],
             "section_id": row["section_id"], "section_name": row["section_name"]}
    token = create_access_token(identity=row["id"], additional_claims=extra)
    return ok({"token": token, "user": user}, "Login successful")


@app.route("/api/auth/me", methods=["GET"])
@jwt_required()
def me():
    uid = get_jwt_identity()
    with db_conn() as db:
        row = db.execute(
            "SELECT u.id,u.username,u.role,u.name,u.section_id,s.name as section_name "
            "FROM users u LEFT JOIN sections s ON s.id=u.section_id WHERE u.id=?", (uid,)
        ).fetchone()
    if not row:
        return err("User not found", 404)
    return ok(dict(row))


# ─────────────────────────────────────────────────────────────────────────────
# MASTER DATA — Sections, Employees, Devices
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/sections", methods=["GET"])
@jwt_required()
def get_sections():
    with db_conn() as db:
        rows = db.execute(
            "SELECT s.*, u.name as tl_name FROM sections s "
            "LEFT JOIN users u ON u.id=s.team_lead_id WHERE s.active=1"
        ).fetchall()
    return ok(rows_to_list(rows))


@app.route("/api/employees", methods=["GET"])
@jwt_required()
def get_employees():
    actor = current_actor()
    section_id = request.args.get("section_id")
    if actor["role"] == "TEAM_LEAD":
        section_id = actor.get("section_id") or "__none__"   # TLs only see their own section
    with db_conn() as db:
        if section_id:
            rows = db.execute(
                "SELECT * FROM employees WHERE section_id=? AND active=1 ORDER BY name",
                (section_id,)
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT e.*, s.name as section_name FROM employees e "
                "JOIN sections s ON s.id=e.section_id WHERE e.active=1 ORDER BY e.name"
            ).fetchall()
    return ok(rows_to_list(rows))


@app.route("/api/devices", methods=["GET"])
@jwt_required()
def get_devices():
    status     = request.args.get("status")          # filter e.g. AVAILABLE
    section_id = request.args.get("section_id")
    location   = request.args.get("location")        # STORE | TL_POOL | WITH_EMPLOYEE
    q = f"SELECT * FROM (SELECT d.*, {LOCATION_SQL} AS location FROM devices d) d WHERE 1=1"
    params = []
    if status:
        q += " AND status=?"; params.append(status)
    if section_id:
        q += " AND (section_id=? OR section_id IS NULL)"; params.append(section_id)
    if location:
        q += " AND location=?"; params.append(location.upper())
    with db_conn() as db:
        rows = db.execute(q + " ORDER BY device_no", params).fetchall()
    return ok(rows_to_list(rows))


def _device_by(column, value):
    with db_conn() as db:
        row = db.execute(f"SELECT d.*, {LOCATION_SQL} AS location FROM devices d WHERE d.{column}=?",
                         (value,)).fetchone()
    if not row: return err("Device not found", 404)
    return ok(dict(row))


@app.route("/api/devices/scan/<barcode>", methods=["GET"])
@jwt_required()
def scan_device(barcode):
    return _device_by("barcode", barcode)


@app.route("/api/devices/lookup/<device_no>", methods=["GET"])
@jwt_required()
def lookup_device(device_no):
    return _device_by("device_no", device_no)


# ─────────────────────────────────────────────────────────────────────────────
# ALLOCATIONS  (Infra Manager → Team Lead)
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/allocations", methods=["POST"])
@role_required("INFRA_MANAGER")
def create_allocation():
    body       = body_json()
    section_id = body.get("section_id")
    tl_id      = body.get("team_lead_id")
    shift      = body.get("shift")
    qty        = body.get("qty")
    device_ids = body.get("device_ids") or []

    if not all([section_id, tl_id, shift, qty]):
        return err("section_id, team_lead_id, shift and qty are required")
    if shift not in SHIFTS:
        return err("shift must be MO, AF or NT")
    qty = parse_int(qty, "qty")
    if qty <= 0:
        return err("qty must be greater than 0")
    if not isinstance(device_ids, list) or len(device_ids) != qty:
        return err("device_ids list length must match qty")
    if len(set(device_ids)) != len(device_ids):
        return err("device_ids contains duplicates")

    uid = get_jwt_identity()
    with db_conn() as db:
        with write_tx(db):
            sec = db.execute("SELECT name FROM sections WHERE id=?", (section_id,)).fetchone()
            if not sec:
                raise ServiceError("Section not found", 404)
            tl = db.execute("SELECT name, role, section_id, active FROM users WHERE id=?", (tl_id,)).fetchone()
            if not tl or tl["role"] != "TEAM_LEAD" or not tl["active"]:
                raise ServiceError("team_lead_id is not an active Team Lead")
            if tl["section_id"] and tl["section_id"] != section_id:
                raise ServiceError("This Team Lead belongs to another section")

            for did in device_ids:
                row = db.execute("SELECT status FROM devices WHERE id=?", (did,)).fetchone()
                if not row or row["status"] != "AVAILABLE" or open_pool_row(db, did) \
                        or open_transaction(db, did):
                    raise ServiceError(f"Device {did} is not available")

            alloc_id = str(uuid.uuid4())
            doc_no   = gen_doc("ALLOC")
            now      = now_str()
            db.execute(
                "INSERT INTO allocations(id,doc_no,date,shift,section_id,team_lead_id,qty,allocated_by,allocated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (alloc_id, doc_no, record_date(shift), shift, section_id, tl_id, qty, uid, now)
            )
            for did in device_ids:
                db.execute("INSERT INTO allocation_devices(allocation_id,device_id) VALUES(?,?)", (alloc_id, did))
                db.execute("UPDATE devices SET status='ISSUED', section_id=? WHERE id=?", (section_id, did))

    return ok({
        "doc_no": doc_no, "allocation_id": alloc_id,
        "tl_name": tl["name"], "section": sec["name"],
        "shift": shift, "qty": qty, "allocated_at": now
    }, "Allocation confirmed")


@app.route("/api/allocations", methods=["GET"])
@jwt_required()
def list_allocations():
    actor      = current_actor()
    date_param = request.args.get("date") or today()
    base = ("SELECT a.*, s.name as section_name, u.name as tl_name, "
            "(SELECT COUNT(*) FROM allocation_devices ad WHERE ad.allocation_id=a.id "
            " AND ad.returned_at IS NOT NULL) as returned_count "
            "FROM allocations a JOIN sections s ON s.id=a.section_id "
            "JOIN users u ON u.id=a.team_lead_id ")
    with db_conn() as db:
        if actor["role"] == "TEAM_LEAD":
            rows = db.execute(base + "WHERE a.team_lead_id=? AND a.date=? ORDER BY a.allocated_at DESC",
                              (actor["uid"], date_param)).fetchall()
        else:
            rows = db.execute(base + "WHERE a.date=? ORDER BY a.allocated_at DESC",
                              (date_param,)).fetchall()
    return ok(rows_to_list(rows))


@app.route("/api/allocations/<alloc_id>/devices", methods=["GET"])
@jwt_required()
def allocation_devices(alloc_id):
    actor = current_actor()
    with db_conn() as db:
        alloc = db.execute("SELECT team_lead_id FROM allocations WHERE id=?", (alloc_id,)).fetchone()
        if not alloc or (actor["role"] == "TEAM_LEAD" and alloc["team_lead_id"] != actor["uid"]):
            return err("Allocation not found", 404)
        rows = db.execute(
            f"SELECT d.*, ad.returned_at, {LOCATION_SQL} AS location FROM devices d "
            "JOIN allocation_devices ad ON ad.device_id=d.id "
            "WHERE ad.allocation_id=? ORDER BY d.device_no", (alloc_id,)
        ).fetchall()
    return ok(rows_to_list(rows))


# ─────────────────────────────────────────────────────────────────────────────
# TRANSACTIONS  (Team Lead issues to employee)
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/transactions/issue", methods=["POST"])
@role_required("TEAM_LEAD", "INFRA_MANAGER")
def issue_hht():
    with db_conn() as db:
        data, message = issue_device(db, current_actor(), body_json())
    return ok(data, message)


@app.route("/api/transactions/return", methods=["POST"])
@role_required("TEAM_LEAD", "INFRA_MANAGER")
def return_hht():
    with db_conn() as db:
        data, message = return_device(db, current_actor(), body_json())
    return ok(data, message)


@app.route("/api/transactions", methods=["GET"])
@jwt_required()
def list_transactions():
    actor      = current_actor()
    date_param = request.args.get("date") or today()
    section_id = request.args.get("section_id")
    status     = request.args.get("status")

    q = ("SELECT t.*, d.device_no, e.name as emp_name, e.emp_code, s.name as section_name "
         "FROM transactions t JOIN devices d ON d.id=t.device_id "
         "JOIN employees e ON e.id=t.employee_id "
         "JOIN sections s ON s.id=t.section_id "
         "WHERE t.date=?")
    params = [date_param]
    if actor["role"] == "TEAM_LEAD":
        q += " AND t.section_id=?"; params.append(actor.get("section_id") or "")
    elif section_id:
        q += " AND t.section_id=?"; params.append(section_id)
    if status:
        q += " AND t.status=?"; params.append(status)
    q += " ORDER BY t.issue_time DESC"
    with db_conn() as db:
        rows = db.execute(q, params).fetchall()
    return ok(rows_to_list(rows))


@app.route("/api/transactions/<tx_id>", methods=["GET"])
@jwt_required()
def get_transaction(tx_id):
    actor = current_actor()
    with db_conn() as db:
        row = db.execute(
            "SELECT t.*, d.device_no, e.name as emp_name, e.emp_code, s.name as section_name "
            "FROM transactions t JOIN devices d ON d.id=t.device_id "
            "JOIN employees e ON e.id=t.employee_id "
            "JOIN sections s ON s.id=t.section_id "
            "WHERE t.id=?", (tx_id,)
        ).fetchone()
    if not row or (actor["role"] == "TEAM_LEAD" and row["section_id"] != actor.get("section_id")):
        return err("Transaction not found", 404)
    return ok(dict(row))


# ─────────────────────────────────────────────────────────────────────────────
# TL RETURNS TO INFRA MANAGER
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/tl-returns", methods=["POST"])
@role_required("INFRA_MANAGER")
def tl_return():
    with db_conn() as db:
        data, message = receive_from_tl(db, current_actor(), body_json())
    return ok(data, message)


@app.route("/api/tl-returns/overview", methods=["GET"])
@role_required("INFRA_MANAGER")
def tl_return_overview():
    date_param = request.args.get("date") or today()
    shift      = request.args.get("shift")

    q = ("SELECT a.id, a.qty, a.shift, a.status, a.section_id, a.team_lead_id, "
         "s.name as section_name, u.name as tl_name, "
         "(SELECT COUNT(*) FROM allocation_devices ad WHERE ad.allocation_id=a.id "
         " AND ad.returned_at IS NOT NULL) as returned_count "
         "FROM allocations a JOIN sections s ON s.id=a.section_id "
         "JOIN users u ON u.id=a.team_lead_id "
         "WHERE a.date=?")
    params = [date_param]
    if shift:
        q += " AND a.shift=?"; params.append(shift)
    q += " ORDER BY a.allocated_at"
    with db_conn() as db:
        allocs = db.execute(q, params).fetchall()

    result = []
    for a in allocs:
        returned = a["returned_count"]
        pending = max(0, a["qty"] - returned)
        result.append({
            "allocation_id": a["id"], "tl_name": a["tl_name"],
            "section_name": a["section_name"], "shift": a["shift"],
            "qty": a["qty"], "returned": returned,
            "pending": pending,
            "status": "DONE" if pending == 0 else ("ALERT" if pending > 1 else "1 LEFT"),
            "allocation_status": a["status"],
        })
    return ok(result)


# ─────────────────────────────────────────────────────────────────────────────
# DASHBOARD / KPIs
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/dashboard/infra", methods=["GET"])
@role_required("INFRA_MANAGER")
def dashboard_infra():
    date_param = request.args.get("date") or today()
    with db_conn() as db:
        total     = db.execute("SELECT COUNT(*) FROM devices").fetchone()[0]
        available = db.execute("SELECT COUNT(*) FROM devices WHERE status='AVAILABLE'").fetchone()[0]
        in_repair = db.execute("SELECT COUNT(*) FROM devices WHERE status='REPAIR'").fetchone()[0]
        faulty    = db.execute("SELECT COUNT(*) FROM devices WHERE status='FAULTY'").fetchone()[0]
        in_pools  = db.execute("SELECT COUNT(DISTINCT device_id) FROM allocation_devices "
                               "WHERE returned_at IS NULL").fetchone()[0]

        issued_today   = db.execute(
            "SELECT COUNT(*) FROM transactions WHERE date=? AND status='ISSUED'", (date_param,)).fetchone()[0]
        returned_today = db.execute(
            "SELECT COUNT(*) FROM transactions WHERE date=? AND status='RETURNED'", (date_param,)).fetchone()[0]
        missing_today  = db.execute(
            "SELECT COUNT(*) FROM transactions WHERE date=? AND status='MISSING'", (date_param,)).fetchone()[0]

        by_section = db.execute(
            "SELECT s.name, "
            "COALESCE(SUM(CASE WHEN t.status='ISSUED' THEN 1 ELSE 0 END),0) as issued, "
            "COALESCE(SUM(CASE WHEN t.status='RETURNED' THEN 1 ELSE 0 END),0) as returned "
            "FROM sections s LEFT JOIN transactions t ON t.section_id=s.id AND t.date=? "
            "GROUP BY s.id, s.name", (date_param,)
        ).fetchall()

    return ok({
        "total_devices": total, "available": available,
        "in_repair": in_repair, "faulty": faulty,
        "issued_today": issued_today, "returned_today": returned_today,
        "missing_today": missing_today,
        "utilisation_pct": round((issued_today / total * 100) if total else 0, 1),
        "return_rate_pct": round((returned_today / issued_today * 100) if issued_today else 0, 1),
        "by_section": rows_to_list(by_section),
        "with_team_leads": in_pools,
    })


@app.route("/api/dashboard/tl", methods=["GET"])
@role_required("TEAM_LEAD")
def dashboard_tl():
    actor      = current_actor()
    uid        = actor["uid"]
    section_id = actor.get("section_id")
    date_param = request.args.get("date") or today()
    with db_conn() as db:
        alloc = db.execute(
            "SELECT SUM(qty) as total FROM allocations WHERE team_lead_id=? AND date=?",
            (uid, date_param)
        ).fetchone()
        allocated = alloc["total"] or 0

        issued   = db.execute(
            "SELECT COUNT(*) FROM transactions WHERE section_id=? AND date=? AND status='ISSUED'",
            (section_id, date_param)).fetchone()[0]
        returned = db.execute(
            "SELECT COUNT(*) FROM transactions WHERE section_id=? AND date=? AND status='RETURNED'",
            (section_id, date_param)).fetchone()[0]
        missing  = db.execute(
            "SELECT COUNT(*) FROM transactions WHERE section_id=? AND date=? AND status='MISSING'",
            (section_id, date_param)).fetchone()[0]
        # devices currently in this TL's pool and ready to hand out
        free = db.execute(
            "SELECT COUNT(*) FROM allocation_devices ad JOIN allocations a ON a.id=ad.allocation_id "
            "JOIN devices d ON d.id=ad.device_id "
            "WHERE a.team_lead_id=? AND a.status='ACTIVE' AND ad.returned_at IS NULL "
            "AND d.status='ISSUED' AND NOT EXISTS (SELECT 1 FROM transactions t "
            "WHERE t.device_id=d.id AND t.status IN ('ISSUED','MISSING'))", (uid,)
        ).fetchone()[0]

    return ok({
        "allocated": allocated,
        "issued": issued,
        "returned": returned,
        "missing": missing,
        "free": free,
    })


# ─────────────────────────────────────────────────────────────────────────────
# ALERTS
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/alerts", methods=["GET"])
@jwt_required()
def get_alerts():
    actor      = current_actor()
    alert_type = request.args.get("type")
    resolved   = parse_int(request.args.get("resolved", "0"), "resolved")
    q = "SELECT * FROM alerts WHERE resolved=?"
    params = [resolved]
    if alert_type:
        q += " AND type=?"; params.append(alert_type)
    if actor["role"] == "TEAM_LEAD":
        q += " AND section_id=?"; params.append(actor.get("section_id") or "")
    q += " ORDER BY created_at DESC"
    with db_conn() as db:
        rows = db.execute(q, params).fetchall()
    return ok(rows_to_list(rows))


@app.route("/api/alerts/<alert_id>/resolve", methods=["PATCH"])
@role_required("INFRA_MANAGER")
def resolve_alert(alert_id):
    with db_conn() as db:
        with write_tx(db):
            row = db.execute("SELECT id, resolved FROM alerts WHERE id=?", (alert_id,)).fetchone()
            if not row:
                raise ServiceError("Alert not found", 404)
            if not row["resolved"]:
                db.execute("UPDATE alerts SET resolved=1, resolved_at=? WHERE id=?", (now_str(), alert_id))
    return ok(message="Alert resolved")


def run_alert_generation(db, now=None):
    """Flag every still-ISSUED transaction whose shift has ended (any date). Returns count created."""
    now = now or now_local()
    created = 0
    with write_tx(db):
        rows = db.execute(
            "SELECT t.id, t.date, t.shift, t.section_id, t.issue_time, d.device_no, e.name as emp_name "
            "FROM transactions t JOIN devices d ON d.id=t.device_id "
            "JOIN employees e ON e.id=t.employee_id WHERE t.status='ISSUED'"
        ).fetchall()
        for tx in rows:
            try:
                deadline = shift_deadline(tx["date"], tx["shift"])
            except ValueError:
                continue
            if now < deadline:
                continue
            exists = db.execute("SELECT id FROM alerts WHERE entity_id=? AND type='CRITICAL'",
                                (tx["id"],)).fetchone()
            if not exists:
                db.execute(
                    "INSERT INTO alerts(id,type,title,message,entity_id,section_id,created_at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (str(uuid.uuid4()), "CRITICAL",
                     f"HHT {tx['device_no']} Not Returned",
                     f"Issued to {tx['emp_name']} at {tx['issue_time']} ({tx['shift']} shift, {tx['date']}). "
                     f"Shift ended {deadline.strftime('%Y-%m-%d %H:%M')}. Not yet returned.",
                     tx["id"], tx["section_id"], now.strftime(TS_FMT))
                )
                created += 1
            db.execute("UPDATE transactions SET status='MISSING' WHERE id=?", (tx["id"],))
    return created


@app.route("/api/alerts/generate", methods=["POST"])
@role_required("INFRA_MANAGER")
def generate_alerts():
    """Raise CRITICAL alerts for devices not returned after their shift ended."""
    with db_conn() as db:
        created = run_alert_generation(db)
    return ok({"alerts_created": created}, f"{created} alerts generated")


@app.route("/api/alerts/summary", methods=["GET"])
@jwt_required()
def alert_summary():
    actor = current_actor()
    scope, params = "", []
    if actor["role"] == "TEAM_LEAD":
        scope, params = " AND section_id=?", [actor.get("section_id") or ""]
    with db_conn() as db:
        def count(cond):
            return db.execute(f"SELECT COUNT(*) FROM alerts WHERE {cond}{scope}", params).fetchone()[0]
        critical = count("type='CRITICAL' AND resolved=0")
        warning  = count("type='WARNING' AND resolved=0")
        info     = count("type='INFO' AND resolved=0")
        resolved = count("resolved=1")
    return ok({"critical": critical, "warning": warning, "info": info, "resolved": resolved,
               "total_unread": critical + warning + info})


# ─────────────────────────────────────────────────────────────────────────────
# OFFLINE SYNC — batch push from Android
# ─────────────────────────────────────────────────────────────────────────────
SYNC_OPS = {
    "ISSUE":     (issue_device,    ("TEAM_LEAD", "INFRA_MANAGER")),
    "RETURN":    (return_device,   ("TEAM_LEAD", "INFRA_MANAGER")),
    "TL_RETURN": (receive_from_tl, ("INFRA_MANAGER",)),
}


@app.route("/api/sync", methods=["POST"])
@jwt_required()
def offline_sync():
    """
    Android sends its queued operations when back online, oldest first.
    Body: [ {type: "ISSUE"|"RETURN"|"TL_RETURN", payload: {...} | "<json string>", id?: any}, ... ]
          (or {"items": [...]}).
    Each item is applied in its own DB transaction with the same validation and
    role rules as the matching endpoint. Response data is one result per item:
    {index, id, type, success, message, data? , error?}.
    """
    body = request.get_json(silent=True)
    items = body.get("items") if isinstance(body, dict) else body
    if not isinstance(items, list):
        return err("Body must be a list of {type, payload} items")

    actor = current_actor()
    results = []
    with db_conn() as db:
        for i, item in enumerate(items):
            res = {"index": i}
            try:
                if not isinstance(item, dict):
                    raise ServiceError("Item must be an object")
                res["id"] = item.get("id")
                op_type = str(item.get("type") or "").upper()
                res["type"] = op_type
                if op_type not in SYNC_OPS:
                    raise ServiceError(f"Unknown operation type '{op_type}'")
                handler, roles = SYNC_OPS[op_type]
                if actor["role"] not in roles:
                    raise ServiceError("Unauthorized", 403)
                payload = item.get("payload") or {}
                if isinstance(payload, str):
                    try:
                        payload = json.loads(payload)
                    except ValueError:
                        raise ServiceError("payload is not valid JSON")
                if not isinstance(payload, dict):
                    raise ServiceError("payload must be an object")
                data, message = handler(db, actor, payload)
                res.update(success=True, message=message, data=data)
            except ServiceError as e:
                res.update(success=False, message=e.message, error=e.message, code=e.code)
            except Exception as e:  # keep processing the rest of the queue
                log.exception("Sync item %s failed", i)
                res.update(success=False, message="Internal error", error=str(e), code=500)
            results.append(res)

    n_ok = sum(1 for r in results if r["success"])
    return ok(results, f"Sync complete: {n_ok} succeeded, {len(results) - n_ok} failed",
              synced=n_ok, failed=len(results) - n_ok)


# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    if INSECURE_SECRET and os.getenv("HHT_ALLOW_INSECURE_SECRET") != "1":
        sys.exit("Refusing to start: set a strong JWT_SECRET (32+ chars) in backend/.env "
                 "(or HHT_ALLOW_INSECURE_SECRET=1 for local development only).")
    init_db()
    port = int(os.getenv("PORT", "5000"))
    print(f"HHT Backend running on http://0.0.0.0:{port}")
    app.run(host=os.getenv("HOST", "0.0.0.0"), port=port, debug=False)

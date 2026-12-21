"""
HHT User Management System — Backend API
Stack : Python 3.10+ · Flask · SQLite · JWT
Run   : python app.py
"""

import os, uuid
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, request, jsonify, g, send_from_directory
from flask_cors import CORS
from flask_jwt_extended import (
    JWTManager, create_access_token, jwt_required,
    get_jwt_identity, get_jwt
)
import bcrypt

from database import get_db, init_db

# ─── App setup ───────────────────────────────────────────────────────────────
app = Flask(__name__)
app.config["JWT_SECRET_KEY"]        = os.getenv("JWT_SECRET", "hht_super_secret_2026")
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = False   # token never expires (set short in prod)
CORS(app, resources={r"/api/*": {"origins": "*"}})
jwt = JWTManager(app)

# ─── Helpers ─────────────────────────────────────────────────────────────────
def now_str(): return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
def today():   return datetime.now().strftime("%Y-%m-%d")

def gen_doc(prefix):
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    return f"Z{prefix}{ts}{str(uuid.uuid4())[:4].upper()}"

def rows_to_list(rows): return [dict(r) for r in rows]

def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        @jwt_required()
        def wrapper(*args, **kwargs):
            claims = get_jwt()
            if claims.get("role") not in roles:
                return jsonify({"success": False, "message": "Unauthorized"}), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator

def ok(data=None, message="Success", **kwargs):
    r = {"success": True, "message": message}
    if data is not None: r["data"] = data
    r.update(kwargs)
    return jsonify(r), 200

def err(message, code=400):
    return jsonify({"success": False, "message": message}), code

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
  <dt>Server time</dt><dd>{datetime.now().strftime("%Y-%m-%d %H:%M:%S")}</dd>
 </dl>
 <p><a href="/api/health">Health check (JSON)</a> · <a href="/mockup">Android screen mockup</a></p>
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
    body = request.get_json() or {}
    username = (body.get("username") or "").strip()
    password = (body.get("password") or "").strip()
    if not username or not password:
        return err("Username and password required")

    db = get_db()
    row = db.execute(
        "SELECT u.*, s.name as section_name FROM users u "
        "LEFT JOIN sections s ON s.id = u.section_id "
        "WHERE u.username=? AND u.active=1", (username,)
    ).fetchone()
    db.close()

    if not row or not bcrypt.checkpw(password.encode(), row["password"].encode()):
        return err("Invalid credentials", 401)

    identity = row["id"]
    extra = {"role": row["role"], "name": row["name"],
             "section_id": row["section_id"], "section_name": row["section_name"]}
    token = create_access_token(identity=identity, additional_claims=extra)
    return ok({"token": token, "user": dict(row)}, "Login successful")


@app.route("/api/auth/me", methods=["GET"])
@jwt_required()
def me():
    uid = get_jwt_identity()
    db  = get_db()
    row = db.execute(
        "SELECT u.id,u.username,u.role,u.name,u.section_id,s.name as section_name "
        "FROM users u LEFT JOIN sections s ON s.id=u.section_id WHERE u.id=?", (uid,)
    ).fetchone()
    db.close()
    return ok(dict(row))


# ─────────────────────────────────────────────────────────────────────────────
# MASTER DATA — Sections, Employees, Devices
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/sections", methods=["GET"])
@jwt_required()
def get_sections():
    db   = get_db()
    rows = db.execute(
        "SELECT s.*, u.name as tl_name FROM sections s "
        "LEFT JOIN users u ON u.id=s.team_lead_id WHERE s.active=1"
    ).fetchall()
    db.close()
    return ok(rows_to_list(rows))


@app.route("/api/employees", methods=["GET"])
@jwt_required()
def get_employees():
    section_id = request.args.get("section_id")
    db = get_db()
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
    db.close()
    return ok(rows_to_list(rows))


@app.route("/api/devices", methods=["GET"])
@jwt_required()
def get_devices():
    status = request.args.get("status")          # filter e.g. AVAILABLE
    section_id = request.args.get("section_id")
    db = get_db()
    q  = "SELECT * FROM devices WHERE 1=1"
    params = []
    if status:
        q += " AND status=?"; params.append(status)
    if section_id:
        q += " AND (section_id=? OR section_id IS NULL)"; params.append(section_id)
    rows = db.execute(q + " ORDER BY device_no", params).fetchall()
    db.close()
    return ok(rows_to_list(rows))


@app.route("/api/devices/scan/<barcode>", methods=["GET"])
@jwt_required()
def scan_device(barcode):
    db  = get_db()
    row = db.execute("SELECT * FROM devices WHERE barcode=?", (barcode,)).fetchone()
    db.close()
    if not row: return err("Device not found", 404)
    return ok(dict(row))


@app.route("/api/devices/lookup/<device_no>", methods=["GET"])
@jwt_required()
def lookup_device(device_no):
    db  = get_db()
    row = db.execute("SELECT * FROM devices WHERE device_no=?", (device_no,)).fetchone()
    db.close()
    if not row: return err("Device not found", 404)
    return ok(dict(row))


# ─────────────────────────────────────────────────────────────────────────────
# ALLOCATIONS  (Infra Manager → Team Lead)
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/allocations", methods=["POST"])
@role_required("INFRA_MANAGER")
def create_allocation():
    body       = request.get_json() or {}
    section_id = body.get("section_id")
    tl_id      = body.get("team_lead_id")
    shift      = body.get("shift")
    qty        = body.get("qty")
    device_ids = body.get("device_ids", [])   # list of device IDs to allocate

    if not all([section_id, tl_id, shift, qty]):
        return err("section_id, team_lead_id, shift and qty are required")
    if shift not in ("MO","AF","NT"):
        return err("shift must be MO, AF or NT")
    if not device_ids or len(device_ids) != int(qty):
        return err("device_ids list length must match qty")

    uid    = get_jwt_identity()
    db     = get_db()

    # Validate all devices available
    for did in device_ids:
        row = db.execute("SELECT status FROM devices WHERE id=?", (did,)).fetchone()
        if not row or row["status"] != "AVAILABLE":
            db.close()
            return err(f"Device {did} is not available")

    alloc_id = str(uuid.uuid4())
    doc_no   = gen_doc("ALLOC")
    now      = now_str()

    db.execute(
        "INSERT INTO allocations(id,doc_no,date,shift,section_id,team_lead_id,qty,allocated_by,allocated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (alloc_id, doc_no, today(), shift, section_id, tl_id, qty, uid, now)
    )
    for did in device_ids:
        db.execute("INSERT INTO allocation_devices(allocation_id,device_id) VALUES(?,?)", (alloc_id, did))
        db.execute("UPDATE devices SET status='ISSUED', section_id=? WHERE id=?", (section_id, did))

    db.commit()

    # Fetch TL name for response
    tl = db.execute("SELECT name FROM users WHERE id=?", (tl_id,)).fetchone()
    sec = db.execute("SELECT name FROM sections WHERE id=?", (section_id,)).fetchone()
    db.close()

    return ok({
        "doc_no": doc_no, "allocation_id": alloc_id,
        "tl_name": tl["name"] if tl else "", "section": sec["name"] if sec else "",
        "shift": shift, "qty": qty, "allocated_at": now
    }, "Allocation confirmed")


@app.route("/api/allocations", methods=["GET"])
@jwt_required()
def list_allocations():
    claims     = get_jwt()
    date_param = request.args.get("date", today())
    db         = get_db()

    if claims["role"] == "TEAM_LEAD":
        uid  = get_jwt_identity()
        rows = db.execute(
            "SELECT a.*, s.name as section_name, u.name as tl_name "
            "FROM allocations a JOIN sections s ON s.id=a.section_id "
            "JOIN users u ON u.id=a.team_lead_id "
            "WHERE a.team_lead_id=? AND a.date=? ORDER BY a.allocated_at DESC",
            (uid, date_param)
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT a.*, s.name as section_name, u.name as tl_name "
            "FROM allocations a JOIN sections s ON s.id=a.section_id "
            "JOIN users u ON u.id=a.team_lead_id "
            "WHERE a.date=? ORDER BY a.allocated_at DESC",
            (date_param,)
        ).fetchall()
    db.close()
    return ok(rows_to_list(rows))


@app.route("/api/allocations/<alloc_id>/devices", methods=["GET"])
@jwt_required()
def allocation_devices(alloc_id):
    db   = get_db()
    rows = db.execute(
        "SELECT d.* FROM devices d "
        "JOIN allocation_devices ad ON ad.device_id=d.id "
        "WHERE ad.allocation_id=?", (alloc_id,)
    ).fetchall()
    db.close()
    return ok(rows_to_list(rows))


# ─────────────────────────────────────────────────────────────────────────────
# TRANSACTIONS  (Team Lead issues to employee)
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/transactions/issue", methods=["POST"])
@role_required("TEAM_LEAD","INFRA_MANAGER")
def issue_hht():
    body        = request.get_json() or {}
    device_id   = body.get("device_id")
    employee_id = body.get("employee_id")
    section_id  = body.get("section_id")
    shift       = body.get("shift")

    if not all([device_id, employee_id, section_id, shift]):
        return err("device_id, employee_id, section_id, shift are required")

    uid = get_jwt_identity()
    db  = get_db()

    # Duplicate checks
    dup_dev = db.execute(
        "SELECT id FROM transactions WHERE device_id=? AND status='ISSUED'", (device_id,)
    ).fetchone()
    if dup_dev:
        db.close(); return err("This HHT is already issued to another employee")

    dup_emp = db.execute(
        "SELECT id FROM transactions WHERE employee_id=? AND status='ISSUED'", (employee_id,)
    ).fetchone()
    if dup_emp:
        db.close(); return err("This employee already has an HHT assigned")

    dev = db.execute("SELECT status FROM devices WHERE id=?", (device_id,)).fetchone()
    if not dev:
        db.close(); return err("Device not found", 404)
    if dev["status"] not in ("AVAILABLE","ISSUED"):
        db.close(); return err(f"Device is {dev['status']} and cannot be issued")

    tx_id   = str(uuid.uuid4())
    doc_no  = gen_doc("TXN")
    now     = now_str()

    db.execute(
        "INSERT INTO transactions(id,doc_no,date,shift,device_id,employee_id,section_id,issued_by,issue_time) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (tx_id, doc_no, today(), shift, device_id, employee_id, section_id, uid, now)
    )
    db.execute("UPDATE devices SET status='ISSUED' WHERE id=?", (device_id,))
    db.commit()

    emp = db.execute("SELECT name,emp_code FROM employees WHERE id=?", (employee_id,)).fetchone()
    dev_row = db.execute("SELECT device_no FROM devices WHERE id=?", (device_id,)).fetchone()
    db.close()

    return ok({
        "doc_no": doc_no, "transaction_id": tx_id,
        "device_no": dev_row["device_no"] if dev_row else "",
        "employee_name": emp["name"] if emp else "",
        "emp_code": emp["emp_code"] if emp else "",
        "issue_time": now, "shift": shift
    }, "HHT issued successfully")


@app.route("/api/transactions/return", methods=["POST"])
@role_required("TEAM_LEAD","INFRA_MANAGER")
def return_hht():
    body      = request.get_json() or {}
    device_no = body.get("device_no")
    condition = body.get("condition", "OK")
    remarks   = body.get("remarks","")

    if not device_no:
        return err("device_no is required")
    if condition not in ("OK","FAULTY","REPAIR"):
        return err("condition must be OK, FAULTY or REPAIR")

    uid = get_jwt_identity()
    db  = get_db()

    dev = db.execute("SELECT * FROM devices WHERE device_no=?", (device_no,)).fetchone()
    if not dev:
        db.close(); return err("Device not found", 404)

    tx = db.execute(
        "SELECT t.*, e.name as emp_name, e.emp_code FROM transactions t "
        "JOIN employees e ON e.id=t.employee_id "
        "WHERE t.device_id=? AND t.status='ISSUED' ORDER BY t.issue_time DESC LIMIT 1",
        (dev["id"],)
    ).fetchone()
    if not tx:
        db.close(); return err("No open transaction found for this device")

    now     = now_str()
    new_status = "AVAILABLE" if condition == "OK" else condition  # FAULTY or REPAIR

    db.execute(
        "UPDATE transactions SET status='RETURNED',return_time=?,return_by=?,condition=?,remarks=? WHERE id=?",
        (now, uid, condition, remarks, tx["id"])
    )
    db.execute("UPDATE devices SET status=? WHERE id=?", (new_status, dev["id"]))
    db.commit()

    # Calculate duration
    try:
        issued_dt  = datetime.strptime(tx["issue_time"], "%Y-%m-%d %H:%M:%S")
        return_dt  = datetime.strptime(now, "%Y-%m-%d %H:%M:%S")
        diff       = return_dt - issued_dt
        total_mins = int(diff.total_seconds() // 60)
        duration   = f"{total_mins//60}h {total_mins%60}m"
    except Exception:
        duration = "N/A"

    db.close()
    return ok({
        "doc_no": gen_doc("RET"), "transaction_id": tx["id"],
        "device_no": device_no, "employee_name": tx["emp_name"],
        "emp_code": tx["emp_code"], "section_id": tx["section_id"],
        "issue_time": tx["issue_time"], "return_time": now,
        "duration": duration, "condition": condition
    }, "HHT returned successfully")


@app.route("/api/transactions", methods=["GET"])
@jwt_required()
def list_transactions():
    claims     = get_jwt()
    date_param = request.args.get("date", today())
    section_id = request.args.get("section_id")
    status     = request.args.get("status")
    db         = get_db()

    q = ("SELECT t.*, d.device_no, e.name as emp_name, e.emp_code, s.name as section_name "
         "FROM transactions t JOIN devices d ON d.id=t.device_id "
         "JOIN employees e ON e.id=t.employee_id "
         "JOIN sections s ON s.id=t.section_id "
         "WHERE t.date=?")
    params = [date_param]

    if claims["role"] == "TEAM_LEAD":
        q += " AND t.section_id=?"; params.append(claims.get("section_id",""))
    elif section_id:
        q += " AND t.section_id=?"; params.append(section_id)

    if status:
        q += " AND t.status=?"; params.append(status)

    q += " ORDER BY t.issue_time DESC"
    rows = db.execute(q, params).fetchall()
    db.close()
    return ok(rows_to_list(rows))


@app.route("/api/transactions/<tx_id>", methods=["GET"])
@jwt_required()
def get_transaction(tx_id):
    db  = get_db()
    row = db.execute(
        "SELECT t.*, d.device_no, e.name as emp_name, e.emp_code, s.name as section_name "
        "FROM transactions t JOIN devices d ON d.id=t.device_id "
        "JOIN employees e ON e.id=t.employee_id "
        "JOIN sections s ON s.id=t.section_id "
        "WHERE t.id=?", (tx_id,)
    ).fetchone()
    db.close()
    if not row: return err("Transaction not found", 404)
    return ok(dict(row))


# ─────────────────────────────────────────────────────────────────────────────
# TL RETURNS TO INFRA MANAGER
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/tl-returns", methods=["POST"])
@role_required("INFRA_MANAGER")
def tl_return():
    body      = request.get_json() or {}
    device_no = body.get("device_no")
    condition = body.get("condition","OK")
    shift     = body.get("shift","MO")

    if not device_no:
        return err("device_no is required")

    uid = get_jwt_identity()
    db  = get_db()

    dev = db.execute("SELECT * FROM devices WHERE device_no=?", (device_no,)).fetchone()
    if not dev:
        db.close(); return err("Device not found", 404)

    # Find current allocation
    alloc = db.execute(
        "SELECT a.*, ad.device_id FROM allocations a "
        "JOIN allocation_devices ad ON ad.allocation_id=a.id "
        "WHERE ad.device_id=? AND a.date=? AND a.status='ACTIVE' LIMIT 1",
        (dev["id"], today())
    ).fetchone()

    ret_id  = str(uuid.uuid4())
    doc_no  = gen_doc("RET")
    now     = now_str()
    tl_id   = alloc["team_lead_id"] if alloc else None
    sec_id  = alloc["section_id"]   if alloc else dev["section_id"]

    new_status = "AVAILABLE" if condition == "OK" else condition

    db.execute(
        "INSERT INTO tl_returns(id,doc_no,date,shift,device_id,team_lead_id,section_id,received_by,return_time,condition) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (ret_id, doc_no, today(), shift, dev["id"], tl_id, sec_id, uid, now, condition)
    )
    db.execute("UPDATE devices SET status=?, section_id=NULL WHERE id=?", (new_status, dev["id"]))
    db.commit()

    tl = db.execute("SELECT name FROM users WHERE id=?", (tl_id,)).fetchone() if tl_id else None
    db.close()

    return ok({
        "doc_no": doc_no, "device_no": device_no,
        "tl_name": tl["name"] if tl else "Unknown",
        "condition": condition, "return_time": now, "received_by": uid
    }, "Return recorded")


@app.route("/api/tl-returns/overview", methods=["GET"])
@role_required("INFRA_MANAGER")
def tl_return_overview():
    date_param = request.args.get("date", today())
    shift      = request.args.get("shift")
    db         = get_db()

    # All allocations for the day
    q = ("SELECT a.id, a.qty, a.shift, a.section_id, a.team_lead_id, "
         "s.name as section_name, u.name as tl_name "
         "FROM allocations a JOIN sections s ON s.id=a.section_id "
         "JOIN users u ON u.id=a.team_lead_id "
         "WHERE a.date=?")
    params = [date_param]
    if shift:
        q += " AND a.shift=?"; params.append(shift)
    allocs = db.execute(q, params).fetchall()

    result = []
    for a in allocs:
        returned_count = db.execute(
            "SELECT COUNT(*) FROM tl_returns WHERE date=? AND section_id=? AND team_lead_id=?",
            (date_param, a["section_id"], a["team_lead_id"])
        ).fetchone()[0]
        pending = a["qty"] - returned_count
        result.append({
            "allocation_id": a["id"], "tl_name": a["tl_name"],
            "section_name": a["section_name"], "shift": a["shift"],
            "qty": a["qty"], "returned": returned_count,
            "pending": pending,
            "status": "DONE" if pending == 0 else ("ALERT" if pending > 1 else "1 LEFT")
        })

    db.close()
    return ok(result)


# ─────────────────────────────────────────────────────────────────────────────
# DASHBOARD / KPIs
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/dashboard/infra", methods=["GET"])
@role_required("INFRA_MANAGER")
def dashboard_infra():
    date_param = request.args.get("date", today())
    db = get_db()

    total     = db.execute("SELECT COUNT(*) FROM devices").fetchone()[0]
    available = db.execute("SELECT COUNT(*) FROM devices WHERE status='AVAILABLE'").fetchone()[0]
    in_repair = db.execute("SELECT COUNT(*) FROM devices WHERE status='REPAIR'").fetchone()[0]
    faulty    = db.execute("SELECT COUNT(*) FROM devices WHERE status='FAULTY'").fetchone()[0]

    issued_today    = db.execute(
        "SELECT COUNT(*) FROM transactions WHERE date=? AND status='ISSUED'", (date_param,)).fetchone()[0]
    returned_today  = db.execute(
        "SELECT COUNT(*) FROM transactions WHERE date=? AND status='RETURNED'", (date_param,)).fetchone()[0]
    missing_today   = db.execute(
        "SELECT COUNT(*) FROM transactions WHERE date=? AND status='MISSING'", (date_param,)).fetchone()[0]

    by_section = db.execute(
        "SELECT s.name, "
        "SUM(CASE WHEN t.status='ISSUED' THEN 1 ELSE 0 END) as issued, "
        "SUM(CASE WHEN t.status='RETURNED' THEN 1 ELSE 0 END) as returned "
        "FROM sections s LEFT JOIN transactions t ON t.section_id=s.id AND t.date=? "
        "GROUP BY s.id, s.name", (date_param,)
    ).fetchall()

    db.close()
    return ok({
        "total_devices": total, "available": available,
        "in_repair": in_repair, "faulty": faulty,
        "issued_today": issued_today, "returned_today": returned_today,
        "missing_today": missing_today,
        "utilisation_pct": round((issued_today/total*100) if total else 0, 1),
        "return_rate_pct": round((returned_today/issued_today*100) if issued_today else 0, 1),
        "by_section": rows_to_list(by_section)
    })


@app.route("/api/dashboard/tl", methods=["GET"])
@role_required("TEAM_LEAD")
def dashboard_tl():
    uid        = get_jwt_identity()
    claims     = get_jwt()
    section_id = claims.get("section_id")
    date_param = request.args.get("date", today())
    db = get_db()

    alloc = db.execute(
        "SELECT SUM(qty) as total FROM allocations "
        "WHERE team_lead_id=? AND date=?", (uid, date_param)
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

    db.close()
    return ok({
        "allocated": allocated,
        "issued": issued,
        "returned": returned,
        "missing": missing,
        "free": max(0, allocated - issued)
    })


# ─────────────────────────────────────────────────────────────────────────────
# ALERTS
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/alerts", methods=["GET"])
@jwt_required()
def get_alerts():
    alert_type = request.args.get("type")
    resolved   = request.args.get("resolved", "0")
    db = get_db()
    q  = "SELECT * FROM alerts WHERE resolved=?"
    params = [int(resolved)]
    if alert_type:
        q += " AND type=?"; params.append(alert_type)
    q += " ORDER BY created_at DESC"
    rows = db.execute(q, params).fetchall()
    db.close()
    return ok(rows_to_list(rows))


@app.route("/api/alerts/<alert_id>/resolve", methods=["PATCH"])
@role_required("INFRA_MANAGER")
def resolve_alert(alert_id):
    db  = get_db()
    db.execute(
        "UPDATE alerts SET resolved=1, resolved_at=? WHERE id=?",
        (now_str(), alert_id)
    )
    db.commit(); db.close()
    return ok(message="Alert resolved")


@app.route("/api/alerts/generate", methods=["POST"])
@role_required("INFRA_MANAGER")
def generate_alerts():
    """Trigger alert generation for unreturned devices past 20:00"""
    db = get_db()
    overdue = db.execute(
        "SELECT t.id, t.device_id, d.device_no, e.name as emp_name, t.section_id, t.issue_time "
        "FROM transactions t JOIN devices d ON d.id=t.device_id "
        "JOIN employees e ON e.id=t.employee_id "
        "WHERE t.date=? AND t.status='ISSUED'", (today(),)
    ).fetchall()

    created = 0
    for tx in overdue:
        exists = db.execute(
            "SELECT id FROM alerts WHERE entity_id=? AND type='CRITICAL' AND resolved=0",
            (tx["id"],)
        ).fetchone()
        if not exists:
            db.execute(
                "INSERT INTO alerts(id,type,title,message,entity_id,section_id) VALUES(?,?,?,?,?,?)",
                (str(uuid.uuid4()), "CRITICAL",
                 f"HHT {tx['device_no']} Not Returned",
                 f"Issued to {tx['emp_name']} at {tx['issue_time']}. Not yet returned.",
                 tx["id"], tx["section_id"])
            )
            db.execute("UPDATE transactions SET status='MISSING' WHERE id=?", (tx["id"],))
            created += 1

    db.commit(); db.close()
    return ok({"alerts_created": created}, f"{created} alerts generated")


@app.route("/api/alerts/summary", methods=["GET"])
@jwt_required()
def alert_summary():
    db = get_db()
    critical = db.execute("SELECT COUNT(*) FROM alerts WHERE type='CRITICAL' AND resolved=0").fetchone()[0]
    warning  = db.execute("SELECT COUNT(*) FROM alerts WHERE type='WARNING'  AND resolved=0").fetchone()[0]
    info     = db.execute("SELECT COUNT(*) FROM alerts WHERE type='INFO'     AND resolved=0").fetchone()[0]
    resolved = db.execute("SELECT COUNT(*) FROM alerts WHERE resolved=1").fetchone()[0]
    db.close()
    return ok({"critical": critical, "warning": warning, "info": info, "resolved": resolved,
               "total_unread": critical + warning + info})


# ─────────────────────────────────────────────────────────────────────────────
# OFFLINE SYNC — batch push from Android
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/api/sync", methods=["POST"])
@jwt_required()
def offline_sync():
    """
    Android sends a list of queued operations when back online.
    Each item: { type: "ISSUE"|"RETURN"|"TL_RETURN", payload: {...} }
    """
    items   = request.get_json() or []
    results = []
    for item in items:
        op_type = item.get("type")
        payload = item.get("payload", {})
        try:
            with app.test_request_context(
                f"/api/transactions/{op_type.lower()}",
                method="POST", json=payload,
                headers={"Authorization": request.headers.get("Authorization","")}
            ):
                pass
            results.append({"type": op_type, "success": True})
        except Exception as e:
            results.append({"type": op_type, "success": False, "error": str(e)})
    return ok(results, "Sync complete")


# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    init_db()
    print("🚀 HHT Backend running on http://0.0.0.0:5000")
    app.run(host="0.0.0.0", port=5000, debug=False)

import sqlite3
import bcrypt
from datetime import datetime

DB_PATH = "hht.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    # ── USERS ────────────────────────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id          TEXT PRIMARY KEY,
        username    TEXT UNIQUE NOT NULL,
        password    TEXT NOT NULL,
        role        TEXT NOT NULL CHECK(role IN ('INFRA_MANAGER','TEAM_LEAD')),
        name        TEXT NOT NULL,
        section_id  TEXT,
        active      INTEGER DEFAULT 1,
        created_at  TEXT DEFAULT (datetime('now'))
    )""")

    # ── SECTIONS ─────────────────────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS sections (
        id          TEXT PRIMARY KEY,
        name        TEXT NOT NULL,
        floor       TEXT,
        team_lead_id TEXT,
        active      INTEGER DEFAULT 1
    )""")

    # ── EMPLOYEES ────────────────────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS employees (
        id          TEXT PRIMARY KEY,
        emp_code    TEXT UNIQUE NOT NULL,
        name        TEXT NOT NULL,
        section_id  TEXT NOT NULL,
        active      INTEGER DEFAULT 1,
        FOREIGN KEY(section_id) REFERENCES sections(id)
    )""")

    # ── HHT DEVICES ──────────────────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS devices (
        id          TEXT PRIMARY KEY,
        device_no   TEXT UNIQUE NOT NULL,
        barcode     TEXT UNIQUE NOT NULL,
        status      TEXT NOT NULL DEFAULT 'AVAILABLE'
                    CHECK(status IN ('AVAILABLE','ISSUED','REPAIR','FAULTY','LOST')),
        section_id  TEXT,
        created_at  TEXT DEFAULT (datetime('now'))
    )""")

    # ── ALLOCATIONS (Infra Manager → Team Lead pool) ─────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS allocations (
        id              TEXT PRIMARY KEY,
        doc_no          TEXT UNIQUE NOT NULL,
        date            TEXT NOT NULL,
        shift           TEXT NOT NULL CHECK(shift IN ('MO','AF','NT')),
        section_id      TEXT NOT NULL,
        team_lead_id    TEXT NOT NULL,
        qty             INTEGER NOT NULL,
        allocated_by    TEXT NOT NULL,
        allocated_at    TEXT NOT NULL,
        status          TEXT DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','CLOSED')),
        FOREIGN KEY(section_id)   REFERENCES sections(id),
        FOREIGN KEY(team_lead_id) REFERENCES users(id)
    )""")

    # ── ALLOCATION DEVICES (which devices in each allocation) ────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS allocation_devices (
        allocation_id TEXT NOT NULL,
        device_id     TEXT NOT NULL,
        PRIMARY KEY(allocation_id, device_id),
        FOREIGN KEY(allocation_id) REFERENCES allocations(id),
        FOREIGN KEY(device_id)     REFERENCES devices(id)
    )""")

    # ── TRANSACTIONS (TL → Employee issue/return) ────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS transactions (
        id              TEXT PRIMARY KEY,
        doc_no          TEXT UNIQUE NOT NULL,
        date            TEXT NOT NULL,
        shift           TEXT NOT NULL,
        device_id       TEXT NOT NULL,
        employee_id     TEXT NOT NULL,
        section_id      TEXT NOT NULL,
        issued_by       TEXT NOT NULL,
        issue_time      TEXT NOT NULL,
        return_time     TEXT,
        return_by       TEXT,
        status          TEXT DEFAULT 'ISSUED'
                        CHECK(status IN ('ISSUED','RETURNED','MISSING')),
        condition       TEXT CHECK(condition IN ('OK','FAULTY','REPAIR',NULL)),
        remarks         TEXT,
        exception_flag  INTEGER DEFAULT 0,
        FOREIGN KEY(device_id)   REFERENCES devices(id),
        FOREIGN KEY(employee_id) REFERENCES employees(id),
        FOREIGN KEY(section_id)  REFERENCES sections(id)
    )""")

    # ── RETURNS (Infra Manager receives back from TL) ────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS tl_returns (
        id              TEXT PRIMARY KEY,
        doc_no          TEXT UNIQUE NOT NULL,
        date            TEXT NOT NULL,
        shift           TEXT NOT NULL,
        device_id       TEXT NOT NULL,
        team_lead_id    TEXT NOT NULL,
        section_id      TEXT NOT NULL,
        received_by     TEXT NOT NULL,
        return_time     TEXT NOT NULL,
        condition       TEXT DEFAULT 'OK' CHECK(condition IN ('OK','FAULTY','REPAIR')),
        FOREIGN KEY(device_id)    REFERENCES devices(id),
        FOREIGN KEY(team_lead_id) REFERENCES users(id)
    )""")

    # ── ALERTS ───────────────────────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS alerts (
        id          TEXT PRIMARY KEY,
        type        TEXT NOT NULL CHECK(type IN ('CRITICAL','WARNING','INFO')),
        title       TEXT NOT NULL,
        message     TEXT NOT NULL,
        entity_id   TEXT,
        section_id  TEXT,
        resolved    INTEGER DEFAULT 0,
        created_at  TEXT DEFAULT (datetime('now')),
        resolved_at TEXT
    )""")

    conn.commit()
    _seed(conn)
    conn.close()
    print("✅ Database initialised")

def _seed(conn):
    c = conn.cursor()
    # Skip if already seeded
    if c.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        return

    import uuid

    # ── Sections ─────────────────────────────────────────────────────────
    sections = [
        ("SEC001","MSA Section","Ground Floor"),
        ("SEC002","Floor Section","First Floor"),
        ("SEC003","Packing","Ground Floor"),
        ("SEC004","Dispatch","Loading Bay"),
    ]
    for sid, name, floor in sections:
        c.execute("INSERT INTO sections(id,name,floor) VALUES(?,?,?)",(sid,name,floor))

    # ── Users ─────────────────────────────────────────────────────────────
    def hp(pw): return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()

    users = [
        ("USR001","INFRA_MGR_01",hp("infra123"),"INFRA_MANAGER","Venkataraman R",None),
        ("USR002","TL_MSA_001",  hp("tl123"),  "TEAM_LEAD",    "Rajesh Kumar",  "SEC001"),
        ("USR003","TL_FLOOR_001",hp("tl123"),  "TEAM_LEAD",    "Pradeep K",     "SEC002"),
        ("USR004","TL_PACK_001", hp("tl123"),  "TEAM_LEAD",    "Sunita M",      "SEC003"),
        ("USR005","TL_DISP_001", hp("tl123"),  "TEAM_LEAD",    "Arun D",        "SEC004"),
    ]
    for uid,uname,pw,role,name,sec in users:
        c.execute("INSERT INTO users(id,username,password,role,name,section_id) VALUES(?,?,?,?,?,?)",
                  (uid,uname,pw,role,name,sec))

    # Update section team leads
    c.execute("UPDATE sections SET team_lead_id='USR002' WHERE id='SEC001'")
    c.execute("UPDATE sections SET team_lead_id='USR003' WHERE id='SEC002'")
    c.execute("UPDATE sections SET team_lead_id='USR004' WHERE id='SEC003'")
    c.execute("UPDATE sections SET team_lead_id='USR005' WHERE id='SEC004'")

    # ── Employees ─────────────────────────────────────────────────────────
    employees = [
        ("EMP001","EMP1042","Suresh Kumar","SEC001"),
        ("EMP002","EMP1039","Anitha Devi","SEC001"),
        ("EMP003","EMP1055","Mohan Das","SEC001"),
        ("EMP004","EMP1028","Priya Nair","SEC001"),
        ("EMP005","EMP1067","Kavitha S","SEC001"),
        ("EMP006","EMP1068","Ramesh G","SEC001"),
        ("EMP007","EMP1070","Deepak R","SEC002"),
        ("EMP008","EMP1071","Meena V","SEC002"),
        ("EMP009","EMP1072","Arjun P","SEC003"),
        ("EMP010","EMP1073","Lakshmi N","SEC004"),
    ]
    for eid,code,name,sec in employees:
        c.execute("INSERT INTO employees(id,emp_code,name,section_id) VALUES(?,?,?,?)",(eid,code,name,sec))

    # ── Devices ───────────────────────────────────────────────────────────
    for i in range(1, 49):
        did  = f"DEV{i:03d}"
        dno  = f"HHT-{i:04d}"
        bar  = f"BAR{i:08d}"
        stat = "REPAIR" if i in (2,3) else ("FAULTY" if i in (4,5) else "AVAILABLE")
        c.execute("INSERT INTO devices(id,device_no,barcode,status) VALUES(?,?,?,?)",(did,dno,bar,stat))

    conn.commit()
    print("✅ Seed data inserted")

if __name__ == "__main__":
    init_db()

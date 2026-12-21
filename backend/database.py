"""
HHT database layer: SQLite schema, safe migrations and seed data.

Run `python database.py` to create / migrate / seed the database.

The database file is `hht.db` next to this file unless the environment
variable HHT_DB_PATH points somewhere else. DB_PATH is read by get_db() at
call time, so tests (or other modules) may reassign `database.DB_PATH`.
"""
import os
import sqlite3
import uuid
from contextlib import contextmanager

import bcrypt

try:  # .env is optional; app.py loads it too
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except Exception:  # pragma: no cover
    pass

_HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.abspath(os.path.join(_HERE, os.getenv("HHT_DB_PATH") or "hht.db"))


def get_db():
    """Open a new connection to DB_PATH (read at call time). Caller must close it."""
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


@contextmanager
def db_conn():
    """`with db_conn() as db:` - connection that is always closed."""
    conn = get_db()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def write_tx(conn):
    """
    Run a block of writes atomically. Takes the SQLite write lock up-front
    (BEGIN IMMEDIATE) so that read-then-write checks (e.g. "is this device
    already issued?") cannot race with another request. Commits on success,
    rolls back on any exception.
    """
    if conn.in_transaction:
        conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.rollback()
        raise
    else:
        conn.commit()


def _columns(conn, table):
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def init_db(verbose=True):
    conn = get_db()
    try:
        _create_schema(conn)
        _migrate(conn, verbose)
        _seed(conn, verbose)
    finally:
        conn.close()
    if verbose:
        print("Database initialised:", DB_PATH)


def _create_schema(conn):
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
        closed_at       TEXT,
        FOREIGN KEY(section_id)   REFERENCES sections(id),
        FOREIGN KEY(team_lead_id) REFERENCES users(id)
    )""")

    # ── ALLOCATION DEVICES (which devices in each allocation) ────────────
    # returned_at NULL  -> device is still out with the TL (the TL's "pool")
    # returned_at set   -> device was received back by Infra (tl_returns)
    c.execute("""
    CREATE TABLE IF NOT EXISTS allocation_devices (
        allocation_id TEXT NOT NULL,
        device_id     TEXT NOT NULL,
        returned_at   TEXT,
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
        allocation_id   TEXT,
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


def _migrate(conn, verbose=True):
    """Additive, idempotent migrations for databases created by older versions."""
    from datetime import datetime
    added = []
    with write_tx(conn):
        if "closed_at" not in _columns(conn, "allocations"):
            conn.execute("ALTER TABLE allocations ADD COLUMN closed_at TEXT")
            added.append("allocations.closed_at")
        if "allocation_id" not in _columns(conn, "tl_returns"):
            conn.execute("ALTER TABLE tl_returns ADD COLUMN allocation_id TEXT")
            added.append("tl_returns.allocation_id")
        backfill = False
        if "returned_at" not in _columns(conn, "allocation_devices"):
            conn.execute("ALTER TABLE allocation_devices ADD COLUMN returned_at TEXT")
            added.append("allocation_devices.returned_at")
            backfill = True

        if backfill:
            # Old versions did not record which allocation a TL return belonged to.
            # Link each still-open allocation row to the first TL return of that
            # device after the allocation; rows whose device is already back in
            # the store (old employee-return set AVAILABLE) are marked returned.
            mig_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            rows = conn.execute(
                "SELECT ad.allocation_id, ad.device_id, a.allocated_at, d.status "
                "FROM allocation_devices ad JOIN allocations a ON a.id=ad.allocation_id "
                "JOIN devices d ON d.id=ad.device_id "
                "WHERE ad.returned_at IS NULL ORDER BY a.allocated_at"
            ).fetchall()
            for r in rows:
                tr = conn.execute(
                    "SELECT id, return_time FROM tl_returns WHERE device_id=? "
                    "AND allocation_id IS NULL AND return_time >= ? "
                    "ORDER BY return_time LIMIT 1",
                    (r["device_id"], r["allocated_at"])
                ).fetchone()
                if tr:
                    conn.execute("UPDATE allocation_devices SET returned_at=? "
                                 "WHERE allocation_id=? AND device_id=?",
                                 (tr["return_time"], r["allocation_id"], r["device_id"]))
                    conn.execute("UPDATE tl_returns SET allocation_id=? WHERE id=?",
                                 (r["allocation_id"], tr["id"]))
                elif r["status"] == "AVAILABLE":
                    conn.execute("UPDATE allocation_devices SET returned_at=? "
                                 "WHERE allocation_id=? AND device_id=?",
                                 (mig_time, r["allocation_id"], r["device_id"]))
            # A device must be open in at most one allocation: keep only the newest.
            dupes = conn.execute(
                "SELECT ad.device_id FROM allocation_devices ad "
                "WHERE ad.returned_at IS NULL GROUP BY ad.device_id HAVING COUNT(*) > 1"
            ).fetchall()
            for d in dupes:
                open_rows = conn.execute(
                    "SELECT ad.allocation_id FROM allocation_devices ad "
                    "JOIN allocations a ON a.id=ad.allocation_id "
                    "WHERE ad.device_id=? AND ad.returned_at IS NULL "
                    "ORDER BY a.allocated_at DESC", (d["device_id"],)
                ).fetchall()
                for o in open_rows[1:]:
                    conn.execute("UPDATE allocation_devices SET returned_at=? "
                                 "WHERE allocation_id=? AND device_id=?",
                                 (mig_time, o["allocation_id"], d["device_id"]))
            # Close allocations that have nothing left out.
            conn.execute(
                "UPDATE allocations SET status='CLOSED', closed_at=COALESCE(closed_at, ?) "
                "WHERE status='ACTIVE' AND EXISTS (SELECT 1 FROM allocation_devices ad "
                "WHERE ad.allocation_id=allocations.id) AND NOT EXISTS ("
                "SELECT 1 FROM allocation_devices ad WHERE ad.allocation_id=allocations.id "
                "AND ad.returned_at IS NULL)", (mig_time,)
            )

        conn.execute("CREATE INDEX IF NOT EXISTS ix_tx_device_status ON transactions(device_id, status)")
        conn.execute("CREATE INDEX IF NOT EXISTS ix_tx_employee_status ON transactions(employee_id, status)")
        conn.execute("CREATE INDEX IF NOT EXISTS ix_tx_date ON transactions(date)")
        conn.execute("CREATE INDEX IF NOT EXISTS ix_ad_device ON allocation_devices(device_id, returned_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS ix_alerts_entity ON alerts(entity_id, type)")
    if added and verbose:
        print("Migrated: added", ", ".join(added))


def _seed(conn, verbose=True):
    c = conn.cursor()
    # Skip if already seeded
    if c.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        return

    with write_tx(conn):
        # ── Sections ─────────────────────────────────────────────────────
        sections = [
            ("SEC001", "MSA Section", "Ground Floor"),
            ("SEC002", "Floor Section", "First Floor"),
            ("SEC003", "Packing", "Ground Floor"),
            ("SEC004", "Dispatch", "Loading Bay"),
        ]
        for sid, name, floor in sections:
            c.execute("INSERT INTO sections(id,name,floor) VALUES(?,?,?)", (sid, name, floor))

        # ── Users ────────────────────────────────────────────────────────
        def hp(pw): return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()

        users = [
            ("USR001", "INFRA_MGR_01", hp("infra123"), "INFRA_MANAGER", "Venkataraman R", None),
            ("USR002", "TL_MSA_001",   hp("tl123"),    "TEAM_LEAD",     "Rajesh Kumar",   "SEC001"),
            ("USR003", "TL_FLOOR_001", hp("tl123"),    "TEAM_LEAD",     "Pradeep K",      "SEC002"),
            ("USR004", "TL_PACK_001",  hp("tl123"),    "TEAM_LEAD",     "Sunita M",       "SEC003"),
            ("USR005", "TL_DISP_001",  hp("tl123"),    "TEAM_LEAD",     "Arun D",         "SEC004"),
        ]
        for uid, uname, pw, role, name, sec in users:
            c.execute("INSERT INTO users(id,username,password,role,name,section_id) VALUES(?,?,?,?,?,?)",
                      (uid, uname, pw, role, name, sec))

        # Update section team leads
        c.execute("UPDATE sections SET team_lead_id='USR002' WHERE id='SEC001'")
        c.execute("UPDATE sections SET team_lead_id='USR003' WHERE id='SEC002'")
        c.execute("UPDATE sections SET team_lead_id='USR004' WHERE id='SEC003'")
        c.execute("UPDATE sections SET team_lead_id='USR005' WHERE id='SEC004'")

        # ── Employees ────────────────────────────────────────────────────
        employees = [
            ("EMP001", "EMP1042", "Suresh Kumar", "SEC001"),
            ("EMP002", "EMP1039", "Anitha Devi", "SEC001"),
            ("EMP003", "EMP1055", "Mohan Das", "SEC001"),
            ("EMP004", "EMP1028", "Priya Nair", "SEC001"),
            ("EMP005", "EMP1067", "Kavitha S", "SEC001"),
            ("EMP006", "EMP1068", "Ramesh G", "SEC001"),
            ("EMP007", "EMP1070", "Deepak R", "SEC002"),
            ("EMP008", "EMP1071", "Meena V", "SEC002"),
            ("EMP009", "EMP1072", "Arjun P", "SEC003"),
            ("EMP010", "EMP1073", "Lakshmi N", "SEC004"),
        ]
        for eid, code, name, sec in employees:
            c.execute("INSERT INTO employees(id,emp_code,name,section_id) VALUES(?,?,?,?)",
                      (eid, code, name, sec))

        # ── Devices ──────────────────────────────────────────────────────
        for i in range(1, 49):
            did = f"DEV{i:03d}"
            dno = f"HHT-{i:04d}"
            bar = f"BAR{i:08d}"
            stat = "REPAIR" if i in (2, 3) else ("FAULTY" if i in (4, 5) else "AVAILABLE")
            c.execute("INSERT INTO devices(id,device_no,barcode,status) VALUES(?,?,?,?)",
                      (did, dno, bar, stat))

    if verbose:
        print("Seed data inserted")


if __name__ == "__main__":
    init_db()

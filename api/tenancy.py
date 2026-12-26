"""Companies and everything that belongs to one: departments, job roles with their PPE, workers, zones, notifications.

Camera ids are unique inside a company ("cam1"), so the database stores them as "<company id>:cam1". Requests and
responses only ever use the short form; scoped() and public_camera() convert.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3

from fastapi import HTTPException

from api import live
from api.auth import ROLE_PERMISSIONS, add_columns

# Protective equipment a job role can require. "ai" = the current YOLO model can see that it is missing.
PPE_ITEMS = {
    "helmet": {"name": "Safety helmet", "ai": True, "missing_in": ("no_helmet", "no_helmet_no_vest")},
    "vest": {"name": "Reflective vest", "ai": True, "missing_in": ("no_vest", "no_helmet_no_vest")},
    "boots": {"name": "Safety boots", "ai": False},
    "gloves": {"name": "Protective gloves", "ai": False},
    "insulated_gloves": {"name": "Insulated gloves", "ai": False},
    "welding_helmet": {"name": "Welding helmet", "ai": False},
    "protective_clothing": {"name": "Protective clothing", "ai": False},
    "goggles": {"name": "Safety goggles", "ai": False},
    "ear_protection": {"name": "Ear protection", "ai": False},
}
ZONE_KINDS = ("restricted", "machinery", "electrical", "authorized_only", "special_ppe")
ZONE_VIOLATIONS = ("restricted_zone", "danger_zone")
ALERT_STATUSES = ("new", "acknowledged", "investigating", "resolved")
ACTIVITY_KINDS = ("mixer_truck", "vehicle_other", "wheelbarrow")

DESCRIPTIONS = {
    "no_helmet": "Detected without a safety helmet",
    "no_vest": "Detected without a reflective vest",
    "no_helmet_no_vest": "Detected without a safety helmet and reflective vest",
    "restricted_zone": "Entered a restricted area",
    "danger_zone": "Entered a dangerous area",
    "chain_open": "The safety chain was left open",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    code            TEXT    NOT NULL UNIQUE,       -- typed by workers when they sign in
    name            TEXT    NOT NULL,
    industry        TEXT,
    is_demo         INTEGER NOT NULL DEFAULT 0,
    ingest_key_hash TEXT                           -- the key this company's camera computer sends
);
CREATE TABLE IF NOT EXISTS departments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    name       TEXT    NOT NULL,
    UNIQUE (company_id, name)
);
CREATE TABLE IF NOT EXISTS job_roles (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    title      TEXT    NOT NULL,
    ppe        TEXT    NOT NULL,                   -- JSON list of PPE_ITEMS keys
    UNIQUE (company_id, title)
);
CREATE TABLE IF NOT EXISTS workers (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id           INTEGER NOT NULL REFERENCES companies(id),
    employee_id          TEXT    NOT NULL,
    name                 TEXT    NOT NULL,
    department_id        INTEGER REFERENCES departments(id),
    job_role_id          INTEGER REFERENCES job_roles(id),
    location             TEXT,
    password_hash        TEXT    NOT NULL,
    disabled             INTEGER NOT NULL DEFAULT 0,
    must_change_password INTEGER NOT NULL DEFAULT 1,
    UNIQUE (company_id, employee_id)
);
CREATE TABLE IF NOT EXISTS zones (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    camera_id  TEXT    NOT NULL REFERENCES cameras(id),
    name       TEXT    NOT NULL,
    kind       TEXT    NOT NULL,
    polygon    TEXT    NOT NULL,                   -- JSON [[x, y], ...], 0-1 of the frame width and height
    active     INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS notifications (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id     INTEGER NOT NULL REFERENCES companies(id),
    recipient_kind TEXT    NOT NULL,               -- user | worker
    recipient_id   INTEGER NOT NULL,
    category       TEXT    NOT NULL,               -- ppe | zone | barrier
    violation      TEXT    NOT NULL,
    title          TEXT    NOT NULL,
    body           TEXT    NOT NULL,
    alert_id       TEXT,
    simulated      INTEGER NOT NULL,
    created_at     TEXT    NOT NULL,
    read_at        TEXT
);
CREATE INDEX IF NOT EXISTS idx_notifications_recipient ON notifications(recipient_kind, recipient_id, id);
CREATE TABLE IF NOT EXISTS site_activity (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    camera_id  TEXT    NOT NULL,
    kind       TEXT    NOT NULL,
    ts         TEXT    NOT NULL,
    source     TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT    NOT NULL,
    company_id INTEGER NOT NULL,
    actor      TEXT    NOT NULL,
    action     TEXT    NOT NULL,
    detail     TEXT
);
"""


def prepare(conn: sqlite3.Connection, code: str, name: str) -> int:
    """Create the tables and the default company, and move data from before companies existed into it."""
    conn.executescript(SCHEMA)
    conn.execute("INSERT OR IGNORE INTO companies (code, name) VALUES (?, ?)", (code, name))
    company = conn.execute("SELECT id FROM companies WHERE code = ?", (code,)).fetchone()[0]
    source = "TEXT NOT NULL DEFAULT 'ai'"          # ai = camera pipeline, manual = image check, demo = simulated
    add_columns(conn, "cameras", {"company_id": "INTEGER", "department_id": "INTEGER"})
    add_columns(conn, "daily_stats", {"company_id": "INTEGER"})
    add_columns(conn, "incidents", {"company_id": "INTEGER", "source": source})
    add_columns(conn, "events", {"company_id": "INTEGER", "source": source, "worker_id": "INTEGER",
                                 "zone_id": "INTEGER"})
    add_columns(conn, "alerts", {"status": "TEXT", "note": "TEXT", "status_ts": "TEXT", "status_by": "TEXT"})
    conn.execute("UPDATE alerts SET status = CASE acknowledged WHEN 1 THEN 'acknowledged' ELSE 'new' END WHERE status IS NULL")
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    for table, column in (("cameras", "id"), ("tracks", "camera_id"), ("events", "camera_id"),
                          ("daily_stats", "camera_id"), ("incidents", "camera"), ("detections", "camera")):
        conn.execute(f"UPDATE {table} SET {column} = ? || {column} WHERE {column} NOT LIKE '%:%'", (f"{company}:",))
    for table in ("cameras", "events", "daily_stats", "incidents"):
        conn.execute(f"UPDATE {table} SET company_id = ? WHERE company_id IS NULL", (company,))
    conn.commit()
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript("""
        CREATE INDEX IF NOT EXISTS idx_events_company ON events(company_id, start_ts);
        CREATE INDEX IF NOT EXISTS idx_events_worker ON events(worker_id, start_ts);
        CREATE INDEX IF NOT EXISTS idx_incidents_company ON incidents(company_id, id);
    """)
    return company


def scoped(company_id: int, camera) -> str:
    text = live.camera_id(camera)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", text):
        raise HTTPException(status_code=400, detail="camera_id may only hold letters, numbers, - and _")
    return f"{company_id}:{text}"


def public_camera(stored: str) -> str:
    return str(stored).partition(":")[2] or str(stored)


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def new_ingest_key(conn: sqlite3.Connection, company_id: int) -> str:
    key = "ssk_" + secrets.token_urlsafe(32)
    conn.execute("UPDATE companies SET ingest_key_hash = ? WHERE id = ?", (key_hash(key), company_id))
    return key


def audit(conn: sqlite3.Connection, user: dict, action: str, detail: str = "") -> None:
    conn.execute("INSERT INTO audit_log (ts, company_id, actor, action, detail) VALUES (?, ?, ?, ?, ?)",
                 (live.utc_now(), user["company_id"], user["login"], action, detail))


def owned(conn: sqlite3.Connection, table: str, row_id, company_id: int):
    """The row, only if it belongs to this company. Another company's id looks exactly like a missing one."""
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ? AND company_id = ?", (row_id, company_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    return row


def category(violation: str) -> str:
    return "zone" if violation in ZONE_VIOLATIONS else "barrier" if violation == "chain_open" else "ppe"


def notify(conn: sqlite3.Connection, alert: sqlite3.Row, to: str, when: str | None = None) -> list[dict]:
    """Store in-app notifications about an alert. to = "managers" or "worker". Returns them for live delivery."""
    company, violation = alert["company_id"], alert["violation"]
    what = DESCRIPTIONS.get(violation, violation)
    place = f"{alert['camera_name']}" + (f" · {alert['zone_name']}" if alert["zone_name"] else "")
    if to == "worker":
        if not alert["worker_id"]:
            return []
        recipients = [("worker", alert["worker_id"])]
        title, body = "A safety violation has been recorded on your account", f"{what}. {place}"
    else:
        roles = [r for r, p in ROLE_PERMISSIONS.items() if "view_alerts" in p]
        recipients = [("user", r[0]) for r in conn.execute(
            f"SELECT id FROM users WHERE company_id = ? AND disabled = 0 AND role IN ({','.join('?' * len(roles))})",
            (company, *roles))]
        who = f"Worker #{alert['employee_id']}: " if alert["worker_id"] else ""
        title = "PPE violation" if category(violation) == "ppe" else "Critical safety alert"
        body = f"{who}{what}. {place}"
    out = []
    for kind, rid in recipients:
        cur = conn.execute(
            "INSERT INTO notifications (company_id, recipient_kind, recipient_id, category, violation, title, body, "
            "alert_id, simulated, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (company, kind, rid, category(violation), violation, title, body, alert["alert_id"],
             int(alert["source"] == "demo"), when or live.utc_now()))
        row = conn.execute("SELECT * FROM notifications WHERE id = ?", (cur.lastrowid,)).fetchone()
        out.append({"to": (kind, rid), "message": dict(notification_payload(row), type="notification")})
    return out


def notification_payload(r: sqlite3.Row) -> dict:
    return {"id": r["id"], "category": r["category"], "violation": r["violation"], "title": r["title"], "body": r["body"],
            "alert_id": r["alert_id"], "simulated": bool(r["simulated"]), "created_at": r["created_at"],
            "read": r["read_at"] is not None, "delivery": "in_app"}


WORKER_SQL = """
SELECT w.*, d.name AS department, j.title AS job_title, j.ppe AS ppe,
       (SELECT COUNT(*) FROM events e WHERE e.worker_id = w.id) AS violations,
       (SELECT COUNT(*) FROM events e JOIN alerts a ON a.event_id = e.id
         WHERE e.worker_id = w.id AND a.status != 'resolved') AS open_violations
FROM workers w LEFT JOIN departments d ON d.id = w.department_id LEFT JOIN job_roles j ON j.id = w.job_role_id
"""


def worker_payload(r: sqlite3.Row) -> dict:
    return {"id": r["id"], "employee_id": r["employee_id"], "name": r["name"], "department_id": r["department_id"],
            "department": r["department"], "job_role_id": r["job_role_id"], "job_title": r["job_title"],
            "location": r["location"], "required_ppe": json.loads(r["ppe"] or "[]"), "violations": r["violations"],
            "open_violations": r["open_violations"], "disabled": bool(r["disabled"]),
            "must_change_password": bool(r["must_change_password"])}


def ppe_status(conn: sqlite3.Connection, worker_id: int, required: list[str]) -> list[dict]:
    """One entry per required item. The cameras cannot recognise who somebody is, so an item is never reported as
    "worn": it is missing (an open violation says so), without open violations, or not checked by the AI at all."""
    open_kinds = {r[0] for r in conn.execute(
        "SELECT DISTINCT e.violation FROM events e JOIN alerts a ON a.event_id = e.id "
        "WHERE e.worker_id = ? AND a.status != 'resolved'", (worker_id,))}
    out = []
    for key in required:
        item = PPE_ITEMS.get(key, {"name": key, "ai": False})
        if not item["ai"]:
            state = "not_checked"
        else:
            state = "missing" if open_kinds & set(item["missing_in"]) else "clear"
        out.append({"item": key, "name": item["name"], "status": state})
    return out

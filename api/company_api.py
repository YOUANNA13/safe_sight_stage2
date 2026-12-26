"""Endpoints for company data: accounts, workers, job roles, cameras, zones, alerts, notifications and demo scenarios.

Every query is limited to user["company_id"], which comes from the signed-in account. Something that belongs to
another company answers 404, exactly like something that does not exist.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from api import demo, live, tenancy
from api.auth import STAFF_ROLES, has_permission, hash_password, readable_password
from api.tenancy import audit, owned, public_camera, scoped

CAMERA_ONLINE_MINUTES = 10
Name = Field(min_length=1, max_length=100)
OptionalName = Field(default=None, min_length=1, max_length=100)


class NewUser(BaseModel):
    name: str = Name
    email: str = Field(max_length=200)
    role: Literal[STAFF_ROLES]


class UserChanges(BaseModel):
    name: str | None = OptionalName
    role: Literal[STAFF_ROLES] | None = None
    disabled: bool | None = None


class NewWorker(BaseModel):
    employee_id: str = Field(pattern=r"^[A-Za-z0-9-]{1,40}$")
    name: str = Name
    department_id: int
    job_role_id: int
    location: str | None = OptionalName


class WorkerChanges(BaseModel):
    name: str | None = OptionalName
    department_id: int | None = None
    job_role_id: int | None = None
    location: str | None = OptionalName
    disabled: bool | None = None


class JobRole(BaseModel):
    title: str = Name
    ppe: list[Literal[tuple(tenancy.PPE_ITEMS)]] = Field(max_length=20)


class CameraChanges(BaseModel):
    name: str | None = OptionalName
    location: str | None = OptionalName
    department_id: int | None = None


class Zone(BaseModel):
    camera_id: str = Field(max_length=40)
    name: str = Name
    kind: Literal[tenancy.ZONE_KINDS]
    polygon: list[tuple[float, float]] = Field(min_length=3, max_length=20)
    active: bool = True


class AlertChanges(BaseModel):
    status: Literal[tenancy.ALERT_STATUSES]
    note: str | None = Field(default=None, max_length=1000)


class AssignWorker(BaseModel):
    worker_id: int | None


class Scenario(BaseModel):
    scenario: Literal[tuple(demo.SCENARIOS)]
    worker_id: int | None = None


def set_columns(conn: sqlite3.Connection, table: str, row_id, changes: dict) -> None:
    if changes:
        conn.execute(f"UPDATE {table} SET {', '.join(f'{c} = ?' for c in changes)} WHERE id = ?",
                     (*changes.values(), row_id))


def add_routes(api: APIRouter, db, auth, hub, announce, snapshot_dir: Path, reports) -> None:
    require = auth.require

    # ---------------- dashboard accounts ----------------

    def user_row(u: sqlite3.Row, me: dict) -> dict:
        return {"id": u["id"], "name": u["name"], "email": u["email"], "role": u["role"], "source": u["source"],
                "disabled": bool(u["disabled"]), "must_change_password": bool(u["must_change_password"]),
                "is_me": me["kind"] == "user" and u["id"] == me["id"]}

    def editable_user(conn: sqlite3.Connection, user_id: int, me: dict, allow_seed: bool = False) -> sqlite3.Row:
        row = owned(conn, "users", user_id, me["company_id"])
        if row["id"] == me["id"]:
            raise HTTPException(status_code=400, detail="You cannot change your own account here")
        if row["source"] == "seed" and not allow_seed:
            raise HTTPException(status_code=400, detail="This account is set in the server settings")
        return row

    @api.get("/users")
    def users(user=Depends(require("view_users"))):
        with db() as conn:
            return [user_row(u, user) for u in conn.execute("SELECT * FROM users WHERE company_id = ? ORDER BY id",
                                                            (user["company_id"],)).fetchall()]

    @api.post("/users", status_code=201)
    def add_user(body: NewUser, user=Depends(require("manage_users"))):
        email = body.email.strip().lower()
        if not re.fullmatch(r"[^@\s<>\"']+@[^@\s<>\"']+\.[^@\s<>\"']+", email):
            raise HTTPException(status_code=422, detail="That email is not valid")
        password = readable_password()
        with db() as conn:
            try:
                cur = conn.execute("INSERT INTO users (email, name, role, password_hash, created_at, company_id, "
                                   "must_change_password) VALUES (?, ?, ?, ?, ?, ?, 1)",
                                   (email, body.name.strip(), body.role, hash_password(password), live.utc_now(),
                                    user["company_id"]))
            except sqlite3.IntegrityError:
                raise HTTPException(status_code=409, detail="This email already has an account")
            audit(conn, user, "add_user", email)
            row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
        return {"user": user_row(row, user), "temporary_password": password}

    @api.patch("/users/{user_id}")
    def edit_user(user_id: int, body: UserChanges, user=Depends(require("manage_users"))):
        changes = body.model_dump(exclude_none=True)
        with db() as conn:
            row = editable_user(conn, user_id, user)
            set_columns(conn, "users", user_id, changes)
            if changes.get("disabled") or changes.get("role", row["role"]) != row["role"]:
                auth.revoke_all(conn, "user", user_id)
            audit(conn, user, "edit_user", f"{row['email']}: {', '.join(changes)}")
            return user_row(owned(conn, "users", user_id, user["company_id"]), user)

    @api.delete("/users/{user_id}")
    def delete_user(user_id: int, user=Depends(require("manage_users"))):
        with db() as conn:
            row = editable_user(conn, user_id, user)
            auth.revoke_all(conn, "user", user_id)
            conn.execute("DELETE FROM notifications WHERE recipient_kind = 'user' AND recipient_id = ?", (user_id,))
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            audit(conn, user, "delete_user", row["email"])
        return {"ok": True}

    @api.post("/users/{user_id}/temporary-password")
    def user_password(user_id: int, user=Depends(require("manage_users"))):
        with db() as conn:
            row = editable_user(conn, user_id, user, allow_seed=True)
            password = auth.set_temporary_password(conn, "user", user_id)
            audit(conn, user, "reset_password", row["email"])
        return {"temporary_password": password}

    # ---------------- company, departments, job roles ----------------

    def job_role(r: sqlite3.Row) -> dict:
        return {"id": r["id"], "title": r["title"], "ppe": json.loads(r["ppe"])}

    @api.get("/company")
    def company(user=Depends(require("view_stats"))):
        cid = user["company_id"]
        with db() as conn:
            c = conn.execute("SELECT * FROM companies WHERE id = ?", (cid,)).fetchone()

            def count(sql: str) -> int:
                return conn.execute(sql, (cid,)).fetchone()[0]

            return {
                "code": c["code"], "name": c["name"], "industry": c["industry"], "is_demo": bool(c["is_demo"]),
                "workers": count("SELECT COUNT(*) FROM workers WHERE company_id = ? AND disabled = 0"),
                "cameras": count("SELECT COUNT(*) FROM cameras WHERE company_id = ?"),
                "zones": count("SELECT COUNT(*) FROM zones WHERE company_id = ? AND active = 1"),
                "total_violations": count("SELECT COUNT(*) FROM events WHERE company_id = ?"),
                "departments": [dict(r) for r in conn.execute(
                    "SELECT id, name FROM departments WHERE company_id = ? ORDER BY name", (cid,))],
                "job_roles": [job_role(r) for r in conn.execute(
                    "SELECT * FROM job_roles WHERE company_id = ? ORDER BY title", (cid,))],
                "ppe_items": [{"item": k, "name": v["name"], "ai": v["ai"]} for k, v in tenancy.PPE_ITEMS.items()],
            }

    @api.post("/job-roles", status_code=201)
    def add_job_role(body: JobRole, user=Depends(require("manage_company"))):
        with db() as conn:
            try:
                cur = conn.execute("INSERT INTO job_roles (company_id, title, ppe) VALUES (?, ?, ?)",
                                   (user["company_id"], body.title.strip(), json.dumps(body.ppe)))
            except sqlite3.IntegrityError:
                raise HTTPException(status_code=409, detail="This job role already exists")
            audit(conn, user, "add_job_role", body.title)
            return job_role(owned(conn, "job_roles", cur.lastrowid, user["company_id"]))

    @api.put("/job-roles/{role_id}")
    def edit_job_role(role_id: int, body: JobRole, user=Depends(require("manage_company"))):
        with db() as conn:
            owned(conn, "job_roles", role_id, user["company_id"])
            try:
                set_columns(conn, "job_roles", role_id, {"title": body.title.strip(), "ppe": json.dumps(body.ppe)})
            except sqlite3.IntegrityError:
                raise HTTPException(status_code=409, detail="This job role already exists")
            audit(conn, user, "edit_job_role", body.title)
            return job_role(owned(conn, "job_roles", role_id, user["company_id"]))

    # ---------------- workers ----------------

    def worker_row(conn: sqlite3.Connection, worker_id: int, company_id: int) -> sqlite3.Row:
        row = conn.execute(tenancy.WORKER_SQL + " WHERE w.id = ? AND w.company_id = ?", (worker_id, company_id)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Not found")
        return row

    def check_places(conn: sqlite3.Connection, changes: dict, company_id: int) -> None:
        for column, table in (("department_id", "departments"), ("job_role_id", "job_roles")):
            if changes.get(column) is not None:
                owned(conn, table, changes[column], company_id)

    @api.get("/workers")
    def workers(user=Depends(require("view_workers"))):
        with db() as conn:
            return [tenancy.worker_payload(r) for r in conn.execute(
                tenancy.WORKER_SQL + " WHERE w.company_id = ? ORDER BY w.name", (user["company_id"],)).fetchall()]

    @api.get("/workers/{worker_id}")
    def worker(worker_id: int, user=Depends(require("view_workers"))):
        with db() as conn:
            out = tenancy.worker_payload(worker_row(conn, worker_id, user["company_id"]))
            out["ppe_status"] = tenancy.ppe_status(conn, worker_id, out["required_ppe"])
        return out

    @api.post("/workers", status_code=201)
    def add_worker(body: NewWorker, user=Depends(require("manage_workers"))):
        password = readable_password()
        with db() as conn:
            check_places(conn, body.model_dump(), user["company_id"])
            try:
                cur = conn.execute("INSERT INTO workers (company_id, employee_id, name, department_id, job_role_id, "
                                   "location, password_hash) VALUES (?, ?, ?, ?, ?, ?, ?)",
                                   (user["company_id"], body.employee_id.upper(), body.name.strip(), body.department_id,
                                    body.job_role_id, body.location, hash_password(password)))
            except sqlite3.IntegrityError:
                raise HTTPException(status_code=409, detail="This employee ID already exists")
            audit(conn, user, "add_worker", body.employee_id)
            row = worker_row(conn, cur.lastrowid, user["company_id"])
        return {"worker": tenancy.worker_payload(row), "temporary_password": password}

    @api.patch("/workers/{worker_id}")
    def edit_worker(worker_id: int, body: WorkerChanges, user=Depends(require("manage_workers"))):
        changes = body.model_dump(exclude_none=True)
        with db() as conn:
            row = worker_row(conn, worker_id, user["company_id"])
            check_places(conn, changes, user["company_id"])
            set_columns(conn, "workers", worker_id, changes)
            if changes.get("disabled"):
                auth.revoke_all(conn, "worker", worker_id)
            audit(conn, user, "edit_worker", f"{row['employee_id']}: {', '.join(changes)}")
            return tenancy.worker_payload(worker_row(conn, worker_id, user["company_id"]))

    @api.post("/workers/{worker_id}/temporary-password")
    def worker_password(worker_id: int, user=Depends(require("manage_workers"))):
        with db() as conn:
            row = worker_row(conn, worker_id, user["company_id"])
            password = auth.set_temporary_password(conn, "worker", worker_id)
            audit(conn, user, "reset_password", row["employee_id"])
        return {"temporary_password": password}

    # ---------------- cameras and zones ----------------

    @api.get("/cameras")
    def cameras(user=Depends(require("view_stats"))):
        since = live.to_utc((datetime.now() - timedelta(minutes=CAMERA_ONLINE_MINUTES)).isoformat(timespec="seconds"))
        cid = user["company_id"]
        with db() as conn:
            rows = conn.execute("""
                SELECT c.*, d.name AS department,
                       (SELECT snapshot_path FROM events e WHERE e.camera_id = c.id AND e.snapshot_path IS NOT NULL
                        ORDER BY start_ts DESC LIMIT 1) AS last_snapshot
                FROM cameras c LEFT JOIN departments d ON d.id = c.department_id
                WHERE c.company_id = ? ORDER BY length(c.id), c.id""", (cid,)).fetchall()
            zones_of: dict[str, list] = {}
            for z in conn.execute("SELECT * FROM zones WHERE company_id = ? AND active = 1 ORDER BY id", (cid,)):
                zones_of.setdefault(z["camera_id"], []).append({"id": z["id"], "name": z["name"], "kind": z["kind"]})
            latest = {r["id"]: [dict(e) for e in conn.execute(
                "SELECT violation, start_ts AS ts, source FROM events WHERE camera_id = ? ORDER BY start_ts DESC LIMIT 3",
                (r["id"],))] for r in rows}
        out = []
        for r in rows:
            online = bool(r["active"] and r["last_seen"] and r["last_seen"] >= since)
            # Never the camera's stream address: it can hold the camera's password.
            out.append({"id": public_camera(r["id"]), "name": r["name"], "location": r["location"],
                        "department_id": r["department_id"], "department": r["department"], "active": bool(r["active"]),
                        "last_seen": r["last_seen"], "online": online,
                        # demo: a sample camera that no real camera has ever sent from
                        "connection": "online" if online else
                                      "demo" if user["company_demo"] and not r["last_seen"] else "offline",
                        "zones": zones_of.get(r["id"], []), "latest_events": latest[r["id"]],
                        "last_snapshot_url": f"/api/snapshots/{r['last_snapshot']}" if r["last_snapshot"] else None})
        return out

    @api.patch("/cameras/{camera}")
    def edit_camera(camera: str, body: CameraChanges, user=Depends(require("manage_company"))):
        cam, changes = scoped(user["company_id"], camera), body.model_dump(exclude_none=True)
        with db() as conn:
            owned(conn, "cameras", cam, user["company_id"])
            check_places(conn, changes, user["company_id"])
            set_columns(conn, "cameras", cam, changes)
            audit(conn, user, "edit_camera", f"{camera}: {', '.join(changes)}")
        return {"ok": True}

    def zone_payload(z: sqlite3.Row) -> dict:
        return {"id": z["id"], "camera_id": public_camera(z["camera_id"]), "camera_name": z["camera_name"],
                "location": z["location"], "name": z["name"], "kind": z["kind"], "polygon": json.loads(z["polygon"]),
                "active": bool(z["active"]), "open_alerts": z["open_alerts"], "safe": z["open_alerts"] == 0}

    ZONE_SQL = """SELECT z.*, c.name AS camera_name, c.location,
        (SELECT COUNT(*) FROM events e JOIN alerts a ON a.event_id = e.id
          WHERE e.zone_id = z.id AND a.status != 'resolved') AS open_alerts
        FROM zones z JOIN cameras c ON c.id = z.camera_id WHERE z.company_id = ?"""

    @api.get("/zones")
    def zones(user=Depends(require("view_stats"))):
        with db() as conn:
            return [zone_payload(z) for z in conn.execute(ZONE_SQL + " ORDER BY z.id", (user["company_id"],)).fetchall()]

    def save_zone(body: Zone, user: dict, zone_id: int | None) -> dict:
        if any(not (0 <= v <= 1) for point in body.polygon for v in point):
            raise HTTPException(status_code=422, detail="Zone points are fractions of the picture, from 0 to 1")
        cam = scoped(user["company_id"], body.camera_id)
        values = (cam, body.name.strip(), body.kind, json.dumps(body.polygon), int(body.active))
        with db() as conn:
            owned(conn, "cameras", cam, user["company_id"])
            if zone_id is None:
                zone_id = conn.execute("INSERT INTO zones (camera_id, name, kind, polygon, active, company_id) "
                                       "VALUES (?, ?, ?, ?, ?, ?)", (*values, user["company_id"])).lastrowid
            else:
                owned(conn, "zones", zone_id, user["company_id"])
                conn.execute("UPDATE zones SET camera_id = ?, name = ?, kind = ?, polygon = ?, active = ? WHERE id = ?",
                             (*values, zone_id))
            audit(conn, user, "save_zone", body.name)
            return zone_payload(conn.execute(ZONE_SQL + " AND z.id = ?", (user["company_id"], zone_id)).fetchone())

    @api.post("/zones", status_code=201)
    def add_zone(body: Zone, user=Depends(require("manage_company"))):
        return save_zone(body, user, None)

    @api.put("/zones/{zone_id}")
    def edit_zone(zone_id: int, body: Zone, user=Depends(require("manage_company"))):
        return save_zone(body, user, zone_id)

    # ---------------- alerts ----------------

    def alert_row(conn: sqlite3.Connection, alert_id: str, user: dict) -> sqlite3.Row:
        row = conn.execute(live.ALERT_SELECT + " WHERE a.id = ? AND e.company_id = ?",
                           (alert_id, user["company_id"])).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="No such alert")
        return row

    @api.get("/alerts")
    def alerts(acknowledged: bool | None = None, camera: str | None = None, limit: int = 50, offset: int = 0,
               from_: str | None = Query(None, alias="from"), to: str | None = None,
               hour_from: int | None = Query(None, ge=0, le=23), hour_to: int | None = Query(None, ge=0, le=23),
               worker_id: int | None = None, violation: str | None = None, location: str | None = None,
               department: str | None = None, zone_id: int | None = None,
               status: Literal[tenancy.ALERT_STATUSES] | None = None, source: Literal["ai", "manual", "demo"] | None = None,
               user=Depends(require("view_alerts"))):
        """from/to: local days (YYYY-MM-DD). hour_from/hour_to: local hours, both included; 22 to 5 spans midnight."""
        where, args = ["e.company_id = ?"], [user["company_id"]]
        for column, value in (("a.acknowledged", None if acknowledged is None else int(acknowledged)),
                              ("e.camera_id", camera and scoped(user["company_id"], camera)), ("e.worker_id", worker_id),
                              ("e.violation", violation), ("c.location", location), ("e.zone_id", zone_id),
                              ("COALESCE(wd.name, cd.name)", department), ("a.status", status), ("e.source", source)):
            if value is not None:
                where.append(f"{column} = ?")
                args.append(value)
        try:
            if from_:
                where.append("e.start_ts >= ?")
                args.append(live.local_day_bounds(from_[:10])[0])
            if to:
                where.append("e.start_ts < ?")
                args.append(live.local_day_bounds(to[:10])[1])
        except ValueError:
            raise HTTPException(status_code=400, detail="from/to must be YYYY-MM-DD")
        if hour_from is not None or hour_to is not None:
            first, last = hour_from or 0, 23 if hour_to is None else hour_to
            hour = "CAST(strftime('%H', e.start_ts, 'localtime') AS INTEGER)"
            where.append(f"({hour} >= ? {'AND' if first <= last else 'OR'} {hour} <= ?)")
            args += [first, last]
        with db() as conn:
            rows = conn.execute(f"{live.ALERT_SELECT} WHERE {' AND '.join(where)} ORDER BY e.start_ts DESC, a.id "
                                "LIMIT ? OFFSET ?", (*args, max(1, min(limit, 500)), max(0, offset))).fetchall()
        return [live.alert_payload(r) for r in rows]

    @api.get("/alerts/{alert_id}")
    def alert(alert_id: str, user=Depends(require("view_alerts"))):
        with db() as conn:
            return live.alert_payload(alert_row(conn, alert_id, user))

    async def change_status(alert_id: str, status: str, note: str | None, user: dict) -> dict:
        def store() -> dict:
            now = live.utc_now()
            with db() as conn:
                alert_row(conn, alert_id, user)
                # acknowledged is what the first dashboard version reads: anything a manager has picked up.
                conn.execute("UPDATE alerts SET status = ?, status_ts = ?, status_by = ?, note = COALESCE(?, note), "
                             "acknowledged = ?, ack_ts = CASE WHEN ? THEN COALESCE(ack_ts, ?) END, "
                             "ack_by = CASE WHEN ? THEN COALESCE(ack_by, ?) END WHERE id = ?",
                             (status, now, user["name"], note, int(status != "new"), status != "new", now,
                              status != "new", user["login"], alert_id))
                audit(conn, user, "alert_status", f"{alert_id}: {status}")
                return live.alert_payload(alert_row(conn, alert_id, user))

        payload = await run_in_threadpool(store)
        if payload["acknowledged"]:
            await hub.broadcast(user["company_id"], {"type": "ack", "alert_id": alert_id})
        await hub.broadcast(user["company_id"], dict(payload, type="alert_status"))
        if payload["worker"]:  # the worker's app reloads its own list
            await hub.deliver([{"to": ("worker", payload["worker"]["id"]), "message": {"type": "refresh"}}])
        return payload

    @api.post("/alerts/{alert_id}/ack")
    async def ack_alert(alert_id: str, user=Depends(require("manage_alerts"))):
        with db() as conn:
            row = alert_row(conn, alert_id, user)
        if row["acknowledged"]:
            return live.alert_payload(row)
        return await change_status(alert_id, "acknowledged", None, user)

    @api.patch("/alerts/{alert_id}")
    async def edit_alert(alert_id: str, body: AlertChanges, user=Depends(require("manage_alerts"))):
        return await change_status(alert_id, body.status, body.note, user)

    @api.put("/alerts/{alert_id}/worker")
    async def assign_worker(alert_id: str, body: AssignWorker, user=Depends(require("manage_alerts"))):
        """The camera cannot recognise people: a manager says who it is, and that worker is then notified."""
        def store():
            with db() as conn:
                before = alert_row(conn, alert_id, user)
                if body.worker_id is not None:
                    owned(conn, "workers", body.worker_id, user["company_id"])
                conn.execute("UPDATE events SET worker_id = ? WHERE id = ?", (body.worker_id, before["event_id"]))
                audit(conn, user, "assign_worker", f"{alert_id}: {body.worker_id}")
                row = alert_row(conn, alert_id, user)
                changed = body.worker_id is not None and body.worker_id != before["worker_id"]
                if before["worker_id"] and before["worker_id"] != body.worker_id:
                    # It was somebody else after all: take the notice back from the first worker.
                    conn.execute("DELETE FROM notifications WHERE recipient_kind = 'worker' AND recipient_id = ? "
                                 "AND alert_id = ?", (before["worker_id"], alert_id))
                return live.alert_payload(row), tenancy.notify(conn, row, "worker") if changed else []

        payload, notifications = await run_in_threadpool(store)
        await hub.broadcast(user["company_id"], dict(payload, type="alert_status"))
        await hub.deliver(notifications)
        return payload

    # ---------------- the signed-in worker ----------------

    def own_violation(row: sqlite3.Row) -> dict:
        out = live.alert_payload(row)
        out["description"] = tenancy.DESCRIPTIONS.get(row["violation"], row["violation"])
        for private in ("worker", "note", "status_by", "track_id", "bbox"):  # the manager's side of the record
            out.pop(private)
        return out

    OWN_ALERTS = live.ALERT_SELECT + " WHERE e.worker_id = ? AND e.company_id = ?"

    @api.get("/me/profile")
    def profile(user=Depends(require("view_own"))):
        with db() as conn:
            w = tenancy.worker_payload(worker_row(conn, user["id"], user["company_id"]))
            w["ppe_status"] = tenancy.ppe_status(conn, user["id"], w["required_ppe"])
        w["company"] = {"name": user["company_name"], "code": user["company_code"], "is_demo": bool(user["company_demo"])}
        w["safety_status"] = "attention" if w["open_violations"] else "clear"
        return w

    @api.get("/me/violations")
    def my_violations(user=Depends(require("view_own"))):
        with db() as conn:
            return [own_violation(r) for r in conn.execute(OWN_ALERTS + " ORDER BY e.start_ts DESC LIMIT 200",
                                                           (user["id"], user["company_id"])).fetchall()]

    @api.get("/me/violations/{alert_id}")
    def my_violation(alert_id: str, user=Depends(require("view_own"))):
        with db() as conn:
            row = conn.execute(OWN_ALERTS + " AND a.id = ?", (user["id"], user["company_id"], alert_id)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Not found")
        return own_violation(row)

    # ---------------- notifications (managers and workers) ----------------

    @api.get("/notifications")
    def notifications(limit: int = 100, user=Depends(require("view_alerts", "view_own"))):
        me = (user["kind"], user["id"])
        with db() as conn:
            rows = conn.execute("SELECT * FROM notifications WHERE recipient_kind = ? AND recipient_id = ? "
                                "ORDER BY created_at DESC, id DESC LIMIT ?", (*me, max(1, min(limit, 200)))).fetchall()
            unread = conn.execute("SELECT COUNT(*) FROM notifications WHERE recipient_kind = ? AND recipient_id = ? "
                                  "AND read_at IS NULL", me).fetchone()[0]
        return {"unread": unread, "items": [tenancy.notification_payload(r) for r in rows]}

    @api.post("/notifications/read-all")
    def read_all(user=Depends(require("view_alerts", "view_own"))):
        with db() as conn:
            conn.execute("UPDATE notifications SET read_at = ? WHERE recipient_kind = ? AND recipient_id = ? "
                         "AND read_at IS NULL", (live.utc_now(), user["kind"], user["id"]))
        return {"ok": True}

    @api.post("/notifications/{notification_id}/read")
    def read_one(notification_id: int, user=Depends(require("view_alerts", "view_own"))):
        with db() as conn:
            n = conn.execute("UPDATE notifications SET read_at = COALESCE(read_at, ?) WHERE id = ? AND recipient_kind = ? "
                             "AND recipient_id = ?", (live.utc_now(), notification_id, user["kind"], user["id"])).rowcount
        if not n:
            raise HTTPException(status_code=404, detail="Not found")
        return {"ok": True}

    # ---------------- site activity and demo scenarios ----------------

    @api.get("/activity")
    def activity(user=Depends(require("view_stats"))):
        """Vehicles and wheelbarrows seen today."""
        start, end = live.local_day_bounds(datetime.now().date().isoformat())
        with db() as conn:
            counts = dict(conn.execute("SELECT kind, COUNT(*) FROM site_activity WHERE company_id = ? AND ts >= ? "
                                       "AND ts < ? GROUP BY kind", (user["company_id"], start, end)).fetchall())
        return {k: counts.get(k, 0) for k in tenancy.ACTIVITY_KINDS}

    @api.post("/demo/scenarios", status_code=201)
    async def run_scenario(body: Scenario, user=Depends(require("manage_alerts"))):
        """Creates a simulated event, stored and shown as DEMO. Only in demo companies, never in a real one."""
        if not user["company_demo"]:
            raise HTTPException(status_code=403, detail="Demo scenarios only run in a demo company")

        def store() -> sqlite3.Row:
            with db() as conn:
                if body.worker_id is not None:
                    owned(conn, "workers", body.worker_id, user["company_id"])
                return demo.run_scenario(conn, reports, snapshot_dir, user["company_id"], body.scenario, body.worker_id)

        row = await run_in_threadpool(store)
        await announce(row)
        return live.alert_payload(row)

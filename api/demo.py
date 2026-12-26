"""Demo companies and simulated safety events. Runs only with SAFESIGHT_DEMO=1.

The companies come from api/demo_companies.json (edit it freely). Their passwords are random and written to
demo_accounts.local.json next to the database, which Git ignores; SAFESIGHT_DEMO_PASSWORD sets one for all of them.
Every event made here has source = "demo" and its picture is a drawing stamped DEMO: nothing here comes from a camera
or from the AI model.
"""
from __future__ import annotations

import json
import os
import random
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw

from api import live, tenancy
from api.auth import hash_password, readable_password

CONFIG = Path(__file__).with_name("demo_companies.json")
SCENARIOS = {  # scenario -> violation
    "missing_helmet": "no_helmet",
    "missing_vest": "no_vest",
    "restricted_zone": "restricted_zone",
    "danger_zone": "danger_zone",
    "open_chain": "chain_open",
}
HISTORY_DAYS = 14
SIZE = (960, 540)


def draw_scene(violation: str, camera_name: str) -> tuple[Image.Image, list[int]]:
    """A simple drawing of the situation, clearly not a photo. Returns the picture and the person's box."""
    img = Image.new("RGB", SIZE, (203, 213, 225))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 340, 960, 540), fill=(148, 163, 184))
    for x in range(40, 960, 150):
        d.rectangle((x, 90, x + 90, 340), fill=(180, 192, 208))
    if violation in tenancy.ZONE_VIOLATIONS:
        d.polygon([(520, 330), (940, 330), (940, 520), (460, 520)], fill=(252, 211, 153), outline=(220, 38, 38), width=5)
    if violation == "chain_open":
        for x in (330, 650):
            d.rectangle((x, 280, x + 16, 470), fill=(234, 179, 8))
        d.line((346, 300, 366, 450), fill=(51, 65, 85), width=6)
        d.line((650, 300, 632, 450), fill=(51, 65, 85), width=6)
        box = [320, 270, 676, 475]
    else:
        x = 640 if violation in tenancy.ZONE_VIOLATIONS else 480
        skin, shirt = (222, 184, 150), (59, 90, 140)
        d.rectangle((x - 28, 350, x - 4, 480), fill=(30, 41, 59))
        d.rectangle((x + 4, 350, x + 28, 480), fill=(30, 41, 59))
        d.rounded_rectangle((x - 45, 220, x + 45, 360), 16, fill=shirt)
        if violation != "no_vest":
            d.rounded_rectangle((x - 45, 220, x + 45, 345), 14, fill=(190, 242, 60))
            d.rectangle((x - 45, 270, x + 45, 284), fill=(241, 245, 249))
        d.ellipse((x - 28, 160, x + 28, 218), fill=skin)
        if violation != "no_helmet":
            d.pieslice((x - 34, 140, x + 34, 214), 180, 360, fill=(250, 204, 21))
            d.rectangle((x - 40, 174, x + 40, 182), fill=(250, 204, 21))
        box = [x - 60, 130, x + 60, 490]
    d.rectangle(box, outline=(220, 38, 38), width=5)
    d.rectangle((0, 0, 960, 44), fill=(180, 83, 9))
    d.text((16, 10), f"DEMO - SIMULATED EVENT, NOT A CAMERA IMAGE  |  {camera_name}", fill="white", font_size=22)
    return img, box


def create(conn: sqlite3.Connection, reports, snapshot_dir: Path, *, violation: str, cam: sqlite3.Row,
           when: datetime, worker_id: int | None, zone_id: int | None, picture: bool) -> str:
    ts = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    event_id, path, incident, box = live.new_id(), None, None, None
    if picture:
        image, box = draw_scene(violation, cam["name"])
        path = f"events/{event_id}.jpg"
        image.save(snapshot_dir / path, quality=85)
        det = {"label": violation, "confidence": 0.0, "box": box, "severity": live.SEVERITY[violation]}
        # Opens its own connection, so nothing may be waiting to be saved on this one.
        conn.commit()
        incident = reports.record_incident(image, [det], cam["id"], "demo scenario", when, "demo")
    _, alert_id = live.create_event(conn, cam=cam["id"], track_id=None, violation=violation, ts=ts, confidence=None,
                                    bbox=box, snapshot_path=path, incident_id=incident, event_id=event_id,
                                    source="demo", worker_id=worker_id, zone_id=zone_id)
    return alert_id


def place(conn: sqlite3.Connection, company_id: int, violation: str, worker_id: int | None = None):
    """A camera (and zone) where this violation makes sense."""
    zone = None
    if violation in tenancy.ZONE_VIOLATIONS:
        dangerous = "kind IN ('machinery', 'electrical')"
        zone = conn.execute(f"SELECT * FROM zones WHERE company_id = ? AND active = 1 AND "
                            f"{dangerous if violation == 'danger_zone' else 'NOT ' + dangerous} ORDER BY RANDOM()",
                            (company_id,)).fetchone()
    if zone:
        cam = conn.execute("SELECT * FROM cameras WHERE id = ?", (zone["camera_id"],)).fetchone()
    else:
        cam = conn.execute("SELECT * FROM cameras WHERE company_id = ? ORDER BY department_id = (SELECT department_id "
                           "FROM workers WHERE id = ?) DESC, RANDOM()", (company_id, worker_id)).fetchone()
    return cam, zone


def run_scenario(conn: sqlite3.Connection, reports, snapshot_dir: Path, company_id: int, scenario: str,
                 worker_id: int | None) -> sqlite3.Row:
    violation, now = SCENARIOS[scenario], datetime.now()
    if violation == "chain_open":
        worker_id = None  # a barrier, not a person
    cam, zone = place(conn, company_id, violation, worker_id)
    alert_id = create(conn, reports, snapshot_dir, violation=violation, cam=cam, when=now, worker_id=worker_id,
                      zone_id=zone["id"] if zone else None, picture=True)
    live.touch_track(conn, cam["id"], None, live.utc_now())
    live.refresh_daily(conn, now.date().isoformat(), cam["id"])
    return conn.execute(live.ALERT_SELECT + " WHERE a.id = ?", (alert_id,)).fetchone()


def seed(connect, reports, snapshot_dir: Path, accounts_file: Path) -> None:
    """Create the demo companies that do not exist yet. Existing ones are left as they are."""
    saved = json.loads(accounts_file.read_text(encoding="utf-8")) if accounts_file.exists() else {}
    passwords = saved.get("accounts", {})
    shared = os.environ.get("SAFESIGHT_DEMO_PASSWORD")
    created = False
    for company in json.loads(CONFIG.read_text(encoding="utf-8")):
        with connect() as conn:
            if conn.execute("SELECT 1 FROM companies WHERE code = ?", (company["code"],)).fetchone():
                continue
            seed_company(conn, reports, snapshot_dir, company, passwords, shared)
            created = True
    if created and not shared:
        accounts_file.write_text(json.dumps({
            "_how": "Demo sign-ins. Managers: username or email + password. Workers: company code + employee ID + "
                    "password. Made on this computer, never committed.", "accounts": passwords},
            indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Demo accounts and their passwords: {accounts_file}")


def seed_company(conn, reports, snapshot_dir: Path, c: dict, passwords: dict, shared: str | None) -> None:
    rng = random.Random(c["code"])  # the same history every time

    def password_hash(key: str) -> str:
        if shared:
            return hash_password(shared)
        return hash_password(passwords.setdefault(key, readable_password()))

    cid = conn.execute("INSERT INTO companies (code, name, industry, is_demo) VALUES (?, ?, ?, 1)",
                       (c["code"], c["name"], c["industry"])).lastrowid
    departments = {n: conn.execute("INSERT INTO departments (company_id, name) VALUES (?, ?)", (cid, n)).lastrowid
                   for n in c["departments"]}
    roles = {t: conn.execute("INSERT INTO job_roles (company_id, title, ppe) VALUES (?, ?, ?)",
                             (cid, t, json.dumps(ppe))).lastrowid for t, ppe in c["job_roles"].items()}
    for m in c["managers"]:
        conn.execute("INSERT INTO users (email, username, name, role, password_hash, created_at, company_id, source) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, 'demo')",
                     (m["email"], m["username"], m["name"], m["role"], password_hash(m["username"]), live.utc_now(), cid))
    workers = []
    for w in c["workers"]:
        workers.append(conn.execute(
            "INSERT INTO workers (company_id, employee_id, name, department_id, job_role_id, location, password_hash, "
            "must_change_password) VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
            (cid, w["employee_id"], w["name"], departments[w["department"]], roles[w["job"]], w["location"],
             password_hash(f"{c['code']} / {w['employee_id']}"))).lastrowid)
    for cam in c["cameras"]:
        conn.execute("INSERT INTO cameras (id, name, location, company_id, department_id) VALUES (?, ?, ?, ?, ?)",
                     (f"{cid}:{cam['id']}", cam["name"], cam["location"], cid, departments[cam["department"]]))
    for z in c["zones"]:
        conn.execute("INSERT INTO zones (company_id, camera_id, name, kind, polygon) VALUES (?, ?, ?, ?, ?)",
                     (cid, f"{cid}:{z['camera']}", z["name"], z["kind"], json.dumps(z["polygon"])))

    # Two weeks of simulated history: older alerts are handled, the newest are still open.
    kinds = ["no_helmet", "no_helmet", "no_vest", "no_vest", "restricted_zone", "danger_zone", "chain_open"]
    now = datetime.now().replace(microsecond=0)
    for back in range(HISTORY_DAYS - 1, -1, -1):
        day = now.replace(hour=0, minute=0, second=0) - timedelta(days=back)
        for n in range(rng.randint(2, 4)):
            when = day + timedelta(hours=rng.randint(8, 16), minutes=rng.randint(0, 59))
            if back == 0:
                when = now - timedelta(minutes=(4 - n) * 9)
            violation = kinds[(back + n * 2) % len(kinds)]
            worker = None if violation == "chain_open" else rng.choice(workers)
            cam, zone = place(conn, cid, violation, worker)
            alert_id = create(conn, reports, snapshot_dir, violation=violation, cam=cam, when=when, worker_id=worker,
                              zone_id=zone["id"] if zone else None, picture=back < 3)
            status = "resolved" if back > 2 else ("investigating", "acknowledged")[n % 2] if back else "new"
            stamp = live.to_utc((when + timedelta(minutes=rng.randint(3, 40))).isoformat())
            conn.execute("UPDATE events SET end_ts = ? WHERE company_id = ? AND end_ts IS NULL",
                         (live.to_utc((when + timedelta(minutes=2)).isoformat()), cid))
            if status != "new":
                conn.execute("UPDATE alerts SET status = ?, status_ts = ?, status_by = ?, acknowledged = 1, ack_ts = ?, "
                             "ack_by = ? WHERE id = ?", (status, stamp, c["managers"][0]["name"], stamp,
                                                         c["managers"][0]["email"], alert_id))
            if back < 3:
                row = conn.execute(live.ALERT_SELECT + " WHERE a.id = ?", (alert_id,)).fetchone()
                for to in ("managers", "worker"):
                    tenancy.notify(conn, row, to, when=row["start_ts"])
                if back:
                    conn.execute("UPDATE notifications SET read_at = ? WHERE alert_id = ?", (stamp, alert_id))
        for cam in c["cameras"]:
            stored = f"{cid}:{cam['id']}"
            for _ in range(rng.randint(8, 16)):  # people walking past, so compliance has something to compare with
                seen = live.to_utc((day + timedelta(minutes=1)).isoformat())
                conn.execute("INSERT INTO tracks (camera_id, first_seen, last_seen) VALUES (?, ?, ?)", (stored, seen, seen))
            live.refresh_daily(conn, day.date().isoformat(), stored)
    for kind, count in (("mixer_truck", 3), ("vehicle_other", 6), ("wheelbarrow", 4)):
        for _ in range(count):
            conn.execute("INSERT INTO site_activity (company_id, camera_id, kind, ts, source) VALUES (?, ?, ?, ?, 'demo')",
                         (cid, f"{cid}:{c['cameras'][0]['id']}", kind, live.utc_now()))

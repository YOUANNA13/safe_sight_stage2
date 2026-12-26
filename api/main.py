from __future__ import annotations

import asyncio
import base64
import binascii
import io
import json
import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import (APIRouter, BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, Response,
                     UploadFile, WebSocket, WebSocketDisconnect)
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field

from api import company_api, demo, live, mailer, tenancy
from api.auth import RESET_TOKEN_SECONDS, Auth, RateLimiter, has_permission, read_seed_users, user_payload
from api.live_video import LiveVideo
from api.reports import Reports
from api.translator import Translator

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.environ.get("SAFESIGHT_DB", ROOT / "api" / "safesight.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
SEED_FILE = ROOT / "api" / "seed_users.json"
if os.environ.get("SAFESIGHT_SEED_USERS"):
    SEED_FILE = DB_PATH.parent / "seed_users.json"
    SEED_FILE.write_text(os.environ["SAFESIGHT_SEED_USERS"], encoding="utf-8")
EXAMPLE_FILE = ROOT / "api" / "seed_users.example.json"
if SEED_FILE.exists() and EXAMPLE_FILE.exists():
    # The example passwords are public on GitHub. They must never open a real server.
    _public = {u["password"] for u in json.loads(EXAMPLE_FILE.read_text(encoding="utf-8"))}
    if any(u["password"] in _public for u in read_seed_users(SEED_FILE)):
        print("WARNING: an account uses a password from seed_users.example.json, which is public. Change it now.")
SERVE_FRONTEND = os.environ.get("SAFESIGHT_SERVE_FRONTEND", "0") == "1"
CAMERAS = int(os.environ.get("SAFESIGHT_CAMERAS", 1))
# For links in e-mails. Never taken from the request, whose Host header a stranger can choose. Render sets the second one.
FRONTEND_URL = (os.environ.get("SAFESIGHT_FRONTEND_URL") or os.environ.get("RENDER_EXTERNAL_URL")
                or "http://127.0.0.1:8000").rstrip("/")
BI_REPORT = Path(os.environ.get("SAFESIGHT_BI_REPORT", ROOT / "powerbi" / "AI_SafeSight_CHV.pdf"))
INGEST_KEY = os.environ.get("SAFESIGHT_INGEST_KEY", "")
# The company that data from before companies existed, SAFESIGHT_INGEST_KEY and the seed accounts belong to.
COMPANY_CODE = os.environ.get("SAFESIGHT_COMPANY_CODE", "MAIN").strip().upper()
COMPANY_NAME = os.environ.get("SAFESIGHT_COMPANY_NAME", "Main company")
DEMO = os.environ.get("SAFESIGHT_DEMO", "0") == "1"
CORS_ORIGINS = [o.strip() for o in os.environ.get("SAFESIGHT_CORS_ORIGINS", "").split(",") if o.strip()]
MAX_BODY = 12 * 1024 * 1024  # bytes
Image.MAX_IMAGE_PIXELS = 50_000_000
CLASS_CONF_FILE = Path(os.environ.get("SAFESIGHT_CLASS_CONF", ROOT / "api" / "class_conf.json"))
_class_conf = json.loads(CLASS_CONF_FILE.read_text(encoding="utf-8")) if CLASS_CONF_FILE.exists() else {}
CONF_THRESHOLD = float(os.environ.get("SAFESIGHT_CONF", _class_conf.get("default", 0.4)))
CLASS_CONF = {k: float(v) for k, v in _class_conf.get("classes", {}).items()}
MIN_CONF = min([CONF_THRESHOLD, *CLASS_CONF.values()])
CAMERA_ONLINE_MINUTES = 10
PERSON_LABELS = {"person"}
HEAD_LABELS = {"helmet", "no_helmet", "blue_helmet", "red_helmet", "white_helmet", "yellow_helmet"}


def find_weights() -> Path:
    if os.environ.get("SAFESIGHT_WEIGHTS"):
        return Path(os.environ["SAFESIGHT_WEIGHTS"])
    trained = sorted((ROOT / "runs").glob("**/weights/best.pt"), key=lambda p: p.stat().st_mtime)
    if trained:
        return trained[-1]
    return ROOT / "yolo11s.pt"


WEIGHTS = model = None
IS_PPE_MODEL = False
if os.environ.get("SAFESIGHT_DETECT", "1") != "0":
    from ultralytics import YOLO
    WEIGHTS = find_weights()
    model = YOLO(str(WEIGHTS))
    IS_PPE_MODEL = any(name in live.SEVERITY for name in model.names.values())
    print(f"Detector weights: {WEIGHTS} | thresholds: default {CONF_THRESHOLD}, per class {CLASS_CONF}")
if model is not None and not IS_PPE_MODEL:
    print(f"WARNING: {WEIGHTS.name} has no violation classes. /api/detect works but will not report violations; "
          "live violations come from the pipeline through /api/ingest/events.")


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


SNAPSHOT_DIR = Path(os.environ.get("SAFESIGHT_SNAPSHOTS", ROOT / "api" / "snapshots"))


def init_db() -> tuple[Reports, int]:
    with db() as conn:
        # WAL: the dashboard can read while the camera pipeline writes, instead of waiting on a lock
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS detections (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT    NOT NULL,
                camera     TEXT    NOT NULL,
                label      TEXT    NOT NULL,
                confidence REAL    NOT NULL,
                severity   TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_detections_created ON detections(created_at);
        """)
    created = Reports(db, SNAPSHOT_DIR)
    with db() as conn:
        live.init_live(conn)
        company = tenancy.prepare(conn, COMPANY_CODE, COMPANY_NAME)
        for i in range(1, CAMERAS + 1):
            live.ensure_camera(conn, f"{company}:cam{i}")
        conn.executescript("""
            CREATE INDEX IF NOT EXISTS idx_events_cam_start ON events(camera_id, start_ts);
            CREATE INDEX IF NOT EXISTS idx_events_cam_snap ON events(camera_id, snapshot_path, start_ts);
            CREATE INDEX IF NOT EXISTS idx_alerts_event ON alerts(event_id);
            CREATE INDEX IF NOT EXISTS idx_alerts_ack ON alerts(acknowledged);
            CREATE INDEX IF NOT EXISTS idx_tracks_cam_first ON tracks(camera_id, first_seen);
        """)
    return created, company


reports, DEFAULT_COMPANY = init_db()
(SNAPSHOT_DIR / "events").mkdir(parents=True, exist_ok=True)
auth = Auth(db, SEED_FILE, DEFAULT_COMPANY)
if DEMO:
    demo.seed(db, reports, SNAPSHOT_DIR, DB_PATH.parent / "demo_accounts.local.json")
USE_TRANSLATION_MODEL = os.environ.get("SAFESIGHT_TRANSLATE", "1") != "0"
translator = Translator(db, ROOT / "api" / "translation_fixes.json", use_model=USE_TRANSLATION_MODEL)
if USE_TRANSLATION_MODEL:
    translator.preload()
hub = live.AlertHub()
video = LiveVideo()
MAX_LIVE_FRAME = 2 * 1024 * 1024  # bytes

app = FastAPI(title="AI SafeSight API")
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS,
                   allow_origin_regex=None if CORS_ORIGINS else r"http://(localhost|127\.0\.0\.1)(:\d+)?",
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                   allow_headers=["Authorization", "Content-Type"])

CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'{wasm}; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; font-src 'self' data:{fonts}; connect-src 'self' ws: wss: data:{fonts}; "
       "worker-src 'self' blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH"):
        length = request.headers.get("content-length", "")
        if not length.isdigit() and "transfer-encoding" in request.headers:
            return JSONResponse({"detail": "Content-Length is required"}, status_code=411)
        if length.isdigit() and int(length) > MAX_BODY:
            return JSONResponse({"detail": "The request is too large"}, status_code=413)
    response = await call_next(request)
    path = request.url.path
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if path not in ("/docs", "/redoc"):  # these two load their page from a CDN
        web_app = path.startswith("/app")  # the Flutter web preview: WebAssembly, and Google's fallback fonts
        response.headers["Content-Security-Policy"] = CSP.format(
            wasm=" 'wasm-unsafe-eval'" if web_app else "", fonts=" https://fonts.gstatic.com" if web_app else "")
    if request.headers.get("x-forwarded-proto", request.url.scheme) == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if path.startswith("/api/") and "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-store"
    return response


def address(request: Request) -> str:
    """Only for counting attempts. Behind a proxy, name the header it sets (one that callers cannot fake)."""
    header = os.environ.get("SAFESIGHT_IP_HEADER", "")
    return (header and request.headers.get(header)) or (request.client.host if request.client else "unknown")


translate_limit = RateLimiter(60, 60)
reset_limit = RateLimiter(5, 15 * 60)
api = APIRouter(prefix="/api")


class TranslateBody(BaseModel):
    texts: list[str]
    target: str = "ar"
    source: str = "en"


@api.post("/translate")
def translate(body: TranslateBody, request: Request):
    # Open to everyone because the sign-in page needs it, so it is limited per address.
    translate_limit.check(address(request))
    translate_limit.hit(address(request))
    from api.translator import MAX_CHARS, MAX_TEXTS
    if len(body.texts) > MAX_TEXTS or any(len(t) > MAX_CHARS for t in body.texts):
        raise HTTPException(status_code=413, detail=f"At most {MAX_TEXTS} texts of {MAX_CHARS} characters")
    try:
        return {"translations": translator.translate(body.texts, body.source, body.target)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class LoginBody(BaseModel):
    email: str = Field(max_length=200)          # an email or a username
    password: str = Field(max_length=200)
    company: str | None = Field(default=None, max_length=40)  # chosen in the app; must be the account's own company
    client: Literal["web", "mobile"] = "web"


class WorkerLoginBody(BaseModel):
    company: str = Field(max_length=40)
    employee_id: str = Field(max_length=40)
    password: str = Field(max_length=200)
    client: Literal["web", "mobile"] = "mobile"


class RefreshBody(BaseModel):
    refresh_token: str = Field(max_length=200)


class ForgotBody(BaseModel):
    email: str = Field(max_length=200)


class ResetBody(BaseModel):
    token: str = Field(max_length=200)
    password: str = Field(max_length=200)


class ChangePasswordBody(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


@api.post("/auth/login")
def login(body: LoginBody, request: Request):
    return auth.login(body.email, body.password, address(request), body.client, body.company)


@api.get("/auth/companies")
def sign_in_companies():
    """For the company list on the app's sign-in pages. Public, so only demo companies: people of a real company
    type its code, and its name is not shown to strangers."""
    with db() as conn:
        rows = conn.execute("SELECT code, name FROM companies WHERE is_demo = 1 ORDER BY name").fetchall()
    return [{"code": r["code"], "name": r["name"]} for r in rows]


@api.post("/auth/worker/login")
def worker_login(body: WorkerLoginBody, request: Request):
    return auth.worker_login(body.company, body.employee_id, body.password, address(request), body.client)


@api.post("/auth/refresh")
def refresh(body: RefreshBody):
    return auth.refresh(body.refresh_token)


@api.post("/auth/logout")
def logout(authorization: str = Header(default=""), body: RefreshBody | None = None):
    for token in (authorization.partition(" ")[2], body.refresh_token if body else ""):
        if token:
            auth.logout(token)
    return {"ok": True}


@api.get("/auth/me")
def me(user=Depends(auth.current_user())):
    return user_payload(user)


@api.post("/auth/change-password")
def change_password(body: ChangePasswordBody, user=Depends(auth.current_user())):
    return auth.change_password(user, body.current_password, body.new_password)


_last_reset_mail: dict[str, float] = {}


@api.post("/auth/forgot-password")
def forgot_password(body: ForgotBody, request: Request, background: BackgroundTasks):
    # The same answer whether or not the address has an account, and the e-mail goes out in the background,
    # so the page does not tell anyone which addresses exist.
    reset_limit.check(address(request))
    reset_limit.hit(address(request))
    email = body.email.strip().lower()
    send = mailer.enabled() and not email.endswith(".test")  # .test = demo accounts, which have no mailbox
    if send and time.time() - _last_reset_mail.get(email, 0) < 120:  # at most one e-mail per address every 2 minutes
        return {"ok": True}
    found = auth.create_reset_token(email)
    if found:
        token, name = found
        link = f"{FRONTEND_URL}/reset-password?token={token}"
        if send:
            _last_reset_mail[email] = time.time()
            background.add_task(mailer.send_password_reset, email, name, link, RESET_TOKEN_SECONDS // 60)
        else:  # the person who runs the server passes the link on
            print(f"[password reset] {email}: {link}")
    return {"ok": True}


@api.post("/auth/reset-password")
def reset_password(body: ResetBody):
    auth.reset_password(body.token, body.password)
    return {"ok": True}


@api.get("/health")
def health():
    return {"status": "ok", "weights": WEIGHTS.name if WEIGHTS else None, "ppe_model": IS_PPE_MODEL,
            "classes": list(model.names.values()) if model else []}


def require_ingest(request: Request, x_api_key: str = Header(default="")) -> int:
    """The company a camera computer sends for. Its key decides, never the request body."""
    if x_api_key:
        if INGEST_KEY and secrets.compare_digest(x_api_key.encode(), INGEST_KEY.encode()):
            return DEFAULT_COMPANY
        with db() as conn:
            row = conn.execute("SELECT id FROM companies WHERE ingest_key_hash = ?",
                               (tenancy.key_hash(x_api_key),)).fetchone()
        if row:
            return row["id"]
    if INGEST_KEY or x_api_key:
        raise HTTPException(status_code=401, detail="Wrong or missing X-API-Key")
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient") or "x-forwarded-for" in request.headers:
        raise HTTPException(status_code=403, detail="Set SAFESIGHT_INGEST_KEY to accept events from other computers")
    return DEFAULT_COMPANY


class IngestEvent(BaseModel):
    event_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")  # also a file name
    camera_id: str
    track_id: int | None = None
    violation: str
    state: Literal["start", "update", "end"] = "start"
    ts: str
    confidence: float | None = None
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    snapshot_jpeg_base64: str | None = None
    simulated: bool = False  # test tools set this: the event is then stored and shown as DEMO data


def decode_snapshot(data: str) -> Image.Image:
    if "," in data[:100] and data.startswith("data:"):
        data = data.split(",", 1)[1]
    try:
        return Image.open(io.BytesIO(base64.b64decode(data, validate=False))).convert("RGB")
    except (binascii.Error, UnidentifiedImageError, ValueError, OSError, Image.DecompressionBombError):
        raise HTTPException(status_code=400, detail="snapshot_jpeg_base64 is not a valid image")


def _end_event(event_id: str, ts: str, cam: str):
    with db() as conn:
        row = conn.execute("SELECT e.id, e.start_ts, a.id AS alert_id FROM events e JOIN alerts a ON a.event_id = e.id "
                           "WHERE e.id = ? AND e.camera_id = ?", (event_id, cam)).fetchone()
        if row is not None:
            conn.execute("UPDATE events SET end_ts = ? WHERE id = ?", (max(ts, row["start_ts"]), row["id"]))
            live.ensure_camera(conn, cam, ts)
    return row


def _store_event(body: "IngestEvent", ts: str, cam: str):
    """Blocking part of /ingest/events (image decode/save, PDF-ready incident, SQLite). Runs in a worker thread."""
    event_id = body.event_id or live.new_id()
    with db() as conn:
        existing = conn.execute("SELECT a.id, e.camera_id FROM alerts a JOIN events e ON e.id = a.event_id "
                                "WHERE a.event_id = ?", (event_id,)).fetchone()
    if existing:
        if existing["camera_id"] != cam:
            raise HTTPException(status_code=409, detail="This event_id is already used")
        return event_id, existing["id"], None

    source = "demo" if body.simulated else "ai"
    snapshot_path = incident_id = None
    if body.snapshot_jpeg_base64:
        image = decode_snapshot(body.snapshot_jpeg_base64)
        snapshot_path = f"events/{event_id}.jpg"
        image.save(SNAPSHOT_DIR / snapshot_path, quality=88)
        det = {"label": body.violation, "confidence": body.confidence or 0.0,
               "box": body.bbox or [0, 0, 0, 0], "severity": live.SEVERITY[body.violation]}
        local_when = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
        incident_id = reports.record_incident(image, [det], cam, "live pipeline", local_when, source)

    with db() as conn:
        live.ensure_camera(conn, cam, ts)
        live.touch_track(conn, cam, body.track_id, ts)
        _, alert_id = live.create_event(conn, cam=cam, track_id=body.track_id, violation=body.violation, ts=ts,
                                        confidence=body.confidence, bbox=body.bbox, snapshot_path=snapshot_path,
                                        incident_id=incident_id, event_id=event_id, source=source)
        live.refresh_daily(conn, live.local_date(ts), cam)
        row = conn.execute(live.ALERT_SELECT + " WHERE a.id = ?", (alert_id,)).fetchone()
    return event_id, alert_id, row


def _update_event(body: "IngestEvent", ts: str, cam: str):
    """Same person, more missing equipment: change the open event's violation (and picture) instead of adding one."""
    with db() as conn:
        old = conn.execute("SELECT id, start_ts, snapshot_path, incident_id FROM events WHERE id = ? AND camera_id = ?",
                           (body.event_id, cam)).fetchone()
    if old is None:
        return None

    snapshot_path = old["snapshot_path"]
    if body.snapshot_jpeg_base64:
        image = decode_snapshot(body.snapshot_jpeg_base64)
        # A new file name, so browsers that cached the old picture load the new one.
        snapshot_path = f"events/{old['id']}-{int(time.time() * 1000)}.jpg"
        image.save(SNAPSHOT_DIR / snapshot_path, quality=88)
        if old["snapshot_path"] and old["snapshot_path"] != snapshot_path:
            (SNAPSHOT_DIR / old["snapshot_path"]).unlink(missing_ok=True)
        if old["incident_id"]:
            det = {"label": body.violation, "confidence": body.confidence or 0.0,
                   "box": body.bbox or [0, 0, 0, 0], "severity": live.SEVERITY[body.violation]}
            reports.update_incident(old["incident_id"], image, [det])

    with db() as conn:
        conn.execute("UPDATE events SET violation = ?, confidence = COALESCE(?, confidence), "
                     "bbox = COALESCE(?, bbox), snapshot_path = ? WHERE id = ?",
                     (body.violation, body.confidence, json.dumps(body.bbox) if body.bbox else None,
                      snapshot_path, old["id"]))
        live.ensure_camera(conn, cam, ts)
        live.refresh_daily(conn, live.local_date(old["start_ts"]), cam)
        return conn.execute(live.ALERT_SELECT + " WHERE e.id = ?", (old["id"],)).fetchone()


@api.post("/ingest/events", status_code=201)
async def ingest_event(body: IngestEvent, company: int = Depends(require_ingest)):
    try:
        ts = live.to_utc(body.ts)
    except ValueError:
        raise HTTPException(status_code=400, detail="ts must be ISO-8601, e.g. 2026-11-23T10:15:02Z")
    cam = tenancy.scoped(company, body.camera_id)

    if body.state == "end":
        if not body.event_id:
            raise HTTPException(status_code=400, detail="event_id is required when state is end")
        row = await run_in_threadpool(_end_event, body.event_id, ts, cam)
        if row is None:
            raise HTTPException(status_code=404, detail="No event with this event_id")
        await hub.broadcast(company, {"type": "event_end", "event_id": row["id"], "ts": ts})
        return {"event_id": row["id"], "alert_id": row["alert_id"]}

    if body.violation not in live.SEVERITY:
        raise HTTPException(status_code=400, detail=f"violation must be one of {', '.join(live.CONTRACT_VIOLATIONS)}")

    if body.state == "update":
        if not body.event_id:
            raise HTTPException(status_code=400, detail="event_id is required when state is update")
        row = await run_in_threadpool(_update_event, body, ts, cam)
        if row is None:
            raise HTTPException(status_code=404, detail="No event with this event_id")
        await hub.broadcast(company, dict(live.ws_violation(row), type="violation_update"))
        return {"event_id": row["event_id"], "alert_id": row["alert_id"]}

    event_id, alert_id, row = await run_in_threadpool(_store_event, body, ts, cam)
    if row is None:
        return {"event_id": event_id, "alert_id": alert_id}
    await announce(row)
    return {"event_id": event_id, "alert_id": alert_id}


async def announce(row: sqlite3.Row) -> None:
    """A new alert: show it on the company's screens and notify its managers (and the worker, if known)."""
    def store() -> list[dict]:
        with db() as conn:
            return tenancy.notify(conn, row, "managers") + tenancy.notify(conn, row, "worker")

    notifications = await run_in_threadpool(store)
    await hub.broadcast(row["company_id"], live.ws_violation(row))
    await hub.deliver(notifications)


class TrackedPerson(BaseModel):
    track_id: int
    bbox: list[float] = Field(min_length=4, max_length=4)


class IngestTracks(BaseModel):
    camera_id: str
    ts: str
    track_ids: list[int] = Field(default_factory=list, max_length=500)
    # With the people's boxes and the frame size the server also checks this camera's safety zones.
    people: list[TrackedPerson] = Field(default_factory=list, max_length=500)
    frame_size: list[int] | None = Field(default=None, min_length=2, max_length=2)
    simulated: bool = False


def check_zones(conn: sqlite3.Connection, company: int, cam: str, body: IngestTracks, ts: str) -> tuple[list, list]:
    """One event per person and zone while they stand in it. Returns (new alert rows, ended event ids)."""
    if not body.frame_size or min(body.frame_size) <= 0:
        return [], []
    width, height = body.frame_size
    inside = {}
    for z in conn.execute("SELECT * FROM zones WHERE camera_id = ? AND active = 1", (cam,)).fetchall():
        polygon = json.loads(z["polygon"])
        for person in body.people:
            x1, _, x2, y2 = person.bbox  # where the person stands: the middle of the box's lower edge
            if live.point_in_polygon((x1 + x2) / 2 / width, y2 / height, polygon):
                inside[(z["id"], person.track_id)] = (z, person)
    open_events = {(r["zone_id"], r["track_id"]): r["id"] for r in conn.execute(
        "SELECT id, zone_id, track_id FROM events WHERE camera_id = ? AND zone_id IS NOT NULL AND track_id IS NOT NULL "
        "AND end_ts IS NULL", (cam,))}
    ended = [event_id for key, event_id in open_events.items() if key not in inside]
    conn.executemany("UPDATE events SET end_ts = MAX(start_ts, ?) WHERE id = ?", [(ts, e) for e in ended])
    rows = []
    for key, (zone, person) in inside.items():
        if key in open_events:
            continue
        event_id, snapshot_path = live.new_id(), None
        jpeg = video.latest(cam)
        if jpeg:  # evidence: the camera's newest live frame
            snapshot_path = f"events/{event_id}.jpg"
            (SNAPSHOT_DIR / snapshot_path).write_bytes(jpeg)
        violation = "danger_zone" if zone["kind"] in ("machinery", "electrical") else "restricted_zone"
        _, alert_id = live.create_event(conn, cam=cam, track_id=person.track_id, violation=violation, ts=ts,
                                        confidence=None, bbox=person.bbox, snapshot_path=snapshot_path,
                                        event_id=event_id, zone_id=zone["id"], source="demo" if body.simulated else "ai")
        rows.append(conn.execute(live.ALERT_SELECT + " WHERE a.id = ?", (alert_id,)).fetchone())
    if rows:
        live.refresh_daily(conn, live.local_date(ts), cam)
    return rows, ended


@api.post("/ingest/tracks")
async def ingest_tracks(body: IngestTracks, company: int = Depends(require_ingest)):
    try:
        ts = live.to_utc(body.ts)
    except ValueError:
        raise HTTPException(status_code=400, detail="ts must be ISO-8601")
    cam = tenancy.scoped(company, body.camera_id)

    def store():
        with db() as conn:
            live.ensure_camera(conn, cam, ts)
            before = conn.execute("SELECT COUNT(*) FROM tracks WHERE camera_id = ?", (cam,)).fetchone()[0]
            for tid in {*body.track_ids, *(p.track_id for p in body.people)}:
                live.touch_track(conn, cam, tid, ts)
            added = conn.execute("SELECT COUNT(*) FROM tracks WHERE camera_id = ?", (cam,)).fetchone()[0] - before
            if added:
                live.refresh_daily(conn, live.local_date(ts), cam)
            return added, *check_zones(conn, company, cam, body, ts)

    new, rows, ended = await run_in_threadpool(store)
    for row in rows:
        await announce(row)
    for event_id in ended:
        await hub.broadcast(company, {"type": "event_end", "event_id": event_id, "ts": ts})
    if new:
        await hub.broadcast(company, {"type": "stats", "camera_id": live.camera_id(body.camera_id), "ts": ts})
    return {"ok": True, "new_tracks": new, "zone_alerts": len(rows)}


class IngestActivity(BaseModel):
    camera_id: str
    ts: str
    kind: Literal["mixer_truck", "vehicle_other", "wheelbarrow"]
    simulated: bool = False


@api.post("/ingest/activity", status_code=201)
def ingest_activity(body: IngestActivity, company: int = Depends(require_ingest)):
    """A vehicle or wheelbarrow came into view: counted as site activity, never an alert."""
    try:
        ts = live.to_utc(body.ts)
    except ValueError:
        raise HTTPException(status_code=400, detail="ts must be ISO-8601")
    cam = tenancy.scoped(company, body.camera_id)
    with db() as conn:
        live.ensure_camera(conn, cam, ts)
        conn.execute("INSERT INTO site_activity (company_id, camera_id, kind, ts, source) VALUES (?, ?, ?, ?, ?)",
                     (company, cam, body.kind, ts, "demo" if body.simulated else "ai"))
    return {"ok": True}


@api.post("/ingest/frame", status_code=204)
async def ingest_frame(request: Request, camera_id: str = Query(...), company: int = Depends(require_ingest)):
    """Newest annotated camera frame (raw JPEG body) for the dashboard's live video. Kept in memory only."""
    jpeg = await request.body()
    if len(jpeg) > MAX_LIVE_FRAME:
        raise HTTPException(status_code=413, detail="Frame too large")
    if not jpeg.startswith(b"\xff\xd8"):
        raise HTTPException(status_code=400, detail="Body must be a JPEG image")
    await video.put(tenancy.scoped(company, camera_id), jpeg)
    return Response(status_code=204)


@api.get("/live/cameras")
def live_cameras(user=Depends(auth.require("view_alerts"))):
    """Cameras that sent a live frame in the last 5 seconds."""
    prefix = f"{user['company_id']}:"
    return {"cameras": [tenancy.public_camera(c) for c in video.live_cameras() if c.startswith(prefix)]}


@api.post("/detect")
async def detect(file: UploadFile = File(...), camera: str = Form("cam1"), user=Depends(auth.require("check_image"))):
    if model is None:
        raise HTTPException(status_code=503, detail="Image check is turned off on this server")
    try:
        # exif_transpose: phone photos store pixels sideways + an EXIF rotation tag; the browser shows them upright,
        # so the model must see (and the boxes must refer to) the upright image too
        image = ImageOps.exif_transpose(Image.open(io.BytesIO(await file.read()))).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(status_code=400, detail="The file is not a valid image")

    result = (await run_in_threadpool(model, image, conf=MIN_CONF, verbose=False))[0]
    when = datetime.now()
    ts = live.to_utc(when.isoformat(timespec="seconds"))
    cam = tenancy.scoped(user["company_id"], camera)

    detections = []
    for box in result.boxes:
        label = model.names[int(box.cls)]
        if float(box.conf) < CLASS_CONF.get(label, CONF_THRESHOLD):
            continue
        detections.append({
            "label": label,
            "confidence": round(float(box.conf), 2),
            "box": [round(v) for v in box.xyxy[0].tolist()],
            "severity": live.SEVERITY.get(label),
        })
    violations = [d for d in detections if d["severity"]]
    persons = sum(d["label"] in PERSON_LABELS for d in detections) or sum(d["label"] in HEAD_LABELS for d in detections)

    incident_id = await run_in_threadpool(reports.record_incident, image, detections, cam, WEIGHTS.name, when, "manual")
    snapshot = None
    if incident_id is not None:
        with db() as conn:
            snapshot = conn.execute("SELECT snapshot FROM incidents WHERE id = ?", (incident_id,)).fetchone()[0]

    with db() as conn:
        live.ensure_camera(conn, cam, ts)
        conn.executemany(
            "INSERT INTO detections (created_at, camera, label, confidence, severity) VALUES (?, ?, ?, ?, ?)",
            [(when.isoformat(timespec="seconds"), cam, d["label"], d["confidence"], d["severity"]) for d in detections])
        for _ in range(max(persons, len(violations))):
            live.touch_track(conn, cam, None, ts)
        alert_ids = []
        for d in violations:
            event_id, alert_id = live.create_event(conn, cam=cam, track_id=None, violation=d["label"], ts=ts,
                                                   confidence=d["confidence"], bbox=d["box"], snapshot_path=snapshot,
                                                   incident_id=incident_id, source="manual")
            conn.execute("UPDATE events SET end_ts = start_ts WHERE id = ?", (event_id,))
            alert_ids.append(alert_id)
        if detections:
            live.refresh_daily(conn, live.local_date(ts), cam)
        rows = [conn.execute(live.ALERT_SELECT + " WHERE a.id = ?", (a,)).fetchone() for a in alert_ids]

    for row in rows:
        await announce(row)
    if detections and not rows:
        await hub.broadcast(user["company_id"], {"type": "stats", "camera_id": live.camera_id(camera), "ts": ts})
    return {"width": image.width, "height": image.height, "detections": detections, "incident_id": incident_id}


def time_range(from_: str | None, to: str | None) -> tuple[str, str, str, str]:
    today = datetime.now().date().isoformat()
    try:
        from_day = (from_ or today)[:10]
        to_day = (to or from_ or today)[:10]
        start = live.to_utc(from_) if from_ and len(from_) > 10 else live.local_day_bounds(from_day)[0]
        end = live.to_utc(to) if to and len(to) > 10 else live.local_day_bounds(to_day)[1]
    except ValueError:
        raise HTTPException(status_code=400, detail="from/to must be YYYY-MM-DD or ISO-8601 times")
    return from_day, to_day, start, end


@api.get("/events")
def events(from_: str | None = Query(None, alias="from"), to: str | None = None, camera: str | None = None,
           violation: str | None = None, limit: int = 200, user=Depends(auth.require("view_stats"))):
    _, _, start, end = time_range(from_, to)
    sql = "SELECT * FROM events WHERE company_id = ? AND start_ts >= ? AND start_ts < ?"
    args: list = [user["company_id"], start, end]
    if camera:
        sql += " AND camera_id = ?"
        args.append(tenancy.scoped(user["company_id"], camera))
    if violation:
        sql += " AND violation = ?"
        args.append(violation)
    sql += " ORDER BY start_ts DESC LIMIT ?"
    args.append(max(1, min(limit, 1000)))
    with db() as conn:
        rows = conn.execute(sql, args).fetchall()
    return [{"event_id": r["id"], "camera_id": tenancy.public_camera(r["camera_id"]), "source": r["source"], "track_id": r["track_id"], "violation": r["violation"],
             "severity": live.SEVERITY.get(r["violation"], "medium"), "start_ts": r["start_ts"], "end_ts": r["end_ts"],
             "confidence": r["confidence"], "bbox": json.loads(r["bbox"]) if r["bbox"] else None,
             "snapshot_url": f"/api/snapshots/{r['snapshot_path']}" if r["snapshot_path"] else None} for r in rows]


@api.get("/statistics")
def statistics(from_: str | None = Query(None, alias="from"), to: str | None = None, camera: str | None = None,
               user=Depends(auth.require("view_stats"))):
    from_day, to_day, start, end = time_range(from_, to)
    cam_sql, cam_args = " AND camera_id LIKE ?", [f"{user['company_id']}:%"]
    if camera:
        cam_sql, cam_args = " AND camera_id = ?", [tenancy.scoped(user["company_id"], camera)]
    with db() as conn:
        rows = conn.execute(f"SELECT * FROM daily_stats WHERE date >= ? AND date <= ?{cam_sql}",
                            (from_day, to_day, *cam_args)).fetchall()
        by_violation = dict(conn.execute(
            f"SELECT violation, COUNT(*) FROM events WHERE start_ts >= ? AND start_ts < ?{cam_sql} GROUP BY violation",
            (start, end, *cam_args)).fetchall())
        active = conn.execute(
            f"SELECT COUNT(*) FROM alerts a JOIN events e ON e.id = a.event_id WHERE a.acknowledged = 0"
            f"{cam_sql.replace('camera_id', 'e.camera_id')}", cam_args).fetchone()[0]
        alerts_sent = conn.execute(
            f"SELECT COUNT(*) FROM alerts a JOIN events e ON e.id = a.event_id WHERE a.sent_ts >= ? AND a.sent_ts < ?"
            f"{cam_sql.replace('camera_id', 'e.camera_id')}", (start, end, *cam_args)).fetchone()[0]
    out = {"from": from_day, "to": to_day, "camera": live.camera_id(camera) if camera else None}
    out.update(live.combine(rows))
    out["violations"] = sum(by_violation.values())
    out["by_violation"] = {k: by_violation.get(k, 0) for k in live.CONTRACT_VIOLATIONS}
    out["by_violation"].update({k: n for k, n in by_violation.items() if k not in live.CONTRACT_VIOLATIONS})
    out["active_alerts"] = active
    out["alerts_sent"] = alerts_sent
    return out


@api.get("/snapshots/{file:path}")
def snapshot(file: str, w: int | None = None, user=Depends(auth.require("view_alerts", "view_own"))):
    # Pictures show people: a manager gets those of their company, a worker only those of their own violations.
    with db() as conn:
        if has_permission(user, "view_alerts"):
            allowed = conn.execute("SELECT 1 FROM events WHERE snapshot_path = ? AND company_id = ? UNION ALL "
                                   "SELECT 1 FROM incidents WHERE snapshot = ? AND company_id = ?",
                                   (file, user["company_id"]) * 2).fetchone()
        else:
            allowed = conn.execute("SELECT 1 FROM events WHERE snapshot_path = ? AND worker_id = ?",
                                   (file, user["id"])).fetchone()
    if not allowed:
        raise HTTPException(status_code=404, detail="No such snapshot")
    path = (SNAPSHOT_DIR / file).resolve()
    if SNAPSHOT_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="No such snapshot")
    if w:
        # small thumbnail for tables/cards: a few KB instead of a full camera frame the browser must decode
        w = max(64, min(w, 640))
        thumb = SNAPSHOT_DIR / "_thumbs" / str(w) / file
        if not thumb.is_file() or thumb.stat().st_mtime < path.stat().st_mtime:
            thumb.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(path) as im:
                im = im.convert("RGB")
                im.thumbnail((w, w * 3 // 4 if im.width >= im.height else w * 2))
                im.save(thumb, "JPEG", quality=78)
        path = thumb
    return Response(path.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@api.get("/analytics")
def analytics(days: int = 7, user=Depends(auth.require("view_stats"))):
    company = user["company_id"]
    days = max(1, min(days, 90))
    today = datetime.now().date()
    day_list = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    range_start = live.local_day_bounds(day_list[0])[0]
    today_start, today_end = live.local_day_bounds(today.isoformat())
    with db() as conn:
        hourly = dict(conn.execute(
            "SELECT CAST(strftime('%H', start_ts, 'localtime') AS INTEGER), COUNT(*) FROM events "
            "WHERE company_id = ? AND start_ts >= ? AND start_ts < ? GROUP BY 1",
            (company, today_start, today_end)).fetchall())
        rows = conn.execute("SELECT * FROM daily_stats WHERE company_id = ? AND date >= ?", (company, day_list[0])).fetchall()
        by_type = dict(conn.execute("SELECT violation, COUNT(*) FROM events WHERE company_id = ? AND start_ts >= ? "
                                    "GROUP BY violation", (company, range_start)).fetchall())
    per_day: dict[str, list] = {}
    for r in rows:
        per_day.setdefault(r["date"], []).append(r)
    totals = [live.combine(per_day.get(d, [])) for d in day_list]
    types = {k: by_type.get(k, 0) for k in live.CONTRACT_VIOLATIONS}
    types.update({k: n for k, n in by_type.items() if k not in live.CONTRACT_VIOLATIONS})
    return {
        "hours": list(range(24)),
        "violationsByHour": [hourly.get(h, 0) for h in range(24)],
        "days": day_list,
        "violationsByDay": [t["violations"] for t in totals],
        "complianceByDay": [round(100 * t["safety_index"], 1) if t["safety_index"] is not None else None for t in totals],
        "violationsByType": types,
    }


@api.get("/incidents")
def incidents(limit: int = 50, user=Depends(auth.require("view_reports"))):
    return reports.list_incidents(user["company_id"], max(1, min(limit, 500)))


@api.get("/incidents/{incident_id}/report.pdf")
def incident_report(incident_id: int, lang: Literal["ar", "en"] = "ar", user=Depends(auth.require("view_reports"))):
    pdf = reports.build_pdf(incident_id, user["company_id"], lang)
    if pdf is None:
        raise HTTPException(status_code=404, detail="No such incident")
    filename = f"safesight-incident-{incident_id}-{lang}.pdf"
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{filename}"'})


@api.get("/bi-report")
def bi_report(user=Depends(auth.require("view_reports"))):
    if user["company_id"] != DEFAULT_COMPANY:  # the exported Power BI file holds one company's figures
        raise HTTPException(status_code=404, detail="No Power BI report for this company")
    if not BI_REPORT.exists():
        raise HTTPException(status_code=404, detail=f"Export the Power BI report to {BI_REPORT.name} first")
    return Response(BI_REPORT.read_bytes(), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{BI_REPORT.name}"'})


company_api.add_routes(api, db, auth, hub, announce, SNAPSHOT_DIR, reports)
app.include_router(api)


async def websocket_user(ws: WebSocket, *permissions: str) -> tuple[dict, dict] | None:
    """The first message carries the access token. Closes with 4401 (not signed in) or 4403 (not allowed)."""
    await ws.accept()
    try:
        first = await asyncio.wait_for(ws.receive_json(), timeout=10)
        user = auth.user_for_token(str(first.get("token", "")))
    except (asyncio.TimeoutError, HTTPException, ValueError, KeyError, AttributeError, WebSocketDisconnect, RuntimeError):
        try:
            await ws.close(code=4401)
        except RuntimeError:
            pass  # already gone
        return None
    if user["must_change_password"] or not has_permission(user, *permissions):
        await ws.close(code=4403)
        return None
    return user, first


async def close_when_signed_out(ws: WebSocket, session_id: int) -> None:
    """An open connection ends with its session: sign-out, turned-off account, new password or expiry."""
    while await run_in_threadpool(auth.session_alive, session_id):
        await asyncio.sleep(SESSION_CHECK_SECONDS)
    hub.clients.pop(ws, None)
    try:
        await ws.close(code=4401)
    except RuntimeError:
        pass


SESSION_CHECK_SECONDS = 10


@app.websocket("/ws/alerts")
async def ws_alerts(ws: WebSocket):
    """Managers get their company's alerts and their notifications; workers only their own notifications."""
    signed_in = await websocket_user(ws, "view_alerts", "view_own")
    if signed_in is None:
        return
    user = signed_in[0]
    await ws.send_json({"type": "ready"})
    hub.clients[ws] = user
    guard = asyncio.create_task(close_when_signed_out(ws, user["session_id"]))
    try:
        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, RuntimeError, KeyError):
        pass
    finally:
        guard.cancel()
        hub.clients.pop(ws, None)


@app.websocket("/ws/live")
async def ws_live(ws: WebSocket):
    """Live annotated video. First message {"token": ..., "camera": "cam1"}; later {"camera": ...} switches camera.
    The server then sends each new frame as a binary JPEG message (newest only: slow viewers skip frames)."""
    signed_in = await websocket_user(ws, "view_alerts")
    if signed_in is None:
        return
    user, first = signed_in

    def stored_id(camera) -> str:
        try:
            return tenancy.scoped(user["company_id"], camera)
        except HTTPException:
            return ""  # not a camera id: no frames

    state = {"camera": stored_id(first.get("camera") or "cam1")}
    guard = asyncio.create_task(close_when_signed_out(ws, user["session_id"]))

    async def receive():
        while True:
            msg = await ws.receive_json()
            if isinstance(msg, dict) and msg.get("camera"):
                state["camera"] = stored_id(msg["camera"])

    receiver = asyncio.create_task(receive())
    try:
        await ws.send_json({"type": "ready", "camera": tenancy.public_camera(state["camera"])})
        last_seq, camera = 0, state["camera"]
        while not receiver.done():
            if camera != state["camera"]:
                last_seq, camera = 0, state["camera"]
            frame = await video.next_frame(camera, last_seq, timeout=1.0)
            if frame is not None:
                last_seq = frame[0]
                await ws.send_bytes(frame[1])
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        receiver.cancel()
        guard.cancel()


if SERVE_FRONTEND:
    PAGES = {"dashboard": "dashboard.html", "forgot-password": "forgot-password.html",
             "reset-password": "reset-password.html"}

    @app.get("/{page}.html", include_in_schema=False)
    def old_address(page: str, request: Request):
        if page != "index" and page not in PAGES:
            raise HTTPException(status_code=404)
        query = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(("/" if page == "index" else f"/{page}") + query, status_code=302)

    @app.get("/dashboard/{view}", include_in_schema=False)
    @app.get("/dashboard", include_in_schema=False)
    @app.get("/forgot-password", include_in_schema=False)
    @app.get("/reset-password", include_in_schema=False)
    def page(request: Request):
        return FileResponse(ROOT / "Frontend" / PAGES[request.url.path.split("/")[1]])

    WEB_APP = ROOT / "mobile" / "build" / "web"
    if WEB_APP.is_dir():  # the Flutter app as a web preview (flutter build web --base-href /app/)
        app.mount("/app", StaticFiles(directory=WEB_APP, html=True), name="app")
    app.mount("/", StaticFiles(directory=ROOT / "Frontend", html=True), name="frontend")

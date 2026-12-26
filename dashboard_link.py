"""
TITAN camera -> SafeSight dashboard API (api/ in this repo).

camera_yolo.py calls DashboardLink.update(result, frame) after every YOLO frame.
This module decides when a person is in violation and sends it to the dashboard API:

  POST /api/ingest/tracks  every 3 s: person track ids in view (people count, camera online)
  POST /api/ingest/events  one event per person while they are in view:
                           state "start" when a tracked person shows no_helmet / no_vest
                           in 6 of the last 10 frames (with a snapshot),
                           state "update" when more equipment is found missing on the same
                           person (no_helmet -> no_helmet_no_vest, with a new snapshot),
                           state "end" when the person has left the camera (3 s unseen)

All HTTP calls run in a background thread, so a slow or stopped dashboard never
slows the camera. If the dashboard is not running, the camera keeps working and
prints a warning.
"""
import base64
import json
import os
import queue
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import cv2

DASHBOARD_DIR = Path(os.environ.get("SAFESIGHT_DIR", Path(__file__).resolve().parent))
API_URL = os.environ.get("SAFESIGHT_API", "http://127.0.0.1:8000")
CAMERA_ID = os.environ.get("SAFESIGHT_CAMERA_ID", "cam1")

LIVE_FPS = float(os.environ.get("SAFESIGHT_LIVE_FPS", "10"))      # live video frames per second (0 = off)
LIVE_WIDTH = int(os.environ.get("SAFESIGHT_LIVE_WIDTH", "960"))    # live video width in pixels
LIVE_QUALITY = int(os.environ.get("SAFESIGHT_LIVE_QUALITY", "70"))  # JPEG quality 1-100

VIOLATION_CLASSES = ("no_helmet", "no_vest")
WINDOW = 10          # frames of history per person
START_HITS = 6       # violation in >= 6 of the last 10 frames -> event start
LEAVE_AFTER = 3.0    # seconds the person is not seen -> they left, event end
TRACKS_EVERY = 3.0   # seconds between /ingest/tracks posts

# Open safety chain: off until the model's chain classes are checked on real footage (they were trained on few,
# AI-generated pictures). Set SAFESIGHT_CHAIN_ALERTS=1 to send an alert after CHAIN_OPEN_AFTER seconds.
CHAIN_ALERTS = os.environ.get("SAFESIGHT_CHAIN_ALERTS", "0") == "1"
CHAIN_OPEN_AFTER = float(os.environ.get("SAFESIGHT_CHAIN_SECONDS", "10"))
CHAIN_GAP = 2.0      # seconds without seeing an open chain -> closed again
ACTIVITY_CLASSES = ("mixer_truck", "vehicle_other", "wheelbarrow")
ACTIVITY_GAP = 60.0  # seconds a kind must be out of view before it counts as a new arrival


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_thresholds():
    """Same per-class thresholds the dashboard uses (api/class_conf.json)."""
    f = DASHBOARD_DIR / "api" / "class_conf.json"
    cc = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return float(cc.get("default", 0.4)), {k: float(v) for k, v in cc.get("classes", {}).items()}


def assign(box, persons):
    """Track id of the smallest person box that contains the centre of the violation box."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    best = None
    for tid, (x1, y1, x2, y2) in persons.items():
        pad = 0.1 * (x2 - x1)
        if x1 - pad <= cx <= x2 + pad and y1 - pad <= cy <= y2:
            area = (x2 - x1) * (y2 - y1)
            if best is None or area < best[1]:
                best = (tid, area)
    return best[0] if best else None


def event_name(missing):
    if set(missing) == {"no_helmet", "no_vest"}:
        return "no_helmet_no_vest"
    return next(iter(missing))


def snapshot_b64(frame, box):
    img = frame.copy()
    x1, y1, x2, y2 = map(int, box)
    cv2.rectangle(img, (x1, y1), (x2, y2), (38, 38, 220), 4)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return base64.b64encode(buf.tobytes()).decode() if ok else None


class LiveVideoSender:
    """Sends the newest annotated frame to POST /api/ingest/frame for the dashboard's live video.

    Own thread and one-frame slot, separate from the violation queue: video never delays a violation,
    and if the network is slow older frames are simply skipped. One kept-alive HTTP connection.
    """

    def __init__(self, api_url, camera_id, key):
        import requests  # installed with ultralytics
        self.url = api_url + "/api/ingest/frame"
        self.params = {"camera_id": camera_id}
        self.session = requests.Session()
        self.session.headers["Content-Type"] = "image/jpeg"
        if key:
            self.session.headers["X-API-Key"] = key
        self.period = 1.0 / LIVE_FPS
        self.slot = None
        self.cond = threading.Condition()
        self.running = True
        self.warned = False
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def update(self, frame):
        with self.cond:
            self.slot = frame
            self.cond.notify()

    def _loop(self):
        next_send = 0.0
        while self.running:
            with self.cond:
                self.cond.wait_for(lambda: self.slot is not None or not self.running)
                frame, self.slot = self.slot, None
            if frame is None:
                continue
            wait = next_send - time.monotonic()
            if wait > 0:
                time.sleep(wait)
                with self.cond:  # a newer frame may have arrived while waiting
                    if self.slot is not None:
                        frame, self.slot = self.slot, None
            next_send = time.monotonic() + self.period
            h, w = frame.shape[:2]
            if w > LIVE_WIDTH:
                frame = cv2.resize(frame, (LIVE_WIDTH, int(h * LIVE_WIDTH / w)), interpolation=cv2.INTER_AREA)
            ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, LIVE_QUALITY])
            if not ok:
                continue
            try:
                r = self.session.post(self.url, params=self.params, data=buf.tobytes(), timeout=5)
                if r.status_code >= 400 and not self.warned:
                    print(f"[LIVE] /api/ingest/frame -> {r.status_code} {r.text[:200]}")
                    self.warned = True
            except Exception as e:  # dashboard down: keep the camera running
                if not self.warned:
                    print(f"[LIVE] Live video not sent ({e}). Camera keeps working.")
                    self.warned = True
                time.sleep(1)

    def stop(self):
        with self.cond:
            self.running = False
            self.cond.notify()
        self.thread.join(timeout=5)
        self.session.close()


class DashboardLink:

    def __init__(self, names, api_url=API_URL, camera_id=CAMERA_ID):
        self.names = names
        self.api = api_url.rstrip("/")
        self.camera_id = camera_id
        self.key = os.environ.get("SAFESIGHT_INGEST_KEY", "")
        self.default_conf, self.class_conf = load_thresholds()

        self.history = {}       # track id -> deque of sets of violation classes per frame
        self.last_seen = {}     # track id -> time last seen
        self.open_events = {}   # track id -> {"event_id", "violation", "missing", "last_seen"}
        self.next_tracks = 0.0
        self.chain_since = self.chain_seen = None   # when the chain was first / last seen open
        self.chain_event = None
        self.activity_seen = {}                     # vehicle kind -> time last seen
        self.people = 0
        self.sent_events = 0

        self.queue = queue.Queue(maxsize=200)
        self.online = None      # None = unknown, True / False after first call
        self.running = True
        self.thread = threading.Thread(target=self._sender, daemon=True)
        self.thread.start()
        self.video = LiveVideoSender(self.api, self.camera_id, self.key) if LIVE_FPS > 0 else None

        print(f"[DASHBOARD] Sending to {self.api} as {self.camera_id} | "
              f"thresholds: default {self.default_conf}, per class {self.class_conf}")

    # ---------------- HTTP (background thread) ----------------

    def _post(self, path, body):
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["X-API-Key"] = self.key
        req = urllib.request.Request(self.api + path, json.dumps(body).encode(), headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                if self.online is not True:
                    print("[DASHBOARD] Connected.")
                self.online = True
                return json.load(r)
        except urllib.error.HTTPError as e:
            self.online = True
            print(f"[DASHBOARD] {path} -> {e.code} {e.read()[:200]!r}")
        except OSError as e:
            if self.online is not False:
                print(f"[DASHBOARD] Not reachable at {self.api} ({e}). "
                      "Is the dashboard running? Camera keeps working.")
            self.online = False
        return None

    def _sender(self):
        while self.running or not self.queue.empty():
            try:
                path, body = self.queue.get(timeout=0.5)
            except queue.Empty:
                continue
            self._post(path, body)

    def _send(self, path, body):
        try:
            self.queue.put_nowait((path, body))
        except queue.Full:
            pass  # dashboard down for a long time: drop instead of using memory

    # ---------------- per-frame logic ----------------

    def update(self, result, frame):
        """result = model.track(...)[0], frame = the frame YOLO saw (BGR)."""
        now = time.time()
        persons, violations, chains, activity = {}, [], [], set()
        boxes = result.boxes

        if boxes is not None:
            for i in range(len(boxes)):
                label = self.names[int(boxes.cls[i])]
                conf = float(boxes.conf[i])
                if conf < self.class_conf.get(label, self.default_conf):
                    continue
                xyxy = boxes.xyxy[i].tolist()
                if label == "person" and boxes.id is not None:
                    persons[int(boxes.id[i])] = xyxy
                elif label in VIOLATION_CLASSES:
                    violations.append((label, conf, xyxy))
                elif label == "chain_open":
                    chains.append((conf, xyxy))
                elif label in ACTIVITY_CLASSES:
                    activity.add(label)

        self.people = len(persons)

        seen_now = {tid: set() for tid in persons}
        best = {}
        for label, conf, box in violations:
            tid = assign(box, persons)
            if tid is None:
                continue  # a violation must belong to a tracked person
            seen_now[tid].add(label)
            if conf > best.get(tid, (0,))[0]:
                best[tid] = (conf, persons[tid])

        for tid, labels in seen_now.items():
            self.history.setdefault(tid, deque(maxlen=WINDOW)).append(labels)
            self.last_seen[tid] = now

        for tid in seen_now:
            h = self.history[tid]
            missing = {v for v in VIOLATION_CLASSES if sum(v in s for s in h) >= START_HITS}
            ev = self.open_events.get(tid)
            if ev is not None:
                ev["last_seen"] = now
            if not missing or (ev is not None and missing <= ev["missing"]):
                continue
            conf, box = best.get(tid, (0.5, persons[tid]))
            body = {"camera_id": self.camera_id, "track_id": tid, "ts": now_iso(),
                    "confidence": round(conf, 2), "bbox": [round(x, 1) for x in box],
                    "snapshot_jpeg_base64": snapshot_b64(frame, box)}
            if ev is None:
                # First violation of this person: one alert, kept until they leave.
                name = event_name(missing)
                ev = {"event_id": str(uuid.uuid4()), "violation": name, "missing": set(missing), "last_seen": now}
                self.open_events[tid] = ev
                self._send("/api/ingest/events", dict(body, event_id=ev["event_id"], violation=name, state="start"))
                self.sent_events += 1
                print(f"[VIOLATION] {name} | person {tid} | {conf:.2f} -> dashboard")
            else:
                # Same person, more missing equipment: update that alert instead of sending a second one.
                ev["missing"] |= missing
                ev["violation"] = event_name(ev["missing"])
                self._send("/api/ingest/events", dict(body, event_id=ev["event_id"], violation=ev["violation"],
                                                      state="update"))
                print(f"[VIOLATION] updated to {ev['violation']} | person {tid} | {conf:.2f} -> dashboard")

        for tid in list(self.open_events):
            ev = self.open_events[tid]
            if now - ev["last_seen"] >= LEAVE_AFTER:
                self._end(tid, ev)
                del self.open_events[tid]

        for tid in [t for t, s in self.last_seen.items() if now - s > 30 and t not in self.open_events]:
            self.history.pop(tid, None)
            self.last_seen.pop(tid, None)

        if now >= self.next_tracks:
            self._send("/api/ingest/tracks", {"camera_id": self.camera_id, "ts": now_iso(),
                                              "track_ids": sorted(persons),
                                              # boxes + frame size: the server checks its safety zones with them
                                              "people": [{"track_id": t, "bbox": [round(v, 1) for v in b]}
                                                         for t, b in persons.items()],
                                              "frame_size": [frame.shape[1], frame.shape[0]]})
            self.next_tracks = now + TRACKS_EVERY

        for kind in activity:
            if now - self.activity_seen.get(kind, 0) > ACTIVITY_GAP:
                self._send("/api/ingest/activity", {"camera_id": self.camera_id, "ts": now_iso(), "kind": kind})
            self.activity_seen[kind] = now
        if CHAIN_ALERTS:
            self._chain(chains, frame, now)

    def _chain(self, chains, frame, now):
        if chains:
            self.chain_since = self.chain_since or now
            self.chain_seen = now
            if self.chain_event is None and now - self.chain_since >= CHAIN_OPEN_AFTER:
                conf, box = max(chains)
                self.chain_event = {"event_id": str(uuid.uuid4()), "violation": "chain_open"}
                self._send("/api/ingest/events", dict(
                    self.chain_event, camera_id=self.camera_id, state="start", ts=now_iso(), confidence=round(conf, 2),
                    bbox=[round(v, 1) for v in box], snapshot_jpeg_base64=snapshot_b64(frame, box)))
                print(f"[VIOLATION] chain_open | {conf:.2f} -> dashboard")
        elif self.chain_since and now - self.chain_seen > CHAIN_GAP:
            if self.chain_event:
                self._end(None, self.chain_event)
            self.chain_since = self.chain_event = None

    def _end(self, tid, ev):
        self._send("/api/ingest/events", {
            "event_id": ev["event_id"], "camera_id": self.camera_id, "track_id": tid,
            "violation": ev["violation"], "state": "end", "ts": now_iso()})
        print(f"[VIOLATION] ended {ev['violation']} | person {tid}")

    def live_frame(self, annotated):
        """Newest annotated frame (with boxes) for the dashboard's live video. Returns at once."""
        if self.video is not None:
            self.video.update(annotated)

    def stop(self):
        if self.video is not None:
            self.video.stop()
        for tid, ev in self.open_events.items():
            self._end(tid, ev)
        self.open_events.clear()
        if self.chain_event:
            self._end(None, self.chain_event)
            self.chain_event = None
        self.running = False
        self.thread.join(timeout=10)

r"""
Measure the delay between the backend (FastAPI) and the frontend (WebSocket /ws/alerts).

  python tools\latency_probe.py synthetic [N]   send N test violations (default 10) and time each one:
                                                POST /api/ingest/events round trip, and POST start -> WebSocket message
      add --with-stats                          send a /ingest/tracks "stats" message 0.2 s before each violation,
                                                as the camera pipeline often does
  python tools\latency_probe.py listen          only log every WebSocket message with a millisecond timestamp
                                                (use together with the real camera pipeline)

Logs in with the first account in api/seed_users.example.json (local test accounts only).
"""
import asyncio
import base64
import io
import json
import sys
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

import websockets
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
API = "http://127.0.0.1:8000"


def stamp():
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]


def login():
    user = json.loads((ROOT / "api" / "seed_users.example.json").read_text(encoding="utf-8"))[0]
    req = urllib.request.Request(API + "/api/auth/login",
                                 json.dumps({"email": user["email"], "password": user["password"]}).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)["token"]


def snapshot_b64():
    img = Image.new("RGB", (1280, 720), (90, 90, 90))  # same size as the camera frames sent by dashboard_link
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return base64.b64encode(buf.getvalue()).decode()


def post_json(path, body):
    req = urllib.request.Request(API + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def post_event(body):
    return post_json("/api/ingest/events", body)


async def open_ws(token):
    ws = await websockets.connect(API.replace("http", "ws") + "/ws/alerts")
    await ws.send(json.dumps({"token": token}))
    assert json.loads(await ws.recv())["type"] == "ready"
    return ws


async def listen():
    ws = await open_ws(login())
    print(f"{stamp()}  connected to /ws/alerts, waiting for messages (Ctrl+C to stop)")
    async for raw in ws:
        msg = json.loads(raw)
        print(f"{stamp()}  WS {msg.get('type'):<10} {msg.get('violation', '')} {msg.get('camera_id', '')}", flush=True)


async def synthetic(n, with_stats=False):
    ws = await open_ws(login())
    snap = snapshot_b64()
    results = []
    for i in range(n):
        event_id = str(uuid.uuid4())
        body = {"event_id": event_id, "camera_id": "cam1", "track_id": 900000 + i, "violation": "no_helmet",
                "state": "start", "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "confidence": 0.9, "bbox": [100, 100, 300, 600], "snapshot_jpeg_base64": snap}
        if with_stats:  # like the camera: a /ingest/tracks "stats" message just before the violation
            post_json("/api/ingest/tracks", {"camera_id": "cam1", "ts": body["ts"], "track_ids": [900000 + i]})
            await asyncio.sleep(0.2)
        t0 = time.perf_counter()
        post = asyncio.get_running_loop().run_in_executor(None, post_event, body)
        while True:
            msg = json.loads(await ws.recv())
            if msg.get("type") == "violation" and msg.get("event_id") == event_id:
                t_ws = time.perf_counter()
                break
        await post
        t_post = time.perf_counter()
        results.append(((t_ws - t0) * 1000, (t_post - t0) * 1000))
        print(f"#{i + 1:<3} POST->WebSocket {results[-1][0]:7.1f} ms | POST round trip {results[-1][1]:7.1f} ms")
        post_event({**{k: body[k] for k in ("event_id", "camera_id", "track_id", "violation")},
                    "state": "end", "ts": body["ts"]})
        await asyncio.sleep(0.5)
    await ws.close()
    ws_ms = sorted(r[0] for r in results)
    print(f"\nPOST->WebSocket: min {ws_ms[0]:.1f} ms | median {ws_ms[len(ws_ms) // 2]:.1f} ms | max {ws_ms[-1]:.1f} ms")
    print("Note: these test events are stored in the local database like real ones.")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "synthetic"
    if mode == "listen":
        asyncio.run(listen())
    else:
        asyncio.run(synthetic(int(sys.argv[2]) if len(sys.argv) > 2 else 10, "--with-stats" in sys.argv))

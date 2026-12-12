
import os
import json
import time
import threading
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import cv2
import numpy as np
from ultralytics import YOLO


# =========================================================
# TITAN AI - HIKVISION + YOLO11 + ANNOTATED RECORDING
# =========================================================

PROJECT_DIR = Path(__file__).resolve().parent
MODEL_PATH = PROJECT_DIR / "models" / "best.pt"

CAMERA_IP = "192.168.1.64"
USERNAME = "admin"
CHANNEL = "101"  # main stream 2560x1440
FRAME_SIZE = (1280, 720)  # resize main stream for speed

IMAGE_SIZE = 640

CONFIDENCE = 0.25
# Annotated video recording settings
RECORD_VIDEO = True
RECORD_FPS = 10

FRAME_INTERVAL = 5
SHOW_WINDOW = True

# Send violations to the SafeSight dashboard API (api/, started by run_api.bat).
# The dashboard address and folder are in dashboard_link.py.
SEND_TO_DASHBOARD = True

BASE_DIR = Path(r"E:\TITAN_Recordings")
VIDEO_DIR = BASE_DIR / "videos"
RAW_VIDEO_DIR = BASE_DIR / "videos_raw"
FRAMES_DIR = BASE_DIR / "frames"
DETECTIONS_DIR = BASE_DIR / "detections"

EXPECTED_CLASSES = [
    "person", "helmet", "no_helmet", "vest", "no_vest",
    "wheelbarrow", "mixer_truck", "vehicle_other",
    "chain_closed", "chain_open"
]


# =========================================================
# PASSWORD
# =========================================================

def get_password():
    password = os.getenv("TITAN_CAMERA_PASSWORD")

    if password:
        return password

    config_file = PROJECT_DIR / "camera.local.json"

    if config_file.exists():
        return json.loads(
            config_file.read_text(encoding="utf-8")
        )["password"]

    raise RuntimeError(
        "Camera password not found. Set TITAN_CAMERA_PASSWORD "
        "or create camera.local.json."
    )


# =========================================================
# CAMERA THREAD
# Continuously captures frames and keeps the newest one.
# =========================================================

class Camera:

    def __init__(self, url):
        self.url = url
        self.cap = None

        self.latest = None
        self.latest_id = 0

        self.cond = threading.Condition()

        self.running = True
        self.connected = False
        self.reconnects = 0

        self.fps = 20.0
        self.size = (0, 0)

    def open(self):

        if self.cap is not None:
            self.cap.release()

        os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = (
            "rtsp_transport;tcp"
        )

        self.cap = cv2.VideoCapture(
            self.url,
            cv2.CAP_FFMPEG
        )

        if not self.cap.isOpened():
            return False

        fps = self.cap.get(cv2.CAP_PROP_FPS)

        if fps and 0 < fps <= 60:
            self.fps = fps

        self.size = (
            int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        )

        return True

    def start(self):

        if not self.open():
            raise ConnectionError(
                "Cannot connect to camera. Check IP, username and password."
            )

        self.connected = True

        self.thread = threading.Thread(
            target=self.loop,
            daemon=True
        )

        self.thread.start()

    def loop(self):

        failures = 0

        while self.running:

            ok, frame = self.cap.read()

            if not ok or frame is None:

                failures += 1

                if failures < 25:
                    time.sleep(0.01)
                    continue

                self.connected = False

                print("[CAMERA] Connection lost. Reconnecting...")

                while self.running:

                    if self.open():
                        break

                    time.sleep(2)

                if not self.running:
                    break

                self.connected = True
                self.reconnects += 1
                failures = 0

                print("[CAMERA] Reconnected.")

                continue

            failures = 0

            frame = cv2.resize(
                frame,
                FRAME_SIZE,
                interpolation=cv2.INTER_AREA
            )

            timestamp = datetime.now()

            with self.cond:

                self.latest = frame.copy()
                self.latest_id += 1

                self.cond.notify_all()

    def read_newest(self, last_id, timeout=10):

        with self.cond:

            self.cond.wait_for(
                lambda: self.latest_id != last_id
                or not self.running,
                timeout=timeout
            )

            if self.latest is None or self.latest_id == last_id:
                return None, None, last_id

            frame = self.latest.copy()
            timestamp = datetime.now()

            return frame, timestamp, self.latest_id

    def stop(self):

        self.running = False

        with self.cond:
            self.cond.notify_all()

        if self.cap is not None:
            self.cap.release()

        if hasattr(self, "thread"):
            self.thread.join(timeout=5)


# =========================================================
# ANNOTATED VIDEO RECORDER
# Writes at a fixed FPS independently of YOLO.
# Repeats the latest annotated frame when YOLO is processing.
# =========================================================

class AnnotatedRecorder:

    def __init__(self, out_dir=VIDEO_DIR, label="Annotated"):

        self.out_dir = out_dir
        self.label = label

        self.running = True

        self.lock = threading.Lock()

        self.latest_frame = None

        self.writer = None
        self.current_hour = None

        self.video_frames = 0

        self.thread = threading.Thread(
            target=self.loop,
            daemon=True
        )

    def start(self):
        self.thread.start()

    def update(self, frame):

        with self.lock:
            self.latest_frame = frame.copy()

    def create_video(self, now, frame):

        if self.writer is not None:
            self.writer.release()

        hour = now.replace(
            minute=0,
            second=0,
            microsecond=0
        )

        next_hour = hour + timedelta(hours=1)

        path = self.out_dir / (
            f"TITAN_{hour:%Y%m%d}_{hour:%H}-{next_hour:%H}.mp4"
        )

        if path.exists():
            path = self.out_dir / (
                f"TITAN_{hour:%Y%m%d}_{hour:%H}-{next_hour:%H}"
                f"_{now:%M%S}.mp4"
            )

        height, width = frame.shape[:2]

        self.writer = cv2.VideoWriter(
            str(path),
            cv2.VideoWriter_fourcc(*"mp4v"),
            RECORD_FPS,
            (width, height)
        )

        if not self.writer.isOpened():
            raise RuntimeError(f"Cannot create video: {path}")

        self.current_hour = hour

        print(f"\n[RECORDER] {self.label} video: {path}")

    def loop(self):

        frame_period = 1.0 / RECORD_FPS
        next_write = time.monotonic()

        while self.running:

            now_mono = time.monotonic()

            if now_mono < next_write:
                time.sleep(min(0.01, next_write - now_mono))
                continue

            next_write += frame_period

            # Avoid accumulating timing drift
            if now_mono - next_write > 1:
                next_write = now_mono + frame_period

            with self.lock:

                frame = (
                    self.latest_frame.copy()
                    if self.latest_frame is not None
                    else None
                )

            if frame is None:
                continue

            now = datetime.now()

            hour = now.replace(
                minute=0,
                second=0,
                microsecond=0
            )

            try:

                if self.writer is None or self.current_hour != hour:
                    self.create_video(now, frame)

                self.writer.write(frame)

                self.video_frames += 1

            except Exception as e:
                print(f"[RECORDER] Error: {e}")

    def stop(self):

        self.running = False

        self.thread.join(timeout=5)

        if self.writer is not None:
            self.writer.release()
            self.writer = None


# =========================================================
# MAIN
# =========================================================

def main():

    for folder in (
        VIDEO_DIR,
        RAW_VIDEO_DIR,
        FRAMES_DIR,
        DETECTIONS_DIR
    ):
        folder.mkdir(parents=True, exist_ok=True)

    import torch

    if torch.cuda.is_available():

        device = 0

        print(
            f"\n[GPU] {torch.cuda.get_device_name(0)}"
        )

    else:

        device = "cpu"

        print("\n[WARNING] CUDA not available. Using CPU.")

    # Load YOLO
    print("\nLoading TITAN YOLO model...")

    if not MODEL_PATH.exists():
        raise FileNotFoundError(
            f"Model not found: {MODEL_PATH}"
        )

    model = YOLO(str(MODEL_PATH))

    names = [
        model.names[i]
        for i in range(len(model.names))
    ]

    if names != EXPECTED_CLASSES:
        raise ValueError(
            f"Model classes mismatch!\n"
            f"Expected: {EXPECTED_CLASSES}\n"
            f"Actual: {names}"
        )

    print("[YOLO] All 10 classes verified.")

    # Warm-up
    model.predict(
        source=np.zeros((360, 640, 3), dtype=np.uint8),
        imgsz=IMAGE_SIZE,
        device=device,
        verbose=False
    )

    # Dashboard link (warm up the tracker too: its first call is slow)
    dashboard = None

    if SEND_TO_DASHBOARD:

        from dashboard_link import DashboardLink

        model.track(
            source=np.zeros((360, 640, 3), dtype=np.uint8),
            imgsz=IMAGE_SIZE,
            device=device,
            persist=True,
            tracker="bytetrack.yaml",
            verbose=False
        )
        model.predictor.trackers[0].reset()

        dashboard = DashboardLink(model.names)

    # Camera connection
    password = get_password()

    url = (
        f"rtsp://{quote(USERNAME, safe='')}:"
        f"{quote(password, safe='')}"
        f"@{CAMERA_IP}:554/Streaming/Channels/{CHANNEL}"
    )

    print(f"\nConnecting to camera {CAMERA_IP}...")

    cam = Camera(url)
    cam.start()

    print(
        f"[CAMERA] Connected: {cam.size[0]}x{cam.size[1]}"
    )

    # Start annotated recorder
    recorder = AnnotatedRecorder()

    # Start raw (no annotation) recorder
    raw_recorder = AnnotatedRecorder(RAW_VIDEO_DIR, "Raw")

    if RECORD_VIDEO:
        recorder.start()
        raw_recorder.start()

    print("\n===================================")
    print("TITAN AI SYSTEM STARTED")
    print(f"Device: {'GPU' if device == 0 else 'CPU'}")
    print(f"YOLO Image Size: {IMAGE_SIZE}")
    print(f"Confidence: {CONFIDENCE}")
    print(f"Video FPS: {RECORD_FPS}")
    print("Live: Annotated")
    print("Video: Annotated + Raw")
    print("Saved frames: Annotated")
    print("Press Q to stop.")
    print("===================================\n")

    processed = 0
    saved_frames = 0
    saved_detections = 0
    total_detections = 0

    last_id = 0

    ai_fps = 0.0
    t_last = time.monotonic()

    next_frame_save = time.monotonic() + FRAME_INTERVAL
    next_detection_save = time.monotonic() + FRAME_INTERVAL
    next_status = time.monotonic() + 10

    # Resizable live window
    if SHOW_WINDOW:
        cv2.namedWindow("TITAN AI - Live Detection", cv2.WINDOW_NORMAL)
        cv2.resizeWindow("TITAN AI - Live Detection", 1280, 720)

    try:

        while True:

            frame, ts, last_id = cam.read_newest(last_id)

            if frame is None:
                print("[CAMERA] Waiting for a new frame...")
                continue

            # Send raw frame to raw recorder
            if RECORD_VIDEO:
                raw_recorder.update(frame)

            # YOLO inference (track = same detections + person IDs,
            # needed so the dashboard counts each person once)
            if SEND_TO_DASHBOARD:
                result = model.track(
                    source=frame,
                    imgsz=IMAGE_SIZE,
                    conf=CONFIDENCE,
                    device=device,
                    persist=True,
                    tracker="bytetrack.yaml",
                    verbose=False
                )[0]
                dashboard.update(result, frame)
            else:
                result = model.predict(
                    source=frame,
                    imgsz=IMAGE_SIZE,
                    conf=CONFIDENCE,
                    device=device,
                    verbose=False
                )[0]

            n = (
                len(result.boxes)
                if result.boxes is not None
                else 0
            )

            processed += 1
            total_detections += n

            now_m = time.monotonic()

            if processed > 1:

                elapsed = max(0.001, now_m - t_last)

                instant_fps = 1.0 / elapsed

                ai_fps = (
                    0.9 * ai_fps
                    + 0.1 * instant_fps
                )

            t_last = now_m

            # Bounding boxes + class names + confidence
            annotated = result.plot(
                labels=True,
                conf=True,
                line_width=2
            )

            # Add timestamp and system information
            status = (
                f"{ts:%Y-%m-%d %H:%M:%S} | "
                f"AI: {ai_fps:.1f} FPS | "
                f"Objects: {n}"
            )

            if SEND_TO_DASHBOARD:
                status += (
                    f" | People: {dashboard.people}"
                    f" | Alerts: {len(dashboard.open_events)}"
                )

            cv2.putText(
                annotated,
                status,
                (8, annotated.shape[0] - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.9,
                (0, 255, 255),
                2
            )

            if not cam.connected:

                cv2.putText(
                    annotated,
                    "CAMERA RECONNECTING",
                    (8, annotated.shape[0] - 50),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.9,
                    (0, 0, 255),
                    2
                )

            # Send annotated frame to recorder
            if RECORD_VIDEO:
                recorder.update(annotated)

            # Live annotated video on the dashboard
            if dashboard is not None:
                dashboard.live_frame(annotated)

            # Save annotated frames every 5 seconds
            if now_m >= next_frame_save:

                filename = (
                    f"TITAN_{ts:%Y%m%d_%H%M%S}.jpg"
                )

                path = FRAMES_DIR / filename

                if cv2.imwrite(str(path), annotated):
                    saved_frames += 1
                    print(f"[FRAME] Saved: {filename}")

                next_frame_save = now_m + FRAME_INTERVAL

            # Save annotated detection images
            if n > 0 and now_m >= next_detection_save:

                counts = {}

                for cls_id in result.boxes.cls.int().tolist():

                    class_name = model.names[cls_id]

                    counts[class_name] = (
                        counts.get(class_name, 0) + 1
                    )

                filename = (
                    f"DETECTION_{ts:%Y%m%d_%H%M%S}.jpg"
                )

                path = DETECTIONS_DIR / filename

                if cv2.imwrite(str(path), annotated):

                    saved_detections += 1

                    print(
                        f"[DETECTION] {filename} | "
                        + ", ".join(
                            f"{k}: {v}"
                            for k, v in counts.items()
                        )
                    )

                next_detection_save = now_m + FRAME_INTERVAL

            # Status
            if now_m >= next_status:

                print(
                    f"[STATUS] AI FPS: {ai_fps:.1f} | "
                    f"Processed: {processed} | "
                    f"Video frames: {recorder.video_frames} | "
                    f"Saved frames: {saved_frames}"
                )

                next_status = now_m + 10

            # Live window
            if SHOW_WINDOW:

                cv2.imshow(
                    "TITAN AI - Live Detection",
                    annotated
                )

                if cv2.waitKey(1) & 0xFF == ord("q"):

                    print("\nStopping TITAN AI...")
                    break

    except KeyboardInterrupt:

        print("\nSystem interrupted by user.")

    finally:

        print("\nStopping camera and recorder...")

        cam.stop()

        if dashboard is not None:
            dashboard.stop()

        if RECORD_VIDEO:
            recorder.stop()
            raw_recorder.stop()

        cv2.destroyAllWindows()

        print("\n========== TITAN SUMMARY ==========")
        print(f"AI processed frames: {processed}")
        print(f"Detection instances: {total_detections}")
        print(f"Annotated videos: {recorder.video_frames} frames")
        print(f"Raw videos: {raw_recorder.video_frames} frames")
        print(f"Annotated frames: {saved_frames}")
        print(f"Detection images: {saved_detections}")
        print(f"Camera reconnects: {cam.reconnects}")
        print(f"Video folder: {VIDEO_DIR}")
        print(f"Raw video folder: {RAW_VIDEO_DIR}")
        print(f"Frames folder: {FRAMES_DIR}")
        print(f"Detections folder: {DETECTIONS_DIR}")
        print("===================================")


if __name__ == "__main__":
    main()

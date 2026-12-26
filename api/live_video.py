"""Live annotated video: the camera pipeline posts JPEG frames, dashboards watch them over a WebSocket.

Only the newest frame per camera is kept (in memory, never on disk). Every viewer gets the newest frame
when it is ready for one, so a slow viewer skips frames instead of falling behind.
"""
from __future__ import annotations

import asyncio
import time


class LiveVideo:

    def __init__(self):
        self.frames: dict[str, tuple[int, bytes, float]] = {}  # camera -> (sequence, jpeg, time received)
        self.cond = asyncio.Condition()

    async def put(self, camera: str, jpeg: bytes) -> None:
        async with self.cond:
            seq = self.frames.get(camera, (0, b"", 0.0))[0] + 1
            self.frames[camera] = (seq, jpeg, time.time())
            self.cond.notify_all()

    async def next_frame(self, camera: str, last_seq: int, timeout: float) -> tuple[int, bytes] | None:
        """Wait until the camera has a frame newer than last_seq; None after timeout."""
        async with self.cond:
            try:
                await asyncio.wait_for(
                    self.cond.wait_for(lambda: self.frames.get(camera, (0,))[0] != last_seq), timeout)
            except asyncio.TimeoutError:
                return None
            seq, jpeg, _ = self.frames[camera]
            return seq, jpeg

    def live_cameras(self, max_age: float = 5.0) -> list[str]:
        now = time.time()
        return sorted(c for c, (_, _, t) in self.frames.items() if now - t <= max_age)

    def latest(self, camera: str, max_age: float = 5.0) -> bytes | None:
        frame = self.frames.get(camera)
        return frame[1] if frame and time.time() - frame[2] <= max_age else None

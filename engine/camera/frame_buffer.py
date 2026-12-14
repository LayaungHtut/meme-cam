"""Thread-safe bounded 1-slot frame buffer (always keeps freshest frame)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Optional

import numpy as np


@dataclass(frozen=True)
class FramePacket:
    frame_rgb: np.ndarray
    frame_id: int
    timestamp: float
    width: int
    height: int


class LatestFrameBuffer:
    """Single-slot lock-protected frame buffer. Never builds an unbounded queue."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._latest: Optional[FramePacket] = None
        self._frame_counter = 0
        self._fps_timestamps: list[float] = []

    def put(self, frame_rgb: np.ndarray) -> FramePacket:
        now = time.monotonic()
        h, w = frame_rgb.shape[:2]
        with self._lock:
            self._frame_counter += 1
            packet = FramePacket(
                frame_rgb=frame_rgb,
                frame_id=self._frame_counter,
                timestamp=now,
                width=w,
                height=h,
            )
            self._latest = packet
            self._fps_timestamps.append(now)
            cutoff = now - 2.0
            while self._fps_timestamps and self._fps_timestamps[0] < cutoff:
                self._fps_timestamps.pop(0)
            return packet

    def get_latest(self) -> Optional[FramePacket]:
        with self._lock:
            return self._latest

    def clear(self) -> None:
        with self._lock:
            self._latest = None
            self._fps_timestamps.clear()

    def get_fps(self) -> float:
        now = time.monotonic()
        with self._lock:
            cutoff = now - 2.0
            while self._fps_timestamps and self._fps_timestamps[0] < cutoff:
                self._fps_timestamps.pop(0)
            if len(self._fps_timestamps) < 2:
                return 0.0
            span = self._fps_timestamps[-1] - self._fps_timestamps[0]
            if span <= 0:
                return 0.0
            return round((len(self._fps_timestamps) - 1) / span, 1)

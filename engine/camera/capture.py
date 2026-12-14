"""Physical webcam enumeration and continuous OpenCV capture thread."""

from __future__ import annotations

import logging
import platform
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import cv2
import numpy as np

from engine.camera.frame_buffer import LatestFrameBuffer

logger = logging.getLogger(__name__)


@dataclass
class CameraDeviceInfo:
    index: int
    name: str
    width: int
    height: int
    available: bool = True

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "name": self.name,
            "width": self.width,
            "height": self.height,
            "available": self.available,
        }


def _preferred_capture_backend() -> int:
    if platform.system() == "Windows":
        return cv2.CAP_DSHOW
    return cv2.CAP_ANY


def enumerate_cameras(max_index: int = 6) -> list[CameraDeviceInfo]:
    """Probe physical camera indices safely without holding devices open."""
    devices: list[CameraDeviceInfo] = []
    backend = _preferred_capture_backend()
    for idx in range(max_index):
        cap = cv2.VideoCapture(idx, backend)
        if cap is not None and cap.isOpened():
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            devices.append(
                CameraDeviceInfo(
                    index=idx,
                    name=f"Camera {idx}",
                    width=width,
                    height=height,
                    available=True,
                )
            )
            cap.release()
        else:
            if cap is not None:
                cap.release()
    return devices


class CameraCapture:
    """Dedicated background capture loop feeding a LatestFrameBuffer.

    Never closes the camera during meme playback; handles transient read failures
    by attempting automatic reconnection before reporting an error.
    """

    def __init__(
        self,
        frame_buffer: LatestFrameBuffer,
        on_status_change: Optional[Callable[[str, Optional[str]], None]] = None,
    ) -> None:
        self._buffer = frame_buffer
        self._on_status_change = on_status_change
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._cap: Optional[cv2.VideoCapture] = None

        self.camera_index: int = 0
        self.target_width: int = 1280
        self.target_height: int = 720
        self.target_fps: int = 30
        self.status: str = "DISCONNECTED"  # DISCONNECTED | CONNECTING | CONNECTED | RECOVERING | ERROR
        self.last_error: Optional[str] = None
        self.actual_width: int = 0
        self.actual_height: int = 0

    def _set_status(self, status: str, error: Optional[str] = None) -> None:
        changed = (status != self.status) or (error != self.last_error)
        self.status = status
        self.last_error = error
        if changed and self._on_status_change:
            try:
                self._on_status_change(status, error)
            except Exception:
                logger.exception("Error in camera status callback")

    def start(
        self,
        camera_index: int = 0,
        width: int = 1280,
        height: int = 720,
        fps: int = 30,
    ) -> None:
        self.stop()
        self.camera_index = camera_index
        self.target_width = width
        self.target_height = height
        self.target_fps = fps
        self._stop_event.clear()
        self._set_status("CONNECTING", None)
        self._thread = threading.Thread(
            target=self._run_loop,
            name="memecam-capture",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._thread = None
        self._release_capture()
        self._buffer.clear()
        self._set_status("DISCONNECTED", None)

    def _open_capture(self) -> bool:
        self._release_capture()
        backend = _preferred_capture_backend()
        cap = cv2.VideoCapture(self.camera_index, backend)
        if not cap or not cap.isOpened():
            if cap:
                cap.release()
            return False
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.target_width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.target_height)
        cap.set(cv2.CAP_PROP_FPS, self.target_fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.actual_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or self.target_width)
        self.actual_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or self.target_height)
        with self._lock:
            self._cap = cap
        return True

    def _release_capture(self) -> None:
        with self._lock:
            if self._cap is not None:
                try:
                    self._cap.release()
                except Exception:
                    logger.exception("Error releasing OpenCV VideoCapture")
                self._cap = None

    def _run_loop(self) -> None:
        consecutive_failures = 0
        max_consecutive_failures = 15
        reconnect_attempts = 0
        max_reconnect_attempts = 5

        if not self._open_capture():
            self._set_status(
                "ERROR",
                f"Unable to open physical camera index {self.camera_index}. "
                "Verify a webcam is connected and not exclusively locked by another app.",
            )
            return

        self._set_status("CONNECTED", None)

        while not self._stop_event.is_set():
            with self._lock:
                cap = self._cap
            if cap is None:
                break

            ok, frame_bgr = cap.read()
            if not ok or frame_bgr is None or frame_bgr.size == 0:
                consecutive_failures += 1
                if consecutive_failures >= max_consecutive_failures:
                    reconnect_attempts += 1
                    if reconnect_attempts > max_reconnect_attempts:
                        self._set_status(
                            "ERROR",
                            f"Physical camera {self.camera_index} stopped returning frames after "
                            f"{max_reconnect_attempts} recovery attempts.",
                        )
                        break
                    self._set_status(
                        "RECOVERING",
                        f"Reconnecting physical camera {self.camera_index} "
                        f"(attempt {reconnect_attempts}/{max_reconnect_attempts})...",
                    )
                    time.sleep(0.5)
                    if self._open_capture():
                        consecutive_failures = 0
                        self._set_status("CONNECTED", None)
                else:
                    time.sleep(0.01)
                continue

            consecutive_failures = 0
            reconnect_attempts = 0
            if self.status != "CONNECTED":
                self._set_status("CONNECTED", None)

            frame_rgb: np.ndarray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
            self._buffer.put(frame_rgb)

        self._release_capture()

    def get_status_dict(self) -> dict:
        return {
            "status": self.status,
            "camera_index": self.camera_index,
            "width": self.actual_width or self.target_width,
            "height": self.actual_height or self.target_height,
            "fps": self._buffer.get_fps(),
            "error": self.last_error,
        }

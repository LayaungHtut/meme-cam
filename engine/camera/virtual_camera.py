"""Virtual camera backend abstraction and Windows pyvirtualcam / diagnostic implementations."""

from __future__ import annotations

import logging
import platform
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class VirtualCameraStatus:
    connected: bool
    backend_name: str
    device_name: str
    width: int
    height: int
    fps: int
    is_real_device: bool
    frames_sent: int
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "connected": self.connected,
            "backend_name": self.backend_name,
            "device_name": self.device_name,
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "is_real_device": self.is_real_device,
            "frames_sent": self.frames_sent,
            "error": self.error,
        }


class VirtualCameraBackend(ABC):
    """Replaceable interface for virtual camera output drivers."""

    @abstractmethod
    def discover_devices(self) -> list[dict]:
        """Discover installed/available virtual camera backends on this system."""

    @abstractmethod
    def connect(self, width: int, height: int, fps: int, preferred_backend: str = "auto") -> bool:
        """Open the virtual camera output stream."""

    @abstractmethod
    def send_frame(self, frame_rgb: np.ndarray) -> bool:
        """Send a normalized RGB frame (HxWx3 uint8) to the virtual camera."""

    @abstractmethod
    def get_status(self) -> VirtualCameraStatus:
        """Return truthful current connection status."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close the virtual camera output stream cleanly."""

    @abstractmethod
    def get_diagnostics(self) -> dict:
        """Return detailed driver/backend diagnostic info."""


class PyVirtualCamBackend(VirtualCameraBackend):
    """Windows virtual camera output via pyvirtualcam (OBS Virtual Camera / Unity Capture)."""

    SUPPORTED_BACKENDS = ("obs", "unitycapture")

    def __init__(self) -> None:
        self._cam = None
        self._backend_name = "none"
        self._device_name = ""
        self._width = 1280
        self._height = 720
        self._fps = 30
        self._frames_sent = 0
        self._last_error: Optional[str] = None

    def _import_pyvirtualcam(self):
        try:
            import pyvirtualcam  # type: ignore

            return pyvirtualcam
        except ImportError as exc:
            self._last_error = f"pyvirtualcam is not installed: {exc}"
            return None

    def discover_devices(self) -> list[dict]:
        pyvirtualcam = self._import_pyvirtualcam()
        results: list[dict] = []
        if pyvirtualcam is None:
            return results

        for backend in self.SUPPORTED_BACKENDS:
            available = False
            device_name = ""
            detail = ""
            try:
                with pyvirtualcam.Camera(
                    width=640,
                    height=360,
                    fps=30,
                    fmt=pyvirtualcam.PixelFormat.RGB,
                    backend=backend,
                ) as probe:
                    available = True
                    device_name = probe.device
                    detail = f"Available via pyvirtualcam ({backend})"
            except Exception as exc:
                detail = str(exc)
            results.append(
                {
                    "backend": backend,
                    "device_name": device_name or (
                        "OBS Virtual Camera" if backend == "obs" else "Unity Video Capture"
                    ),
                    "available": available,
                    "detail": detail,
                }
            )
        return results

    def connect(self, width: int, height: int, fps: int, preferred_backend: str = "auto") -> bool:
        self.disconnect()
        self._width = width
        self._height = height
        self._fps = fps
        self._frames_sent = 0
        self._last_error = None

        pyvirtualcam = self._import_pyvirtualcam()
        if pyvirtualcam is None:
            return False

        candidates = (
            list(self.SUPPORTED_BACKENDS)
            if preferred_backend == "auto"
            else [preferred_backend]
        )
        errors: list[str] = []

        for backend in candidates:
            try:
                cam = pyvirtualcam.Camera(
                    width=width,
                    height=height,
                    fps=fps,
                    fmt=pyvirtualcam.PixelFormat.RGB,
                    backend=backend,
                )
                self._cam = cam
                self._backend_name = backend
                self._device_name = cam.device
                self._last_error = None
                logger.info(
                    "Connected to virtual camera '%s' via backend '%s' (%dx%d @ %d FPS)",
                    self._device_name,
                    self._backend_name,
                    width,
                    height,
                    fps,
                )
                return True
            except Exception as exc:
                errors.append(f"{backend}: {exc}")

        self._last_error = (
            "No Windows virtual camera driver available. Install OBS Studio (30+) with Virtual Camera "
            "or register Unity Capture DirectShow Filter. Details: " + "; ".join(errors)
        )
        logger.warning(self._last_error)
        return False

    def send_frame(self, frame_rgb: np.ndarray) -> bool:
        if self._cam is None:
            return False
        try:
            self._cam.send(frame_rgb)
            self._frames_sent += 1
            return True
        except Exception as exc:
            self._last_error = f"Virtual camera send_frame failed: {exc}"
            logger.exception("Virtual camera send_frame failed")
            return False

    def get_status(self) -> VirtualCameraStatus:
        return VirtualCameraStatus(
            connected=self._cam is not None,
            backend_name=self._backend_name,
            device_name=self._device_name,
            width=self._width,
            height=self._height,
            fps=self._fps,
            is_real_device=True,
            frames_sent=self._frames_sent,
            error=self._last_error,
        )

    def disconnect(self) -> None:
        if self._cam is not None:
            try:
                self._cam.close()
            except Exception:
                logger.exception("Error closing pyvirtualcam")
            self._cam = None
        self._backend_name = "none"
        self._device_name = ""

    def get_diagnostics(self) -> dict:
        pyvirtualcam = self._import_pyvirtualcam()
        return {
            "platform": platform.platform(),
            "pyvirtualcam_installed": pyvirtualcam is not None,
            "pyvirtualcam_version": getattr(pyvirtualcam, "__version__", None) if pyvirtualcam else None,
            "active_backend": self._backend_name,
            "device_name": self._device_name,
            "connected": self._cam is not None,
            "frames_sent": self._frames_sent,
            "last_error": self._last_error,
            "install_instructions": (
                "Install OBS Studio (https://obsproject.com) or register Unity Capture "
                "(https://github.com/schellingb/UnityCapture) as Administrator."
            ),
        }


class DiagnosticSinkBackend(VirtualCameraBackend):
    """Non-device diagnostic sink for headless testing and pipeline verification.

    Explicitly marks is_real_device=False so the UI never misrepresents it as a
    Windows virtual webcam visible to conferencing apps.
    """

    def __init__(self) -> None:
        self._connected = False
        self._width = 1280
        self._height = 720
        self._fps = 30
        self._frames_sent = 0
        self._last_frame: Optional[np.ndarray] = None
        self._last_frame_time: float = 0.0

    def discover_devices(self) -> list[dict]:
        return [
            {
                "backend": "diagnostic",
                "device_name": "Diagnostic Sink (Internal Test Only — Not a Windows Virtual Camera)",
                "available": True,
                "detail": "Captures output frames in-memory for pipeline testing.",
            }
        ]

    def connect(self, width: int, height: int, fps: int, preferred_backend: str = "diagnostic") -> bool:
        self._width = width
        self._height = height
        self._fps = fps
        self._frames_sent = 0
        self._connected = True
        return True

    def send_frame(self, frame_rgb: np.ndarray) -> bool:
        if not self._connected:
            return False
        self._last_frame = frame_rgb
        self._last_frame_time = time.monotonic()
        self._frames_sent += 1
        return True

    def get_last_frame(self) -> Optional[np.ndarray]:
        return self._last_frame

    def get_status(self) -> VirtualCameraStatus:
        return VirtualCameraStatus(
            connected=self._connected,
            backend_name="diagnostic",
            device_name="Diagnostic Sink (Internal Test Only)",
            width=self._width,
            height=self._height,
            fps=self._fps,
            is_real_device=False,
            frames_sent=self._frames_sent,
            error=None,
        )

    def disconnect(self) -> None:
        self._connected = False
        self._last_frame = None

    def get_diagnostics(self) -> dict:
        return {
            "active_backend": "diagnostic",
            "is_real_device": False,
            "connected": self._connected,
            "frames_sent": self._frames_sent,
            "note": "Diagnostic sink is for internal pipeline verification only.",
        }

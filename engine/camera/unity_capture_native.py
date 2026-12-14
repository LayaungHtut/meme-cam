"""Pure-Python Win32 ctypes shared-memory writer for Unity Capture DirectShow Filter.

Implements the MIT-licensed UnityCapture SharedImageMemory protocol using only
signed Windows system DLLs (kernel32.dll) via Python's built-in ctypes module.
Zero unsigned native .pyd extensions and zero GPLv2 dependencies.
"""

from __future__ import annotations

import ctypes
import logging
import platform
import struct
import winreg
from typing import Optional

import numpy as np

from engine.camera.virtual_camera import VirtualCameraBackend, VirtualCameraStatus

logger = logging.getLogger(__name__)

# Win32 constants
SYNCHRONIZE = 0x00100000
EVENT_MODIFY_STATE = 0x0002
FILE_MAP_WRITE = 0x0002
WAIT_OBJECT_0 = 0x00000000
INFINITE = 0xFFFFFFFF

# UnityCapture SharedImageMemory protocol constants (from schellingb/UnityCapture shared.inl)
FORMAT_UINT8 = 0
RESIZEMODE_LINEAR = 1
MIRRORMODE_DISABLED = 0
HEADER_STRUCT = struct.Struct("<Iiiiiiii")  # maxSize, width, height, stride, format, resizemode, mirrormode, timeout
HEADER_SIZE = HEADER_STRUCT.size  # 32 bytes

DIRECTSHOW_VIDEO_INPUT_CLSID = r"SOFTWARE\Classes\CLSID\{860BB310-5D01-11d0-BD3B-00A0C911CE86}\Instance"


def _unity_object_names(cap_num: int) -> tuple[bytes, bytes, bytes, bytes]:
    suffix = b"" if cap_num == 0 else chr(ord("0") + cap_num).encode("ascii")
    return (
        b"UnityCapture_Mutx" + suffix,
        b"UnityCapture_Want" + suffix,
        b"UnityCapture_Sent" + suffix,
        b"UnityCapture_Data" + suffix,
    )


def discover_unity_capture_registry() -> list[dict]:
    """Inspect Windows DirectShow Video Input registry for registered Unity Capture devices."""
    if platform.system() != "Windows":
        return []

    found: list[dict] = []
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, DIRECTSHOW_VIDEO_INPUT_CLSID) as key:
                idx = 0
                while True:
                    try:
                        sub_name = winreg.EnumKey(key, idx)
                        idx += 1
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(key, sub_name) as sub:
                            friendly, _ = winreg.QueryValueEx(sub, "FriendlyName")
                            if "unity" in str(friendly).lower() and "capture" in str(friendly).lower():
                                found.append(
                                    {
                                        "backend": "unitycapture_native",
                                        "device_name": str(friendly),
                                        "clsid": sub_name,
                                        "available": True,
                                        "detail": "Registered Unity Capture DirectShow filter (pure-Python ctypes writer)",
                                    }
                                )
                    except OSError:
                        continue
        except OSError:
            continue
    return found


class UnityCaptureSharedMemBackend(VirtualCameraBackend):
    """Pure-Python ctypes writer for Unity Capture DirectShow Filter (Windows x64)."""

    def __init__(self, cap_num: int = 0) -> None:
        self._cap_num = max(0, int(cap_num))
        self._connected = False
        self._width = 1280
        self._height = 720
        self._fps = 30
        self._frames_sent = 0
        self._last_error: Optional[str] = None
        self._receiver_attached = False

        self._h_mutex = None
        self._h_want_event = None
        self._h_sent_event = None
        self._h_shared_file = None
        self._p_shared_buf = None
        self._kernel32 = None

        if platform.system() == "Windows":
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.OpenMutexA.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_char_p]
            k32.OpenMutexA.restype = ctypes.c_void_p
            k32.CreateEventA.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_char_p]
            k32.CreateEventA.restype = ctypes.c_void_p
            k32.OpenEventA.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_char_p]
            k32.OpenEventA.restype = ctypes.c_void_p
            k32.OpenFileMappingA.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_char_p]
            k32.OpenFileMappingA.restype = ctypes.c_void_p
            k32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
            k32.MapViewOfFile.restype = ctypes.c_void_p
            k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
            k32.UnmapViewOfFile.restype = ctypes.c_int
            k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            k32.WaitForSingleObject.restype = ctypes.c_uint32
            k32.ReleaseMutex.argtypes = [ctypes.c_void_p]
            k32.ReleaseMutex.restype = ctypes.c_int
            k32.SetEvent.argtypes = [ctypes.c_void_p]
            k32.SetEvent.restype = ctypes.c_int
            k32.CloseHandle.argtypes = [ctypes.c_void_p]
            k32.CloseHandle.restype = ctypes.c_int
            self._kernel32 = k32

    def _try_attach_shared_memory(self) -> bool:
        if self._p_shared_buf:
            return True
        if self._kernel32 is None:
            return False

        k32 = self._kernel32
        name_mutx, name_want, name_sent, name_data = _unity_object_names(self._cap_num)

        if not self._h_mutex:
            self._h_mutex = k32.OpenMutexA(SYNCHRONIZE, 0, name_mutx)
            if not self._h_mutex:
                return False

        k32.WaitForSingleObject(self._h_mutex, INFINITE)
        try:
            if not self._h_want_event:
                self._h_want_event = k32.CreateEventA(None, 0, 0, name_want)
                if not self._h_want_event:
                    return False

            if not self._h_sent_event:
                self._h_sent_event = k32.OpenEventA(EVENT_MODIFY_STATE, 0, name_sent)
                if not self._h_sent_event:
                    return False

            if not self._h_shared_file:
                self._h_shared_file = k32.OpenFileMappingA(FILE_MAP_WRITE, 0, name_data)
                if not self._h_shared_file:
                    return False

            self._p_shared_buf = k32.MapViewOfFile(self._h_shared_file, FILE_MAP_WRITE, 0, 0, 0)
            if not self._p_shared_buf:
                return False

            self._receiver_attached = True
            return True
        finally:
            k32.ReleaseMutex(self._h_mutex)

    def _release_handles(self) -> None:
        k32 = self._kernel32
        if k32 is not None:
            if self._p_shared_buf:
                k32.UnmapViewOfFile(self._p_shared_buf)
            for handle in (self._h_shared_file, self._h_sent_event, self._h_want_event, self._h_mutex):
                if handle:
                    k32.CloseHandle(handle)
        self._p_shared_buf = None
        self._h_shared_file = None
        self._h_sent_event = None
        self._h_want_event = None
        self._h_mutex = None
        self._receiver_attached = False

    def discover_devices(self) -> list[dict]:
        devices = discover_unity_capture_registry()
        if devices:
            return devices
        return [
            {
                "backend": "unitycapture_native",
                "device_name": "Unity Video Capture (Pure-Python ctypes)",
                "available": self._try_attach_shared_memory(),
                "detail": (
                    "Unity Capture DirectShow filter not found in registry. "
                    "Install UnityCapture (https://github.com/schellingb/UnityCapture) "
                    "by running Install/Install.bat as Administrator."
                ),
            }
        ]

    def connect(
        self,
        width: int,
        height: int,
        fps: int,
        preferred_backend: str = "unitycapture_native",
    ) -> bool:
        self.disconnect()
        if platform.system() != "Windows":
            self._last_error = "UnityCaptureSharedMemBackend is only supported on Windows."
            return False

        self._width = width
        self._height = height
        self._fps = fps
        self._frames_sent = 0
        self._last_error = None

        registered = discover_unity_capture_registry()
        attached = self._try_attach_shared_memory()
        if not registered and not attached:
            self._last_error = (
                "Unity Capture DirectShow filter is not registered on this system. "
                "Download https://github.com/schellingb/UnityCapture and run Install\\Install.bat as Administrator."
            )
            return False

        self._connected = True
        logger.info(
            "UnityCaptureSharedMemBackend ready (cap_num=%d, receiver_attached=%s, %dx%d @ %d FPS)",
            self._cap_num,
            attached,
            width,
            height,
            fps,
        )
        return True

    def send_frame(self, frame_rgb: np.ndarray) -> bool:
        if not self._connected or self._kernel32 is None:
            return False

        # UnityCapture DirectShow filter creates the shared memory when a conferencing app opens the camera.
        if not self._try_attach_shared_memory():
            return True

        h, w = frame_rgb.shape[:2]
        # Convert RGB -> bottom-up RGBA uint8 expected by UnityCaptureFilter
        rgba = np.empty((h, w, 4), dtype=np.uint8)
        rgba[:, :, :3] = frame_rgb[::-1]
        rgba[:, :, 3] = 255
        raw_bytes = rgba.tobytes()
        data_size = len(raw_bytes)

        k32 = self._kernel32
        max_size = ctypes.c_uint32.from_address(self._p_shared_buf).value
        if max_size < data_size:
            self._last_error = f"Frame size ({data_size} bytes) exceeds UnityCapture maxSize ({max_size})."
            return False

        k32.WaitForSingleObject(self._h_mutex, INFINITE)
        try:
            header_bytes = HEADER_STRUCT.pack(
                max_size,
                w,
                h,
                w,  # stride in pixels
                FORMAT_UINT8,
                RESIZEMODE_LINEAR,
                MIRRORMODE_DISABLED,
                1000,  # timeout ms
            )
            ctypes.memmove(self._p_shared_buf, header_bytes, HEADER_SIZE)
            ctypes.memmove(self._p_shared_buf + HEADER_SIZE, raw_bytes, data_size)
        finally:
            k32.ReleaseMutex(self._h_mutex)

        k32.SetEvent(self._h_sent_event)
        self._frames_sent += 1
        return True

    def get_status(self) -> VirtualCameraStatus:
        return VirtualCameraStatus(
            connected=self._connected,
            backend_name="unitycapture_native",
            device_name="Unity Video Capture (Native ctypes)",
            width=self._width,
            height=self._height,
            fps=self._fps,
            is_real_device=True,
            frames_sent=self._frames_sent,
            error=self._last_error,
        )

    def disconnect(self) -> None:
        self._connected = False
        self._release_handles()

    def get_diagnostics(self) -> dict:
        return {
            "active_backend": "unitycapture_native",
            "pure_python_ctypes": True,
            "smart_app_control_compatible": True,
            "license": "MIT (no GPLv2 dependency)",
            "cap_num": self._cap_num,
            "connected": self._connected,
            "receiver_attached": self._receiver_attached,
            "frames_sent": self._frames_sent,
            "registered_devices": discover_unity_capture_registry(),
            "last_error": self._last_error,
        }

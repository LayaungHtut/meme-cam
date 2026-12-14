"""Real Windows Win32 shared-memory loopback test for UnityCaptureSharedMemBackend."""

from __future__ import annotations

import ctypes
import platform
import struct

import numpy as np
import pytest

from engine.camera.unity_capture_native import (
    FORMAT_UINT8,
    HEADER_SIZE,
    HEADER_STRUCT,
    UnityCaptureSharedMemBackend,
    _unity_object_names,
)

PAGE_READWRITE = 0x04
FILE_MAP_ALL_ACCESS = 0x000F001F
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
WAIT_OBJECT_0 = 0x00000000


@pytest.mark.skipif(platform.system() != "Windows", reason="Windows-only Win32 shared-memory test")
def test_unity_capture_shared_memory_roundtrip() -> None:
    """Create real Win32 receiver objects (cap_num=9) and verify header + RGBA frame delivery."""
    cap_num = 9
    name_mutx, _name_want, name_sent, name_data = _unity_object_names(cap_num)
    w, h = 160, 90
    max_size = w * h * 4 * 2
    total_bytes = HEADER_SIZE + max_size

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexA.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]
    k32.CreateMutexA.restype = ctypes.c_void_p
    k32.CreateEventA.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_char_p]
    k32.CreateEventA.restype = ctypes.c_void_p
    k32.CreateFileMappingA.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_char_p,
    ]
    k32.CreateFileMappingA.restype = ctypes.c_void_p
    k32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
    k32.MapViewOfFile.restype = ctypes.c_void_p
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k32.WaitForSingleObject.restype = ctypes.c_uint32
    k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]

    h_mutex = k32.CreateMutexA(None, 0, name_mutx)
    h_sent = k32.CreateEventA(None, 0, 0, name_sent)
    h_map = k32.CreateFileMappingA(INVALID_HANDLE_VALUE, None, PAGE_READWRITE, 0, total_bytes, name_data)
    assert h_mutex and h_sent and h_map

    p_view = k32.MapViewOfFile(h_map, FILE_MAP_ALL_ACCESS, 0, 0, 0)
    assert p_view

    # Initialize maxSize in SharedMemHeader just like UnityCaptureFilter does
    ctypes.memmove(p_view, struct.pack("<I", max_size), 4)

    backend = UnityCaptureSharedMemBackend(cap_num=cap_num)
    try:
        assert backend.connect(width=w, height=h, fps=30) is True
        status = backend.get_status()
        assert status.connected is True
        assert status.is_real_device is True

        # Create a test frame with distinct top-row and bottom-row RGB colors
        frame = np.zeros((h, w, 3), dtype=np.uint8)
        frame[0, :, :] = (255, 10, 20)      # top row
        frame[-1, :, :] = (30, 240, 180)    # bottom row

        assert backend.send_frame(frame) is True
        assert backend.get_status().frames_sent == 1

        # SentFrameEvent must be signaled
        assert k32.WaitForSingleObject(h_sent, 500) == WAIT_OBJECT_0

        # Read back header and verify fields
        raw_header = ctypes.string_at(p_view, HEADER_SIZE)
        r_max, r_w, r_h, r_stride, r_fmt, r_resize, r_mirror, r_timeout = HEADER_STRUCT.unpack(raw_header)
        assert r_max == max_size
        assert r_w == w
        assert r_h == h
        assert r_stride == w
        assert r_fmt == FORMAT_UINT8
        assert r_resize == 1
        assert r_mirror == 0
        assert r_timeout == 1000

        # Verify bottom-up RGBA pixel data: first row in shared memory == last row of input frame
        first_pixel = ctypes.string_at(p_view + HEADER_SIZE, 4)
        assert tuple(first_pixel) == (30, 240, 180, 255)
    finally:
        backend.disconnect()
        k32.UnmapViewOfFile(p_view)
        k32.CloseHandle(h_map)
        k32.CloseHandle(h_sent)
        k32.CloseHandle(h_mutex)

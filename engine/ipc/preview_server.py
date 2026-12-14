"""Token-authenticated loopback HTTP server for low-overhead UI video preview and meme thumbnails."""

from __future__ import annotations

import logging
import mimetypes
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class PreviewFrameStore:
    """Holds the latest JPEG-encoded preview frame (thread-safe, 1-slot)."""

    def __init__(self, max_width: int = 640, jpeg_quality: int = 75) -> None:
        self._lock = threading.Lock()
        self._jpeg_bytes: Optional[bytes] = None
        self._frame_seq: int = 0
        self._last_encode_time: float = 0.0
        self._max_width = max_width
        self._jpeg_quality = jpeg_quality

    def update_from_rgb(self, frame_rgb: np.ndarray, min_interval_sec: float = 0.05) -> None:
        now = time.monotonic()
        if now - self._last_encode_time < min_interval_sec:
            return
        self._last_encode_time = now
        h, w = frame_rgb.shape[:2]
        if w > self._max_width:
            scale = self._max_width / float(w)
            resized = cv2.resize(
                frame_rgb,
                (self._max_width, max(1, int(h * scale))),
                interpolation=cv2.INTER_AREA,
            )
        else:
            resized = frame_rgb
        bgr = cv2.cvtColor(resized, cv2.COLOR_RGB2BGR)
        ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), self._jpeg_quality])
        if ok:
            with self._lock:
                self._jpeg_bytes = buf.tobytes()
                self._frame_seq += 1

    def get_latest_jpeg(self) -> tuple[Optional[bytes], int]:
        with self._lock:
            return self._jpeg_bytes, self._frame_seq


class PreviewServer:
    """Loopback-only authenticated HTTP server for MJPEG preview and meme image thumbnails."""

    def __init__(
        self,
        host: str,
        port: int,
        token: str,
        preview_store: PreviewFrameStore,
        resolve_meme_path: Callable[[str], Optional[str]],
    ) -> None:
        self._host = host
        self._port = port
        self._token = token
        self._preview_store = preview_store
        self._resolve_meme_path = resolve_meme_path
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    @property
    def port(self) -> int:
        if self._server:
            return int(self._server.server_address[1])
        return self._port

    def start(self) -> int:
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args) -> None:  # noqa: A002
                pass

            def _is_authorized(self, query: dict[str, list[str]]) -> bool:
                tok = (query.get("token") or [""])[0]
                if not tok:
                    auth = self.headers.get("Authorization", "")
                    if auth.startswith("Bearer "):
                        tok = auth[7:].strip()
                return bool(parent._token) and tok == parent._token

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                query = parse_qs(parsed.query)
                if not self._is_authorized(query):
                    self.send_response(401)
                    self.send_header("Content-Type", "text/plain")
                    self.end_headers()
                    self.wfile.write(b"Unauthorized")
                    return

                if parsed.path == "/preview.jpg":
                    data, _ = parent._preview_store.get_latest_jpeg()
                    if not data:
                        self.send_response(503)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return

                if parsed.path == "/preview.mjpeg":
                    self.send_response(200)
                    self.send_header(
                        "Content-Type", "multipart/x-mixed-replace; boundary=memecamframe"
                    )
                    self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    last_seq = -1
                    try:
                        while not parent._stop_event.is_set():
                            data, seq = parent._preview_store.get_latest_jpeg()
                            if data is not None and seq != last_seq:
                                last_seq = seq
                                header = (
                                    b"--memecamframe\r\n"
                                    b"Content-Type: image/jpeg\r\n"
                                    + f"Content-Length: {len(data)}\r\n\r\n".encode("ascii")
                                )
                                self.wfile.write(header + data + b"\r\n")
                                self.wfile.flush()
                            time.sleep(0.04)
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                        pass
                    return

                if parsed.path.startswith("/meme/"):
                    meme_id = parsed.path[len("/meme/") :].strip("/")
                    file_path = parent._resolve_meme_path(meme_id)
                    if not file_path or not Path(file_path).is_file():
                        self.send_response(404)
                        self.end_headers()
                        return
                    p = Path(file_path)
                    mime, _ = mimetypes.guess_type(str(p))
                    raw = p.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", mime or "application/octet-stream")
                    self.send_header("Cache-Control", "private, max-age=60")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return

                self.send_response(404)
                self.end_headers()

        self._stop_event.clear()
        self._server = ThreadingHTTPServer((self._host, self._port), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="memecam-preview-http",
            daemon=True,
        )
        self._thread.start()
        logger.info("Preview server listening on http://%s:%d", self._host, self.port)
        return self.port

    def stop(self) -> None:
        self._stop_event.set()
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                logger.exception("Error stopping preview server")
            self._server = None
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

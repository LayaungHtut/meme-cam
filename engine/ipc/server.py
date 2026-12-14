"""Token-authenticated loopback WebSocket IPC server for MemeCam."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

import websockets
from websockets.asyncio.server import ServerConnection as WebSocketServerProtocol

from engine.ipc.protocol import (
    CMD_CALIBRATE_NEUTRAL,
    CMD_CONNECT_VCAM,
    CMD_DELETE_MEME,
    CMD_DELETE_TRIGGER,
    CMD_DISCONNECT_VCAM,
    CMD_DISCOVER_VCAMS,
    CMD_DOWNLOAD_MODEL,
    CMD_EMERGENCY_RESTORE,
    CMD_GET_DIAGNOSTICS,
    CMD_GET_STATE,
    CMD_IMPORT_MEME,
    CMD_LIST_CAMERAS,
    CMD_SET_AUTO_DETECTION,
    CMD_SET_DIAGNOSTIC_MODE,
    CMD_SHUTDOWN,
    CMD_START_CAMERA,
    CMD_STOP_CAMERA,
    CMD_TOGGLE_PAUSE,
    CMD_TRIGGER_MEME,
    CMD_UPDATE_EXPRESSION,
    CMD_UPDATE_HOTKEY,
    CMD_UPDATE_MEME,
    CMD_UPDATE_SETTINGS,
    CMD_UPSERT_TRIGGER,
    EVENT_CAMERA_LIST,
    EVENT_DIAGNOSTICS,
    EVENT_ENGINE_ERROR,
    EVENT_ENGINE_READY,
    EVENT_SHUTDOWN,
    EVENT_STATE_SNAPSHOT,
    make_event,
    parse_command,
)
from engine.pipeline import MemeCamPipeline

logger = logging.getLogger(__name__)


class IPCServer:
    """Loopback-only authenticated WebSocket server bridging the Python engine and Desktop UI."""

    def __init__(
        self,
        pipeline: MemeCamPipeline,
        host: str,
        port: int,
        token: str,
        preview_port: int,
        on_shutdown_requested: Optional[asyncio.Event] = None,
    ) -> None:
        self._pipeline = pipeline
        self._host = host
        self._port = port
        self._token = token
        self._preview_port = preview_port
        self._shutdown_event = on_shutdown_requested or asyncio.Event()
        self._clients: set[WebSocketServerProtocol] = set()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._ws_server = None

    @property
    def port(self) -> int:
        if self._ws_server and self._ws_server.sockets:
            return int(self._ws_server.sockets[0].getsockname()[1])
        return self._port

    def broadcast_from_thread(self, event_type: str, payload: dict[str, Any]) -> None:
        """Thread-safe event broadcast callable from capture/output/detection worker threads."""
        if self._loop is None or self._loop.is_closed() or not self._clients:
            return
        msg = make_event(event_type, payload)
        self._loop.call_soon_threadsafe(self._schedule_broadcast, msg)

    def _schedule_broadcast(self, msg: str) -> None:
        for ws in list(self._clients):
            asyncio.create_task(self._safe_send(ws, msg))

    async def _safe_send(self, ws: WebSocketServerProtocol, msg: str) -> None:
        try:
            await ws.send(msg)
        except Exception:
            self._clients.discard(ws)

    def _check_token(self, ws: WebSocketServerProtocol) -> bool:
        path = getattr(ws, "path", "") or getattr(getattr(ws, "request", None), "path", "")
        parsed = urlparse(path)
        query = parse_qs(parsed.query)
        token = (query.get("token") or [""])[0]
        if not token:
            headers = getattr(ws, "request_headers", None) or getattr(
                getattr(ws, "request", None), "headers", {}
            )
            auth = headers.get("Authorization", "") if headers else ""
            if auth.startswith("Bearer "):
                token = auth[7:].strip()
        return bool(self._token) and token == self._token

    async def _handler(self, ws: WebSocketServerProtocol) -> None:
        if not self._check_token(ws):
            await ws.close(code=4401, reason="Unauthorized")
            return

        self._clients.add(ws)
        try:
            await ws.send(
                make_event(
                    EVENT_ENGINE_READY,
                    {
                        "preview_url": f"http://{self._host}:{self._preview_port}/preview.mjpeg?token={self._token}",
                        "preview_base_url": f"http://{self._host}:{self._preview_port}",
                        "state": self._pipeline.get_full_state(),
                    },
                )
            )
            async for raw in ws:
                if not isinstance(raw, str):
                    continue
                await self._handle_message(ws, raw)
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            self._clients.discard(ws)

    async def _handle_message(self, ws: WebSocketServerProtocol, raw: str) -> None:
        req_id: Optional[str] = None
        try:
            cmd, payload, req_id = parse_command(raw)
        except ValueError as exc:
            await ws.send(make_event(EVENT_ENGINE_ERROR, {"message": str(exc)}, req_id))
            return

        try:
            if cmd == CMD_GET_STATE:
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_LIST_CAMERAS:
                cams = await asyncio.to_thread(self._pipeline.list_cameras)
                await ws.send(make_event(EVENT_CAMERA_LIST, {"cameras": cams}, req_id))
            elif cmd == CMD_START_CAMERA:
                await asyncio.to_thread(
                    self._pipeline.start_camera,
                    payload.get("camera_index"),
                    payload.get("width"),
                    payload.get("height"),
                    payload.get("fps"),
                )
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_STOP_CAMERA:
                await asyncio.to_thread(self._pipeline.stop_camera)
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_DISCOVER_VCAMS:
                vcams = await asyncio.to_thread(self._pipeline.discover_virtual_cameras)
                await ws.send(make_event(EVENT_DIAGNOSTICS, {"virtual_cameras": vcams}, req_id))
            elif cmd == CMD_CONNECT_VCAM:
                await asyncio.to_thread(
                    self._pipeline.connect_virtual_camera, payload.get("backend")
                )
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_DISCONNECT_VCAM:
                await asyncio.to_thread(self._pipeline.disconnect_virtual_camera)
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_TRIGGER_MEME:
                self._pipeline.trigger_manual_meme(
                    meme_id=payload["meme_id"],
                    duration_ms=payload.get("duration_ms"),
                )
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_EMERGENCY_RESTORE:
                self._pipeline.emergency_restore()
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_SET_AUTO_DETECTION:
                self._pipeline.set_auto_detection(bool(payload.get("enabled", True)))
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_TOGGLE_PAUSE:
                self._pipeline.toggle_pause()
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_SET_DIAGNOSTIC_MODE:
                self._pipeline.set_diagnostic_mode(bool(payload.get("enabled", False)))
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_IMPORT_MEME:
                await asyncio.to_thread(
                    self._pipeline.import_meme,
                    payload.get("name", "Imported Meme"),
                    payload.get("file_path"),
                    payload.get("filename"),
                    payload.get("data_base64"),
                )
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_UPDATE_MEME:
                self._pipeline.update_meme(
                    meme_id=payload["meme_id"],
                    name=payload.get("name"),
                    enabled=payload.get("enabled"),
                )
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_DELETE_MEME:
                self._pipeline.delete_meme(payload["meme_id"])
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_UPSERT_TRIGGER:
                self._pipeline.upsert_trigger(
                    meme_id=payload["meme_id"],
                    expression_id=payload["expression_id"],
                    duration_ms=int(payload.get("duration_ms", 3000)),
                    cooldown_ms=int(payload.get("cooldown_ms", 5000)),
                    priority=int(payload.get("priority", 1)),
                )
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_DELETE_TRIGGER:
                self._pipeline.delete_trigger(payload["trigger_id"])
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_UPDATE_EXPRESSION:
                self._pipeline.update_expression(payload)
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_UPDATE_HOTKEY:
                self._pipeline.update_hotkey(payload)
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_UPDATE_SETTINGS:
                self._pipeline.update_settings(payload)
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_CALIBRATE_NEUTRAL:
                self._pipeline.calibrate_neutral_face(reset=bool(payload.get("reset", False)))
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_GET_DIAGNOSTICS:
                diag = await asyncio.to_thread(self._pipeline.get_diagnostics)
                await ws.send(make_event(EVENT_DIAGNOSTICS, diag, req_id))
            elif cmd == CMD_DOWNLOAD_MODEL:
                result = await asyncio.to_thread(self._pipeline.download_model)
                await ws.send(make_event(EVENT_DIAGNOSTICS, {"model_download": result}, req_id))
                await ws.send(make_event(EVENT_STATE_SNAPSHOT, self._pipeline.get_full_state(), req_id))
            elif cmd == CMD_SHUTDOWN:
                await ws.send(make_event(EVENT_SHUTDOWN, {"status": "shutting_down"}, req_id))
                self._shutdown_event.set()
        except Exception as exc:
            logger.exception("IPC command %s failed", cmd)
            await ws.send(make_event(EVENT_ENGINE_ERROR, {"message": str(exc), "command": cmd}, req_id))

    async def start(self) -> int:
        self._loop = asyncio.get_running_loop()
        self._ws_server = await websockets.serve(
            self._handler,
            self._host,
            self._port,
            max_size=24 * 1024 * 1024,  # Allow up to 15 MB base64 image uploads safely
        )
        logger.info("IPC WebSocket listening on ws://%s:%d", self._host, self.port)
        return self.port

    async def stop(self) -> None:
        for ws in list(self._clients):
            try:
                await ws.close(code=1001, reason="Engine shutting down")
            except Exception:
                pass
        self._clients.clear()
        if self._ws_server is not None:
            self._ws_server.close()
            await self._ws_server.wait_closed()
            self._ws_server = None

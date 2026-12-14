"""Unit and integration tests for authenticated loopback IPC and end-to-end pipeline."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import numpy as np
import pytest
import websockets
from PIL import Image

from engine.camera.virtual_camera import DiagnosticSinkBackend
from engine.ipc.protocol import (
    CMD_CONNECT_VCAM,
    CMD_EMERGENCY_RESTORE,
    CMD_GET_STATE,
    CMD_SHUTDOWN,
    CMD_TRIGGER_MEME,
    EVENT_ENGINE_READY,
    EVENT_STATE_SNAPSHOT,
    parse_command,
)
from engine.ipc.server import IPCServer
from engine.pipeline import MemeCamPipeline
from engine.storage.database import MemeCamDatabase


def test_parse_command_validation() -> None:
    cmd, payload, req_id = parse_command(json.dumps({"type": "GET_STATE", "payload": {}, "request_id": "r1"}))
    assert cmd == "GET_STATE"
    assert payload == {}
    assert req_id == "r1"

    with pytest.raises(ValueError):
        parse_command("not json")

    with pytest.raises(ValueError):
        parse_command(json.dumps({"type": "INVALID_CMD"}))


@pytest.mark.asyncio
async def test_ipc_auth_and_end_to_end_pipeline(tmp_path: Path) -> None:
    db = MemeCamDatabase(tmp_path / "ipc_test.db")
    meme_img = tmp_path / "test_meme.png"
    Image.new("RGB", (640, 360), color=(20, 220, 120)).save(meme_img, format="PNG")
    meme = db.create_meme("Green Flash", str(meme_img), "image/png")

    diag_vcam = DiagnosticSinkBackend()
    shutdown_event = asyncio.Event()
    server_holder: list[IPCServer] = []

    pipeline = MemeCamPipeline(
        db=db,
        vcam_backend=diag_vcam,
        event_sink=lambda et, pl: server_holder[0].broadcast_from_thread(et, pl) if server_holder else None,
        enable_hotkeys=False,
    )
    # Push synthetic live frame into buffer
    pipeline.frame_buffer.put(np.full((720, 1280, 3), 30, dtype=np.uint8))

    server = IPCServer(
        pipeline=pipeline,
        host="127.0.0.1",
        port=0,
        token="super-secret-token",
        preview_port=8766,
        on_shutdown_requested=shutdown_event,
    )
    server_holder.append(server)
    pipeline.start()
    port = await server.start()

    try:
        # 1. Unauthorized client must be rejected with 4401
        async with websockets.connect(f"ws://127.0.0.1:{port}/?token=wrong") as bad_ws:
            with pytest.raises(websockets.exceptions.ConnectionClosed) as exc_info:
                await bad_ws.recv()
            assert exc_info.value.code == 4401

        # 2. Authorized client connects, connects diagnostic vcam, triggers meme, emergency restores
        async with websockets.connect(f"ws://127.0.0.1:{port}/?token=super-secret-token") as ws:
            ready = json.loads(await ws.recv())
            assert ready["type"] == EVENT_ENGINE_READY

            # Connect diagnostic vcam
            await ws.send(json.dumps({"type": CMD_CONNECT_VCAM, "payload": {"backend": "diagnostic"}, "request_id": "1"}))
            snap = await _recv_request(ws, "1")
            assert snap["type"] == EVENT_STATE_SNAPSHOT
            assert snap["payload"]["virtual_camera"]["connected"] is True
            assert snap["payload"]["virtual_camera"]["is_real_device"] is False

            # Trigger manual meme
            await ws.send(
                json.dumps(
                    {
                        "type": CMD_TRIGGER_MEME,
                        "payload": {"meme_id": meme["id"], "duration_ms": 2000},
                        "request_id": "2",
                    }
                )
            )
            snap2 = await _recv_request(ws, "2")
            assert snap2["payload"]["reaction"]["state"] == "REACTION_ACTIVE"
            assert snap2["payload"]["reaction"]["active_reaction"]["meme_id"] == meme["id"]

            # Wait briefly for output loop to send at least one meme frame to diagnostic sink
            await asyncio.sleep(0.12)
            assert pipeline._diag_vcam.get_status().frames_sent > 0
            last_frame = pipeline._diag_vcam.get_last_frame()
            assert last_frame is not None
            assert last_frame.shape == (720, 1280, 3)

            # Emergency restore
            await ws.send(json.dumps({"type": CMD_EMERGENCY_RESTORE, "payload": {}, "request_id": "3"}))
            snap3 = await _recv_request(ws, "3")
            assert snap3["payload"]["reaction"]["state"] == "LIVE_CAMERA"

            # Shutdown command sets event
            await ws.send(json.dumps({"type": CMD_SHUTDOWN, "payload": {}, "request_id": "4"}))
            await asyncio.wait_for(shutdown_event.wait(), timeout=2.0)
    finally:
        await server.stop()
        pipeline.stop()


async def _recv_request(ws, req_id: str) -> dict:
    for _ in range(20):
        raw = await asyncio.wait_for(ws.recv(), timeout=3.0)
        msg = json.loads(raw)
        if msg.get("request_id") == req_id:
            return msg
    raise AssertionError(f"Did not receive response for request_id={req_id}")

"""Typed IPC message names and validation helpers."""

from __future__ import annotations

import json
from typing import Any

# Server -> Client event types
EVENT_ENGINE_READY = "ENGINE_READY"
EVENT_ENGINE_ERROR = "ENGINE_ERROR"
EVENT_CAMERA_LIST = "CAMERA_LIST"
EVENT_CAMERA_CONNECTED = "CAMERA_CONNECTED"
EVENT_CAMERA_DISCONNECTED = "CAMERA_DISCONNECTED"
EVENT_VIRTUAL_CAMERA_READY = "VIRTUAL_CAMERA_READY"
EVENT_VIRTUAL_CAMERA_ERROR = "VIRTUAL_CAMERA_ERROR"
EVENT_DETECTION_UPDATE = "DETECTION_UPDATE"
EVENT_REACTION_STARTED = "REACTION_STARTED"
EVENT_REACTION_FINISHED = "REACTION_FINISHED"
EVENT_SETTINGS_UPDATED = "SETTINGS_UPDATED"
EVENT_FPS_UPDATE = "FPS_UPDATE"
EVENT_STATE_SNAPSHOT = "STATE_SNAPSHOT"
EVENT_DIAGNOSTICS = "DIAGNOSTICS"
EVENT_SHUTDOWN = "SHUTDOWN"

# Client -> Server command types
CMD_GET_STATE = "GET_STATE"
CMD_LIST_CAMERAS = "LIST_CAMERAS"
CMD_START_CAMERA = "START_CAMERA"
CMD_STOP_CAMERA = "STOP_CAMERA"
CMD_CONNECT_VCAM = "CONNECT_VCAM"
CMD_DISCONNECT_VCAM = "DISCONNECT_VCAM"
CMD_DISCOVER_VCAMS = "DISCOVER_VCAMS"
CMD_TRIGGER_MEME = "TRIGGER_MEME"
CMD_EMERGENCY_RESTORE = "EMERGENCY_RESTORE"
CMD_SET_AUTO_DETECTION = "SET_AUTO_DETECTION"
CMD_TOGGLE_PAUSE = "TOGGLE_PAUSE"
CMD_SET_DIAGNOSTIC_MODE = "SET_DIAGNOSTIC_MODE"
CMD_IMPORT_MEME = "IMPORT_MEME"
CMD_UPDATE_MEME = "UPDATE_MEME"
CMD_DELETE_MEME = "DELETE_MEME"
CMD_UPSERT_TRIGGER = "UPSERT_TRIGGER"
CMD_DELETE_TRIGGER = "DELETE_TRIGGER"
CMD_UPDATE_EXPRESSION = "UPDATE_EXPRESSION"
CMD_UPDATE_HOTKEY = "UPDATE_HOTKEY"
CMD_UPDATE_SETTINGS = "UPDATE_SETTINGS"
CMD_GET_DIAGNOSTICS = "GET_DIAGNOSTICS"
CMD_DOWNLOAD_MODEL = "DOWNLOAD_MODEL"
CMD_CALIBRATE_NEUTRAL = "CALIBRATE_NEUTRAL"
CMD_SHUTDOWN = "SHUTDOWN"

VALID_COMMANDS = {
    CMD_GET_STATE,
    CMD_LIST_CAMERAS,
    CMD_START_CAMERA,
    CMD_STOP_CAMERA,
    CMD_CONNECT_VCAM,
    CMD_DISCONNECT_VCAM,
    CMD_DISCOVER_VCAMS,
    CMD_TRIGGER_MEME,
    CMD_EMERGENCY_RESTORE,
    CMD_SET_AUTO_DETECTION,
    CMD_TOGGLE_PAUSE,
    CMD_SET_DIAGNOSTIC_MODE,
    CMD_IMPORT_MEME,
    CMD_UPDATE_MEME,
    CMD_DELETE_MEME,
    CMD_UPSERT_TRIGGER,
    CMD_DELETE_TRIGGER,
    CMD_UPDATE_EXPRESSION,
    CMD_UPDATE_HOTKEY,
    CMD_UPDATE_SETTINGS,
    CMD_GET_DIAGNOSTICS,
    CMD_DOWNLOAD_MODEL,
    CMD_CALIBRATE_NEUTRAL,
    CMD_SHUTDOWN,
}


def make_event(event_type: str, payload: dict[str, Any], request_id: str | None = None) -> str:
    msg: dict[str, Any] = {"type": event_type, "payload": payload}
    if request_id is not None:
        msg["request_id"] = request_id
    return json.dumps(msg)


def parse_command(raw: str) -> tuple[str, dict[str, Any], str | None]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed JSON message: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("IPC message must be a JSON object.")

    cmd = data.get("type")
    if not isinstance(cmd, str) or cmd not in VALID_COMMANDS:
        raise ValueError(f"Unsupported IPC command: {cmd!r}")

    payload = data.get("payload", {})
    if not isinstance(payload, dict):
        raise ValueError("IPC 'payload' must be a JSON object.")

    req_id = data.get("request_id")
    if req_id is not None and not isinstance(req_id, str):
        raise ValueError("IPC 'request_id' must be a string if provided.")

    return cmd, payload, req_id

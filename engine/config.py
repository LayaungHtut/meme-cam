"""Configuration constants and local application data paths for MemeCam."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "MemeCam"
ENGINE_VERSION = "0.1.0"

DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 720
DEFAULT_FPS = 30

DEFAULT_DURATION_MS = 3000
MIN_DURATION_MS = 1000
MAX_DURATION_MS = 10000
DEFAULT_COOLDOWN_MS = 5000
DEFAULT_PERSISTENCE_MS = 350

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
MAX_MEME_FILE_BYTES = 15 * 1024 * 1024  # 15 MB

DEFAULT_IPC_HOST = "127.0.0.1"
DEFAULT_IPC_PORT = 8765
DEFAULT_PREVIEW_PORT = 8766

MEDIAPIPE_FACE_LANDMARKER_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_landmarker/face_landmarker/float16/1/face_landmarker.task"
)


def get_project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def get_app_data_dir() -> Path:
    override = os.environ.get("MEMECAM_DATA_DIR")
    if override:
        base = Path(override)
    else:
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            base = Path(local_app_data) / APP_NAME
        else:
            base = Path.home() / ".memecam"
    base.mkdir(parents=True, exist_ok=True)
    return base


def get_memes_dir() -> Path:
    path = get_app_data_dir() / "memes"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_db_path() -> Path:
    return get_app_data_dir() / "memecam.db"


def get_model_path() -> Path:
    # Prefer workspace assets/models first, fallback to user app data models dir
    workspace_model = get_project_root() / "assets" / "models" / "face_landmarker.task"
    if workspace_model.exists():
        return workspace_model
    app_model_dir = get_app_data_dir() / "models"
    app_model_dir.mkdir(parents=True, exist_ok=True)
    return app_model_dir / "face_landmarker.task"


@dataclass
class EngineConfig:
    ipc_host: str = DEFAULT_IPC_HOST
    ipc_port: int = DEFAULT_IPC_PORT
    preview_port: int = DEFAULT_PREVIEW_PORT
    ipc_token: str = ""
    width: int = DEFAULT_WIDTH
    height: int = DEFAULT_HEIGHT
    fps: int = DEFAULT_FPS
    camera_index: int = 0
    virtual_camera_backend: str = "auto"  # auto | obs | unitycapture | diagnostic
    diagnostic_mode: bool = False
    auto_detection_enabled: bool = True
    detection_max_fps: float = 15.0

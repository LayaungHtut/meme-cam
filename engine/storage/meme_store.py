"""Safe local meme file import, validation, and bundled meme pack seeding."""

from __future__ import annotations

import base64
import io
import shutil
import uuid
from pathlib import Path
from typing import Optional

from PIL import Image, UnidentifiedImageError

from engine.config import (
    ALLOWED_IMAGE_EXTENSIONS,
    ALLOWED_MIME_TYPES,
    MAX_MEME_FILE_BYTES,
    get_memes_dir,
    get_project_root,
)
from engine.storage.database import MemeCamDatabase


def import_meme_from_path(
    source_path: Path | str,
    target_dir: Optional[Path] = None,
) -> tuple[Path, str]:
    """Validate and copy a local image into the managed MemeCam memes folder."""
    src = Path(source_path)
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(f"File not found: {src}")

    ext = src.suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError(
            f"Unsupported image format '{ext}'. Allowed formats: PNG, JPG, JPEG, WebP."
        )

    size_bytes = src.stat().st_size
    if size_bytes <= 0:
        raise ValueError("Image file is empty.")
    if size_bytes > MAX_MEME_FILE_BYTES:
        raise ValueError(
            f"Image exceeds maximum allowed size of {MAX_MEME_FILE_BYTES // (1024 * 1024)} MB."
        )

    try:
        with Image.open(src) as img:
            img.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"File is not a valid image: {exc}") from exc

    dest_dir = target_dir or get_memes_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / f"{uuid.uuid4().hex}{ext}"
    shutil.copy2(src, dest_path)
    return dest_path, ALLOWED_MIME_TYPES[ext]


def import_meme_from_base64(
    filename: str,
    data_base64: str,
    target_dir: Optional[Path] = None,
) -> tuple[Path, str]:
    """Validate and save a base64-encoded image uploaded from the local UI."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError(
            f"Unsupported image format '{ext}'. Allowed formats: PNG, JPG, JPEG, WebP."
        )

    # Strip data URL prefix if present
    if "," in data_base64 and data_base64.startswith("data:"):
        data_base64 = data_base64.split(",", 1)[1]

    try:
        raw_bytes = base64.b64decode(data_base64, validate=True)
    except Exception as exc:
        raise ValueError(f"Invalid base64 image payload: {exc}") from exc

    if len(raw_bytes) == 0:
        raise ValueError("Uploaded image is empty.")
    if len(raw_bytes) > MAX_MEME_FILE_BYTES:
        raise ValueError(
            f"Image exceeds maximum allowed size of {MAX_MEME_FILE_BYTES // (1024 * 1024)} MB."
        )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"Uploaded file is not a valid image: {exc}") from exc

    dest_dir = target_dir or get_memes_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / f"{uuid.uuid4().hex}{ext}"
    dest_path.write_bytes(raw_bytes)
    return dest_path, ALLOWED_MIME_TYPES[ext]


BUNDLED_MEME_FACES_PACK_KEY = "seeded_meme_faces_pack_v1"
LEGACY_STARTERS_REMOVED_KEY = "removed_placeholder_starters_v1"

LEGACY_PLACEHOLDER_FILENAMES: set[str] = {
    "starter_surprise.png",
    "starter_laugh.png",
    "starter_suspicious.png",
    "starter_anger.png",
}

BUNDLED_MEME_FACES: list[tuple[str, str, str, str, Optional[str]]] = [
    ("meme_speed_shocked.jpg", "Shocked Hands On Head", "image/jpeg", "SURPRISE", "hk-slot-1"),
    ("meme_squid_game_stunned.jpg", "Squid Game Stunned", "image/jpeg", "SURPRISE", None),
    ("meme_speed_trying_not_to_laugh.jpg", "Trying Not To Laugh", "image/jpeg", "LAUGHING", "hk-slot-2"),
    ("meme_flight_tongue_out.jpg", "Freaking Out", "image/jpeg", "LAUGHING", None),
    ("meme_breaking_chains.jpg", "Breaking Chains", "image/jpeg", "LAUGHING", None),
    ("meme_accepting_fate_dog.jpg", "Accepting Fate Dog", "image/jpeg", "SADNESS", None),
    ("meme_rodrick_crying.jpg", "Crying Eyes Closed", "image/jpeg", "SADNESS", None),
    ("meme_get_out_crying.jpg", "Get Out Crying", "image/jpeg", "SADNESS", None),
    ("meme_doakes_suspicious.jpg", "Doakes Suspicious", "image/jpeg", "SUSPICIOUS", "hk-slot-3"),
    ("meme_anthony_mackie_smirk.jpg", "Smug Smirk", "image/jpeg", "SUSPICIOUS", None),
    ("meme_glowing_paper.jpg", "Glowing Paper Squint", "image/jpeg", "SUSPICIOUS", None),
    ("meme_squid_game_cheering.jpg", "Squid Game Screaming", "image/jpeg", "ANGER", "hk-slot-4"),
]


def ensure_starter_memes(db: MemeCamDatabase) -> None:
    """Remove legacy placeholder text cards and seed bundled meme faces once per database."""
    starter_dir = get_project_root() / "assets" / "default-memes"
    _remove_legacy_placeholder_starters(db)
    _ensure_bundled_meme_faces(db, starter_dir)
    _assign_default_hotkeys_if_empty(db, starter_dir)


def _remove_legacy_placeholder_starters(db: MemeCamDatabase) -> None:
    """Remove the 4 old generated placeholder text memes from existing databases."""
    if db.get_settings().get(LEGACY_STARTERS_REMOVED_KEY) == "true":
        return

    for meme in db.list_memes():
        file_path = meme.get("file_path") or ""
        if Path(file_path).name.lower() in LEGACY_PLACEHOLDER_FILENAMES:
            db.delete_meme(meme["id"])

    db.update_settings({LEGACY_STARTERS_REMOVED_KEY: "true"})


def _ensure_bundled_meme_faces(db: MemeCamDatabase, starter_dir: Path) -> None:
    """Seed the bundled meme faces pack once per database (including existing user DBs)."""
    if db.get_settings().get(BUNDLED_MEME_FACES_PACK_KEY) == "true":
        return

    existing_paths = {Path(m["file_path"]).resolve() for m in db.list_memes() if m.get("file_path")}
    for filename, meme_name, mime_type, expr_name, _hk_id in BUNDLED_MEME_FACES:
        path = (starter_dir / filename).resolve()
        if not path.exists() or path in existing_paths:
            continue
        meme = db.create_meme(name=meme_name, file_path=str(path), mime_type=mime_type)
        db.upsert_meme_trigger(meme["id"], expr_name, duration_ms=3000, cooldown_ms=5000, priority=1)
        existing_paths.add(path)

    db.update_settings({BUNDLED_MEME_FACES_PACK_KEY: "true"})


def _assign_default_hotkeys_if_empty(db: MemeCamDatabase, starter_dir: Path) -> None:
    """Populate unassigned Alt+1..Alt+4 hotkey slots with bundled meme faces."""
    hotkeys_by_id = {hk["id"]: hk for hk in db.list_hotkeys()}
    memes_by_path = {
        Path(m["file_path"]).resolve(): m["id"]
        for m in db.list_memes()
        if m.get("file_path")
    }
    for filename, _meme_name, _mime_type, _expr_name, hk_id in BUNDLED_MEME_FACES:
        if not hk_id:
            continue
        hk = hotkeys_by_id.get(hk_id)
        if not hk or hk.get("meme_id"):
            continue
        meme_id = memes_by_path.get((starter_dir / filename).resolve())
        if meme_id:
            try:
                db.update_hotkey(hk_id, meme_id=meme_id)
            except Exception:
                pass

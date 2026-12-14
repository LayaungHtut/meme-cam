"""Safe local meme file import, validation, and starter meme asset generator."""

from __future__ import annotations

import base64
import io
import shutil
import uuid
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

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


def _render_starter_meme(
    dest_path: Path,
    headline: str,
    subtext: str,
    badge: str,
    bg_top: tuple[int, int, int],
    bg_bottom: tuple[int, int, int],
    accent: tuple[int, int, int],
) -> None:
    """Programmatically create a crisp 1280x720 starter meme PNG (CC0 / original art)."""
    w, h = 1280, 720
    img = Image.new("RGB", (w, h), bg_top)
    draw = ImageDraw.Draw(img)

    # Vertical gradient
    for y in range(h):
        t = y / float(h - 1)
        r = int(bg_top[0] * (1 - t) + bg_bottom[0] * t)
        g = int(bg_top[1] * (1 - t) + bg_bottom[1] * t)
        b = int(bg_top[2] * (1 - t) + bg_bottom[2] * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Frame border
    draw.rounded_rectangle([36, 36, w - 36, h - 36], radius=28, outline=accent, width=6)

    # Badge pill
    draw.rounded_rectangle([72, 72, 360, 128], radius=20, fill=accent)

    try:
        font_badge = ImageFont.truetype("arialbd.ttf", 28)
        font_big = ImageFont.truetype("arialbd.ttf", 88)
        font_sub = ImageFont.truetype("arial.ttf", 38)
    except OSError:
        font_badge = ImageFont.load_default()
        font_big = ImageFont.load_default()
        font_sub = ImageFont.load_default()

    draw.text((96, 84), badge, fill=(14, 14, 18), font=font_badge)
    draw.text((88, 250), headline, fill=(250, 250, 255), font=font_big)
    draw.text((88, 390), subtext, fill=(210, 210, 230), font=font_sub)
    draw.text((88, h - 108), "MEMECAM STARTER PACK  //  REPLACE WITH YOUR OWN MEMES", fill=accent, font=font_badge)

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest_path, format="PNG")


def ensure_starter_memes(db: MemeCamDatabase) -> None:
    """Seed original starter memes on first launch so manual and automatic triggers work immediately."""
    if db.list_memes():
        return

    starter_dir = get_project_root() / "assets" / "default-memes"
    starter_specs = [
        (
            "starter_surprise.png",
            "Shocked Reaction",
            "SURPRISE",
            "WAIT... WHAT?!",
            "Triggered by wide eyes + open jaw (or Alt+1)",
            "SURPRISE",
            "hk-slot-1",
            (28, 18, 48),
            (12, 10, 20),
            (168, 85, 247),
        ),
        (
            "starter_laugh.png",
            "Big Laugh",
            "LAUGHING",
            "AHAHAHA!!",
            "Triggered by smile + laugh (or Alt+2)",
            "LAUGHING",
            "hk-slot-2",
            (18, 32, 48),
            (10, 14, 24),
            (56, 189, 248),
        ),
        (
            "starter_suspicious.png",
            "Side-Eye Sus",
            "SUSPICIOUS",
            "NOT SURE IF...",
            "Triggered by side-eye / squint (or Alt+3)",
            "SUSPICIOUS",
            "hk-slot-3",
            (38, 26, 16),
            (16, 12, 12),
            (250, 204, 21),
        ),
        (
            "starter_anger.png",
            "Table Flip Mode",
            "ANGER",
            "EXCUSE ME?!",
            "Triggered by furrowed brows (or Alt+4)",
            "ANGER",
            "hk-slot-4",
            (48, 16, 24),
            (18, 10, 14),
            (248, 113, 113),
        ),
    ]

    for (
        filename,
        meme_name,
        badge,
        headline,
        subtext,
        expr_name,
        hk_id,
        bg_top,
        bg_bottom,
        accent,
    ) in starter_specs:
        path = starter_dir / filename
        if not path.exists():
            _render_starter_meme(path, headline, subtext, badge, bg_top, bg_bottom, accent)
        meme = db.create_meme(name=meme_name, file_path=str(path), mime_type="image/png")
        db.upsert_meme_trigger(meme["id"], expr_name, duration_ms=3000, cooldown_ms=5000, priority=1)
        try:
            db.update_hotkey(hk_id, meme_id=meme["id"])
        except Exception:
            pass

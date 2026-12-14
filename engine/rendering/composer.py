"""Frame composition, image validation, caching, and diagnostic color bars."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError

from engine.config import ALLOWED_IMAGE_EXTENSIONS, MAX_MEME_FILE_BYTES

logger = logging.getLogger(__name__)


def validate_and_load_image_rgb(file_path: Path | str) -> np.ndarray:
    """Safely validate and load a local meme image as an HxWx3 uint8 RGB numpy array.

    Rejects unsupported extensions, oversized files, and corrupt/non-image files.
    Never executes file contents.
    """
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Meme image not found: {path}")

    ext = path.suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError(
            f"Unsupported image extension '{ext}'. Allowed: {sorted(ALLOWED_IMAGE_EXTENSIONS)}"
        )

    size_bytes = path.stat().st_size
    if size_bytes <= 0:
        raise ValueError("Image file is empty.")
    if size_bytes > MAX_MEME_FILE_BYTES:
        raise ValueError(
            f"Image file ({size_bytes} bytes) exceeds maximum allowed size ({MAX_MEME_FILE_BYTES} bytes)."
        )

    try:
        with Image.open(path) as img:
            img.verify()
        with Image.open(path) as img:
            rgb_img = img.convert("RGB")
            arr = np.asarray(rgb_img, dtype=np.uint8)
            if arr.ndim != 3 or arr.shape[2] != 3:
                raise ValueError("Image could not be converted to 3-channel RGB.")
            return np.ascontiguousarray(arr)
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"Invalid or corrupted image file: {exc}") from exc


def normalize_frame_rgb(
    frame_rgb: np.ndarray,
    target_width: int,
    target_height: int,
    fit_mode: str = "contain",
    bg_color: tuple[int, int, int] = (14, 14, 18),
) -> np.ndarray:
    """Normalize any HxWx3 uint8 RGB image to exact (target_height, target_width, 3) RGB.

    fit_mode:
      - 'contain': preserves aspect ratio with dark studio letterboxing (ideal for memes)
      - 'cover': fills entire frame with centered crop (ideal for webcam frames)
    """
    h, w = frame_rgb.shape[:2]
    if w == target_width and h == target_height and frame_rgb.dtype == np.uint8:
        return np.ascontiguousarray(frame_rgb)

    if fit_mode == "cover":
        scale = max(target_width / w, target_height / h)
        new_w = max(1, int(round(w * scale)))
        new_h = max(1, int(round(h * scale)))
        resized = cv2.resize(frame_rgb, (new_w, new_h), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
        x0 = max(0, (new_w - target_width) // 2)
        y0 = max(0, (new_h - target_height) // 2)
        cropped = resized[y0 : y0 + target_height, x0 : x0 + target_width]
        return np.ascontiguousarray(cropped)

    # Default: 'contain'
    scale = min(target_width / w, target_height / h)
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    resized = cv2.resize(frame_rgb, (new_w, new_h), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    canvas = np.empty((target_height, target_width, 3), dtype=np.uint8)
    canvas[:, :] = bg_color
    x0 = (target_width - new_w) // 2
    y0 = (target_height - new_h) // 2
    canvas[y0 : y0 + new_h, x0 : x0 + new_w] = resized
    return canvas


def generate_diagnostic_frame(
    width: int,
    height: int,
    frame_index: int = 0,
    subtitle: str = "MEMECAM DIAGNOSTIC SIGNAL",
) -> np.ndarray:
    """Generate SMPTE-inspired color bars with a live motion indicator for virtual camera verification."""
    canvas = np.zeros((height, width, 3), dtype=np.uint8)
    colors = [
        (192, 192, 192),  # light gray
        (192, 192, 0),    # yellow
        (0, 192, 192),    # cyan
        (0, 192, 0),      # green
        (192, 0, 192),    # magenta
        (192, 0, 0),      # red
        (0, 0, 192),      # blue
    ]
    bar_w = width // len(colors)
    bar_h = int(height * 0.72)
    for idx, color in enumerate(colors):
        x0 = idx * bar_w
        x1 = width if idx == len(colors) - 1 else (idx + 1) * bar_w
        canvas[0:bar_h, x0:x1] = color

    # Bottom studio bar
    canvas[bar_h:height, :] = (18, 16, 26)
    # Moving purple sweep bar to visually confirm live frame updates
    sweep_w = max(40, width // 10)
    sweep_x = (frame_index * 12) % max(1, width - sweep_w)
    canvas[bar_h : bar_h + 10, sweep_x : sweep_x + sweep_w] = (147, 51, 234)

    cv2.putText(
        canvas,
        subtitle,
        (36, bar_h + 70),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.1,
        (240, 240, 250),
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        canvas,
        f"{width}x{height} RGB  |  FRAME #{frame_index}",
        (36, bar_h + 120),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.75,
        (167, 139, 250),
        2,
        cv2.LINE_AA,
    )
    return canvas


def generate_status_card_frame(
    width: int,
    height: int,
    title: str,
    detail: str,
    accent_rgb: tuple[int, int, int] = (139, 92, 246),
) -> np.ndarray:
    """Render a clean studio status card when no camera frame is available (e.g., RECOVERING/ERROR)."""
    canvas = np.full((height, width, 3), (14, 14, 20), dtype=np.uint8)
    cv2.rectangle(canvas, (40, 40), (width - 40, height - 40), accent_rgb, 2)
    cv2.putText(
        canvas,
        "MEMECAM",
        (72, 110),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        accent_rgb,
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        canvas,
        title,
        (72, height // 2 - 10),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.35,
        (245, 245, 250),
        3,
        cv2.LINE_AA,
    )
    cv2.putText(
        canvas,
        detail[:80],
        (72, height // 2 + 45),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.75,
        (180, 180, 195),
        2,
        cv2.LINE_AA,
    )
    return canvas


class FrameComposer:
    """Caches normalized meme frames and composes the final output frame for virtual camera + preview."""

    def __init__(self, width: int = 1280, height: int = 720) -> None:
        self._lock = threading.Lock()
        self.width = width
        self.height = height
        self._meme_cache: dict[tuple[str, int, int], np.ndarray] = {}
        self._diag_frame_idx = 0

    def set_dimensions(self, width: int, height: int) -> None:
        with self._lock:
            if width != self.width or height != self.height:
                self.width = width
                self.height = height
                self._meme_cache.clear()

    def invalidate_cache(self, file_path: Optional[str] = None) -> None:
        with self._lock:
            if file_path is None:
                self._meme_cache.clear()
            else:
                keys = [k for k in self._meme_cache if k[0] == file_path]
                for k in keys:
                    del self._meme_cache[k]

    def get_meme_frame(self, file_path: str) -> Optional[np.ndarray]:
        with self._lock:
            key = (file_path, self.width, self.height)
            cached = self._meme_cache.get(key)
            if cached is not None:
                return cached
            target_w, target_h = self.width, self.height

        try:
            raw_rgb = validate_and_load_image_rgb(file_path)
            normalized = normalize_frame_rgb(raw_rgb, target_w, target_h, fit_mode="contain")
        except Exception:
            logger.exception("Failed to load/normalize meme image: %s", file_path)
            return None

        with self._lock:
            # Cap cache to 64 memes to bound memory
            if len(self._meme_cache) >= 64:
                oldest_key = next(iter(self._meme_cache))
                del self._meme_cache[oldest_key]
            self._meme_cache[(file_path, target_w, target_h)] = normalized
        return normalized

    def compose(
        self,
        live_frame_rgb: Optional[np.ndarray],
        active_meme_path: Optional[str],
        state: str,
        diagnostic_mode: bool = False,
        error_detail: Optional[str] = None,
    ) -> tuple[np.ndarray, str]:
        """Compose the next normalized RGB frame and return (frame_rgb, output_source_label)."""
        with self._lock:
            w, h = self.width, self.height

        if active_meme_path and state == "REACTION_ACTIVE":
            meme_frame = self.get_meme_frame(active_meme_path)
            if meme_frame is not None:
                return meme_frame, "MEME"

        if diagnostic_mode:
            self._diag_frame_idx += 1
            return (
                generate_diagnostic_frame(w, h, self._diag_frame_idx),
                "DIAGNOSTIC_BARS",
            )

        if live_frame_rgb is not None:
            return normalize_frame_rgb(live_frame_rgb, w, h, fit_mode="cover"), "LIVE_CAMERA"

        if state == "RECOVERING":
            return (
                generate_status_card_frame(
                    w,
                    h,
                    "RECOVERING CAMERA...",
                    error_detail or "Reconnecting to physical webcam.",
                    accent_rgb=(245, 158, 11),
                ),
                "STATUS_CARD",
            )

        if state == "ERROR":
            return (
                generate_status_card_frame(
                    w,
                    h,
                    "CAMERA UNAVAILABLE",
                    error_detail or "Select a physical webcam or enable Diagnostic Mode.",
                    accent_rgb=(239, 68, 68),
                ),
                "STATUS_CARD",
            )

        return (
            generate_status_card_frame(
                w,
                h,
                "WAITING FOR CAMERA",
                "Start the engine and select a physical webcam in Studio.",
                accent_rgb=(139, 92, 246),
            ),
            "STATUS_CARD",
        )

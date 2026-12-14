"""Frame composition, image validation, caching, and diagnostic color bars."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, UnidentifiedImageError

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


VALID_OVERLAY_MODES = {"face", "overlay", "fullscreen"}
VALID_OVERLAY_POSITIONS = {"top-right", "bottom-right", "top-left", "bottom-left"}


def compute_reaction_transition(
    elapsed_ms: float,
    remaining_ms: float,
    duration_ms: float,
    fade_ms: float = 260.0,
) -> tuple[float, float]:
    """Compute smooth (opacity, scale) for meme fade-in/pop-in and fade-out transitions."""
    effective_fade = max(1.0, min(float(fade_ms), float(duration_ms) * 0.25))
    t_in = max(0.0, min(1.0, float(elapsed_ms) / effective_fade))
    t_out = max(0.0, min(1.0, float(remaining_ms) / effective_fade))

    # Cubic ease-out for entrance, smoothstep for exit
    ease_in = 1.0 - (1.0 - t_in) ** 3
    ease_out = t_out * t_out * (3.0 - 2.0 * t_out)

    opacity = max(0.0, min(1.0, min(ease_in, ease_out)))
    scale = 0.86 + 0.14 * ease_in
    return opacity, scale


def _map_face_box_to_cover_output(
    face_box: tuple[float, float, float, float],
    src_w: int,
    src_h: int,
    out_w: int,
    out_h: int,
) -> tuple[float, float, float, float]:
    """Map normalized source-frame face box (cx, cy, bw, bh) onto cover-cropped output pixels."""
    cx, cy, bw, bh = face_box
    scale = max(out_w / float(max(1, src_w)), out_h / float(max(1, src_h)))
    new_w = src_w * scale
    new_h = src_h * scale
    crop_x = max(0.0, (new_w - out_w) * 0.5)
    crop_y = max(0.0, (new_h - out_h) * 0.5)

    out_cx = cx * new_w - crop_x
    out_cy = cy * new_h - crop_y
    out_bw = bw * new_w
    out_bh = bh * new_h
    return out_cx, out_cy, out_bw, out_bh


def _build_pip_card_rgba(
    raw_rgb: np.ndarray,
    frame_width: int,
    frame_height: int,
    size_fraction: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Build a cached rounded-corner PiP card with subtle border and drop shadow.

    Returns (card_rgb_uint8, alpha_float32_HxWx1) ready for fast ROI alpha blending.
    """
    clamped_size = max(0.18, min(0.55, float(size_fraction)))
    max_w = max(80, int(round(frame_width * clamped_size)))
    max_h = max(80, int(round(frame_height * clamped_size * 1.15)))

    src_h, src_w = raw_rgb.shape[:2]
    scale = min(max_w / float(src_w), max_h / float(src_h))
    card_w = max(32, int(round(src_w * scale)))
    card_h = max(32, int(round(src_h * scale)))

    resized = cv2.resize(
        raw_rgb,
        (card_w, card_h),
        interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR,
    )

    radius = max(8, int(round(min(card_w, card_h) * 0.065)))
    border_w = max(2, int(round(frame_width / 420.0)))
    shadow_pad = max(8, int(round(frame_width / 90.0)))
    shadow_offset_y = max(3, shadow_pad // 3)

    canvas_w = card_w + shadow_pad * 2
    canvas_h = card_h + shadow_pad * 2 + shadow_offset_y

    # Soft drop shadow
    shadow_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow_layer)
    shadow_draw.rounded_rectangle(
        [
            shadow_pad,
            shadow_pad + shadow_offset_y,
            shadow_pad + card_w - 1,
            shadow_pad + shadow_offset_y + card_h - 1,
        ],
        radius=radius,
        fill=(0, 0, 0, 150),
    )
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=max(3, shadow_pad // 2)))

    # Rounded mask for the meme image
    mask = Image.new("L", (card_w, card_h), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle([0, 0, card_w - 1, card_h - 1], radius=radius, fill=255)

    card_img = Image.fromarray(resized).convert("RGBA")
    card_img.putalpha(mask)

    # Composite card onto shadow canvas
    canvas = Image.alpha_composite(
        shadow_layer,
        Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0)),
    )
    canvas.paste(card_img, (shadow_pad, shadow_pad), card_img)

    # Crisp subtle white/violet border around the card
    border_draw = ImageDraw.Draw(canvas)
    border_draw.rounded_rectangle(
        [shadow_pad, shadow_pad, shadow_pad + card_w - 1, shadow_pad + card_h - 1],
        radius=radius,
        outline=(255, 255, 255, 210),
        width=border_w,
    )

    rgba_arr = np.asarray(canvas, dtype=np.uint8)
    card_rgb = np.ascontiguousarray(rgba_arr[:, :, :3])
    alpha = (rgba_arr[:, :, 3:4].astype(np.float32)) / 255.0
    return card_rgb, np.ascontiguousarray(alpha)


class FrameComposer:
    """Caches normalized meme frames and composes the final output frame for virtual camera + preview."""

    def __init__(
        self,
        width: int = 1280,
        height: int = 720,
        overlay_mode: str = "face",
        overlay_position: str = "top-right",
        overlay_size: float = 0.32,
    ) -> None:
        self._lock = threading.Lock()
        self.width = width
        self.height = height
        self.overlay_mode = overlay_mode if overlay_mode in VALID_OVERLAY_MODES else "face"
        self.overlay_position = (
            overlay_position if overlay_position in VALID_OVERLAY_POSITIONS else "top-right"
        )
        self.overlay_size = max(0.18, min(0.55, float(overlay_size)))
        self._meme_cache: dict[tuple[str, int, int], np.ndarray] = {}
        self._pip_cache: dict[tuple[str, int, int, int], tuple[np.ndarray, np.ndarray]] = {}
        self._diag_frame_idx = 0

    def set_dimensions(self, width: int, height: int) -> None:
        with self._lock:
            if width != self.width or height != self.height:
                self.width = width
                self.height = height
                self._meme_cache.clear()
                self._pip_cache.clear()

    def set_overlay_config(
        self,
        mode: Optional[str] = None,
        position: Optional[str] = None,
        size: Optional[float] = None,
    ) -> None:
        with self._lock:
            if mode is not None and mode in VALID_OVERLAY_MODES:
                self.overlay_mode = mode
            if position is not None and position in VALID_OVERLAY_POSITIONS:
                self.overlay_position = position
            if size is not None:
                new_size = max(0.18, min(0.55, float(size)))
                if abs(new_size - self.overlay_size) > 1e-4:
                    self.overlay_size = new_size
                    self._pip_cache.clear()

    def invalidate_cache(self, file_path: Optional[str] = None) -> None:
        with self._lock:
            if file_path is None:
                self._meme_cache.clear()
                self._pip_cache.clear()
            else:
                for k in [k for k in self._meme_cache if k[0] == file_path]:
                    del self._meme_cache[k]
                for k in [k for k in self._pip_cache if k[0] == file_path]:
                    del self._pip_cache[k]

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

    def get_meme_pip_card(
        self,
        file_path: str,
        size_override: Optional[float] = None,
    ) -> Optional[tuple[np.ndarray, np.ndarray]]:
        with self._lock:
            target_size = (
                max(0.18, min(0.65, float(size_override)))
                if size_override is not None
                else self.overlay_size
            )
            # Quantize to 2% buckets so face-distance tracking reuses cached cards smoothly
            size_bucket = int(round(target_size * 50)) * 2
            key = (file_path, self.width, self.height, size_bucket)
            cached = self._pip_cache.get(key)
            if cached is not None:
                return cached
            target_w, target_h = self.width, self.height

        try:
            raw_rgb = validate_and_load_image_rgb(file_path)
            card = _build_pip_card_rgba(raw_rgb, target_w, target_h, size_bucket / 100.0)
        except Exception:
            logger.exception("Failed to load/build PiP meme card: %s", file_path)
            return None

        with self._lock:
            if len(self._pip_cache) >= 64:
                oldest_key = next(iter(self._pip_cache))
                del self._pip_cache[oldest_key]
            self._pip_cache[(file_path, target_w, target_h, size_bucket)] = card
        return card

    @staticmethod
    def _scale_card(
        card_rgb: np.ndarray,
        alpha: np.ndarray,
        scale: float,
    ) -> tuple[np.ndarray, np.ndarray]:
        if abs(scale - 1.0) < 0.01:
            return card_rgb, alpha
        ch, cw = card_rgb.shape[:2]
        nw = max(16, int(round(cw * scale)))
        nh = max(16, int(round(ch * scale)))
        scaled_rgb = cv2.resize(card_rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)
        scaled_a = cv2.resize(alpha[:, :, 0], (nw, nh), interpolation=cv2.INTER_LINEAR)[:, :, np.newaxis]
        return scaled_rgb, scaled_a

    @staticmethod
    def _blend_card_at(
        base_rgb: np.ndarray,
        card_rgb: np.ndarray,
        alpha: np.ndarray,
        x0: int,
        y0: int,
        opacity: float = 1.0,
    ) -> np.ndarray:
        frame_h, frame_w = base_rgb.shape[:2]
        card_h, card_w = card_rgb.shape[:2]

        # Compute clipped overlap between card and frame
        src_x0 = max(0, -x0)
        src_y0 = max(0, -y0)
        dst_x0 = max(0, x0)
        dst_y0 = max(0, y0)
        dst_x1 = min(frame_w, x0 + card_w)
        dst_y1 = min(frame_h, y0 + card_h)
        cw = dst_x1 - dst_x0
        ch = dst_y1 - dst_y0
        if cw <= 0 or ch <= 0 or opacity <= 0.001:
            return base_rgb

        out = base_rgb.copy()
        roi = out[dst_y0:dst_y1, dst_x0:dst_x1].astype(np.float32)
        fg = card_rgb[src_y0 : src_y0 + ch, src_x0 : src_x0 + cw].astype(np.float32)
        a = alpha[src_y0 : src_y0 + ch, src_x0 : src_x0 + cw] * float(opacity)
        blended = fg * a + roi * (1.0 - a)
        out[dst_y0:dst_y1, dst_x0:dst_x1] = np.clip(blended, 0, 255).astype(np.uint8)
        return out

    @classmethod
    def _blend_pip_onto_frame(
        cls,
        base_rgb: np.ndarray,
        card_rgb: np.ndarray,
        alpha: np.ndarray,
        position: str,
        opacity: float = 1.0,
        scale: float = 1.0,
    ) -> np.ndarray:
        frame_h, frame_w = base_rgb.shape[:2]
        full_h, full_w = card_rgb.shape[:2]
        margin = max(12, int(round(frame_w * 0.02)))

        if position == "top-left":
            anchor_cx = margin + full_w // 2
            anchor_cy = margin + full_h // 2
        elif position == "bottom-left":
            anchor_cx = margin + full_w // 2
            anchor_cy = max(full_h // 2, frame_h - margin - full_h // 2)
        elif position == "bottom-right":
            anchor_cx = max(full_w // 2, frame_w - margin - full_w // 2)
            anchor_cy = max(full_h // 2, frame_h - margin - full_h // 2)
        else:  # "top-right"
            anchor_cx = max(full_w // 2, frame_w - margin - full_w // 2)
            anchor_cy = margin + full_h // 2

        s_rgb, s_alpha = cls._scale_card(card_rgb, alpha, scale)
        sh, sw = s_rgb.shape[:2]
        x0 = int(round(anchor_cx - sw / 2.0))
        y0 = int(round(anchor_cy - sh / 2.0))
        return cls._blend_card_at(base_rgb, s_rgb, s_alpha, x0, y0, opacity=opacity)

    @classmethod
    def _blend_face_onto_frame(
        cls,
        base_rgb: np.ndarray,
        card_rgb: np.ndarray,
        alpha: np.ndarray,
        center_x: float,
        center_y: float,
        opacity: float = 1.0,
        scale: float = 1.0,
    ) -> np.ndarray:
        frame_h, frame_w = base_rgb.shape[:2]
        s_rgb, s_alpha = cls._scale_card(card_rgb, alpha, scale)
        sh, sw = s_rgb.shape[:2]
        margin = max(8, int(round(frame_w * 0.015)))

        x0 = int(round(center_x - sw / 2.0))
        y0 = int(round(center_y - sh / 2.0))
        # Clamp gently inside frame so the meme never gets cut off near edges
        x0 = max(margin, min(frame_w - sw - margin, x0)) if sw + 2 * margin <= frame_w else (frame_w - sw) // 2
        y0 = max(margin, min(frame_h - sh - margin, y0)) if sh + 2 * margin <= frame_h else (frame_h - sh) // 2
        return cls._blend_card_at(base_rgb, s_rgb, s_alpha, x0, y0, opacity=opacity)

    def compose(
        self,
        live_frame_rgb: Optional[np.ndarray],
        active_meme_path: Optional[str],
        state: str,
        diagnostic_mode: bool = False,
        error_detail: Optional[str] = None,
        face_box: Optional[tuple[float, float, float, float]] = None,
        opacity: float = 1.0,
        scale: float = 1.0,
    ) -> tuple[np.ndarray, str]:
        """Compose the next normalized RGB frame and return (frame_rgb, output_source_label)."""
        with self._lock:
            w, h = self.width, self.height
            overlay_mode = self.overlay_mode
            overlay_position = self.overlay_position
            overlay_size = self.overlay_size

        clamped_opacity = max(0.0, min(1.0, float(opacity)))
        clamped_scale = max(0.5, min(1.2, float(scale)))

        if active_meme_path and state == "REACTION_ACTIVE":
            base_frame: Optional[np.ndarray] = None
            if live_frame_rgb is not None:
                base_frame = normalize_frame_rgb(live_frame_rgb, w, h, fit_mode="cover")
            elif diagnostic_mode:
                self._diag_frame_idx += 1
                base_frame = generate_diagnostic_frame(w, h, self._diag_frame_idx)

            if overlay_mode == "face" and base_frame is not None:
                if face_box is not None and live_frame_rgb is not None:
                    src_h, src_w = live_frame_rgb.shape[:2]
                    out_cx, out_cy, out_bw, out_bh = _map_face_box_to_cover_output(
                        face_box, src_w, src_h, w, h
                    )
                    # Size meme card comfortably over the detected face, scaled by overlay_size
                    face_frac = max(out_bw / float(w), (out_bh / float(h)) * 0.85)
                    size_mult = overlay_size / 0.32
                    target_frac = max(0.22, min(0.60, face_frac * 1.45 * size_mult))
                else:
                    out_cx, out_cy = w * 0.5, h * 0.45
                    target_frac = overlay_size

                pip = self.get_meme_pip_card(active_meme_path, size_override=target_frac)
                if pip is not None:
                    card_rgb, alpha = pip
                    return (
                        self._blend_face_onto_frame(
                            base_frame,
                            card_rgb,
                            alpha,
                            center_x=out_cx,
                            center_y=out_cy,
                            opacity=clamped_opacity,
                            scale=clamped_scale,
                        ),
                        "MEME",
                    )

            if overlay_mode == "overlay" and base_frame is not None:
                pip = self.get_meme_pip_card(active_meme_path)
                if pip is not None:
                    card_rgb, alpha = pip
                    return (
                        self._blend_pip_onto_frame(
                            base_frame,
                            card_rgb,
                            alpha,
                            overlay_position,
                            opacity=clamped_opacity,
                            scale=clamped_scale,
                        ),
                        "MEME",
                    )

            meme_frame = self.get_meme_frame(active_meme_path)
            if meme_frame is not None:
                if base_frame is not None and clamped_opacity < 0.999:
                    blended = (
                        meme_frame.astype(np.float32) * clamped_opacity
                        + base_frame.astype(np.float32) * (1.0 - clamped_opacity)
                    )
                    return np.clip(blended, 0, 255).astype(np.uint8), "MEME"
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

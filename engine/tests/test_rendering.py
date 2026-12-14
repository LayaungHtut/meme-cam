"""Unit tests for image validation, frame normalization, diagnostic bars, and FrameComposer."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from engine.rendering.composer import (
    FrameComposer,
    generate_diagnostic_frame,
    normalize_frame_rgb,
    validate_and_load_image_rgb,
)


def test_validate_and_load_image_rgb(tmp_path: Path) -> None:
    good_png = tmp_path / "meme.png"
    Image.new("RGB", (400, 300), color=(120, 40, 200)).save(good_png, format="PNG")
    arr = validate_and_load_image_rgb(good_png)
    assert arr.shape == (300, 400, 3)
    assert arr.dtype == np.uint8

    # Reject unsupported extension
    bad_ext = tmp_path / "script.exe"
    bad_ext.write_bytes(b"not an image")
    with pytest.raises(ValueError):
        validate_and_load_image_rgb(bad_ext)

    # Reject corrupt image
    corrupt = tmp_path / "corrupt.png"
    corrupt.write_bytes(b"broken bytes")
    with pytest.raises(ValueError):
        validate_and_load_image_rgb(corrupt)


def test_normalize_frame_contain_and_cover() -> None:
    square = np.full((500, 500, 3), 200, dtype=np.uint8)
    contained = normalize_frame_rgb(square, 1280, 720, fit_mode="contain")
    assert contained.shape == (720, 1280, 3)
    # Left border should be letterboxed dark studio color
    assert tuple(contained[360, 10]) == (14, 14, 18)
    # Center should be the meme image
    assert tuple(contained[360, 640]) == (200, 200, 200)

    covered = normalize_frame_rgb(square, 1280, 720, fit_mode="cover")
    assert covered.shape == (720, 1280, 3)
    assert tuple(covered[360, 10]) == (200, 200, 200)


def test_frame_composer_switches_between_live_meme_and_diagnostic(tmp_path: Path) -> None:
    meme_path = tmp_path / "shock.png"
    Image.new("RGB", (640, 360), color=(255, 0, 128)).save(meme_path, format="PNG")

    composer = FrameComposer(width=1280, height=720)
    live = np.full((480, 640, 3), 50, dtype=np.uint8)

    frame, source = composer.compose(live, None, "LIVE_CAMERA", diagnostic_mode=False)
    assert source == "LIVE_CAMERA"
    assert frame.shape == (720, 1280, 3)

    frame_m, source_m = composer.compose(live, str(meme_path), "REACTION_ACTIVE", diagnostic_mode=False)
    assert source_m == "MEME"
    assert frame_m.shape == (720, 1280, 3)
    assert tuple(frame_m[360, 640]) == (255, 0, 128)

    diag, source_d = composer.compose(None, None, "LIVE_CAMERA", diagnostic_mode=True)
    assert source_d == "DIAGNOSTIC_BARS"
    assert diag.shape == (720, 1280, 3)

    bars = generate_diagnostic_frame(1280, 720, frame_index=5)
    assert bars.shape == (720, 1280, 3)

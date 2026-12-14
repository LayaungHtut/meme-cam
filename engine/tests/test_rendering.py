"""Unit tests for image validation, frame normalization, diagnostic bars, and FrameComposer."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from engine.rendering.composer import (
    FrameComposer,
    compute_reaction_transition,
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

    # Default face mode: meme centers on detected face while background stays live webcam
    frame_face, source_face = composer.compose(
        live,
        str(meme_path),
        "REACTION_ACTIVE",
        diagnostic_mode=False,
        face_box=(0.25, 0.5, 0.2, 0.3),
        opacity=1.0,
        scale=1.0,
    )
    assert source_face == "MEME"
    assert frame_face.shape == (720, 1280, 3)
    assert tuple(frame_face[360, 320]) == (255, 0, 128)
    assert tuple(frame_face[360, 1100]) == (50, 50, 50)

    # Fade transition blends meme with live webcam at partial opacity
    frame_fade, _ = composer.compose(
        live,
        str(meme_path),
        "REACTION_ACTIVE",
        diagnostic_mode=False,
        face_box=(0.25, 0.5, 0.2, 0.3),
        opacity=0.5,
        scale=0.95,
    )
    r_fade, g_fade, b_fade = frame_fade[360, 320]
    assert 140 <= int(r_fade) <= 165 and 20 <= int(g_fade) <= 35 and 80 <= int(b_fade) <= 95

    # Corner overlay mode: live webcam stays visible at center, meme card sits in top-right corner
    composer.set_overlay_config(mode="overlay", position="top-right")
    frame_m, source_m = composer.compose(live, str(meme_path), "REACTION_ACTIVE", diagnostic_mode=False)
    assert source_m == "MEME"
    assert frame_m.shape == (720, 1280, 3)
    assert tuple(frame_m[360, 640]) == (50, 50, 50)
    assert tuple(frame_m[120, 1080]) == (255, 0, 128)

    # Switching corner to bottom-left moves the overlay card
    composer.set_overlay_config(position="bottom-left", size=0.35)
    frame_bl, source_bl = composer.compose(live, str(meme_path), "REACTION_ACTIVE", diagnostic_mode=False)
    assert source_bl == "MEME"
    assert tuple(frame_bl[120, 1080]) == (50, 50, 50)
    assert tuple(frame_bl[600, 180]) == (255, 0, 128)

    # Fullscreen mode replaces the entire frame with the meme
    composer.set_overlay_config(mode="fullscreen")
    frame_fs, source_fs = composer.compose(live, str(meme_path), "REACTION_ACTIVE", diagnostic_mode=False)
    assert source_fs == "MEME"
    assert tuple(frame_fs[360, 640]) == (255, 0, 128)

    # Transition curve sanity check
    op0, sc0 = compute_reaction_transition(0, 3000, 3000)
    op_mid, sc_mid = compute_reaction_transition(1000, 2000, 3000)
    op_end, _ = compute_reaction_transition(3000, 0, 3000)
    assert op0 == 0.0 and sc0 < 1.0
    assert op_mid == 1.0 and sc_mid == 1.0
    assert op_end == 0.0

    # Feathered edge mask fades smoothly to 0 at corners and stays 1 at center
    pip = composer.get_meme_pip_card(str(meme_path))
    assert pip is not None
    _, alpha = pip
    assert alpha[0, 0, 0] == 0.0
    assert alpha[alpha.shape[0] // 2, alpha.shape[1] // 2, 0] == 1.0

    diag, source_d = composer.compose(None, None, "LIVE_CAMERA", diagnostic_mode=True)
    assert source_d == "DIAGNOSTIC_BARS"
    assert diag.shape == (720, 1280, 3)

    bars = generate_diagnostic_frame(1280, 720, frame_index=5)
    assert bars.shape == (720, 1280, 3)

"""Integration test verifying MediaPipe Face Landmarker model loads and runs inference."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from engine.detection.face_detector import MediaPipeFaceDetector


def test_mediapipe_face_landmarker_loads_and_runs() -> None:
    model_path = Path("D:/meme_camera/assets/models/face_landmarker.task")
    assert model_path.exists(), "face_landmarker.task must exist in assets/models/"

    detector = MediaPipeFaceDetector(model_path=model_path)
    assert detector.initialize() is True
    assert detector.is_ready is True

    try:
        # Run inference on a blank synthetic RGB frame (should cleanly return face_detected=False)
        blank = np.zeros((360, 640, 3), dtype=np.uint8)
        result = detector.detect(blank, timestamp_ms=100)
        assert result.model_ready is True
        assert result.face_detected is False
        assert result.error is None
        assert result.inference_ms >= 0.0
    finally:
        detector.close()

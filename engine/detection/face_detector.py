"""MediaPipe Face Landmarker wrapper extracting facial blendshapes and head yaw."""

from __future__ import annotations

import logging
import math
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from engine.config import MEDIAPIPE_FACE_LANDMARKER_URL, get_model_path

logger = logging.getLogger(__name__)


@dataclass
class FaceDetectionResult:
    face_detected: bool
    blendshapes: dict[str, float]
    head_yaw_deg: float
    inference_ms: float
    model_ready: bool
    face_box: Optional[tuple[float, float, float, float]] = None  # normalized (cx, cy, w, h)
    error: Optional[str] = None


def download_face_landmarker_model(target_path: Optional[Path] = None) -> Path:
    """Download the official Apache-2.0 MediaPipe Face Landmarker .task bundle locally."""
    dest = target_path or get_model_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(".task.download")
    urllib.request.urlretrieve(MEDIAPIPE_FACE_LANDMARKER_URL, tmp_path)
    tmp_path.replace(dest)
    return dest


class MediaPipeFaceDetector:
    """Local MediaPipe Face Landmarker detector running on downscaled RGB frames."""

    def __init__(self, model_path: Optional[Path] = None, max_width: int = 640) -> None:
        self._model_path = model_path or get_model_path()
        self._max_width = max_width
        self._landmarker = None
        self._mp = None
        self._last_error: Optional[str] = None
        self._last_timestamp_ms: int = 0

    @property
    def model_path(self) -> Path:
        return self._model_path

    @property
    def is_ready(self) -> bool:
        return self._landmarker is not None

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error

    def initialize(self) -> bool:
        self.close()
        if not self._model_path.exists():
            self._last_error = (
                f"Face Landmarker model missing at {self._model_path}. "
                "Run scripts/download_model.ps1 or click Download Model in Expression Lab."
            )
            return False

        try:
            import mediapipe as mp  # type: ignore

            self._mp = mp
            base_options = mp.tasks.BaseOptions(model_asset_path=str(self._model_path))
            options = mp.tasks.vision.FaceLandmarkerOptions(
                base_options=base_options,
                running_mode=mp.tasks.vision.RunningMode.VIDEO,
                output_face_blendshapes=True,
                output_facial_transformation_matrixes=True,
                num_faces=1,
            )
            self._landmarker = mp.tasks.vision.FaceLandmarker.create_from_options(options)
            self._last_error = None
            logger.info("MediaPipe Face Landmarker initialized from %s", self._model_path)
            return True
        except Exception as exc:
            self._last_error = f"Failed to initialize MediaPipe Face Landmarker: {exc}"
            logger.exception("MediaPipe initialization error")
            self._landmarker = None
            return False

    def close(self) -> None:
        if self._landmarker is not None:
            try:
                self._landmarker.close()
            except Exception:
                logger.exception("Error closing MediaPipe FaceLandmarker")
            self._landmarker = None

    def detect(self, frame_rgb: np.ndarray, timestamp_ms: int) -> FaceDetectionResult:
        if self._landmarker is None or self._mp is None:
            return FaceDetectionResult(
                face_detected=False,
                blendshapes={},
                head_yaw_deg=0.0,
                inference_ms=0.0,
                model_ready=False,
                error=self._last_error,
            )

        import time

        t0 = time.perf_counter()
        # Downscale for fast CPU inference
        h, w = frame_rgb.shape[:2]
        if w > self._max_width:
            scale = self._max_width / float(w)
            resized = cv2.resize(
                frame_rgb,
                (self._max_width, max(1, int(h * scale))),
                interpolation=cv2.INTER_AREA,
            )
        else:
            resized = frame_rgb

        # MediaPipe VIDEO mode requires strictly increasing timestamps
        if timestamp_ms <= self._last_timestamp_ms:
            timestamp_ms = self._last_timestamp_ms + 1
        self._last_timestamp_ms = timestamp_ms

        try:
            mp_image = self._mp.Image(
                image_format=self._mp.ImageFormat.SRGB,
                data=np.ascontiguousarray(resized),
            )
            result = self._landmarker.detect_for_video(mp_image, timestamp_ms)
            inference_ms = (time.perf_counter() - t0) * 1000.0

            if not result.face_blendshapes:
                return FaceDetectionResult(
                    face_detected=False,
                    blendshapes={},
                    head_yaw_deg=0.0,
                    inference_ms=round(inference_ms, 2),
                    model_ready=True,
                )

            blendshapes = {
                cat.category_name: round(float(cat.score), 4)
                for cat in result.face_blendshapes[0]
            }

            yaw_deg = 0.0
            if result.facial_transformation_matrixes:
                mat = np.asarray(result.facial_transformation_matrixes[0], dtype=np.float64)
                if mat.shape[0] >= 3 and mat.shape[1] >= 3:
                    # Approximate yaw from rotation matrix R[0, 2]
                    yaw_deg = math.degrees(math.asin(max(-1.0, min(1.0, float(mat[0, 2])))))

            face_box: Optional[tuple[float, float, float, float]] = None
            if result.face_landmarks and result.face_landmarks[0]:
                xs = [lm.x for lm in result.face_landmarks[0]]
                ys = [lm.y for lm in result.face_landmarks[0]]
                min_x = max(0.0, min(1.0, min(xs)))
                max_x = max(0.0, min(1.0, max(xs)))
                min_y = max(0.0, min(1.0, min(ys)))
                max_y = max(0.0, min(1.0, max(ys)))
                bw = max(0.05, max_x - min_x)
                bh = max(0.05, max_y - min_y)
                cx = (min_x + max_x) * 0.5
                cy = (min_y + max_y) * 0.5
                face_box = (cx, cy, bw, bh)

            return FaceDetectionResult(
                face_detected=True,
                blendshapes=blendshapes,
                head_yaw_deg=round(yaw_deg, 2),
                inference_ms=round(inference_ms, 2),
                model_ready=True,
                face_box=face_box,
            )
        except Exception as exc:
            self._last_error = f"Detection error: {exc}"
            logger.exception("MediaPipe detect_for_video failed")
            return FaceDetectionResult(
                face_detected=False,
                blendshapes={},
                head_yaw_deg=0.0,
                inference_ms=0.0,
                model_ready=True,
                error=self._last_error,
            )

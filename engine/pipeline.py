"""Core MemeCam processing pipeline orchestrating capture, detection, reactions, composition, and vcam."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Optional

from engine.camera.capture import CameraCapture, enumerate_cameras
from engine.camera.frame_buffer import LatestFrameBuffer
from engine.camera.virtual_camera import (
    DiagnosticSinkBackend,
    PyVirtualCamBackend,
    VirtualCameraBackend,
)
from engine.camera.unity_capture_native import UnityCaptureSharedMemBackend
from engine.config import (
    DEFAULT_COOLDOWN_MS,
    DEFAULT_DURATION_MS,
    DEFAULT_FPS,
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    ENGINE_VERSION,
)
from engine.detection.expressions import ExpressionAnalyzer
from engine.detection.face_detector import (
    FaceDetectionResult,
    MediaPipeFaceDetector,
    download_face_landmarker_model,
)
from engine.ipc.hotkeys import GlobalHotkeyManager
from engine.ipc.preview_server import PreviewFrameStore
from engine.ipc.protocol import (
    EVENT_CAMERA_CONNECTED,
    EVENT_CAMERA_DISCONNECTED,
    EVENT_DETECTION_UPDATE,
    EVENT_ENGINE_ERROR,
    EVENT_FPS_UPDATE,
    EVENT_REACTION_FINISHED,
    EVENT_REACTION_STARTED,
    EVENT_SETTINGS_UPDATED,
    EVENT_VIRTUAL_CAMERA_ERROR,
    EVENT_VIRTUAL_CAMERA_READY,
)
from engine.reactions.manager import ActiveReaction, EngineState, ReactionManager
from engine.rendering.composer import FrameComposer, compute_reaction_transition
from engine.storage.database import MemeCamDatabase
from engine.storage.meme_store import (
    ensure_starter_memes,
    import_meme_from_base64,
    import_meme_from_path,
)

logger = logging.getLogger(__name__)


class MemeCamPipeline:
    """Coordinates all local threads with non-blocking frame handoff."""

    def __init__(
        self,
        db: Optional[MemeCamDatabase] = None,
        vcam_backend: Optional[VirtualCameraBackend] = None,
        event_sink: Optional[Callable[[str, dict[str, Any]], None]] = None,
        enable_hotkeys: bool = True,
    ) -> None:
        self.db = db or MemeCamDatabase()
        ensure_starter_memes(self.db)

        self._event_sink = event_sink
        self._enable_hotkeys = enable_hotkeys

        self.frame_buffer = LatestFrameBuffer()
        self.preview_store = PreviewFrameStore(max_width=640, jpeg_quality=75)

        settings = self.db.get_settings()
        self.output_width = int(settings.get("output_width", DEFAULT_WIDTH))
        self.output_height = int(settings.get("output_height", DEFAULT_HEIGHT))
        self.output_fps = max(10, min(60, int(settings.get("output_fps", DEFAULT_FPS))))
        self.camera_index = int(settings.get("camera_index", 0))
        self.virtual_camera_preference = settings.get("virtual_camera_backend", "auto")
        self.diagnostic_mode = settings.get("diagnostic_mode", "false").lower() == "true"

        self.composer = FrameComposer(
            width=self.output_width,
            height=self.output_height,
            overlay_mode=settings.get("meme_display_mode", "face"),
            overlay_position=settings.get("overlay_position", "top-right"),
            overlay_size=float(settings.get("overlay_size", "0.32")),
        )
        self.reactions = ReactionManager(
            on_reaction_started=self._handle_reaction_started,
            on_reaction_finished=self._handle_reaction_finished,
        )
        self.reactions.set_auto_detection(
            settings.get("auto_detection_enabled", "true").lower() == "true"
        )

        self.analyzer = ExpressionAnalyzer(
            sensitivity_multiplier=float(settings.get("expression_sensitivity", "1.0"))
        )
        self.analyzer.update_configs(self.db.get_expression_configs())

        self.detector = MediaPipeFaceDetector()
        self.detector.initialize()

        self.capture = CameraCapture(
            frame_buffer=self.frame_buffer,
            on_status_change=self._handle_camera_status_change,
        )

        self._vcam_lock = threading.Lock()
        self._real_vcam: VirtualCameraBackend = vcam_backend or PyVirtualCamBackend()
        self._unity_native_vcam = UnityCaptureSharedMemBackend(cap_num=0)
        self._diag_vcam = DiagnosticSinkBackend()
        self._active_vcam: VirtualCameraBackend = self._real_vcam

        self._hotkeys = GlobalHotkeyManager(on_action=self._handle_hotkey_action)

        self._stop_event = threading.Event()
        self._output_thread: Optional[threading.Thread] = None
        self._detection_thread: Optional[threading.Thread] = None

        self._output_fps_actual: float = 0.0
        self._output_source: str = "STATUS_CARD"
        self._latest_detection: dict[str, Any] = {
            "face_detected": False,
            "model_ready": self.detector.is_ready,
            "model_error": self.detector.last_error,
            "blendshapes": {},
            "scores": {},
            "top_expression": None,
            "top_score": 0.0,
            "head_yaw_deg": 0.0,
            "inference_ms": 0.0,
            "persistence_progress": {},
            "neutral_calibrated": False,
        }
        self._expr_round_robin: dict[str, int] = {}
        self._face_box_lock = threading.Lock()
        self._smoothed_face_box: Optional[tuple[float, float, float, float]] = None
        self._last_face_seen_at: float = 0.0

    def _emit(self, event_type: str, payload: dict[str, Any]) -> None:
        if self._event_sink:
            try:
                self._event_sink(event_type, payload)
            except Exception:
                logger.exception("Error in pipeline event_sink for %s", event_type)

    # ---------------- Lifecycle ----------------

    def start(self) -> None:
        self._stop_event.clear()
        if self._enable_hotkeys:
            self._hotkeys.register_hotkeys(self.db.list_hotkeys())

        self._output_thread = threading.Thread(
            target=self._output_loop,
            name="memecam-output",
            daemon=True,
        )
        self._output_thread.start()

        self._detection_thread = threading.Thread(
            target=self._detection_loop,
            name="memecam-detection",
            daemon=True,
        )
        self._detection_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._hotkeys.stop()
        self.capture.stop()
        if self._output_thread and self._output_thread.is_alive():
            self._output_thread.join(timeout=3.0)
        if self._detection_thread and self._detection_thread.is_alive():
            self._detection_thread.join(timeout=3.0)
        with self._vcam_lock:
            self._real_vcam.disconnect()
            self._unity_native_vcam.disconnect()
            self._diag_vcam.disconnect()
        self.detector.close()
        self.db.close()

    # ---------------- Callbacks ----------------

    def _handle_camera_status_change(self, status: str, error: Optional[str]) -> None:
        self.reactions.set_camera_health(status, error)
        if status == "CONNECTED":
            self._emit(EVENT_CAMERA_CONNECTED, self.capture.get_status_dict())
        elif status in ("DISCONNECTED", "ERROR", "RECOVERING"):
            self._emit(EVENT_CAMERA_DISCONNECTED, self.capture.get_status_dict())

    def _handle_reaction_started(self, reaction: ActiveReaction) -> None:
        self.db.record_reaction(
            meme_id=reaction.meme_id,
            meme_name=reaction.meme_name,
            trigger_source=reaction.source.value,
            expression_name=reaction.expression_name,
        )
        self._emit(
            EVENT_REACTION_STARTED,
            {
                "reaction": reaction.to_dict(time.monotonic()),
                "state": self.reactions.state.value,
            },
        )

    def _handle_reaction_finished(self, reaction: ActiveReaction, reason: str) -> None:
        self._emit(
            EVENT_REACTION_FINISHED,
            {
                "meme_id": reaction.meme_id,
                "meme_name": reaction.meme_name,
                "reason": reason,
                "state": self.reactions.state.value,
            },
        )

    def _handle_hotkey_action(self, action: str, meme_id: Optional[str]) -> None:
        if action == "EMERGENCY_RESTORE":
            self.emergency_restore()
        elif action == "TOGGLE_AUTO_DETECTION":
            self.set_auto_detection(not self.reactions.auto_detection_enabled)
        elif action == "TOGGLE_PAUSE":
            self.toggle_pause()
        elif action.startswith("MEME_SLOT_"):
            if meme_id:
                self.trigger_manual_meme(meme_id)
            else:
                # Fallback to Nth enabled meme if slot not explicitly bound
                try:
                    slot_idx = int(action.split("_")[-1]) - 1
                    memes = [m for m in self.db.list_memes() if m["enabled"]]
                    if 0 <= slot_idx < len(memes):
                        self.trigger_manual_meme(memes[slot_idx]["id"])
                except Exception:
                    pass

    # ---------------- Worker Loops ----------------

    def _output_loop(self) -> None:
        fps_window: list[float] = []
        last_fps_emit = time.monotonic()

        while not self._stop_event.is_set():
            loop_start = time.monotonic()
            state, active_reaction = self.reactions.tick()

            packet = self.frame_buffer.get_latest()
            live_rgb = packet.frame_rgb if packet is not None else None
            active_meme_path = active_reaction.file_path if active_reaction else None

            opacity = 1.0
            scale = 1.0
            if active_reaction is not None:
                elapsed_ms = (loop_start - active_reaction.started_at) * 1000.0
                remaining_ms = active_reaction.remaining_ms(loop_start)
                opacity, scale = compute_reaction_transition(
                    elapsed_ms=elapsed_ms,
                    remaining_ms=remaining_ms,
                    duration_ms=active_reaction.duration_ms,
                )

            with self._face_box_lock:
                face_box = (
                    self._smoothed_face_box
                    if (self._smoothed_face_box is not None and (loop_start - self._last_face_seen_at) <= 1.5)
                    else None
                )

            composed_rgb, source_label = self.composer.compose(
                live_frame_rgb=live_rgb,
                active_meme_path=active_meme_path,
                state=state.value,
                diagnostic_mode=self.diagnostic_mode,
                error_detail=self.capture.last_error,
                face_box=face_box,
                opacity=opacity,
                scale=scale,
            )
            self._output_source = source_label

            # Push to virtual camera if connected
            with self._vcam_lock:
                vcam = self._active_vcam
                if vcam.get_status().connected:
                    vcam.send_frame(composed_rgb)

            # Update throttled UI preview buffer (~20 FPS max)
            self.preview_store.update_from_rgb(composed_rgb, min_interval_sec=0.05)

            now = time.monotonic()
            fps_window.append(now)
            cutoff = now - 2.0
            while fps_window and fps_window[0] < cutoff:
                fps_window.pop(0)
            if len(fps_window) >= 2:
                span = fps_window[-1] - fps_window[0]
                if span > 0:
                    self._output_fps_actual = round((len(fps_window) - 1) / span, 1)

            if now - last_fps_emit >= 0.5:
                last_fps_emit = now
                self._emit(
                    EVENT_FPS_UPDATE,
                    {
                        "capture_fps": self.frame_buffer.get_fps(),
                        "output_fps": self._output_fps_actual,
                        "output_source": self._output_source,
                        "reaction_snapshot": self.reactions.get_snapshot(),
                    },
                )

            target_period = 1.0 / float(max(10, self.output_fps))
            elapsed = time.monotonic() - loop_start
            sleep_time = target_period - elapsed
            if sleep_time > 0.001:
                self._stop_event.wait(sleep_time)

    def _detection_loop(self) -> None:
        last_frame_id = -1
        last_emit = 0.0
        min_period = 1.0 / 15.0  # ~15 Hz max detection cadence

        while not self._stop_event.is_set():
            t0 = time.monotonic()
            packet = self.frame_buffer.get_latest()

            if packet is not None and packet.frame_id != last_frame_id:
                last_frame_id = packet.frame_id
                timestamp_ms = int(t0 * 1000.0)
                det: FaceDetectionResult = self.detector.detect(packet.frame_rgb, timestamp_ms)

                if det.face_detected:
                    if det.face_box is not None:
                        with self._face_box_lock:
                            if self._smoothed_face_box is None:
                                self._smoothed_face_box = det.face_box
                            else:
                                a = 0.35
                                px, py, pw, ph = self._smoothed_face_box
                                nx, ny, nw, nh = det.face_box
                                self._smoothed_face_box = (
                                    px + a * (nx - px),
                                    py + a * (ny - py),
                                    pw + a * (nw - pw),
                                    ph + a * (nh - ph),
                                )
                            self._last_face_seen_at = t0

                    evaluation = self.analyzer.evaluate(
                        det.blendshapes, head_yaw_deg=det.head_yaw_deg
                    )
                    if (
                        evaluation.triggered_expression
                        and self.reactions.auto_detection_enabled
                        and self.reactions.state == EngineState.LIVE_CAMERA
                    ):
                        self._trigger_expression_meme(evaluation.triggered_expression)

                    self._latest_detection = {
                        "face_detected": True,
                        "model_ready": det.model_ready,
                        "model_error": det.error,
                        "blendshapes": det.blendshapes,
                        "scores": evaluation.scores,
                        "top_expression": evaluation.top_expression,
                        "top_score": evaluation.top_score,
                        "head_yaw_deg": det.head_yaw_deg,
                        "inference_ms": det.inference_ms,
                        "persistence_progress": evaluation.persistence_progress,
                        "neutral_calibrated": self.analyzer.has_neutral_baseline,
                    }
                else:
                    self._latest_detection = {
                        "face_detected": False,
                        "model_ready": det.model_ready,
                        "model_error": det.error,
                        "blendshapes": {},
                        "scores": {},
                        "top_expression": None,
                        "top_score": 0.0,
                        "head_yaw_deg": 0.0,
                        "inference_ms": det.inference_ms,
                        "persistence_progress": {},
                        "neutral_calibrated": self.analyzer.has_neutral_baseline,
                    }

                if t0 - last_emit >= 0.15:
                    last_emit = t0
                    self._emit(EVENT_DETECTION_UPDATE, self._latest_detection)
            else:
                if t0 - last_emit >= 1.0:
                    last_emit = t0
                    self._latest_detection["model_ready"] = self.detector.is_ready
                    self._latest_detection["model_error"] = self.detector.last_error
                    self._emit(EVENT_DETECTION_UPDATE, self._latest_detection)

            elapsed = time.monotonic() - t0
            wait_s = max(0.01, min_period - elapsed)
            self._stop_event.wait(wait_s)

    def _trigger_expression_meme(self, expression_name: str) -> bool:
        triggers = self.db.get_triggers_for_expression(expression_name)
        if not triggers:
            return False
        # Round-robin across multiple memes mapped to the same expression
        idx = self._expr_round_robin.get(expression_name, 0) % len(triggers)
        self._expr_round_robin[expression_name] = idx + 1
        chosen = triggers[idx]
        return self.reactions.trigger_automatic(
            expression_name=expression_name,
            meme_id=chosen["meme_id"],
            meme_name=chosen["meme_name"],
            file_path=chosen["file_path"],
            duration_ms=int(chosen["duration_ms"]),
            cooldown_ms=int(chosen["cooldown_ms"]),
        )

    # ---------------- Public Control API ----------------

    def list_cameras(self) -> list[dict]:
        return [c.to_dict() for c in enumerate_cameras()]

    def start_camera(
        self,
        camera_index: Optional[int] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
        fps: Optional[int] = None,
    ) -> dict:
        if camera_index is not None:
            self.camera_index = int(camera_index)
        if width is not None and height is not None:
            self.output_width = int(width)
            self.output_height = int(height)
            self.composer.set_dimensions(self.output_width, self.output_height)
        if fps is not None:
            self.output_fps = max(10, min(60, int(fps)))

        self.db.update_settings(
            {
                "camera_index": self.camera_index,
                "output_width": self.output_width,
                "output_height": self.output_height,
                "output_fps": self.output_fps,
            }
        )
        self.capture.start(
            camera_index=self.camera_index,
            width=self.output_width,
            height=self.output_height,
            fps=self.output_fps,
        )
        return self.capture.get_status_dict()

    def stop_camera(self) -> dict:
        self.capture.stop()
        return self.capture.get_status_dict()

    def discover_virtual_cameras(self) -> list[dict]:
        devices = self._unity_native_vcam.discover_devices()
        devices.extend(self._real_vcam.discover_devices())
        devices.extend(self._diag_vcam.discover_devices())
        return devices

    def connect_virtual_camera(self, preferred_backend: Optional[str] = None) -> dict:
        backend = preferred_backend or self.virtual_camera_preference
        self.virtual_camera_preference = backend
        self.db.update_settings({"virtual_camera_backend": backend})

        with self._vcam_lock:
            self._real_vcam.disconnect()
            self._unity_native_vcam.disconnect()
            self._diag_vcam.disconnect()

            if backend == "diagnostic":
                self._active_vcam = self._diag_vcam
                ok = self._active_vcam.connect(
                    width=self.output_width,
                    height=self.output_height,
                    fps=self.output_fps,
                    preferred_backend=backend,
                )
            elif backend == "unitycapture_native":
                self._active_vcam = self._unity_native_vcam
                ok = self._active_vcam.connect(
                    width=self.output_width,
                    height=self.output_height,
                    fps=self.output_fps,
                    preferred_backend=backend,
                )
            elif backend == "auto":
                if self._unity_native_vcam.connect(
                    width=self.output_width,
                    height=self.output_height,
                    fps=self.output_fps,
                    preferred_backend="unitycapture_native",
                ):
                    self._active_vcam = self._unity_native_vcam
                    ok = True
                else:
                    self._active_vcam = self._real_vcam
                    ok = self._active_vcam.connect(
                        width=self.output_width,
                        height=self.output_height,
                        fps=self.output_fps,
                        preferred_backend="auto",
                    )
            else:
                self._active_vcam = self._real_vcam
                ok = self._active_vcam.connect(
                    width=self.output_width,
                    height=self.output_height,
                    fps=self.output_fps,
                    preferred_backend=backend,
                )
            status = self._active_vcam.get_status().to_dict()

        if ok:
            self._emit(EVENT_VIRTUAL_CAMERA_READY, status)
        else:
            self._emit(EVENT_VIRTUAL_CAMERA_ERROR, status)
        return status

    def disconnect_virtual_camera(self) -> dict:
        with self._vcam_lock:
            self._active_vcam.disconnect()
            status = self._active_vcam.get_status().to_dict()
        self._emit(EVENT_VIRTUAL_CAMERA_READY, status)
        return status

    def trigger_manual_meme(self, meme_id: str, duration_ms: Optional[int] = None) -> bool:
        meme = self.db.get_meme(meme_id)
        if not meme:
            self._emit(EVENT_ENGINE_ERROR, {"message": f"Meme not found: {meme_id}"})
            return False
        settings = self.db.get_settings()
        dur = int(duration_ms or settings.get("default_duration_ms", DEFAULT_DURATION_MS))
        return self.reactions.trigger_manual(
            meme_id=meme["id"],
            meme_name=meme["name"],
            file_path=meme["file_path"],
            duration_ms=dur,
        )

    def emergency_restore(self) -> bool:
        return self.reactions.emergency_restore()

    def set_auto_detection(self, enabled: bool) -> bool:
        val = self.reactions.set_auto_detection(enabled)
        self.db.update_settings({"auto_detection_enabled": val})
        self._emit(EVENT_SETTINGS_UPDATED, self.db.get_settings())
        return val

    def toggle_pause(self) -> str:
        return self.reactions.toggle_pause().value

    def set_diagnostic_mode(self, enabled: bool) -> bool:
        self.diagnostic_mode = bool(enabled)
        self.db.update_settings({"diagnostic_mode": self.diagnostic_mode})
        self._emit(EVENT_SETTINGS_UPDATED, self.db.get_settings())
        return self.diagnostic_mode

    def import_meme(
        self,
        name: str,
        file_path: Optional[str] = None,
        filename: Optional[str] = None,
        data_base64: Optional[str] = None,
    ) -> dict:
        if file_path:
            stored_path, mime = import_meme_from_path(file_path)
        elif filename and data_base64:
            stored_path, mime = import_meme_from_base64(filename, data_base64)
        else:
            raise ValueError("Provide either 'file_path' or ('filename' and 'data_base64').")
        return self.db.create_meme(name=name, file_path=str(stored_path), mime_type=mime)

    def update_meme(self, meme_id: str, name: Optional[str] = None, enabled: Optional[bool] = None) -> Optional[dict]:
        return self.db.update_meme(meme_id=meme_id, name=name, enabled=enabled)

    def delete_meme(self, meme_id: str) -> bool:
        file_path = self.db.delete_meme(meme_id)
        if file_path is None:
            return False
        self.composer.invalidate_cache(file_path)
        if self._enable_hotkeys:
            self._hotkeys.register_hotkeys(self.db.list_hotkeys())
        return True

    def upsert_trigger(
        self,
        meme_id: str,
        expression_id: str,
        duration_ms: int = DEFAULT_DURATION_MS,
        cooldown_ms: int = DEFAULT_COOLDOWN_MS,
        priority: int = 1,
    ) -> dict:
        return self.db.upsert_meme_trigger(
            meme_id=meme_id,
            expression_name_or_id=expression_id,
            duration_ms=duration_ms,
            cooldown_ms=cooldown_ms,
            priority=priority,
        )

    def delete_trigger(self, trigger_id: str) -> bool:
        return self.db.delete_meme_trigger(trigger_id)

    def update_expression(self, payload: dict) -> Optional[dict]:
        updated = self.db.update_expression(
            expression_id=payload["expression_id"],
            enabled=payload.get("enabled"),
            threshold=payload.get("threshold"),
            persistence_ms=payload.get("persistence_ms"),
            release_threshold=payload.get("release_threshold"),
        )
        self.analyzer.update_configs(self.db.get_expression_configs())
        return updated

    def calibrate_neutral_face(self, reset: bool = False) -> bool:
        if reset:
            self.analyzer.clear_neutral_baseline()
            self._latest_detection["neutral_calibrated"] = False
            return False
        blendshapes = self._latest_detection.get("blendshapes") or {}
        if blendshapes:
            self.analyzer.set_neutral_baseline(blendshapes)
            self._latest_detection["neutral_calibrated"] = True
            return True
        return False

    def update_hotkey(self, payload: dict) -> dict:
        updated = self.db.update_hotkey(
            hotkey_id=payload["hotkey_id"],
            key_combination=payload.get("key_combination"),
            meme_id=payload.get("meme_id"),
            clear_meme=bool(payload.get("clear_meme", False)),
            enabled=payload.get("enabled"),
        )
        if self._enable_hotkeys:
            self._hotkeys.register_hotkeys(self.db.list_hotkeys())
        return updated

    def update_settings(self, updates: dict[str, Any]) -> dict[str, str]:
        merged = self.db.update_settings(updates)
        if "output_width" in updates or "output_height" in updates:
            self.output_width = int(merged.get("output_width", DEFAULT_WIDTH))
            self.output_height = int(merged.get("output_height", DEFAULT_HEIGHT))
            self.composer.set_dimensions(self.output_width, self.output_height)
        if "output_fps" in updates:
            self.output_fps = max(10, min(60, int(merged.get("output_fps", DEFAULT_FPS))))
        if "expression_sensitivity" in updates:
            self.analyzer.set_sensitivity(float(merged.get("expression_sensitivity", "1.0")))
        if "auto_detection_enabled" in updates:
            self.reactions.set_auto_detection(
                merged.get("auto_detection_enabled", "true").lower() == "true"
            )
        if "diagnostic_mode" in updates:
            self.diagnostic_mode = merged.get("diagnostic_mode", "false").lower() == "true"
        if "virtual_camera_backend" in updates:
            self.virtual_camera_preference = merged.get("virtual_camera_backend", "auto")
        if any(k in updates for k in ("meme_display_mode", "overlay_position", "overlay_size")):
            self.composer.set_overlay_config(
                mode=merged.get("meme_display_mode", "face"),
                position=merged.get("overlay_position", "top-right"),
                size=float(merged.get("overlay_size", "0.32")),
            )
        self._emit(EVENT_SETTINGS_UPDATED, merged)
        return merged

    def download_model(self) -> dict:
        path = download_face_landmarker_model(self.detector.model_path)
        ready = self.detector.initialize()
        return {
            "model_path": str(path),
            "model_ready": ready,
            "error": self.detector.last_error,
        }

    def get_diagnostics(self) -> dict:
        with self._vcam_lock:
            vcam_diag = self._active_vcam.get_diagnostics()
        return {
            "engine_version": ENGINE_VERSION,
            "db_path": str(self.db.db_path),
            "model_path": str(self.detector.model_path),
            "model_ready": self.detector.is_ready,
            "model_error": self.detector.last_error,
            "hotkeys_running": self._hotkeys.is_running,
            "hotkeys_error": self._hotkeys.last_error,
            "camera": self.capture.get_status_dict(),
            "virtual_camera": vcam_diag,
            "output_fps": self._output_fps_actual,
            "output_source": self._output_source,
        }

    def get_full_state(self) -> dict:
        with self._vcam_lock:
            vcam_status = self._active_vcam.get_status().to_dict()
        return {
            "engine_version": ENGINE_VERSION,
            "camera": self.capture.get_status_dict(),
            "virtual_camera": vcam_status,
            "reaction": self.reactions.get_snapshot(),
            "detection": self._latest_detection,
            "output_fps": self._output_fps_actual,
            "output_source": self._output_source,
            "diagnostic_mode": self.diagnostic_mode,
            "memes": self.db.list_memes(),
            "expressions": self.db.list_expressions(),
            "hotkeys": self.db.list_hotkeys(),
            "settings": self.db.get_settings(),
            "recent_reactions": self.db.list_recent_reactions(limit=15),
        }

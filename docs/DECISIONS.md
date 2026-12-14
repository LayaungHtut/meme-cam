# MemeCam — Architecture Decisions

## ADR-001: Python 3.11 for Computer Vision & Video Engine
- **Decision:** Use Python 3.11 (via `uv` managed interpreter `3.11.17`) for the local processing engine (`engine/`).
- **Context:** System default Python is 3.13.15, which lacks official prebuilt Windows wheels for MediaPipe Tasks API. Python 3.11 has mature, verified prebuilt wheels for `mediapipe`, `opencv-python`, `numpy`, `pyvirtualcam`, `websockets`, and `pynput`.
- **Consequence:** Engine virtual environment is created with `uv venv --python 3.11`.

## ADR-002: Replaceable Virtual Camera Adapter (`VirtualCameraBackend`)
- **Decision:** Abstract virtual camera output behind `VirtualCameraBackend` (`engine/camera/virtual_camera.py`) with `PyVirtualCamBackend` as the primary implementation supporting `auto`, `obs`, and `unitycapture` backends, plus a `DiagnosticSinkBackend` for headless/driverless CI and self-tests (clearly labeled as diagnostic, never presented as a real Windows virtual camera).
- **Context:** `pyvirtualcam` does not install a Windows kernel/DirectShow driver; it feeds frames into OBS Virtual Camera or Unity Capture. Separating the adapter allows future replacement with a permissive MIT UnityCapture shared-memory writer if GPLv2 copyleft needs to be avoided.

## ADR-003: Authenticated Loopback WebSocket + Local MJPEG Preview
- **Decision:** Use a `127.0.0.1`-bound WebSocket server (`websockets`) with a per-launch cryptographically random bearer token (`MEMECAM_IPC_TOKEN`) for all control commands and low-frequency status events (`ENGINE_READY`, `DETECTION_UPDATE`, `REACTION_STARTED`, `FPS_UPDATE`, etc.).
- **Preview transport:** Serve a separate lightweight, token-authenticated localhost HTTP MJPEG/snapshot endpoint (or throttled JPEG preview frame over a dedicated preview channel at 15–20 FPS max, 640x360) so the UI displays a smooth live preview without saturating the JSON control channel or blocking the 30 FPS virtual camera output thread.
- **Security:** Bound strictly to `127.0.0.1`. Unauthenticated connections are rejected immediately. No video or face data ever leaves the machine.

## ADR-004: Decoupled Multi-Threaded Video Pipeline
- **Decision:** Separate the engine into four non-blocking concerns:
  1. **Capture Thread:** Reads frames from OpenCV (`CAP_DSHOW` on Windows) into a bounded 1-slot `LatestFrameBuffer` (drop-oldest, zero queue growth).
  2. **Detection Worker Thread:** Polls the latest frame at a configurable cadence (default ~15 Hz, downscaled to max 640px width), runs MediaPipe Face Landmarker with blendshapes, and feeds `ExpressionAnalyzer` -> `ReactionManager`.
  3. **Output / Composer Thread:** Runs on a monotonic 30 FPS pacing loop. Reads the active state from `ReactionManager` (`LIVE_CAMERA` vs `REACTION_ACTIVE` vs `PAUSED` vs `RECOVERING`/`ERROR`), composes either the latest live camera frame or the cached, aspect-fitted meme frame (or diagnostic color bars), normalizes to `1280x720 RGB`, and writes to `VirtualCameraBackend.send_frame()`.
  4. **Asyncio IPC & Hotkey Loop:** Serves UI commands, broadcasts throttled status/telemetry, and listens for global hotkeys.
- **Consequence:** Slow face detection never stalls virtual camera output, and meme activation never closes or reopens the physical webcam.

## ADR-005: Tauri 2 Desktop Shell + Browser Dev Fallback
- **Decision:** Build the desktop frontend in `apps/desktop/` with React 19 + TypeScript + Vite + Tailwind CSS + Lucide icons, wrapped in a Tauri 2 Rust shell (`apps/desktop/src-tauri/`).
- **Context:** Rust (`rustc`/`cargo`) is not currently installed in the local workspace environment. By keeping all backend communication over the authenticated local WebSocket IPC (with Tauri sidecar spawning in `src-tauri/src/lib.rs` and an equivalent `scripts/run_dev.ps1` launcher for Vite + Python engine), the full application can be developed, run, and tested immediately on Windows, while remaining 100% ready for `cargo tauri build` once Rust is installed.

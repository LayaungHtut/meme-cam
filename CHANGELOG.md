# Changelog

## [0.1.0] - 2026-12-14
### Added
- **Phase 0**: Workspace inspection, open-source research, `LICENSE_AUDIT.md`, `THIRD_PARTY_NOTICES.md`, `SYSTEM_ARCHITECTURE.md`, `PRODUCT_REQUIREMENTS.md`, `IMPLEMENTATION_ROADMAP.md`, `TESTING_STRATEGY.md`, `AGENTS.md`, and `docs/DECISIONS.md`.
- **Engine (`engine/`)**:
  - OpenCV `CAP_DSHOW` capture thread with automatic reconnection and 1-slot `LatestFrameBuffer`.
  - Replaceable `VirtualCameraBackend` with pure-Python Win32 `ctypes` `UnityCaptureSharedMemBackend` (MIT-compatible & Windows Smart App Control safe), `PyVirtualCamBackend` (`obs`/`unitycapture`), and `DiagnosticSinkBackend`.
  - MediaPipe Face Landmarker (`face_landmarker.task`) integration with configurable heuristic scoring (`SURPRISE`, `LAUGHING`, `SADNESS`, `ANGER`, `SUSPICIOUS`), persistence debouncing, and neutral hysteresis.
  - `ReactionManager` monotonic state machine (`LIVE_CAMERA`, `REACTION_ACTIVE`, `PAUSED`, `RECOVERING`, `ERROR`) with strict trigger priority.
  - `FrameComposer` with meme caching, aspect-fit normalization, and SMPTE diagnostic color bars.
  - SQLite database with versioned migrations and safe local image import/validation + royalty-free starter memes.
  - Authenticated `127.0.0.1` WebSocket IPC server, HTTP MJPEG/thumbnail preview server, and `pynput` global hotkeys.
- **Desktop UI (`apps/desktop/`)**:
  - React 19 + TypeScript + Tailwind CSS + Tauri 2 Rust sidecar shell.
  - Complete **Studio**, **Meme Library**, **Expression Lab**, and **Settings** screens.
- **Scripts & Packaging (`scripts/`, `engine/memecam_engine.spec`)**:
  - `run_dev.ps1`, `download_model.ps1`, `build_engine.ps1`.
- **Tests (`engine/tests/`)**:
  - 13 automated unit & integration tests (all passing).

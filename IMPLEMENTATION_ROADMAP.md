# MemeCam — Implementation Roadmap

| Phase | Name | Status | Verification & Notes |
| --- | --- | --- | --- |
| Phase 0 | Workspace & Open-Source Research | DONE | Inspected Windows 11 x64 environment, verified Python 3.11.17 via `uv`, audited licenses (`LICENSE_AUDIT.md`), documented ADRs (`docs/DECISIONS.md`). |
| Phase 1 | Foundation (Engine + Desktop Shell + IPC) | DONE | Python 3.11 venv + all dependencies installed; authenticated `127.0.0.1` WebSocket IPC + preview HTTP server; React/TS/Tailwind + Tauri 2 shell created. |
| Phase 2 | Camera Capture | DONE | OpenCV `CAP_DSHOW` capture thread, webcam enumeration, 1-slot `LatestFrameBuffer`, automatic recovery (`RECOVERING`), clean shutdown. Physical webcam test requires connected hardware. |
| Phase 3 | Virtual Camera | BLOCKED (Driver/Hardware Acceptance) | `VirtualCameraBackend` + `PyVirtualCamBackend` (`obs`/`unitycapture`) + `DiagnosticSinkBackend` implemented and unit/integration tested. Real Google Meet/Discord acceptance test is **BLOCKED** until OBS Studio Virtual Camera or Unity Capture DirectShow filter is installed on the host machine. |
| Phase 4 | Manual Meme Switching | DONE | `FrameComposer`, meme cache, `ReactionManager` state machine (3s default, auto-restore, emergency restore, priorities), global hotkeys (`pynput`). Verified by `pytest`. |
| Phase 5 | Automatic Detection | DONE | MediaPipe 0.10.35 Face Landmarker integrated, `face_landmarker.task` downloaded (3.76 MB) and verified via `test_mediapipe.py`, expression scoring + persistence debounce + hysteresis verified. |
| Phase 6 | Meme Library & SQLite | DONE | SQLite schema migrations, CRUD, safe PNG/JPG/JPEG/WebP validation, starter meme generator, hotkey conflict detection. Verified by `test_storage.py`. |
| Phase 7 | Full Creator UI | DONE | Studio, Meme Library, Expression Lab, and Settings views implemented. `npm run build` (`tsc --noEmit && vite build`) PASSED (4.34s) using `@rollup/wasm-node` override for Windows Smart App Control compatibility. |
| Phase 8 | Reliability & Diagnostics | DONE | Thread-safe bounded buffers, camera recovery loop, diagnostic color bars mode, live diagnostics endpoint, clean engine shutdown verified in smoke test. |
| Phase 9 | Packaging | PARTIAL (Rust Build Blocked) | PyInstaller sidecar (`apps/desktop/src-tauri/binaries/memecam-engine-x86_64-pc-windows-msvc.exe`) built cleanly via `scripts/build_engine.ps1`. `cargo tauri build` is **BLOCKED** pending Rust MSVC toolchain completion (requires UAC elevation for `Rustlang.Rust.MSVC` MSI or trusted TLS root for `rustup`). |
| Phase 10 | Release Candidate & Verification | IN PROGRESS | 13/13 Python unit & integration tests pass, live engine smoke test passes, `npm run build` passes, PyInstaller sidecar built. Pending host prerequisites (OBS Virtual Camera / Unity Capture driver + physical webcam acceptance test + Tauri Rust build). |

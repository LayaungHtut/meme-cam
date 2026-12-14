# MemeCam

**Your face. Your memes. Your meetings.**

MemeCam is a 100% local, privacy-first Windows 10/11 (x64) AI-assisted virtual webcam application. It captures your physical webcam, detects facial expressions locally using MediaPipe Face Landmarker, and temporarily replaces your camera feed with an assigned meme before automatically returning to live video — while also supporting instant manual keyboard shortcuts and an emergency return-to-camera button.

---

## Features Implemented

- **Decoupled Real-Time Video Pipeline (`engine/pipeline.py`)**:
  - OpenCV `CAP_DSHOW` webcam capture into a bounded 1-slot `LatestFrameBuffer` (zero unbounded frame queues).
  - Non-blocking MediaPipe Face Landmarker worker (`output_face_blendshapes=True`) with configurable expression heuristics (`SURPRISE`, `LAUGHING`, `SADNESS`, `ANGER`, `SUSPICIOUS`), sustained hold debouncing (`persistence_ms`), release-threshold hysteresis, and cooldowns.
  - Monotonic 30 FPS output composer normalizing live camera frames, cached meme images, or diagnostic color bars to `1280×720 RGB` (configurable).
- **Replaceable Virtual Camera Output (`engine/camera/virtual_camera.py`)**:
  - `VirtualCameraBackend` abstraction with `PyVirtualCamBackend` (`obs` and `unitycapture` Windows backends) and `DiagnosticSinkBackend` (explicitly marked `is_real_device=False` for internal pipeline tests).
- **Reaction State Machine (`engine/reactions/manager.py`)**:
  - States: `LIVE_CAMERA`, `REACTION_ACTIVE`, `PAUSED`, `RECOVERING`, `ERROR`.
  - Strict priorities: Emergency Restore (`Alt+0`) > Manual Trigger (`Alt+1..4`) > Automatic Expression Trigger.
- **Global Windows Keyboard Shortcuts (`engine/ipc/hotkeys.py`)**:
  - Default mappings: `Alt+1..4` (meme slots), `Alt+0` (emergency restore), `Alt+M` (toggle auto detection), `Alt+P` (pause/resume). Unregisters cleanly on exit.
- **SQLite Persistence & Safe Local Meme Library (`engine/storage/`)**:
  - Versioned schema migrations (`memes`, `expressions`, `meme_triggers`, `hotkeys`, `settings`, `reaction_history`).
  - Safe PNG/JPG/JPEG/WebP import validation (Pillow verify + 15 MB limit + UUID storage in `%LOCALAPPDATA%\MemeCam\memes`).
  - Programmatically generated royalty-free starter memes in `assets/default-memes/`.
- **Authenticated Loopback IPC (`engine/ipc/`)**:
  - Strictly bound to `127.0.0.1` with per-session random bearer token authentication for WebSocket control and local MJPEG/thumbnail preview.
- **Dark Creator Studio Desktop UI (`apps/desktop/`)**:
  - Tauri 2 + React 19 + TypeScript + Vite + Tailwind CSS + Lucide icons.
  - Four screens: **Studio**, **Meme Library**, **Expression Lab**, and **Settings**.

---

## Prerequisites (Windows 10/11 x64)

1. **Python 3.11** (verified with `3.11.17` via `uv`).
2. **Node.js 20+** and **npm**.
3. **A Windows Virtual Camera Driver** (required for Google Meet / Discord / Zoom to see MemeCam):
   - **Option A (Recommended):** Install [OBS Studio 30+](https://obsproject.com) (includes OBS Virtual Camera).
   - **Option B:** Download [Unity Capture](https://github.com/schellingb/UnityCapture) and run `Install\Install.bat` **as Administrator**.
4. **Rust & Cargo (Optional — required only for `cargo tauri build` native `.exe`/NSIS installer):**
   - Install from https://rustup.rs/ (MSVC Build Tools / Visual Studio 2022 already present on Windows).

---

## Setup & Running

### 1. Python Engine Environment
```powershell
uv venv engine\.venv --python 3.11
engine\.venv\Scripts\python.exe -m pip install -r engine\requirements.txt
```

### 2. Download MediaPipe Face Landmarker Model (Apache-2.0)
```powershell
.\scripts\download_model.ps1
```
*(Or click **Download Face Landmarker Model** inside Expression Lab.)*

### 3. Install Frontend Dependencies
```powershell
cd apps\desktop
npm install
```

### 4. Launch MemeCam (Development Mode)
```powershell
.\scripts\run_dev.ps1
```
Pass `-Diagnostic` to start with SMPTE-style color bars for testing without a physical webcam:
```powershell
.\scripts\run_dev.ps1 -Diagnostic
```

### 5. Run Automated Tests
```powershell
engine\.venv\Scripts\python.exe -m pytest engine\tests -v
cd apps\desktop; npx tsc --noEmit
```

### 6. Packaging (Tauri 2 + PyInstaller Sidecar)
```powershell
# Build standalone Python sidecar executable
.\scripts\build_engine.ps1

# Build Tauri 2 desktop app & NSIS Windows installer (requires Rust/Cargo)
cd apps\desktop
npm run tauri build
```

---

## Privacy & Security

- Zero cloud services, accounts, or telemetry.
- Webcam frames and facial landmarks remain strictly in local RAM and are never recorded or uploaded.
- Local WebSocket and preview HTTP endpoints bind exclusively to `127.0.0.1` and require a per-launch random bearer token.

---

## Licensing & Notices

See [LICENSE_AUDIT.md](LICENSE_AUDIT.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for the full dependency audit, including GPLv2 obligations when bundling `pyvirtualcam`.
"# meme-cam" 

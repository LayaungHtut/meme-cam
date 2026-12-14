# MemeCam — Product Requirements Document

## 1. Vision
**MemeCam** ("Your face. Your memes. Your meetings.") is a local, privacy-first Windows virtual webcam application that detects facial expressions in real time and temporarily replaces the user's webcam feed with an assigned meme image before automatically returning to live video.

## 2. Functional Requirements

### FR-1: Physical Camera Capture
- Enumerate available Windows webcams.
- Select physical input camera, target resolution (default 1280x720), and target FPS (default 30).
- Recover cleanly from temporary read failures (`RECOVERING` -> `LIVE_CAMERA` or `ERROR`).

### FR-2: Virtual Camera Output
- Abstract virtual camera output behind `VirtualCameraBackend`.
- Support `pyvirtualcam` with Windows backends (`obs` and `unitycapture`).
- Output continuous normalized RGB frames (`1280x720 @ 30 FPS` default) selectable in Google Meet, Zoom, Discord, Teams, etc.
- Provide a Diagnostic Mode (SMPTE-style color bars + overlay) to verify virtual camera output without requiring a physical face.

### FR-3: Manual & Emergency Controls
- Manual meme trigger via UI or global hotkeys (`Alt+1` through `Alt+4`).
- Emergency restore to live camera (`Alt+0` or prominent Studio button).
- Toggle automatic detection (`Alt+M`) and Pause (`Alt+P`).
- Global hotkeys work while another application (e.g., Google Meet) has focus, and unregister cleanly on exit.

### FR-4: Automatic Expression Detection
- MediaPipe Face Landmarker with facial blendshapes (`output_face_blendshapes=True`).
- Configurable heuristic expression categories: `SURPRISE`, `LAUGHING`, `SADNESS`, `ANGER`, `SUSPICIOUS`.
- Configurable activation threshold, release threshold (hysteresis), persistence duration (default 350 ms), cooldown (default 5000 ms), and neutral-state reset.

### FR-5: Meme Library & Persistence
- Import local PNG, JPG, JPEG, WebP images (validated, size-limited, never executed).
- Rename, enable/disable, delete memes.
- Assign one or more memes to expressions or manual hotkey slots, with per-trigger duration (1000–10000 ms, default 3000 ms) and cooldown.
- Persist all data in SQLite with schema migrations.

### FR-6: Studio Creator UI
- Dark creator-studio aesthetic (charcoal/black surfaces, electric purple/violet accents, subtle blue highlights).
- Navigation: Studio, Meme Library, Expression Lab, Settings.
- Always show truthful physical camera status, virtual camera status, detection status, active reaction, remaining time, and current output source.

## 3. Non-Functional Requirements
- **Local-only**: Zero mandatory cloud APIs, accounts, or telemetry.
- **Performance**: Target 1280x720 @ 30 FPS output; manual trigger < 200 ms; detection-to-output < 500 ms.
- **Stability**: Bounded frame buffers; clean shutdown releasing camera and virtual camera handles.

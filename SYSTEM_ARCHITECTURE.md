# MemeCam — System Architecture

## 1. High-Level Overview

MemeCam is a 100% local Windows 10/11 (x64) desktop application composed of two cooperating local processes:

1. **Desktop UI Shell (`apps/desktop/`)**: Tauri 2 + React + TypeScript + Vite + Tailwind CSS. Manages the user interface (Studio, Meme Library, Expression Lab, Settings) and launches/supervises the local Python engine sidecar.
2. **Local Video & AI Processing Engine (`engine/`)**: Python 3.11 process responsible for physical webcam capture, MediaPipe Face Landmarker blendshape analysis, reaction state machine, frame composition, virtual camera output, SQLite storage, global hotkeys, and authenticated loopback IPC.

```
+-------------------------------------------------------------------+
|                     DESKTOP UI (Tauri 2 / React)                  |
|  Studio  |  Meme Library  |  Expression Lab  |  Settings          |
+----------------------------+--------------------------------------+
                             | Loopback WebSocket (127.0.0.1, Token Auth)
                             | + Authenticated Local Preview Stream
+----------------------------v--------------------------------------+
|                    PYTHON ENGINE (engine/main.py)                 |
|                                                                   |
|  [Physical Webcam] -> [OpenCV Capture Thread]                     |
|                              |                                    |
|                              v                                    |
|                     [LatestFrameBuffer (size=1)]                  |
|                        /                     \                    |
|                       v                       v                   |
|        [Detection Worker (~15 Hz)]     [Composer/Output (30 FPS)] |
|        MediaPipe Face Landmarker              ^                   |
|        -> ExpressionAnalyzer                  |                   |
|        -> ReactionManager (State Machine) ----+                   |
|                 ^                             |                   |
|   [Global Hotkeys / UI Manual Trigger]        v                   |
|                                    [VirtualCameraBackend]         |
|                                    (OBS Virtual Cam / UnityCap)   |
|                                               |                   |
|  [SQLite DB + Local Meme Store]               v                   |
|                                    [Google Meet / Zoom / Discord] |
+-------------------------------------------------------------------+
```

## 2. Threading & Real-Time Guarantees

- **Bounded latest-frame buffer**: The capture thread overwrites a single lock-protected slot (`LatestFrameBuffer`). Stale frames are never queued.
- **Decoupled detection**: The MediaPipe detection worker reads the latest frame asynchronously. If MediaPipe takes 40 ms on a frame, the 30 FPS output thread continues smoothly without stuttering.
- **Continuous virtual camera stream**: Switching to a meme replaces the pixels passed to `VirtualCameraBackend.send_frame()` inside the composer thread. The physical webcam handle is never closed during a reaction, and when the reaction timer expires, the composer immediately resumes reading the freshest frame from `LatestFrameBuffer`.
- **Monotonic timing**: All reaction durations, persistence timers, and cooldowns use `time.monotonic()`.

## 3. Reaction State Machine

States: `LIVE_CAMERA`, `REACTION_ACTIVE`, `PAUSED`, `RECOVERING`, `ERROR`.

Priority order:
1. Emergency restore (`Alt+0` or UI button) — immediately returns to `LIVE_CAMERA`.
2. Manual trigger (`Alt+1..4` or UI button) — can start from `LIVE_CAMERA` or replace an active automatic reaction.
3. Automatic expression trigger — only fires when in `LIVE_CAMERA`, automatic detection is enabled, expression score exceeds `threshold` for `persistence_ms`, expression is not on cooldown, and neutral hysteresis has been satisfied.

## 4. Local Security & Privacy

- All video frames stay in local RAM; no frames or facial images are written to disk or sent over any network.
- IPC binds strictly to `127.0.0.1` and requires a per-session random bearer token (`MEMECAM_IPC_TOKEN`).
- Uploaded memes are validated by extension, Pillow image verification, and maximum file size (15 MB), then copied into `%LOCALAPPDATA%\MemeCam\memes` with sanitized UUID filenames.

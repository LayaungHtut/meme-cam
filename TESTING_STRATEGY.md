# MemeCam — Testing Strategy

## 1. Unit Tests (`engine/tests/`)
Run with: `engine\.venv\Scripts\pytest.exe engine/tests -v`

Coverage:
- **Reaction State Machine (`test_reactions.py`)**:
  - Live -> Reaction -> Live automatic restoration after monotonic duration.
  - Trigger priority: Emergency restore > Manual > Automatic.
  - Manual replaces automatic; automatic cannot interrupt manual.
  - Cooldown enforcement and neutral-state hysteresis reset.
  - Pause/resume and recovery/error transitions.
- **Expression Scoring (`test_expressions.py`)**:
  - Blendshape aggregation for `SURPRISE`, `LAUGHING`, `SADNESS`, `ANGER`, `SUSPICIOUS`.
  - Sustained persistence duration (`persistence_ms`) debouncing.
  - Release threshold hysteresis preventing rapid re-triggering.
- **Frame Composition & Image Loading (`test_rendering.py`)**:
  - Aspect-ratio-preserving letterbox/fit normalization to `1280x720 RGB`.
  - BGR/RGB conversion accuracy.
  - Diagnostic color bar generation.
  - File validation (reject unsupported formats, oversized files, corrupt bytes).
- **SQLite Storage (`test_storage.py`)**:
  - Schema migration execution and idempotency.
  - CRUD for memes, expressions, meme_triggers, hotkeys, settings, reaction_history.
  - Persistence across database reopen.
- **IPC Protocol (`test_ipc.py`)**:
  - Token authentication enforcement (reject missing/invalid token).
  - Message schema validation and command dispatch.

## 2. Integration Tests (`engine/tests/test_integration.py`)
- End-to-end pipeline with synthetic frames -> `LatestFrameBuffer` -> `ReactionManager` -> `FrameComposer` -> `DiagnosticSinkBackend`.
- Authenticated WebSocket client connecting to engine server, triggering a manual meme, verifying `REACTION_STARTED` and `REACTION_FINISHED` events, and calling `SHUTDOWN`.

## 3. Frontend Verification (`apps/desktop/`)
- TypeScript type checking (`npx tsc --noEmit`).
- Production Vite build (`npm run build`).

## 4. Manual Acceptance Checklist (Hardware & Conferencing Apps)
1. Install a Windows virtual camera backend (OBS Studio 30+ Virtual Camera or Unity Capture DirectShow filter).
2. Launch MemeCam (`scripts/run_dev.ps1` or packaged desktop app).
3. Select physical webcam in Studio and click **Start Engine**.
4. Connect Virtual Camera and verify device status reports `CONNECTED`.
5. Open Google Meet or Discord and select `OBS Virtual Camera` / `Unity Video Capture`.
6. Confirm live webcam appears in the meeting preview.
7. Press `Alt+1` (or click a meme trigger) — verify meme displays for 3 seconds and live camera automatically returns.
8. Enable Automatic Detection, hold a surprised face for ~350 ms — verify automatic meme trigger and cooldown.
9. Press `Alt+0` during a meme — verify immediate return to live webcam.
10. Close MemeCam — verify webcam LED turns off and global hotkeys stop firing.

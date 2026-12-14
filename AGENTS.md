# MemeCam — Engineering Conventions (`AGENTS.md`)

## Workspace Layout
- `apps/desktop/` — Tauri 2 + React + TypeScript + Vite + Tailwind CSS desktop application.
- `engine/` — Python 3.11 video processing, MediaPipe detection, reaction state machine, SQLite storage, and loopback IPC server.
- `assets/models/` — Local MediaPipe `.task` model files.
- `assets/default-memes/` — Programmatically generated royalty-free starter memes.
- `scripts/` — Windows PowerShell development, model-download, and packaging scripts.
- `docs/` — Architecture Decision Records (`DECISIONS.md`).

## Key Commands
- Create/sync Python 3.11 env: `uv venv engine/.venv --python 3.11` and `uv pip install --python engine/.venv/Scripts/python.exe -r engine/requirements.txt`
- Run Python tests: `engine/.venv/Scripts/pytest.exe engine/tests -v`
- Run Python engine standalone: `engine/.venv/Scripts/python.exe -m engine.main`
- Run Frontend dev server: `cd apps/desktop; npm run dev`
- Build Frontend: `cd apps/desktop; npm run build`
- Package Python sidecar: `scripts/build_engine.ps1`
- Full dev launch (Engine + UI): `scripts/run_dev.ps1`

## Architectural Rules
1. Never block the 30 FPS virtual camera output thread on MediaPipe inference or UI IPC.
2. Never disconnect/reopen the physical webcam when activating a meme.
3. Never bind IPC to `0.0.0.0`; always bind to `127.0.0.1` with bearer token auth.
4. Never save webcam footage or face images to disk.
5. Never report a simulated/diagnostic sink as a real Windows virtual camera.
6. Run `pytest` and `npm run build` after changes and record honest results.

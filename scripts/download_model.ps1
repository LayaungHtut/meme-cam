$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $Root "engine\.venv\Scripts\python.exe"
$ModelDest = Join-Path $Root "assets\models\face_landmarker.task"

& $PythonExe -c "from pathlib import Path; from engine.detection.face_detector import download_face_landmarker_model; p = download_face_landmarker_model(Path(r'$ModelDest')); print('Downloaded model:', p, p.stat().st_size, 'bytes')"

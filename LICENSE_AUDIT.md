# MemeCam — License Audit

Last updated: 2026-12-14

This document audits all open-source dependencies, models, and external drivers used by MemeCam, including license compatibility and distribution obligations.

## Dependency Audit Table

| Component | Category | Repository / Source | License | Distribution Obligations & Notes |
| --- | --- | --- | --- | --- |
| **Tauri 2** | Desktop Shell | https://github.com/tauri-apps/tauri | Apache-2.0 OR MIT | Permissive. Include license notice in `THIRD_PARTY_NOTICES.md`. |
| **React** | Frontend UI | https://github.com/facebook/react | MIT | Permissive. Retain copyright notice. |
| **Vite** | Frontend Bundler | https://github.com/vitejs/vite | MIT | Permissive. |
| **Tailwind CSS** | Styling | https://github.com/tailwindlabs/tailwindcss | MIT | Permissive. |
| **Lucide React** | Icons | https://github.com/lucide-icons/lucide | ISC | Permissive. |
| **Python 3.11** | Engine Runtime | https://www.python.org/ | PSF-2.0 | Permissive. Include PSF license if bundled via PyInstaller. |
| **OpenCV (`opencv-python`)** | Video Capture & Image Ops | https://github.com/opencv/opencv | Apache-2.0 | Permissive (OpenCV 4.5+). |
| **MediaPipe (`mediapipe`)** | Face Landmarker & Blendshapes | https://github.com/google-ai-edge/mediapipe | Apache-2.0 | Permissive. Face Landmarker `.task` model is Apache-2.0. |
| **NumPy** | Array Processing | https://github.com/numpy/numpy | BSD-3-Clause | Permissive. |
| **Pillow** | Image Loading & Validation | https://github.com/python-pillow/Pillow | MIT-CMU | Permissive. |
| **websockets** | Local Loopback IPC | https://github.com/python-websockets/websockets | BSD-3-Clause | Permissive. |
| **pynput** | Global Hotkeys (Windows) | https://github.com/moses-palmer/pynput | LGPL-3.0 | Weak copyleft. Dynamically linked / replaceable Python module; keep notice and allow relinking or replace with Tauri `tauri-plugin-global-shortcut` (MIT/Apache-2.0) when Rust builds are active. |
| **pyvirtualcam** | Virtual Camera Output Adapter | https://github.com/letmaik/pyvirtualcam | **GPL-2.0** | **Strong copyleft.** See GPLv2 Analysis below. |
| **Unity Capture (DirectShow Filter)** | Virtual Camera Driver (External) | https://github.com/schellingb/UnityCapture | **MIT** (Filter) / **zlib** (Unity Plugin) | Permissive. Installed externally via `regsvr32` with Administrator privileges. |
| **OBS Virtual Camera** | Virtual Camera Driver (External) | https://github.com/obsproject/obs-studio | **GPL-2.0** | External user-installed dependency; MemeCam does not bundle OBS binaries. |
| **PyInstaller** | Python Bundler | https://github.com/pyinstaller/pyinstaller | GPL-2.0 with Bootloader Exception | Exception explicitly permits distributing bundled executables under any license, subject to licenses of bundled Python packages. |

## Critical Licensing Analysis: `pyvirtualcam` (GPLv2)

1. **`pyvirtualcam` is licensed under GPLv2.**
2. If MemeCam distributes a compiled Python sidecar (`memecam-engine.exe`) that bundles `pyvirtualcam`, the combined work distributed with `pyvirtualcam` **must comply with GPLv2** (meaning the corresponding source code for the Python engine — and potentially the combined desktop distribution if considered a single derivative work — must be made available under GPLv2).
3. **Architectural Mitigation:**
   - MemeCam isolates all virtual camera I/O behind `engine/camera/virtual_camera.py` (`VirtualCameraBackend` ABC).
   - MemeCam now includes a **pure-Python `ctypes` UnityCapture writer** (`engine/camera/unity_capture_native.py`, MIT-compatible, zero GPLv2 dependency, zero unsigned `.pyd` extensions — works even under strict Windows Smart App Control) alongside the optional `PyVirtualCamBackend`.
   - For an open-source GPLv2 release of MemeCam bundling `pyvirtualcam` (for OBS Virtual Camera), compliance requires making MemeCam's source code available under GPLv2-compatible terms. For a purely permissive distribution, remove `pyvirtualcam` from `engine/requirements.txt` and ship exclusively with `UnityCaptureSharedMemBackend`.

## Model Asset Licensing

- **MediaPipe Face Landmarker (`face_landmarker.task`)**: Published by Google AI Edge under Apache-2.0. Downloaded locally into `assets/models/face_landmarker.task` (or app data directory) and executed 100% locally.
- **Default Meme Placeholders**: Generated programmatically in-repo (CC0 / MIT) so no copyrighted third-party images are shipped by default. Users import their own memes locally.

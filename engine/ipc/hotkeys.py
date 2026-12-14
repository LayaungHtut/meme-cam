"""Global Windows keyboard shortcut manager using pynput with safe registration & teardown."""

from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

logger = logging.getLogger(__name__)


def _to_pynput_combo(combo: str) -> str:
    """Convert human-readable combo like 'Alt+1' or 'Ctrl+Shift+M' into pynput format '<alt>+1'."""
    parts = [p.strip() for p in combo.split("+") if p.strip()]
    converted: list[str] = []
    mod_map = {
        "alt": "<alt>",
        "ctrl": "<ctrl>",
        "control": "<ctrl>",
        "shift": "<shift>",
        "cmd": "<cmd>",
        "win": "<cmd>",
        "super": "<cmd>",
    }
    for part in parts:
        low = part.lower()
        if low in mod_map:
            converted.append(mod_map[low])
        elif len(low) == 1:
            converted.append(low)
        else:
            converted.append(f"<{low}>")
    return "+".join(converted)


class GlobalHotkeyManager:
    """Registers global keyboard shortcuts that work even when conferencing apps are focused."""

    def __init__(self, on_action: Callable[[str, Optional[str]], None]) -> None:
        self._on_action = on_action
        self._lock = threading.Lock()
        self._listener = None
        self._active_bindings: dict[str, tuple[str, Optional[str]]] = {}
        self._last_error: Optional[str] = None

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error

    @property
    def is_running(self) -> bool:
        return self._listener is not None

    def register_hotkeys(self, hotkey_rows: list[dict]) -> bool:
        """Unregister previous bindings and register all enabled hotkeys safely."""
        self.stop()
        mapping: dict[str, Callable[[], None]] = {}
        bindings: dict[str, tuple[str, Optional[str]]] = {}

        for row in hotkey_rows:
            if not row.get("enabled", True):
                continue
            combo = str(row.get("key_combination", "")).strip()
            action = str(row.get("action", "")).strip()
            meme_id = row.get("meme_id")
            if not combo or not action:
                continue
            pynput_key = _to_pynput_combo(combo)
            bindings[pynput_key] = (action, meme_id)

            def _make_cb(act: str, mid: Optional[str]) -> Callable[[], None]:
                return lambda: self._dispatch(act, mid)

            mapping[pynput_key] = _make_cb(action, meme_id)

        if not mapping:
            self._active_bindings = {}
            return True

        try:
            from pynput import keyboard  # type: ignore

            listener = keyboard.GlobalHotKeys(mapping)
            listener.daemon = True
            listener.start()
            with self._lock:
                self._listener = listener
                self._active_bindings = bindings
                self._last_error = None
            logger.info("Registered %d global hotkeys", len(mapping))
            return True
        except Exception as exc:
            self._last_error = f"Global hotkeys unavailable: {exc}"
            logger.warning(self._last_error)
            return False

    def _dispatch(self, action: str, meme_id: Optional[str]) -> None:
        try:
            self._on_action(action, meme_id)
        except Exception:
            logger.exception("Error handling global hotkey action %s", action)

    def stop(self) -> None:
        with self._lock:
            listener = self._listener
            self._listener = None
            self._active_bindings = {}
        if listener is not None:
            try:
                listener.stop()
            except Exception:
                logger.exception("Error stopping global hotkey listener")

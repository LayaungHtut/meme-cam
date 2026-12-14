"""SQLite persistence layer with versioned schema migrations."""

from __future__ import annotations

import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from engine.config import (
    DEFAULT_COOLDOWN_MS,
    DEFAULT_DURATION_MS,
    DEFAULT_FPS,
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    get_db_path,
)
from engine.detection.expressions import DEFAULT_EXPRESSION_CONFIGS, ExpressionConfig

SCHEMA_VERSION = 1

MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS memes (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            file_path TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS expressions (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            enabled INTEGER NOT NULL DEFAULT 1,
            threshold REAL NOT NULL DEFAULT 0.55,
            persistence_ms INTEGER NOT NULL DEFAULT 350,
            release_threshold REAL NOT NULL DEFAULT 0.30
        );

        CREATE TABLE IF NOT EXISTS meme_triggers (
            id TEXT PRIMARY KEY,
            meme_id TEXT NOT NULL,
            expression_id TEXT NOT NULL,
            duration_ms INTEGER NOT NULL DEFAULT 3000,
            cooldown_ms INTEGER NOT NULL DEFAULT 5000,
            priority INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (meme_id) REFERENCES memes(id) ON DELETE CASCADE,
            FOREIGN KEY (expression_id) REFERENCES expressions(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS hotkeys (
            id TEXT PRIMARY KEY,
            key_combination TEXT NOT NULL UNIQUE,
            action TEXT NOT NULL,
            meme_id TEXT,
            enabled INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (meme_id) REFERENCES memes(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS reaction_history (
            id TEXT PRIMARY KEY,
            meme_id TEXT,
            meme_name TEXT,
            trigger_source TEXT NOT NULL,
            expression_name TEXT,
            created_at TEXT NOT NULL
        );
        """,
    ),
]

DEFAULT_SETTINGS: dict[str, str] = {
    "camera_index": "0",
    "virtual_camera_backend": "auto",
    "output_width": str(DEFAULT_WIDTH),
    "output_height": str(DEFAULT_HEIGHT),
    "output_fps": str(DEFAULT_FPS),
    "default_duration_ms": str(DEFAULT_DURATION_MS),
    "default_cooldown_ms": str(DEFAULT_COOLDOWN_MS),
    "expression_sensitivity": "1.0",
    "auto_detection_enabled": "true",
    "diagnostic_mode": "false",
    "start_minimized": "false",
    "auto_connect_vcam": "false",
    "meme_display_mode": "face",
    "overlay_position": "top-right",
    "overlay_size": "0.32",
}

DEFAULT_HOTKEYS: list[tuple[str, str, str]] = [
    ("hk-slot-1", "Alt+1", "MEME_SLOT_1"),
    ("hk-slot-2", "Alt+2", "MEME_SLOT_2"),
    ("hk-slot-3", "Alt+3", "MEME_SLOT_3"),
    ("hk-slot-4", "Alt+4", "MEME_SLOT_4"),
    ("hk-emergency", "Alt+0", "EMERGENCY_RESTORE"),
    ("hk-toggle-auto", "Alt+M", "TOGGLE_AUTO_DETECTION"),
    ("hk-pause", "Alt+P", "TOGGLE_PAUSE"),
]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class MemeCamDatabase:
    """Thread-safe SQLite database for MemeCam metadata and settings."""

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self._db_path = Path(db_path) if db_path else get_db_path()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA journal_mode = WAL;")
        self._run_migrations()
        self._seed_defaults()

    @property
    def db_path(self) -> Path:
        return self._db_path

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _run_migrations(self) -> None:
        with self._lock:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations "
                "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);"
            )
            cur = self._conn.execute("SELECT version FROM schema_migrations")
            applied = {row["version"] for row in cur.fetchall()}
            for version, sql in MIGRATIONS:
                if version not in applied:
                    self._conn.executescript(sql)
                    self._conn.execute(
                        "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                        (version, _utc_now()),
                    )
                    self._conn.commit()

    def _seed_defaults(self) -> None:
        with self._lock:
            for key, value in DEFAULT_SETTINGS.items():
                self._conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (key, value),
                )
            for name, cfg in DEFAULT_EXPRESSION_CONFIGS.items():
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO expressions
                    (id, name, enabled, threshold, persistence_ms, release_threshold)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"expr-{name.lower()}",
                        name,
                        1 if cfg.enabled else 0,
                        cfg.threshold,
                        cfg.persistence_ms,
                        cfg.release_threshold,
                    ),
                )
            for hk_id, combo, action in DEFAULT_HOTKEYS:
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO hotkeys (id, key_combination, action, meme_id, enabled)
                    VALUES (?, ?, ?, NULL, 1)
                    """,
                    (hk_id, combo, action),
                )
            # One-time default upgrade: switch existing DBs from previous 'overlay' default to 'face'
            migrated = self._conn.execute(
                "SELECT value FROM settings WHERE key = 'face_overlay_default_v1'"
            ).fetchone()
            if not migrated:
                self._conn.execute(
                    "UPDATE settings SET value = 'face' WHERE key = 'meme_display_mode' AND value = 'overlay'"
                )
                self._conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES ('face_overlay_default_v1', 'true')"
                )
            self._conn.commit()

    # ---------------- Settings ----------------

    def get_settings(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
            return {row["key"]: row["value"] for row in rows}

    def update_settings(self, updates: dict[str, Any]) -> dict[str, str]:
        with self._lock:
            for key, val in updates.items():
                str_val = (
                    "true"
                    if val is True
                    else "false"
                    if val is False
                    else str(val)
                )
                self._conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, str_val),
                )
            self._conn.commit()
        return self.get_settings()

    # ---------------- Memes ----------------

    def list_memes(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, name, file_path, mime_type, enabled, created_at "
                "FROM memes ORDER BY created_at ASC"
            ).fetchall()
            memes = []
            for row in rows:
                meme = dict(row)
                meme["enabled"] = bool(meme["enabled"])
                triggers = self._conn.execute(
                    """
                    SELECT mt.id, mt.meme_id, mt.expression_id, e.name AS expression_name,
                           mt.duration_ms, mt.cooldown_ms, mt.priority
                    FROM meme_triggers mt
                    JOIN expressions e ON e.id = mt.expression_id
                    WHERE mt.meme_id = ?
                    """,
                    (meme["id"],),
                ).fetchall()
                meme["triggers"] = [dict(t) for t in triggers]
                hk_rows = self._conn.execute(
                    "SELECT id, key_combination, action, enabled FROM hotkeys WHERE meme_id = ?",
                    (meme["id"],),
                ).fetchall()
                meme["hotkeys"] = [
                    {**dict(h), "enabled": bool(h["enabled"])} for h in hk_rows
                ]
                memes.append(meme)
            return memes

    def get_meme(self, meme_id: str) -> Optional[dict]:
        with self._lock:
            row = self._conn.execute(
                "SELECT id, name, file_path, mime_type, enabled, created_at FROM memes WHERE id = ?",
                (meme_id,),
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["enabled"] = bool(d["enabled"])
            return d

    def create_meme(
        self,
        name: str,
        file_path: str,
        mime_type: str,
        enabled: bool = True,
        meme_id: Optional[str] = None,
    ) -> dict:
        mid = meme_id or f"meme-{uuid.uuid4().hex[:12]}"
        created = _utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO memes (id, name, file_path, mime_type, enabled, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (mid, name.strip() or "Untitled Meme", file_path, mime_type, 1 if enabled else 0, created),
            )
            self._conn.commit()
        return self.get_meme(mid) or {}

    def update_meme(
        self,
        meme_id: str,
        name: Optional[str] = None,
        enabled: Optional[bool] = None,
    ) -> Optional[dict]:
        with self._lock:
            existing = self._conn.execute("SELECT id FROM memes WHERE id = ?", (meme_id,)).fetchone()
            if not existing:
                return None
            if name is not None:
                self._conn.execute(
                    "UPDATE memes SET name = ? WHERE id = ?",
                    (name.strip() or "Untitled Meme", meme_id),
                )
            if enabled is not None:
                self._conn.execute(
                    "UPDATE memes SET enabled = ? WHERE id = ?",
                    (1 if enabled else 0, meme_id),
                )
            self._conn.commit()
        return self.get_meme(meme_id)

    def delete_meme(self, meme_id: str) -> Optional[str]:
        with self._lock:
            row = self._conn.execute(
                "SELECT file_path FROM memes WHERE id = ?", (meme_id,)
            ).fetchone()
            if not row:
                return None
            file_path = row["file_path"]
            self._conn.execute("DELETE FROM memes WHERE id = ?", (meme_id,))
            self._conn.commit()
            return file_path

    # ---------------- Expressions ----------------

    def list_expressions(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, name, enabled, threshold, persistence_ms, release_threshold "
                "FROM expressions ORDER BY name ASC"
            ).fetchall()
            out = []
            for row in rows:
                d = dict(row)
                d["enabled"] = bool(d["enabled"])
                triggers = self._conn.execute(
                    """
                    SELECT mt.id, mt.meme_id, m.name AS meme_name, m.file_path, m.enabled AS meme_enabled,
                           mt.duration_ms, mt.cooldown_ms, mt.priority
                    FROM meme_triggers mt
                    JOIN memes m ON m.id = mt.meme_id
                    WHERE mt.expression_id = ?
                    ORDER BY mt.priority ASC
                    """,
                    (d["id"],),
                ).fetchall()
                d["triggers"] = [
                    {**dict(t), "meme_enabled": bool(t["meme_enabled"])} for t in triggers
                ]
                out.append(d)
            return out

    def get_expression_configs(self) -> list[ExpressionConfig]:
        return [
            ExpressionConfig(
                name=e["name"],
                enabled=bool(e["enabled"]),
                threshold=float(e["threshold"]),
                persistence_ms=int(e["persistence_ms"]),
                release_threshold=float(e["release_threshold"]),
            )
            for e in self.list_expressions()
        ]

    def update_expression(
        self,
        expression_id: str,
        enabled: Optional[bool] = None,
        threshold: Optional[float] = None,
        persistence_ms: Optional[int] = None,
        release_threshold: Optional[float] = None,
    ) -> Optional[dict]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM expressions WHERE id = ? OR name = ?",
                (expression_id, expression_id),
            ).fetchone()
            if not row:
                return None
            eid = row["id"]
            new_enabled = row["enabled"] if enabled is None else (1 if enabled else 0)
            new_threshold = row["threshold"] if threshold is None else max(0.15, min(0.95, float(threshold)))
            new_persist = row["persistence_ms"] if persistence_ms is None else max(50, min(3000, int(persistence_ms)))
            new_release = row["release_threshold"] if release_threshold is None else max(0.05, min(new_threshold, float(release_threshold)))
            self._conn.execute(
                """
                UPDATE expressions
                SET enabled = ?, threshold = ?, persistence_ms = ?, release_threshold = ?
                WHERE id = ?
                """,
                (new_enabled, new_threshold, new_persist, new_release, eid),
            )
            self._conn.commit()
        for expr in self.list_expressions():
            if expr["id"] == eid:
                return expr
        return None

    # ---------------- Meme Triggers ----------------

    def upsert_meme_trigger(
        self,
        meme_id: str,
        expression_name_or_id: str,
        duration_ms: int = DEFAULT_DURATION_MS,
        cooldown_ms: int = DEFAULT_COOLDOWN_MS,
        priority: int = 1,
    ) -> dict:
        with self._lock:
            expr = self._conn.execute(
                "SELECT id, name FROM expressions WHERE id = ? OR name = ?",
                (expression_name_or_id, expression_name_or_id),
            ).fetchone()
            if not expr:
                raise ValueError(f"Unknown expression: {expression_name_or_id}")
            existing = self._conn.execute(
                "SELECT id FROM meme_triggers WHERE meme_id = ? AND expression_id = ?",
                (meme_id, expr["id"]),
            ).fetchone()
            if existing:
                tid = existing["id"]
                self._conn.execute(
                    """
                    UPDATE meme_triggers
                    SET duration_ms = ?, cooldown_ms = ?, priority = ?
                    WHERE id = ?
                    """,
                    (int(duration_ms), int(cooldown_ms), int(priority), tid),
                )
            else:
                tid = f"trig-{uuid.uuid4().hex[:12]}"
                self._conn.execute(
                    """
                    INSERT INTO meme_triggers (id, meme_id, expression_id, duration_ms, cooldown_ms, priority)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (tid, meme_id, expr["id"], int(duration_ms), int(cooldown_ms), int(priority)),
                )
            self._conn.commit()
            return {
                "id": tid,
                "meme_id": meme_id,
                "expression_id": expr["id"],
                "expression_name": expr["name"],
                "duration_ms": int(duration_ms),
                "cooldown_ms": int(cooldown_ms),
                "priority": int(priority),
            }

    def delete_meme_trigger(self, trigger_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM meme_triggers WHERE id = ?", (trigger_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def get_triggers_for_expression(self, expression_name: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT mt.id, mt.meme_id, m.name AS meme_name, m.file_path,
                       mt.duration_ms, mt.cooldown_ms, mt.priority
                FROM meme_triggers mt
                JOIN expressions e ON e.id = mt.expression_id
                JOIN memes m ON m.id = mt.meme_id
                WHERE e.name = ? AND e.enabled = 1 AND m.enabled = 1
                ORDER BY mt.priority ASC, mt.id ASC
                """,
                (expression_name,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---------------- Hotkeys ----------------

    def list_hotkeys(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT h.id, h.key_combination, h.action, h.meme_id, h.enabled, m.name AS meme_name
                FROM hotkeys h
                LEFT JOIN memes m ON m.id = h.meme_id
                ORDER BY h.action ASC
                """
            ).fetchall()
            return [{**dict(r), "enabled": bool(r["enabled"])} for r in rows]

    def update_hotkey(
        self,
        hotkey_id: str,
        key_combination: Optional[str] = None,
        meme_id: Optional[str] = None,
        clear_meme: bool = False,
        enabled: Optional[bool] = None,
    ) -> dict:
        with self._lock:
            row = self._conn.execute("SELECT * FROM hotkeys WHERE id = ?", (hotkey_id,)).fetchone()
            if not row:
                raise ValueError(f"Unknown hotkey id: {hotkey_id}")
            new_combo = row["key_combination"] if key_combination is None else key_combination.strip()
            if new_combo != row["key_combination"]:
                conflict = self._conn.execute(
                    "SELECT id, action FROM hotkeys WHERE LOWER(key_combination) = LOWER(?) AND id != ?",
                    (new_combo, hotkey_id),
                ).fetchone()
                if conflict:
                    raise ValueError(
                        f"Hotkey conflict: '{new_combo}' is already assigned to {conflict['action']}."
                    )
            new_meme_id = None if clear_meme else (row["meme_id"] if meme_id is None else meme_id)
            new_enabled = row["enabled"] if enabled is None else (1 if enabled else 0)
            self._conn.execute(
                """
                UPDATE hotkeys
                SET key_combination = ?, meme_id = ?, enabled = ?
                WHERE id = ?
                """,
                (new_combo, new_meme_id, new_enabled, hotkey_id),
            )
            self._conn.commit()
        for hk in self.list_hotkeys():
            if hk["id"] == hotkey_id:
                return hk
        raise ValueError(f"Hotkey disappeared: {hotkey_id}")

    # ---------------- Reaction History ----------------

    def record_reaction(
        self,
        meme_id: Optional[str],
        meme_name: Optional[str],
        trigger_source: str,
        expression_name: Optional[str] = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO reaction_history (id, meme_id, meme_name, trigger_source, expression_name, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    f"hist-{uuid.uuid4().hex[:12]}",
                    meme_id,
                    meme_name,
                    trigger_source,
                    expression_name,
                    _utc_now(),
                ),
            )
            self._conn.commit()

    def list_recent_reactions(self, limit: int = 25) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, meme_id, meme_name, trigger_source, expression_name, created_at
                FROM reaction_history
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
            return [dict(r) for r in rows]

"""Unit tests for SQLite migrations, CRUD operations, hotkey conflict detection, and persistence."""

from __future__ import annotations

from pathlib import Path

import pytest

from engine.storage.database import MemeCamDatabase


def test_database_migrations_and_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "test_memecam.db"
    db = MemeCamDatabase(db_file)

    # Seeded defaults exist
    assert len(db.list_expressions()) == 5
    assert len(db.list_hotkeys()) == 7
    settings = db.get_settings()
    assert settings["output_width"] == "1280"
    assert settings["output_height"] == "720"

    # Create meme & map trigger
    meme = db.create_meme("Surprised Pikachu", str(tmp_path / "pika.png"), "image/png")
    assert meme["name"] == "Surprised Pikachu"
    trig = db.upsert_meme_trigger(meme["id"], "SURPRISE", duration_ms=3500, cooldown_ms=4000, priority=1)
    assert trig["expression_name"] == "SURPRISE"

    # Update settings & reopen DB to verify persistence
    db.update_settings({"default_duration_ms": "4200", "output_fps": "24"})
    db.close()

    db2 = MemeCamDatabase(db_file)
    assert db2.get_settings()["default_duration_ms"] == "4200"
    assert db2.get_settings()["output_fps"] == "24"
    memes = db2.list_memes()
    assert len(memes) == 1
    assert memes[0]["triggers"][0]["duration_ms"] == 3500

    # Hotkey conflict detection
    with pytest.raises(ValueError, match="Hotkey conflict"):
        db2.update_hotkey("hk-slot-2", key_combination="Alt+1")

    # Reaction history recording
    db2.record_reaction(meme["id"], meme["name"], "MANUAL", None)
    hist = db2.list_recent_reactions(limit=5)
    assert len(hist) == 1
    assert hist[0]["trigger_source"] == "MANUAL"

    db2.close()

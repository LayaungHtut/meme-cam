"""Unit tests for SQLite migrations, CRUD operations, hotkey conflict detection, and persistence."""

from __future__ import annotations

from pathlib import Path

import pytest

from engine.rendering.composer import validate_and_load_image_rgb
from engine.storage.database import MemeCamDatabase
from engine.storage.meme_store import BUNDLED_MEME_FACES, ensure_starter_memes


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


def test_bundled_meme_faces_seeding_and_idempotency(tmp_path: Path) -> None:
    # Fresh DB gets only the bundled meme faces (no legacy placeholder cards)
    fresh_db = MemeCamDatabase(tmp_path / "fresh.db")
    ensure_starter_memes(fresh_db)
    memes = fresh_db.list_memes()
    assert len(memes) == len(BUNDLED_MEME_FACES)

    # Every bundled meme face file exists, is valid RGB, and has an expression trigger
    bundled_names = {entry[1] for entry in BUNDLED_MEME_FACES}
    seeded_bundled = [m for m in memes if m["name"] in bundled_names]
    assert len(seeded_bundled) == len(BUNDLED_MEME_FACES)
    for meme in seeded_bundled:
        arr = validate_and_load_image_rgb(meme["file_path"])
        assert arr.ndim == 3 and arr.shape[2] == 3
        assert len(meme["triggers"]) == 1

    # Default Alt+1..Alt+4 hotkey slots are assigned to real meme faces
    slot_hotkeys = [h for h in fresh_db.list_hotkeys() if h["action"].startswith("MEME_SLOT_")]
    assert len(slot_hotkeys) == 4
    assert all(h["meme_id"] is not None for h in slot_hotkeys)

    # Deleting a bundled meme is respected on subsequent launches
    removed = seeded_bundled[0]
    fresh_db.delete_meme(removed["id"])
    ensure_starter_memes(fresh_db)
    remaining_ids = {m["id"] for m in fresh_db.list_memes()}
    assert removed["id"] not in remaining_ids
    assert len(remaining_ids) == len(BUNDLED_MEME_FACES) - 1
    fresh_db.close()

    # Existing DB with legacy placeholder starters + custom meme removes the 4 placeholders
    existing_db = MemeCamDatabase(tmp_path / "existing.db")
    s1 = existing_db.create_meme("Shocked Reaction", str(tmp_path / "starter_surprise.png"), "image/png")
    existing_db.create_meme("Big Laugh", str(tmp_path / "starter_laugh.png"), "image/png")
    existing_db.create_meme("Side-Eye Sus", str(tmp_path / "starter_suspicious.png"), "image/png")
    existing_db.create_meme("Table Flip Mode", str(tmp_path / "starter_anger.png"), "image/png")
    existing_db.update_hotkey("hk-slot-1", meme_id=s1["id"])
    existing_db.create_meme("Custom Meme", str(tmp_path / "custom.png"), "image/png")

    ensure_starter_memes(existing_db)
    remaining = existing_db.list_memes()
    remaining_names = {m["name"] for m in remaining}
    assert "Custom Meme" in remaining_names
    assert "Shocked Reaction" not in remaining_names
    assert "Big Laugh" not in remaining_names
    assert "Side-Eye Sus" not in remaining_names
    assert "Table Flip Mode" not in remaining_names
    assert len(remaining) == 1 + len(BUNDLED_MEME_FACES)
    hk1 = next(h for h in existing_db.list_hotkeys() if h["id"] == "hk-slot-1")
    assert hk1["meme_id"] is not None and hk1["meme_id"] != s1["id"]
    existing_db.close()

"""Unit tests for ReactionManager state machine, priorities, timers, and cooldowns."""

from __future__ import annotations

from engine.reactions.manager import EngineState, ReactionManager, TriggerSource


class FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_manual_reaction_duration_and_auto_restore() -> None:
    clock = FakeClock()
    events: list[tuple[str, str]] = []
    mgr = ReactionManager(
        clock=clock,
        on_reaction_started=lambda r: events.append(("start", r.meme_id)),
        on_reaction_finished=lambda r, reason: events.append(("finish", reason)),
    )

    assert mgr.state == EngineState.LIVE_CAMERA
    assert mgr.trigger_manual("m1", "Pikachu", "p.png", duration_ms=3000) is True
    assert mgr.state == EngineState.REACTION_ACTIVE

    clock.advance(2.9)
    state, active = mgr.tick()
    assert state == EngineState.REACTION_ACTIVE
    assert active is not None
    assert active.remaining_ms(clock.now) > 0

    clock.advance(0.15)
    state, active = mgr.tick()
    assert state == EngineState.LIVE_CAMERA
    assert active is None
    assert events == [("start", "m1"), ("finish", "COMPLETED")]


def test_trigger_priorities_emergency_manual_auto() -> None:
    clock = FakeClock()
    mgr = ReactionManager(clock=clock)

    # Automatic starts from LIVE_CAMERA
    assert mgr.trigger_automatic("SURPRISE", "m1", "AutoMeme", "a.png", duration_ms=3000, cooldown_ms=5000) is True
    assert mgr.state == EngineState.REACTION_ACTIVE

    # Competing automatic trigger is ignored during playback
    assert mgr.trigger_automatic("LAUGHING", "m2", "Laugh", "l.png", duration_ms=3000, cooldown_ms=5000) is False

    # Manual trigger CAN replace an active automatic reaction
    assert mgr.trigger_manual("m3", "ManualMeme", "m.png", duration_ms=3000) is True
    snap = mgr.get_snapshot()
    assert snap["active_reaction"]["meme_id"] == "m3"
    assert snap["active_reaction"]["source"] == TriggerSource.MANUAL.value

    # Automatic cannot interrupt manual
    assert mgr.trigger_automatic("ANGER", "m4", "Anger", "an.png", duration_ms=3000, cooldown_ms=5000) is False

    # Priority 1: Emergency restore immediately returns to LIVE_CAMERA
    assert mgr.emergency_restore() is True
    assert mgr.state == EngineState.LIVE_CAMERA
    assert mgr.get_snapshot()["active_reaction"] is None


def test_cooldown_prevents_rapid_retrigger() -> None:
    clock = FakeClock()
    mgr = ReactionManager(clock=clock)

    assert mgr.trigger_automatic("SURPRISE", "m1", "Shock", "s.png", duration_ms=2000, cooldown_ms=5000) is True
    clock.advance(2.1)
    mgr.tick()
    assert mgr.state == EngineState.LIVE_CAMERA

    # Still within 5000ms cooldown after finish
    assert mgr.trigger_automatic("SURPRISE", "m1", "Shock", "s.png", duration_ms=2000, cooldown_ms=5000) is False

    clock.advance(5.0)
    assert mgr.trigger_automatic("SURPRISE", "m1", "Shock", "s.png", duration_ms=2000, cooldown_ms=5000) is True


def test_pause_and_camera_recovery_transitions() -> None:
    clock = FakeClock()
    mgr = ReactionManager(clock=clock)

    assert mgr.pause() == EngineState.PAUSED
    assert mgr.trigger_automatic("SURPRISE", "m1", "Shock", "s.png") is False
    assert mgr.resume() == EngineState.LIVE_CAMERA

    assert mgr.set_camera_health("RECOVERING", "Reconnecting...") == EngineState.RECOVERING
    assert mgr.trigger_manual("m1", "Shock", "s.png") is False
    assert mgr.set_camera_health("CONNECTED") == EngineState.LIVE_CAMERA

    assert mgr.set_camera_health("ERROR", "Disconnected") == EngineState.ERROR
    assert mgr.set_camera_health("CONNECTED") == EngineState.LIVE_CAMERA

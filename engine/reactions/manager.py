"""Reaction state machine with monotonic timers, strict priorities, and cooldowns."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional

from engine.config import DEFAULT_COOLDOWN_MS, DEFAULT_DURATION_MS, MAX_DURATION_MS, MIN_DURATION_MS


class EngineState(str, Enum):
    LIVE_CAMERA = "LIVE_CAMERA"
    REACTION_ACTIVE = "REACTION_ACTIVE"
    PAUSED = "PAUSED"
    RECOVERING = "RECOVERING"
    ERROR = "ERROR"


class TriggerSource(str, Enum):
    MANUAL = "MANUAL"
    AUTOMATIC = "AUTOMATIC"


@dataclass
class ActiveReaction:
    meme_id: str
    meme_name: str
    file_path: str
    source: TriggerSource
    expression_name: Optional[str]
    started_at: float
    duration_ms: int
    cooldown_ms: int

    def remaining_ms(self, now: float) -> int:
        elapsed_ms = int((now - self.started_at) * 1000.0)
        return max(0, self.duration_ms - elapsed_ms)

    def is_expired(self, now: float) -> bool:
        return (now - self.started_at) * 1000.0 >= self.duration_ms

    def to_dict(self, now: float) -> dict:
        return {
            "meme_id": self.meme_id,
            "meme_name": self.meme_name,
            "file_path": self.file_path,
            "source": self.source.value,
            "expression_name": self.expression_name,
            "duration_ms": self.duration_ms,
            "remaining_ms": self.remaining_ms(now),
        }


class ReactionManager:
    """Thread-safe reaction state machine.

    Trigger priorities:
      1. Emergency restore (always wins, immediately restores LIVE_CAMERA)
      2. Manual trigger (can activate from LIVE_CAMERA or replace AUTOMATIC reaction)
      3. Automatic expression trigger (only from LIVE_CAMERA, respects cooldown & auto toggle)
    """

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        on_reaction_started: Optional[Callable[[ActiveReaction], None]] = None,
        on_reaction_finished: Optional[Callable[[ActiveReaction, str], None]] = None,
    ) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._on_reaction_started = on_reaction_started
        self._on_reaction_finished = on_reaction_finished

        self._state: EngineState = EngineState.LIVE_CAMERA
        self._active_reaction: Optional[ActiveReaction] = None
        self._auto_detection_enabled: bool = True
        self._expression_cooldowns: dict[str, float] = {}  # expression_name -> monotonic_until
        self._global_auto_cooldown_until: float = 0.0
        self._error_message: Optional[str] = None

    @staticmethod
    def _clamp_duration(duration_ms: int) -> int:
        return max(MIN_DURATION_MS, min(MAX_DURATION_MS, int(duration_ms)))

    @property
    def state(self) -> EngineState:
        with self._lock:
            return self._state

    @property
    def auto_detection_enabled(self) -> bool:
        with self._lock:
            return self._auto_detection_enabled

    def set_auto_detection(self, enabled: bool) -> bool:
        with self._lock:
            self._auto_detection_enabled = bool(enabled)
            return self._auto_detection_enabled

    def toggle_auto_detection(self) -> bool:
        with self._lock:
            self._auto_detection_enabled = not self._auto_detection_enabled
            return self._auto_detection_enabled

    def pause(self) -> EngineState:
        finished: Optional[ActiveReaction] = None
        with self._lock:
            if self._active_reaction is not None:
                finished = self._active_reaction
                self._active_reaction = None
            if self._state in (EngineState.LIVE_CAMERA, EngineState.REACTION_ACTIVE):
                self._state = EngineState.PAUSED
            state = self._state
        if finished and self._on_reaction_finished:
            self._on_reaction_finished(finished, "PAUSED")
        return state

    def resume(self) -> EngineState:
        with self._lock:
            if self._state == EngineState.PAUSED:
                self._state = EngineState.LIVE_CAMERA
            return self._state

    def toggle_pause(self) -> EngineState:
        with self._lock:
            is_paused = self._state == EngineState.PAUSED
        return self.resume() if is_paused else self.pause()

    def set_camera_health(self, camera_status: str, error_message: Optional[str] = None) -> EngineState:
        finished: Optional[ActiveReaction] = None
        with self._lock:
            if camera_status == "RECOVERING":
                if self._active_reaction is not None:
                    finished = self._active_reaction
                    self._active_reaction = None
                self._state = EngineState.RECOVERING
                self._error_message = error_message
            elif camera_status == "ERROR":
                if self._active_reaction is not None:
                    finished = self._active_reaction
                    self._active_reaction = None
                self._state = EngineState.ERROR
                self._error_message = error_message
            elif camera_status == "CONNECTED":
                self._error_message = None
                if self._state in (EngineState.RECOVERING, EngineState.ERROR):
                    self._state = EngineState.LIVE_CAMERA
            state = self._state
        if finished and self._on_reaction_finished:
            self._on_reaction_finished(finished, "CAMERA_INTERRUPTED")
        return state

    def emergency_restore(self) -> bool:
        """Priority 1: Immediately abort any active reaction and return to LIVE_CAMERA."""
        finished: Optional[ActiveReaction] = None
        with self._lock:
            if self._active_reaction is not None:
                finished = self._active_reaction
                self._active_reaction = None
            if self._state in (EngineState.REACTION_ACTIVE, EngineState.PAUSED):
                self._state = EngineState.LIVE_CAMERA
            restored = finished is not None
        if finished and self._on_reaction_finished:
            self._on_reaction_finished(finished, "EMERGENCY_RESTORE")
        return restored

    def trigger_manual(
        self,
        meme_id: str,
        meme_name: str,
        file_path: str,
        duration_ms: int = DEFAULT_DURATION_MS,
        cooldown_ms: int = 0,
    ) -> bool:
        """Priority 2: Manual trigger works from LIVE_CAMERA, PAUSED, or replaces an active reaction."""
        now = self._clock()
        replaced: Optional[ActiveReaction] = None
        with self._lock:
            if self._state in (EngineState.RECOVERING, EngineState.ERROR):
                return False
            if self._active_reaction is not None:
                replaced = self._active_reaction
            reaction = ActiveReaction(
                meme_id=meme_id,
                meme_name=meme_name,
                file_path=file_path,
                source=TriggerSource.MANUAL,
                expression_name=None,
                started_at=now,
                duration_ms=self._clamp_duration(duration_ms),
                cooldown_ms=max(0, int(cooldown_ms)),
            )
            self._active_reaction = reaction
            self._state = EngineState.REACTION_ACTIVE

        if replaced and self._on_reaction_finished:
            self._on_reaction_finished(replaced, "REPLACED_BY_MANUAL")
        if self._on_reaction_started:
            self._on_reaction_started(reaction)
        return True

    def trigger_automatic(
        self,
        expression_name: str,
        meme_id: str,
        meme_name: str,
        file_path: str,
        duration_ms: int = DEFAULT_DURATION_MS,
        cooldown_ms: int = DEFAULT_COOLDOWN_MS,
    ) -> bool:
        """Priority 3: Automatic expression trigger. Never interrupts an active reaction."""
        now = self._clock()
        with self._lock:
            if not self._auto_detection_enabled:
                return False
            if self._state != EngineState.LIVE_CAMERA:
                return False
            if self._active_reaction is not None:
                return False
            if now < self._global_auto_cooldown_until:
                return False
            expr_until = self._expression_cooldowns.get(expression_name, 0.0)
            if now < expr_until:
                return False

            clamped_duration = self._clamp_duration(duration_ms)
            safe_cooldown = max(0, int(cooldown_ms))
            reaction = ActiveReaction(
                meme_id=meme_id,
                meme_name=meme_name,
                file_path=file_path,
                source=TriggerSource.AUTOMATIC,
                expression_name=expression_name,
                started_at=now,
                duration_ms=clamped_duration,
                cooldown_ms=safe_cooldown,
            )
            self._active_reaction = reaction
            self._state = EngineState.REACTION_ACTIVE
            # Cooldown begins after the reaction finishes
            finish_time = now + (clamped_duration / 1000.0)
            self._expression_cooldowns[expression_name] = finish_time + (safe_cooldown / 1000.0)
            self._global_auto_cooldown_until = finish_time + min(1.0, safe_cooldown / 1000.0)

        if self._on_reaction_started:
            self._on_reaction_started(reaction)
        return True

    def tick(self) -> tuple[EngineState, Optional[ActiveReaction]]:
        """Advance state machine using monotonic clock. Called by output loop at 30 FPS."""
        now = self._clock()
        finished: Optional[ActiveReaction] = None
        with self._lock:
            if self._state == EngineState.REACTION_ACTIVE and self._active_reaction is not None:
                if self._active_reaction.is_expired(now):
                    finished = self._active_reaction
                    self._active_reaction = None
                    self._state = EngineState.LIVE_CAMERA
            state = self._state
            active = self._active_reaction

        if finished and self._on_reaction_finished:
            self._on_reaction_finished(finished, "COMPLETED")
        return state, active

    def get_snapshot(self) -> dict:
        now = self._clock()
        with self._lock:
            cooldowns_remaining = {
                expr: max(0, int((until - now) * 1000.0))
                for expr, until in self._expression_cooldowns.items()
                if until > now
            }
            return {
                "state": self._state.value,
                "auto_detection_enabled": self._auto_detection_enabled,
                "active_reaction": self._active_reaction.to_dict(now)
                if self._active_reaction
                else None,
                "cooldowns_ms": cooldowns_remaining,
                "error": self._error_message,
            }

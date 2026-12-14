"""Configurable heuristic expression scoring with persistence debouncing and hysteresis."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Optional


@dataclass
class ExpressionConfig:
    name: str
    enabled: bool = True
    threshold: float = 0.55
    persistence_ms: int = 350
    release_threshold: float = 0.30


@dataclass
class _ExpressionRuntime:
    above_since: Optional[float] = None
    armed: bool = True  # Must drop below release_threshold (neutral reset) before re-arming


@dataclass
class ExpressionEvaluation:
    scores: dict[str, float]
    top_expression: Optional[str]
    top_score: float
    triggered_expression: Optional[str]
    persistence_progress: dict[str, float] = field(default_factory=dict)


DEFAULT_EXPRESSION_CONFIGS: dict[str, ExpressionConfig] = {
    "SURPRISE": ExpressionConfig(
        name="SURPRISE",
        enabled=True,
        threshold=0.52,
        persistence_ms=350,
        release_threshold=0.28,
    ),
    "LAUGHING": ExpressionConfig(
        name="LAUGHING",
        enabled=True,
        threshold=0.58,
        persistence_ms=350,
        release_threshold=0.30,
    ),
    "SADNESS": ExpressionConfig(
        name="SADNESS",
        enabled=True,
        threshold=0.45,
        persistence_ms=400,
        release_threshold=0.22,
    ),
    "ANGER": ExpressionConfig(
        name="ANGER",
        enabled=True,
        threshold=0.48,
        persistence_ms=350,
        release_threshold=0.24,
    ),
    "SUSPICIOUS": ExpressionConfig(
        name="SUSPICIOUS",
        enabled=True,
        threshold=0.50,
        persistence_ms=400,
        release_threshold=0.25,
    ),
}


def compute_expression_scores(
    blendshapes: dict[str, float],
    head_yaw_deg: float = 0.0,
    neutral_baseline: Optional[dict[str, float]] = None,
) -> dict[str, float]:
    """Compute heuristic 0..1 expression indicator scores from MediaPipe facial blendshapes.

    Applies cross-expression suppression (e.g., Duchenne smile eye-squint does not trigger
    ANGER/SUSPICIOUS, talking jaw-open alone does not trigger SURPRISE, blinking does not
    spike squint) and optional resting-face neutral baseline subtraction.

    Note: These are geometric facial-action heuristics, not psychological emotion recognition.
    """

    def g(key: str) -> float:
        raw = float(blendshapes.get(key, 0.0))
        if neutral_baseline:
            base = float(neutral_baseline.get(key, 0.0))
            # Subtract resting baseline (capped at 0.45 so strong expressions always remain reachable)
            base_clamped = min(0.45, max(0.0, base))
            if raw <= base_clamped:
                return 0.0
            return min(1.0, (raw - base_clamped) / max(0.25, 1.0 - base_clamped))
        return raw

    # Core facial action cues
    eye_wide = 0.5 * (g("eyeWideLeft") + g("eyeWideRight"))
    jaw_open = g("jawOpen")
    brow_inner_up = g("browInnerUp")
    brow_outer_up = 0.5 * (g("browOuterUpLeft") + g("browOuterUpRight"))
    brow_up = 0.5 * (brow_inner_up + brow_outer_up)
    brow_down = 0.5 * (g("browDownLeft") + g("browDownRight"))

    smile = 0.5 * (g("mouthSmileLeft") + g("mouthSmileRight"))
    cheek_squint = 0.5 * (g("cheekSquintLeft") + g("cheekSquintRight"))
    frown = 0.5 * (g("mouthFrownLeft") + g("mouthFrownRight"))
    nose_sneer = 0.5 * (g("noseSneerLeft") + g("noseSneerRight"))
    mouth_press = 0.5 * (g("mouthPressLeft") + g("mouthPressRight"))
    mouth_shrug_lower = g("mouthShrugLower")

    # Dampen eye squint during blinks so normal blinking doesn't spike ANGER / SUSPICIOUS
    blink = 0.5 * (g("eyeBlinkLeft") + g("eyeBlinkRight"))
    raw_squint = 0.5 * (g("eyeSquintLeft") + g("eyeSquintRight"))
    squint = raw_squint * (1.0 - 0.65 * blink)

    # SURPRISE: wide eyes + open jaw + raised brows
    # Guard against talking (jawOpen alone without wide eyes or raised brows) and wide-mouth laughing
    surprise_raw = 0.38 * eye_wide + 0.34 * jaw_open + 0.28 * brow_up
    if eye_wide < 0.15 and brow_up < 0.20:
        surprise_raw *= 0.35
    if smile > 0.50:
        surprise_raw *= max(0.2, 1.0 - (smile - 0.50) * 1.4)
    surprise = min(1.0, surprise_raw)

    # LAUGHING: bilateral smile + open mouth / cheek squint (Duchenne smile)
    if smile > 0.25 and frown < 0.35:
        laugh_boost = max(jaw_open, 0.85 * cheek_squint)
        laughing = min(1.0, 0.65 * smile + 0.35 * laugh_boost)
    else:
        laughing = 0.35 * smile if frown < 0.35 else 0.0

    # SADNESS: mouth frown + inner brow raise + lower lip shrug
    # Suppress when smiling or doing a surprised wide-eye/open-jaw face
    sadness_raw = 0.55 * frown + 0.35 * brow_inner_up + 0.10 * mouth_shrug_lower
    if frown < 0.15 and brow_inner_up < 0.35:
        sadness_raw *= 0.45
    if smile > 0.25 or eye_wide > 0.35 or jaw_open > 0.40:
        sadness_raw *= 0.25
    sadness = min(1.0, sadness_raw)

    # ANGER: lowered brows + squint + optional nose sneer / lip press
    # Require real brow lowering and suppress during smiling (Duchenne squint != anger)
    anger_raw = 0.62 * brow_down + 0.30 * squint + 0.12 * max(nose_sneer, mouth_press)
    if brow_down < 0.22:
        anger_raw *= 0.30
    if smile > 0.30:
        anger_raw *= max(0.15, 1.0 - (smile - 0.30) * 1.5)
    anger = min(1.0, anger_raw)

    # SUSPICIOUS: side-eye gaze + squint + asymmetric brow + slight head yaw
    # Require intentional side-eye or asymmetric brow/squint, and suppress when smiling/open-mouth
    look_side = max(
        0.5 * (g("eyeLookOutLeft") + g("eyeLookInRight")),
        0.5 * (g("eyeLookInLeft") + g("eyeLookOutRight")),
    )
    brow_asym = abs(g("browOuterUpLeft") - g("browOuterUpRight")) + abs(
        g("browDownLeft") - g("browDownRight")
    )
    yaw_component = min(1.0, abs(head_yaw_deg) / 35.0)
    suspicious_raw = (
        0.45 * look_side
        + 0.28 * squint
        + 0.17 * min(1.0, brow_asym)
        + 0.10 * yaw_component
    )
    if look_side < 0.22 and brow_asym < 0.22:
        suspicious_raw *= 0.45
    if smile > 0.35 or jaw_open > 0.35:
        suspicious_raw *= 0.30
    suspicious = min(1.0, suspicious_raw)

    return {
        "SURPRISE": round(surprise, 4),
        "LAUGHING": round(laughing, 4),
        "SADNESS": round(sadness, 4),
        "ANGER": round(anger, 4),
        "SUSPICIOUS": round(suspicious, 4),
    }


class ExpressionAnalyzer:
    """Evaluates blendshape frames with EMA smoothing, persistence debouncing, and neutral hysteresis."""

    def __init__(
        self,
        configs: Optional[dict[str, ExpressionConfig]] = None,
        clock: Callable[[], float] = time.monotonic,
        sensitivity_multiplier: float = 1.0,
        ema_alpha: float = 0.55,
    ) -> None:
        self._clock = clock
        self._configs: dict[str, ExpressionConfig] = {
            k: ExpressionConfig(
                name=v.name,
                enabled=v.enabled,
                threshold=v.threshold,
                persistence_ms=v.persistence_ms,
                release_threshold=v.release_threshold,
            )
            for k, v in (configs or DEFAULT_EXPRESSION_CONFIGS).items()
        }
        self._runtime: dict[str, _ExpressionRuntime] = {
            name: _ExpressionRuntime() for name in self._configs
        }
        self._sensitivity_multiplier = max(0.5, min(1.5, float(sensitivity_multiplier)))
        self._ema_alpha = max(0.15, min(1.0, float(ema_alpha)))
        self._smoothed_scores: dict[str, float] = {}
        self._neutral_baseline: Optional[dict[str, float]] = None

    @property
    def has_neutral_baseline(self) -> bool:
        return self._neutral_baseline is not None

    def set_neutral_baseline(self, blendshapes: dict[str, float]) -> None:
        self._neutral_baseline = {k: float(v) for k, v in blendshapes.items()}
        self._smoothed_scores.clear()
        self.reset()

    def clear_neutral_baseline(self) -> None:
        self._neutral_baseline = None
        self._smoothed_scores.clear()
        self.reset()

    def update_configs(self, configs: list[ExpressionConfig]) -> None:
        for cfg in configs:
            self._configs[cfg.name] = cfg
            if cfg.name not in self._runtime:
                self._runtime[cfg.name] = _ExpressionRuntime()

    def set_sensitivity(self, multiplier: float) -> None:
        # Higher sensitivity -> slightly lower effective threshold
        self._sensitivity_multiplier = max(0.5, min(1.5, float(multiplier)))

    def reset(self) -> None:
        self._smoothed_scores.clear()
        for rt in self._runtime.values():
            rt.above_since = None
            rt.armed = True

    def evaluate(
        self,
        blendshapes: dict[str, float],
        head_yaw_deg: float = 0.0,
    ) -> ExpressionEvaluation:
        now = self._clock()
        raw_scores = compute_expression_scores(
            blendshapes,
            head_yaw_deg=head_yaw_deg,
            neutral_baseline=self._neutral_baseline,
        )

        # Smooth scores with asymmetric EMA (smooth rising spikes, snappy release on neutral)
        scores: dict[str, float] = {}
        release_alpha = min(1.0, max(self._ema_alpha, 0.75))
        for name, raw_val in raw_scores.items():
            prev = self._smoothed_scores.get(name)
            if prev is None:
                smoothed = raw_val
            else:
                alpha = self._ema_alpha if raw_val >= prev else release_alpha
                smoothed = prev + alpha * (raw_val - prev)
            self._smoothed_scores[name] = smoothed
            scores[name] = round(smoothed, 4)

        top_name = max(scores, key=lambda k: scores[k]) if scores else None
        top_score = scores[top_name] if top_name else 0.0

        triggered_candidates: list[tuple[float, str]] = []
        persistence_progress: dict[str, float] = {}

        for name, cfg in self._configs.items():
            score = scores.get(name, 0.0)
            rt = self._runtime.setdefault(name, _ExpressionRuntime())

            effective_threshold = max(0.15, min(0.95, cfg.threshold / self._sensitivity_multiplier))
            effective_release = min(effective_threshold * 0.7, cfg.release_threshold)
            hold_floor = effective_threshold * 0.85

            if not cfg.enabled:
                rt.above_since = None
                persistence_progress[name] = 0.0
                continue

            if not rt.armed:
                if score <= effective_release:
                    rt.armed = True
                rt.above_since = None
                persistence_progress[name] = 0.0
                continue

            # Start persistence when crossing effective_threshold; tolerate minor dips down to hold_floor
            is_holding = (score >= effective_threshold) or (
                rt.above_since is not None and score >= hold_floor
            )
            if is_holding:
                if rt.above_since is None:
                    rt.above_since = now
                elapsed_ms = (now - rt.above_since) * 1000.0
                req_ms = max(50, cfg.persistence_ms)
                progress = min(1.0, elapsed_ms / req_ms)
                persistence_progress[name] = round(progress, 3)
                # Only trigger if this expression is dominant (within 0.03 of top score)
                if elapsed_ms >= req_ms and score >= effective_threshold and score >= top_score - 0.03:
                    triggered_candidates.append((score, name))
            else:
                rt.above_since = None
                persistence_progress[name] = 0.0

        triggered_expression: Optional[str] = None
        if triggered_candidates:
            triggered_candidates.sort(reverse=True)
            triggered_expression = triggered_candidates[0][1]
            # Disarm triggered expression until user relaxes below release_threshold
            self._runtime[triggered_expression].armed = False
            self._runtime[triggered_expression].above_since = None

        return ExpressionEvaluation(
            scores=scores,
            top_expression=top_name,
            top_score=top_score,
            triggered_expression=triggered_expression,
            persistence_progress=persistence_progress,
        )

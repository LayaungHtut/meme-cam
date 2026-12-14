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
) -> dict[str, float]:
    """Compute heuristic 0..1 expression indicator scores from MediaPipe facial blendshapes.

    Note: These are geometric facial-action heuristics, not psychological emotion recognition.
    """

    def g(key: str) -> float:
        return float(blendshapes.get(key, 0.0))

    # SURPRISE: wide eyes + open jaw + raised brows
    eye_wide = 0.5 * (g("eyeWideLeft") + g("eyeWideRight"))
    jaw_open = g("jawOpen")
    brow_up = (g("browInnerUp") + 0.5 * (g("browOuterUpLeft") + g("browOuterUpRight"))) / 2.0
    surprise = min(1.0, 0.38 * eye_wide + 0.34 * jaw_open + 0.28 * brow_up)

    # LAUGHING: strong bilateral smile + open mouth
    smile = 0.5 * (g("mouthSmileLeft") + g("mouthSmileRight"))
    laughing = min(1.0, 0.65 * smile + 0.35 * jaw_open) if smile > 0.25 else 0.4 * smile

    # SADNESS: mouth frown + inner brow raise
    frown = 0.5 * (g("mouthFrownLeft") + g("mouthFrownRight"))
    sadness = min(1.0, 0.60 * frown + 0.40 * g("browInnerUp"))

    # ANGER: lowered brows + squinting eyes
    brow_down = 0.5 * (g("browDownLeft") + g("browDownRight"))
    squint = 0.5 * (g("eyeSquintLeft") + g("eyeSquintRight"))
    anger = min(1.0, 0.62 * brow_down + 0.38 * squint)

    # SUSPICIOUS: side-eye gaze + asymmetric squint/brow + optional slight head yaw
    look_side = max(
        0.5 * (g("eyeLookOutLeft") + g("eyeLookInRight")),
        0.5 * (g("eyeLookInLeft") + g("eyeLookOutRight")),
    )
    brow_asym = abs(g("browOuterUpLeft") - g("browOuterUpRight")) + abs(
        g("browDownLeft") - g("browDownRight")
    )
    yaw_component = min(1.0, abs(head_yaw_deg) / 35.0)
    suspicious = min(1.0, 0.45 * look_side + 0.30 * squint + 0.15 * min(1.0, brow_asym) + 0.10 * yaw_component)

    return {
        "SURPRISE": round(surprise, 4),
        "LAUGHING": round(laughing, 4),
        "SADNESS": round(sadness, 4),
        "ANGER": round(anger, 4),
        "SUSPICIOUS": round(suspicious, 4),
    }


class ExpressionAnalyzer:
    """Evaluates blendshape frames with persistence debouncing and neutral hysteresis."""

    def __init__(
        self,
        configs: Optional[dict[str, ExpressionConfig]] = None,
        clock: Callable[[], float] = time.monotonic,
        sensitivity_multiplier: float = 1.0,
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

    def update_configs(self, configs: list[ExpressionConfig]) -> None:
        for cfg in configs:
            self._configs[cfg.name] = cfg
            if cfg.name not in self._runtime:
                self._runtime[cfg.name] = _ExpressionRuntime()

    def set_sensitivity(self, multiplier: float) -> None:
        # Higher sensitivity -> slightly lower effective threshold
        self._sensitivity_multiplier = max(0.5, min(1.5, float(multiplier)))

    def reset(self) -> None:
        for rt in self._runtime.values():
            rt.above_since = None
            rt.armed = True

    def evaluate(
        self,
        blendshapes: dict[str, float],
        head_yaw_deg: float = 0.0,
    ) -> ExpressionEvaluation:
        now = self._clock()
        scores = compute_expression_scores(blendshapes, head_yaw_deg=head_yaw_deg)

        triggered_candidates: list[tuple[float, str]] = []
        persistence_progress: dict[str, float] = {}

        for name, cfg in self._configs.items():
            score = scores.get(name, 0.0)
            rt = self._runtime.setdefault(name, _ExpressionRuntime())

            effective_threshold = max(0.15, min(0.95, cfg.threshold / self._sensitivity_multiplier))
            effective_release = min(effective_threshold * 0.7, cfg.release_threshold)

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

            if score >= effective_threshold:
                if rt.above_since is None:
                    rt.above_since = now
                elapsed_ms = (now - rt.above_since) * 1000.0
                req_ms = max(50, cfg.persistence_ms)
                progress = min(1.0, elapsed_ms / req_ms)
                persistence_progress[name] = round(progress, 3)
                if elapsed_ms >= req_ms:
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

        top_name = max(scores, key=lambda k: scores[k]) if scores else None
        top_score = scores[top_name] if top_name else 0.0

        return ExpressionEvaluation(
            scores=scores,
            top_expression=top_name,
            top_score=top_score,
            triggered_expression=triggered_expression,
            persistence_progress=persistence_progress,
        )

"""Unit tests for heuristic expression scoring, persistence debouncing, and neutral hysteresis."""

from __future__ import annotations

from engine.detection.expressions import ExpressionAnalyzer, ExpressionConfig, compute_expression_scores


class FakeClock:
    def __init__(self, start: float = 50.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_compute_expression_scores_categories() -> None:
    surprise_bs = {
        "eyeWideLeft": 0.85,
        "eyeWideRight": 0.80,
        "jawOpen": 0.90,
        "browInnerUp": 0.80,
        "browOuterUpLeft": 0.75,
        "browOuterUpRight": 0.75,
    }
    scores = compute_expression_scores(surprise_bs)
    assert scores["SURPRISE"] > 0.75
    assert scores["ANGER"] < 0.1

    laugh_bs = {"mouthSmileLeft": 0.9, "mouthSmileRight": 0.88, "jawOpen": 0.7}
    laugh_scores = compute_expression_scores(laugh_bs)
    assert laugh_scores["LAUGHING"] > 0.75

    anger_bs = {"browDownLeft": 0.85, "browDownRight": 0.82, "eyeSquintLeft": 0.7, "eyeSquintRight": 0.7}
    anger_scores = compute_expression_scores(anger_bs)
    assert anger_scores["ANGER"] > 0.7


def test_persistence_debounce_and_hysteresis_reset() -> None:
    clock = FakeClock()
    analyzer = ExpressionAnalyzer(
        configs={
            "SURPRISE": ExpressionConfig(
                name="SURPRISE",
                enabled=True,
                threshold=0.55,
                persistence_ms=350,
                release_threshold=0.25,
            )
        },
        clock=clock,
    )

    high_surprise = {
        "eyeWideLeft": 0.9,
        "eyeWideRight": 0.9,
        "jawOpen": 0.9,
        "browInnerUp": 0.8,
        "browOuterUpLeft": 0.8,
        "browOuterUpRight": 0.8,
    }
    neutral = {}

    # Initial frame above threshold does not trigger immediately
    ev1 = analyzer.evaluate(high_surprise)
    assert ev1.triggered_expression is None

    # After 200ms still building persistence
    clock.advance(0.20)
    ev2 = analyzer.evaluate(high_surprise)
    assert ev2.triggered_expression is None
    assert 0.5 <= ev2.persistence_progress["SURPRISE"] < 1.0

    # After 360ms total -> triggers!
    clock.advance(0.16)
    ev3 = analyzer.evaluate(high_surprise)
    assert ev3.triggered_expression == "SURPRISE"

    # Holding expression continuously must NOT re-trigger until neutral hysteresis reset
    clock.advance(0.50)
    ev4 = analyzer.evaluate(high_surprise)
    assert ev4.triggered_expression is None

    # Relax to neutral -> re-arms expression
    clock.advance(0.10)
    analyzer.evaluate(neutral)

    # Now holding again for 350ms can trigger again
    clock.advance(0.05)
    assert analyzer.evaluate(high_surprise).triggered_expression is None
    clock.advance(0.36)
    assert analyzer.evaluate(high_surprise).triggered_expression == "SURPRISE"


def test_cross_expression_suppression_and_neutral_calibration() -> None:
    # 1. Duchenne smile (smile + eye squint) must score LAUGHING, NOT ANGER or SUSPICIOUS
    duchenne_smile = {
        "mouthSmileLeft": 0.85,
        "mouthSmileRight": 0.85,
        "cheekSquintLeft": 0.70,
        "cheekSquintRight": 0.70,
        "eyeSquintLeft": 0.65,
        "eyeSquintRight": 0.65,
        "browDownLeft": 0.20,
        "browDownRight": 0.20,
    }
    s_smile = compute_expression_scores(duchenne_smile)
    assert s_smile["LAUGHING"] > 0.70
    assert s_smile["ANGER"] < 0.20
    assert s_smile["SUSPICIOUS"] < 0.20

    # 2. Talking (jawOpen alone) must NOT trigger SURPRISE
    talking = {"jawOpen": 0.75}
    s_talk = compute_expression_scores(talking)
    assert s_talk["SURPRISE"] < 0.20

    # 3. Blinking with squint must NOT trigger ANGER
    blinking = {
        "eyeBlinkLeft": 0.90,
        "eyeBlinkRight": 0.90,
        "eyeSquintLeft": 0.70,
        "eyeSquintRight": 0.70,
    }
    s_blink = compute_expression_scores(blinking)
    assert s_blink["ANGER"] < 0.20
    assert s_blink["SUSPICIOUS"] < 0.20

    # 4. Neutral baseline calibration zeroes out a resting face with elevated browDown/frown
    resting_face = {
        "browDownLeft": 0.32,
        "browDownRight": 0.30,
        "mouthFrownLeft": 0.30,
        "mouthFrownRight": 0.28,
        "eyeSquintLeft": 0.25,
        "eyeSquintRight": 0.25,
    }
    s_before = compute_expression_scores(resting_face)
    assert s_before["ANGER"] > 0.20
    s_after = compute_expression_scores(resting_face, neutral_baseline=resting_face)
    assert all(v == 0.0 for v in s_after.values())

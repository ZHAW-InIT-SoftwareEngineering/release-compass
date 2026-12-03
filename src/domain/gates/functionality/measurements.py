"""Expose a FunctionalityGate's test results as gate-agnostic measurements.

This is the only module that knows which functionality metrics are scored
(ADR 0017).
"""

from src.domain.gates.functionality.functionality_gate import (
    FunctionalityGate,
    TestCaseResult,
)
from src.domain.gates.gate import GateKind
from src.domain.scoring import Measure, Measurement


def _pass_rate(test: TestCaseResult) -> float | None:
    """100 for a passed test, 0 for a failed one, None if neither is stated."""
    if test.passed and not test.failed:
        return 100.0
    if test.failed and not test.passed:
        return 0.0
    return None


def _weight(test: TestCaseResult) -> float:
    # Pending and skipped tests did not run, so they are recorded, not scored.
    return 0.0 if test.pending or test.skipped else 1.0


def functionality_measure(gate: FunctionalityGate) -> Measure:
    def measure(metric: str, aggregation: str) -> list[Measurement]:
        return [
            Measurement(
                name,
                f"tests[{name}].{aggregation}",
                _pass_rate(test),
                "%",
                _weight(test),
            )
            for name, test in sorted(gate.tests.items())
        ]

    return measure


KIND = GateKind(
    name="functionality",
    gate=FunctionalityGate,
    read=functionality_measure,
    supported={"test_outcomes": ("pass_rate_percent",)},
)

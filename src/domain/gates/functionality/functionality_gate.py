"""Canonical domain models for the functionality gate (ADR 0017)."""

from dataclasses import dataclass, field

from src.domain.gates.gate import Gate


@dataclass
class TestOutcomes:
    """How many tests a run registered, and how each ended."""

    tests: int
    passed: int
    failed: int
    pending: int
    skipped: int


@dataclass
class TestCaseResult:
    """One executed or skipped test of a run."""

    name: str
    passed: bool
    failed: bool
    pending: bool
    skipped: bool
    duration_ms: float | None = None
    supporting_evidence: dict[str, object] = field(default_factory=dict)


@dataclass
class FunctionalityGate(Gate):
    """Functional test evidence normalized from a single report/run."""

    test_outcomes: TestOutcomes | None = None
    # Test name (unique within the run) -> its result.
    tests: dict[str, TestCaseResult] = field(default_factory=dict)

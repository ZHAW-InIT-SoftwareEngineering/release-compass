"""Supported gate types and the measurements each stores (ADR 0012).

Every store keeps exactly the measurements scoring can request, so adapters
read them from here instead of knowing individual gates.
"""

from collections.abc import Iterator
from typing import Any

from src.domain.gates.functionality import measurements as functionality
from src.domain.gates.gate import Gate, GateKind
from src.domain.gates.performance import measurements as performance
from src.domain.scoring import Measurement

GATE_KINDS: dict[type[Gate], GateKind[Any]] = {
    kind.gate: kind for kind in (performance.KIND, functionality.KIND)
}


def gate_class(gate_type: str) -> type[Gate]:
    """The domain gate filled by sources mapped to ``gate_type``."""
    for kind in GATE_KINDS.values():
        if kind.name == gate_type:
            return kind.gate
    raise ValueError(f"Unsupported gate type {gate_type!r}")


def gate_kind(gate: Gate) -> GateKind[Any]:
    try:
        return GATE_KINDS[type(gate)]
    except KeyError:
        raise ValueError(f"Unsupported gate type {type(gate).__name__}") from None


def gate_measurements(gate: Gate) -> Iterator[tuple[str, str, Measurement]]:
    """Yield (metric, statistic, measurement) for every supported statistic."""
    kind = gate_kind(gate)
    measure = kind.measure(gate)
    for metric, statistics in kind.supported.items():
        for statistic in statistics:
            for measurement in measure(metric, statistic):
                yield metric, statistic, measurement

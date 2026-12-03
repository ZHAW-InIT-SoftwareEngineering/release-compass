from collections.abc import Callable, Mapping
from dataclasses import dataclass
from uuid import UUID

from src.domain.scoring import Measure, Measurement


@dataclass
class Gate:
    baseline_report_id: UUID | None = None


@dataclass(frozen=True)
class GateKind[G: Gate]:
    """What a gate supplies so scoring and stores stay gate-agnostic (ADR 0012).

    Each gate's ``measurements`` module defines one; the registry lists them.
    """

    # Names the gate in configs, stored reports and tools.
    name: str
    gate: type[G]
    # Reads (metric, aggregation) from a gate; called only for supported pairs.
    read: Callable[[G], Measure]
    # Metric -> aggregations a target may name.
    supported: Mapping[str, tuple[str, ...]]

    def measure(self, gate: G) -> Measure:
        """``read`` that rejects metrics and aggregations not in ``supported``."""
        read = self.read(gate)

        def measure(metric: str, aggregation: str) -> list[Measurement]:
            if aggregation not in self.supported.get(metric, ()):
                raise ValueError(
                    f"Unsupported {self.name} measure {metric}.{aggregation}"
                )
            return read(metric, aggregation)

        return measure

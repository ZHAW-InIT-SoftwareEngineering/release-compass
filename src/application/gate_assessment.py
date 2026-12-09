"""Composition of the configured gates with the gate-agnostic assessment."""

from collections.abc import Mapping

from src.application.ports.outbound.report_repository import ReportRepository
from src.application.use_cases.assess_reports import AssessmentService
from src.domain.assessment import GateDefinition
from src.domain.gates.registry import GATE_KINDS
from src.domain.scoring import POLICY_VERSION
from src.domain.targets import MetricTarget, check_targets


def build_assessment_service(
    repository: ReportRepository,
    targets: Mapping[str, Mapping[str, MetricTarget]],
) -> AssessmentService:
    """Require each gate type in ``targets``, scored against its targets."""
    supported = {kind.name: kind.supported for kind in GATE_KINDS.values()}
    definitions = []
    for gate_type, gate_targets in targets.items():
        if gate_type not in supported:
            raise ValueError(
                f"Unsupported gate type {gate_type!r}; use one of "
                f"{', '.join(sorted(supported))}"
            )
        check_targets(gate_targets, supported[gate_type])
        definitions.append(GateDefinition(gate_type, gate_targets, POLICY_VERSION))
    return AssessmentService(repository, definitions)

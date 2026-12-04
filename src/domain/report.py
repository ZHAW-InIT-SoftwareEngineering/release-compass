from dataclasses import dataclass, field
from uuid import UUID, uuid4

from src.domain.gates.gate import Gate


@dataclass
class Report:
    report_id: UUID = field(default_factory=uuid4)
    generated_at_date: str | None = None
    generated_at_time: str | None = None
    gates: list[Gate] = field(default_factory=list)
    source_fingerprint: str | None = None
    ingestion_sequence: int | None = None
    # Every file the report was imported from, aliases included (ADR 0018).
    source_paths: list[str] = field(default_factory=list)

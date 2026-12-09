"""Incrementally import static report sources, independently of client configuration."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from src.application.ports.outbound.report_ingestion import ReportIngestionPort
from src.application.ports.outbound.report_repository import ReportRepository
from src.domain.gates.registry import gate_kind
from src.domain.history import generated_at, report_order
from src.domain.report import Report


@dataclass(frozen=True)
class GateInput:
    path: Path
    # Names the ingestion mapping; required so the format is never guessed.
    source: str


@dataclass(frozen=True)
class ReportInput:
    """One report: the source file of each of its gates (ADR 0018)."""

    # Gate type -> the file filling that gate.
    gates: Mapping[str, GateInput]
    # Fallback when no source file states its timestamp (ADR 0009).
    generated_at_date: str | None = None
    generated_at_time: str | None = None

    def __post_init__(self):
        if not self.gates:
            raise ValueError("A report needs at least one gate input")

    @property
    def paths(self) -> list[str]:
        return [str(self.gates[gate_type].path) for gate_type in sorted(self.gates)]


@dataclass
class _ImportBatch:
    latest_stored_at: datetime | None
    next_sequence: int
    pending: dict[str, Report]
    aliases: dict[UUID, list[str]]
    selected: list[Report]


def import_reports(
    inputs: list[ReportInput],
    ingestion: ReportIngestionPort,
    repository: ReportRepository,
) -> list[Report]:
    batch = _new_import_batch(repository)
    for item in inputs:
        _import_report(item, ingestion, repository, batch)
    _persist_import_batch(repository, batch)
    return batch.selected


def _new_import_batch(repository: ReportRepository) -> _ImportBatch:
    state = repository.import_state()
    return _ImportBatch(
        latest_stored_at=state.latest_generated_at,
        next_sequence=state.max_ingestion_sequence,
        pending={},
        aliases={},
        selected=[],
    )


def _import_report(
    item: ReportInput,
    ingestion: ReportIngestionPort,
    repository: ReportRepository,
    batch: _ImportBatch,
) -> None:
    file_hashes = {path: _file_hash(Path(path)) for path in item.paths}
    fingerprint = _fingerprint(file_hashes.values())
    report = batch.pending.get(fingerprint) or repository.get_by_fingerprint(
        fingerprint
    )
    if report is not None:
        _reuse_report(report, item, batch)
        return

    runs = [
        _ingest_gate(gate_type, gate_input, ingestion)
        for gate_type, gate_input in sorted(item.gates.items())
    ]
    for path, file_hash in file_hashes.items():
        _ensure_source_unchanged(Path(path), file_hash)
    report = Report(gates=[gate for run in runs for gate in run.gates])
    _apply_timestamp(report, runs, item)
    _reject_backdated_report(report, item, batch.latest_stored_at)
    batch.next_sequence += 1
    report.ingestion_sequence = batch.next_sequence
    report.source_fingerprint = fingerprint
    report.source_paths = item.paths
    batch.pending[fingerprint] = report
    batch.selected.append(report)


def _file_hash(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _fingerprint(file_hashes: Iterable[str]) -> str:
    """Identify a report by its set of source files, in any order (ADR 0018)."""
    return sha256("\n".join(sorted(file_hashes)).encode()).hexdigest()


def _ingest_gate(
    gate_type: str, gate_input: GateInput, ingestion: ReportIngestionPort
) -> Report:
    """Ingest one source file, which must fill exactly the configured gate."""
    run = ingestion.ingest(gate_input.path, gate_input.source)
    filled = [gate_kind(gate).name for gate in run.gates]
    if filled != [gate_type]:
        raise ValueError(
            f"Source {gate_input.path} as {gate_input.source!r} fills "
            f"{filled or 'no gate'}, configured as {gate_type!r}"
        )
    return run


def _reuse_report(report: Report, item: ReportInput, batch: _ImportBatch) -> None:
    batch.aliases.setdefault(report.report_id, []).extend(item.paths)
    batch.selected.append(report)


def _ensure_source_unchanged(path: Path, file_hash: str) -> None:
    # Static sources must not change between hashing and normalization.
    if _file_hash(path) != file_hash:
        raise ValueError(f"Report changed during import: {path}")


def _apply_timestamp(report: Report, runs: list[Report], item: ReportInput) -> None:
    """Use the latest source timestamp, else the configured one (ADR 0018)."""
    stamped = []
    for run, path in zip(runs, item.paths, strict=True):
        if (run.generated_at_date is None) != (run.generated_at_time is None):
            raise ValueError(f"Report {path} must provide both generated-at fields")
        if run.generated_at_date is not None:
            stamped.append(run)
    if stamped:
        latest = max(stamped, key=generated_at)
        report.generated_at_date = latest.generated_at_date
        report.generated_at_time = latest.generated_at_time
        return
    paths = ", ".join(item.paths)
    if (item.generated_at_date is None) != (item.generated_at_time is None):
        raise ValueError(
            f"Report configuration {paths} must provide both generated-at fields"
        )
    if item.generated_at_date is None:
        raise ValueError(f"Report {paths} has no complete generated-at timestamp")
    report.generated_at_date = item.generated_at_date
    report.generated_at_time = item.generated_at_time


def _reject_backdated_report(
    report: Report, item: ReportInput, latest_stored_at: datetime | None
) -> None:
    timestamp = generated_at(report)
    if latest_stored_at is not None and timestamp < latest_stored_at:
        raise ValueError(f"Backdated import rejected: {', '.join(item.paths)}")


def _persist_import_batch(repository: ReportRepository, batch: _ImportBatch) -> None:
    reports = sorted(batch.pending.values(), key=report_order)
    repository.save_import_batch(reports, batch.aliases)

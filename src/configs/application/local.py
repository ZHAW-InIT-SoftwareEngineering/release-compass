from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    ValidationInfo,
    model_validator,
)


def _resolve(path: Path, info: ValidationInfo) -> Path:
    """Join a relative path onto the config dir given as validation context."""
    base_dir = (info.context or {}).get("base_dir")
    if base_dir is None or str(path) == ":memory:":
        return path
    return base_dir / path


# A path in local.yaml: relative to the config dir, absolute paths kept (ADR 0019).
ConfigPath = Annotated[Path, AfterValidator(_resolve)]


class SystemConfig(BaseModel):
    # Adapter of ReportRepository used by the composition root (ADR 0013).
    store: Literal["knowledge_base", "sqlite"] = "knowledge_base"
    # Folder of the knowledge base Turtle files, e.g. facts.ttl.
    kb_dir: ConfigPath | None = None
    db_path: ConfigPath | None = None
    # LLM endpoint config, e.g. OpenRouter or self-hosted SGLang (ADR 0016).
    llm: ConfigPath
    # Phoenix tracing (ADR 0010) and the CI/CD dispatch target.
    trace: ConfigPath
    cicd: ConfigPath

    @model_validator(mode="after")
    def _check_store_path(self):
        path = self.kb_dir if self.store == "knowledge_base" else self.db_path
        if path is None:
            name = "kb_dir" if self.store == "knowledge_base" else "db_path"
            raise ValueError(f"Store {self.store!r} requires system.{name}")
        return self


class IngestionConfig(BaseModel):
    # Source name -> HTML mapping configuration file.
    mappings: dict[str, ConfigPath]


class GateInputConfig(BaseModel):
    """The source file filling one gate of a report (ADR 0018)."""

    path: ConfigPath
    source: str


class ReportInputConfig(BaseModel):
    # Gate type -> its source file; at least one gate.
    gates: dict[str, GateInputConfig] = Field(min_length=1)
    # Fallback when no source file states its timestamp (ADR 0009).
    generated_at_date: str | None = None
    generated_at_time: str | None = None


class DataConfig(BaseModel):
    reports: list[ReportInputConfig]


class LocalConfig(BaseModel):
    system: SystemConfig
    ingestion: IngestionConfig
    # Required gate type -> its targets file (ADR 0005, ADR 0012).
    gates: dict[str, ConfigPath] = Field(min_length=1)
    data: DataConfig

    @model_validator(mode="after")
    def _check_report_gates(self):
        for report in self.data.reports:
            for gate_type, item in report.gates.items():
                if gate_type not in self.gates:
                    raise ValueError(
                        f"Report {item.path} fills gate {gate_type!r} "
                        "without configured targets"
                    )
                if item.source not in self.ingestion.mappings:
                    raise ValueError(
                        f"Report {item.path} uses source {item.source!r} "
                        "without an ingestion mapping"
                    )
        return self


def load_local_config(path: Path, base_dir: Path) -> LocalConfig:
    """Load local.yaml with every relative path resolved against ``base_dir``."""
    with path.open(encoding="utf-8") as config_file:
        config_data = yaml.safe_load(config_file)
    return LocalConfig.model_validate(config_data, context={"base_dir": base_dir})

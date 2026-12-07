from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph.state import CompiledStateGraph

from src.adapters.outbound.github_dispatch import GitHubDispatch
from src.adapters.outbound.html_report import HTMLReport
from src.adapters.outbound.ontology.turtle_kb import TurtleKB
from src.adapters.outbound.sqlite.sqlite_db import SQLiteDB
from src.adapters.outbound.yaml_target_source import YamlTargetSource
from src.application.gate_assessment import build_assessment_service
from src.application.ports.outbound.report_questions import ReportQuestions
from src.application.ports.outbound.report_repository import ReportRepository
from src.application.use_cases.answer_report_questions import (
    ReportNotFoundError,
    ReportQuestionService,
)
from src.application.use_cases.import_reports import (
    GateInput,
    ReportInput,
    import_reports,
)
from src.configs.application.local import LocalConfig, SystemConfig
from src.configs.cicd.github_dispatch_config import load_github_dispatch_config
from src.configs.env import read_env_file
from src.configs.ingestion.html_mapping import load_html_mapping
from src.configs.llm.llm_config import load_llm_config
from src.domain.assessment import Outcome
from src.domain.history import report_order
from src.domain.report import Report
from src.harness.graph import build_graph
from src.harness.system.system_prompt import system_prompt
from src.harness.tools.cicd_tools import build_cicd_tool
from src.harness.tools.report_tools import build_tools
from src.llm.llm import init_llm


@dataclass(frozen=True)
class ChatSession:
    """A ready-to-chat agent, independent of the user interface driving it."""

    graph: CompiledStateGraph
    system_prompt: str
    trace_metadata: dict[str, str]


class Store(ReportRepository, ReportQuestions, Protocol):
    """Import, assessment and question answering in one store."""


def open_repository(system: SystemConfig) -> Store:
    """The configured store; every store implements the same port (ADR 0013)."""
    match system.store:
        case "knowledge_base":
            return _open_knowledge_base(system)
        case "sqlite":
            return _open_sqlite(system)
        case unknown:
            raise ValueError(f"Unsupported store: {unknown!r}")


def _open_knowledge_base(system: SystemConfig) -> TurtleKB:
    assert system.kb_dir is not None
    return TurtleKB(system.kb_dir)


def _open_sqlite(system: SystemConfig) -> SQLiteDB:
    assert system.db_path is not None
    return SQLiteDB(system.db_path)


@dataclass(frozen=True)
class AssessedReports:
    """Imported and assessed reports, ready for questions; needs no LLM.

    Shared by every interface on top of the config dir: the CLI chat now, an
    MCP server later.
    """

    questions: ReportQuestionService
    current_report: Report
    assessment_version: str

    def current_outcome(self) -> Outcome | None:
        """The current report's outcome; None when it is missing."""
        try:
            return self.questions.describe_report(self.current_report.report_id).outcome
        except ReportNotFoundError:
            return None


def load_assessed_reports(config: LocalConfig) -> AssessedReports:
    """Import the configured reports and assess them against the gate targets."""
    repository = open_repository(config.system)
    reports = import_reports(
        [
            ReportInput(
                {
                    gate_type: GateInput(gate.path, gate.source)
                    for gate_type, gate in item.gates.items()
                },
                item.generated_at_date,
                item.generated_at_time,
            )
            for item in config.data.reports
        ],
        HTMLReport(
            {
                source: load_html_mapping(path)
                for source, path in config.ingestion.mappings.items()
            }
        ),
        repository,
    )
    if not reports:
        raise ValueError("At least one stored report is required for chat")
    assessment = build_assessment_service(
        repository,
        {
            gate_type: YamlTargetSource(path).targets()
            for gate_type, path in config.gates.items()
        },
    )

    assessment.prepare()
    return AssessedReports(
        questions=ReportQuestionService(repository, assessment.gates),
        current_report=max(reports, key=report_order),
        assessment_version=assessment.version,
    )


def build_chat_session(config: LocalConfig, env_file: Path) -> ChatSession:
    """Assess the reports, then wire the LLM, tools and graph.

    ``config`` comes from the config dir with its paths resolved; secrets are
    read from ``env_file`` only.
    """
    assessed = load_assessed_reports(config)
    current_report = assessed.current_report

    def deployment_payload() -> dict[str, str]:
        """The dispatch's client payload; the graph only lets 'pass' through."""
        return {
            "report_id": str(current_report.report_id),
            "outcome": assessed.current_outcome() or "missing",
        }

    cicd_config = load_github_dispatch_config(config.system.cicd)
    # A missing token only fails the CI/CD call, so report questions still work.
    dispatch = GitHubDispatch(
        cicd_config, read_env_file(cicd_config.token_env, env_file)
    )
    tools = [
        *build_tools(assessed.questions),
        build_cicd_tool(dispatch, deployment_payload),
    ]
    model_with_tools = init_llm(
        load_llm_config(config.system.llm), env_file
    ).bind_tools(tools)

    # One checkpointer for the process; conversations are separated by thread_id.
    graph = build_graph(
        model_with_tools, tools, MemorySaver(), assessed.current_outcome
    )
    return ChatSession(
        graph=graph,
        system_prompt=system_prompt(current_report),
        trace_metadata={
            "current_report_id": str(current_report.report_id),
            "assessment_version": assessed.assessment_version,
            "store": config.system.store,
        },
    )

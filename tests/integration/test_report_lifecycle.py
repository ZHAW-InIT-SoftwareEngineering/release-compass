import json
import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from src.adapters.outbound.html_report import HTMLReport
from src.adapters.outbound.ontology.turtle_kb import TurtleKB
from src.adapters.outbound.sqlite.sqlite_db import SQLiteDB
from src.adapters.outbound.yaml_target_source import YamlTargetSource
from src.application.gate_assessment import build_assessment_service
from src.application.use_cases.answer_report_questions import ReportQuestionService
from src.application.use_cases.import_reports import (
    GateInput,
    ReportInput,
    import_reports,
)
from src.configs.ingestion.html_mapping import load_html_mapping
from src.domain.gates.functionality.functionality_gate import FunctionalityGate
from src.domain.gates.performance.performance_gate import PerformanceGate
from src.harness.tools.report_tools import build_tools

ROOT = Path(__file__).resolve().parents[2]
TEASTORE = ROOT / "data/raw/reports/example_reports/TeaStoreReports"
LOCUST_PATH = TEASTORE / "Locust/Locust_TeaStore_Report_Original.html"
CYPRESS_PATH = TEASTORE / "Cypress_Mocha/Cypress_TeaStore_Report_Original.html"
REPORT_PATHS = {str(LOCUST_PATH), str(CYPRESS_PATH)}
GATE_TYPES = ["performance", "functionality"]
TARGETS = {
    gate_type: YamlTargetSource(
        ROOT / f"configs/gates/{gate_type}/{gate_type}_gate.yaml"
    ).targets()
    for gate_type in GATE_TYPES
}

KB_OUTCOME = """
SELECT ?generated_at ?path ?outcome WHERE {
    ?report ai2core:has_id ?id ;
            release-compass:generated_at ?generated_at ;
            release-compass:source_path ?path ;
            release-compass:outcome ?outcome .
}
"""


class RealReportFlowTests(unittest.TestCase):
    """The real TeaStore Original run (Locust + Cypress), in each store."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.ingestion = HTMLReport(
            {
                source: load_html_mapping(ROOT / f"configs/ingestion/{source}.yaml")
                for source in ("locust", "mochawesome")
            }
        )

    def import_and_assess(self, repository, report=None):
        report = report or ReportInput(
            {
                "performance": GateInput(LOCUST_PATH, "locust"),
                "functionality": GateInput(CYPRESS_PATH, "mochawesome"),
            }
        )
        (imported,) = import_reports([report], self.ingestion, repository)
        service = build_assessment_service(repository, TARGETS)
        service.prepare()
        return imported, service.version

    def test_imports_one_gate_per_file(self):
        imported, _ = self.import_and_assess(TurtleKB(self.directory))
        tests, performance = imported.gates
        assert isinstance(performance, PerformanceGate)
        assert isinstance(tests, FunctionalityGate)
        assert performance.response_time is not None
        self.assertEqual(performance.response_time.observation_count, 194700)
        self.assertEqual(len(performance.transactions), 1129)
        self.assertEqual(len(tests.tests), 23)
        self.assertTrue(all(test.passed for test in tests.tests.values()))

    def test_knowledge_base_flow(self):
        imported, version = self.import_and_assess(TurtleKB(self.directory))
        reopened = TurtleKB(self.directory)
        reopened.open_assessment(version)
        rows = reopened.select(KB_OUTCOME, {"id": str(imported.report_id)})
        # The Locust run ended after the Cypress run, so it dates the report.
        self.assertEqual(
            {row["generated_at"] for row in rows},
            {datetime(2026, 11, 10, 10, 2, 29, tzinfo=UTC)},
        )
        self.assertEqual({row["path"] for row in rows}, REPORT_PATHS)
        self.assertTrue(all(str(row["outcome"]).endswith("#pass") for row in rows))

    def test_sqlite_flow(self):
        path = self.directory / "reports.sqlite3"
        repository = SQLiteDB(path)
        self.addCleanup(repository.close)
        imported, version = self.import_and_assess(repository)
        connection = sqlite3.connect(path)
        self.addCleanup(connection.close)
        rows = connection.execute(
            """SELECT r.generated_at, p.path, a.outcome FROM reports r
               JOIN source_paths p USING (report_id)
               JOIN report_assessments a USING (report_id)
               WHERE r.report_id = ? AND a.version = ?""",
            (str(imported.report_id), version),
        ).fetchall()
        self.assertEqual(
            sorted(rows),
            sorted(
                ("2026-11-10T10:02:29+00:00", path, "pass") for path in REPORT_PATHS
            ),
        )

    def test_failing_tests_fail_the_report_and_are_named(self):
        wrong_total = (
            TEASTORE / "Cypress_Mocha/Cypress_TeaStore_Report_WrongTotalCost.html"
        )
        report = ReportInput({"functionality": GateInput(wrong_total, "mochawesome")})
        store = TurtleKB(self.directory)
        imported, _ = self.import_and_assess(store, report)
        tools = {
            tool.name: tool
            for tool in build_tools(ReportQuestionService(store, GATE_TYPES))
        }
        answer = json.loads(
            tools["explain_outcome"].invoke({"report_id": str(imported.report_id)})
        )
        self.assertEqual(answer["outcome"], "fail")
        self.assertEqual(answer["missing_required_gates"], ["performance"])
        ((metric,),) = [gate["metrics"] for gate in answer["gates"]]
        self.assertEqual(metric["metric"], "test_outcomes")
        self.assertEqual(metric["score"], 20 / 23)
        self.assertEqual(
            {source["source"] for source in metric["missing_target"]},
            {
                "Shopping cart should add a product to the card",
                "Shopping cart should add different products to the cart",
                "Shopping cart should update the quantity",
            },
        )

    def test_both_stores_give_the_same_tool_answers(self):
        """The real report's tool answers are equal and short enough for the LLM."""
        sqlite_store = SQLiteDB(self.directory / "reports.sqlite3")
        self.addCleanup(sqlite_store.close)
        answers = []
        for store in (TurtleKB(self.directory / "kb"), sqlite_store):
            imported, _ = self.import_and_assess(store)
            report_id = imported.report_id
            tools = {
                tool.name: tool
                for tool in build_tools(ReportQuestionService(store, GATE_TYPES))
            }
            arguments = {"report_id": str(report_id)}

            def answer(name, extra=None, tools=tools, report_id=report_id):
                # Each import assigns a new UUID; compare everything else.
                arguments = {"report_id": str(report_id)} | (extra or {})
                text = tools[name].invoke(arguments)
                return json.loads(text.replace(str(report_id), "<report>"))

            answers.append(
                {
                    name: answer(name)
                    for name in ("describe_report", "get_baseline", "explain_outcome")
                }
                | {
                    "compare_gate": answer(
                        "compare_gate", {"baseline_report_id": str(report_id)}
                    ),
                    "compare_tests": answer(
                        "compare_gate",
                        {
                            "baseline_report_id": str(report_id),
                            "gate_type": "functionality",
                            "metric": "test_outcomes",
                            "statistic": "pass_rate_percent",
                        },
                    ),
                }
            )
            self.assertLess(len(tools["explain_outcome"].invoke(arguments)), 10_000)
        knowledge_base, sqlite = answers
        self.assertEqual(knowledge_base, sqlite)
        self.assertEqual(knowledge_base["explain_outcome"]["outcome"], "pass")
        self.assertEqual(knowledge_base["compare_gate"]["matched_sources"], 1129)
        self.assertEqual(knowledge_base["compare_tests"]["matched_sources"], 23)


if __name__ == "__main__":
    unittest.main()

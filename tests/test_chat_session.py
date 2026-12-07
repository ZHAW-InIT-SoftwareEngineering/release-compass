import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.adapters.outbound.ontology.turtle_kb import (
    FACTS_FILE,
    TurtleKB,
)
from src.chat_session import build_chat_session
from src.configs.application.local import LocalConfig
from tests.example_sut import CONFIG_DIR
from tests.example_sut import TEASTORE_REPORTS as TEASTORE

# The original TeaStore run: a Locust file and a Cypress (Mochawesome) file.
EXAMPLE_REPORT = {
    "gates": {
        "performance": {
            "path": TEASTORE / "Locust/Locust_TeaStore_Report_Original.html",
            "source": "locust",
        },
        "functionality": {
            "path": TEASTORE / "Cypress_Mocha/Cypress_TeaStore_Report_Original.html",
            "source": "mochawesome",
        },
    }
}

OPENROUTER_CONFIG = "llm/openrouter.yaml"
SGLANG_CONFIG = "llm/sglang.yaml"


class BuildChatSessionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.kb_dir = Path(directory.name) / "kb"
        self.env_file = Path(directory.name) / ".env"

    def build(self, reports, store="knowledge_base", llm=OPENROUTER_CONFIG):
        config = LocalConfig.model_validate(
            {
                "system": {
                    "store": store,
                    "kb_dir": self.kb_dir,
                    "db_path": self.kb_dir.parent / "reports.sqlite3",
                    "llm": llm,
                    "trace": "trace/trace.yaml",
                    "cicd": "cicd/github_dispatch.yaml",
                },
                "ingestion": {
                    "mappings": {
                        "locust": "ingestion/locust.yaml",
                        "mochawesome": "ingestion/mochawesome.yaml",
                    }
                },
                "gates": {
                    "performance": "gates/performance/performance_gate.yaml",
                    "functionality": "gates/functionality/functionality_gate.yaml",
                },
                "data": {"reports": reports},
            },
            context={"base_dir": CONFIG_DIR},
        )
        self.llm = Mock()
        with (
            patch("src.chat_session.init_llm", return_value=self.llm) as init_llm,
            patch("src.chat_session.GitHubDispatch") as dispatch,
            patch("src.chat_session.read_env_file") as read_env_file,
        ):
            self.dispatch = dispatch.return_value
            session = build_chat_session(config, self.env_file)
            ((self.llm_config, self.llm_env_file), _) = init_llm.call_args
            ((_, self.token_env_file), _) = read_env_file.call_args
            return session

    def bound_tool(self, name):
        (tools,), _ = self.llm.bind_tools.call_args
        return next(tool for tool in tools if tool.name == name)

    def bound_tool_names(self):
        (tools,), _ = self.llm.bind_tools.call_args
        return [tool.name for tool in tools]

    def test_imports_assesses_and_wires_tools_on_knowledge_base(self):
        session = self.build([EXAMPLE_REPORT])

        self.assertEqual(session.trace_metadata["store"], "knowledge_base")
        self.assertIn(
            session.trace_metadata["current_report_id"], session.system_prompt
        )
        self.assertEqual(
            self.bound_tool_names(),
            [
                "describe_report",
                "get_previous_report",
                "get_baseline",
                "compare_gate",
                "explain_outcome",
                "cicd_tool",
            ],
        )
        self.assertTrue((self.kb_dir / FACTS_FILE).exists())
        self.assertEqual(len(list(self.kb_dir.glob("assessment-*.ttl"))), 1)
        rows = TurtleKB(self.kb_dir).select(
            "SELECT ?report WHERE { ?report a release-compass:Report }"
        )
        self.assertEqual(len(rows), 1)
        gate_types = TurtleKB(self.kb_dir).select(
            "SELECT ?type WHERE { ?gate release-compass:gate_type ?type }"
        )
        self.assertEqual(
            {str(row["type"]) for row in gate_types}, {"performance", "functionality"}
        )

    def test_cicd_tool_dispatches_current_report_payload(self):
        session = self.build([EXAMPLE_REPORT])

        self.bound_tool("cicd_tool").invoke({})

        self.dispatch.trigger.assert_called_once_with(
            {
                "report_id": session.trace_metadata["current_report_id"],
                "outcome": "pass",
            }
        )

    def test_imports_and_assesses_in_sqlite_when_configured(self):
        session = self.build([EXAMPLE_REPORT], "sqlite")
        self.assertEqual(session.trace_metadata["store"], "sqlite")
        self.assertFalse(self.kb_dir.exists())
        connection = sqlite3.connect(self.kb_dir.parent / "reports.sqlite3")
        self.addCleanup(connection.close)
        self.assertEqual(
            connection.execute("SELECT outcome FROM report_assessments").fetchall(),
            [("pass",)],
        )

    def test_uses_llm_config_selected_in_local_config(self):
        self.build([EXAMPLE_REPORT], llm=SGLANG_CONFIG)
        self.assertEqual(self.llm_config.api_key_env, "SGLANG_API_KEY")

        self.build([EXAMPLE_REPORT])
        self.assertEqual(self.llm_config.api_key_env, "OPENROUTER_API_KEY")

    def test_reads_secrets_from_the_given_env_file(self):
        self.build([EXAMPLE_REPORT])
        self.assertEqual(self.llm_env_file, self.env_file)
        self.assertEqual(self.token_env_file, self.env_file)

    def test_requires_a_stored_report(self):
        with self.assertRaisesRegex(ValueError, "At least one stored report"):
            self.build([])


if __name__ == "__main__":
    unittest.main()

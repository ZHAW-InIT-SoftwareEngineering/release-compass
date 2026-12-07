import os
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from src.configs.application.local import LocalConfig, load_local_config
from tests.example_sut import CONFIG_DIR

SYSTEM = {
    "kb_dir": "data/kb",
    "llm": "llm/openrouter.yaml",
    "trace": "trace/trace.yaml",
    "cicd": "cicd/github_dispatch.yaml",
}
PERFORMANCE = {"path": "locust.html", "source": "locust"}
FUNCTIONALITY = {"path": "mocha.html", "source": "mochawesome"}


def config(reports, mappings=None, system=None, gates=None):
    return {
        "system": {**SYSTEM, **(system or {})},
        "ingestion": {
            "mappings": mappings
            or {"locust": "locust.yaml", "mochawesome": "mochawesome.yaml"}
        },
        "gates": gates
        or {"performance": "performance.yaml", "functionality": "functionality.yaml"},
        "data": {"reports": reports},
    }


class LocalConfigTests(unittest.TestCase):
    def test_accepts_report_with_a_file_per_gate(self):
        local = LocalConfig.model_validate(
            config(
                [
                    {
                        "gates": {
                            "performance": PERFORMANCE,
                            "functionality": FUNCTIONALITY,
                        }
                    }
                ]
            )
        )
        gates = local.data.reports[0].gates
        self.assertEqual(gates["performance"].source, "locust")
        self.assertEqual(str(gates["functionality"].path), "mocha.html")

    def test_requires_at_least_one_gate_per_report(self):
        with self.assertRaisesRegex(ValidationError, "at least 1"):
            LocalConfig.model_validate(config([{"gates": {}}]))

    def test_requires_gate_source(self):
        with self.assertRaisesRegex(ValidationError, "source"):
            LocalConfig.model_validate(
                config([{"gates": {"performance": {"path": "report.html"}}}])
            )

    def test_rejects_source_without_mapping(self):
        with self.assertRaisesRegex(ValidationError, "'junit' without"):
            LocalConfig.model_validate(
                config(
                    [{"gates": {"performance": {"path": "r.html", "source": "junit"}}}]
                )
            )

    def test_rejects_gate_without_targets(self):
        with self.assertRaisesRegex(ValidationError, "'functionality' without"):
            LocalConfig.model_validate(
                config(
                    [{"gates": {"functionality": FUNCTIONALITY}}],
                    gates={"performance": "performance.yaml"},
                )
            )

    def test_store_defaults_to_knowledge_base(self):
        local = LocalConfig.model_validate(config([]))
        self.assertEqual(local.system.store, "knowledge_base")

    def test_requires_llm_trace_and_cicd_configs(self):
        for key in ("llm", "trace", "cicd"):
            data = config([])
            del data["system"][key]
            with self.subTest(key=key), self.assertRaisesRegex(ValidationError, key):
                LocalConfig.model_validate(data)

    def test_accepts_selected_llm_config(self):
        local = LocalConfig.model_validate(
            config([], system={"llm": "llm/sglang.yaml"})
        )
        self.assertEqual(str(local.system.llm), "llm/sglang.yaml")

    def test_resolves_relative_paths_against_base_dir(self):
        base_dir = Path("/sut/.release-compass")
        local = LocalConfig.model_validate(
            config(
                [{"gates": {"performance": PERFORMANCE}}],
                system={"store": "sqlite", "db_path": "data/db.sqlite3"},
            ),
            context={"base_dir": base_dir},
        )
        self.assertEqual(
            [
                local.system.kb_dir,
                local.system.db_path,
                local.system.llm,
                local.system.trace,
                local.system.cicd,
                local.ingestion.mappings["locust"],
                local.gates["performance"],
                local.data.reports[0].gates["performance"].path,
            ],
            [
                base_dir / "data/kb",
                base_dir / "data/db.sqlite3",
                base_dir / "llm/openrouter.yaml",
                base_dir / "trace/trace.yaml",
                base_dir / "cicd/github_dispatch.yaml",
                base_dir / "locust.yaml",
                base_dir / "performance.yaml",
                base_dir / "locust.html",
            ],
        )

    def test_keeps_absolute_and_in_memory_paths(self):
        local = LocalConfig.model_validate(
            config(
                [{"gates": {"performance": {**PERFORMANCE, "path": "/r/l.html"}}}],
                system={"store": "sqlite", "db_path": ":memory:"},
            ),
            context={"base_dir": Path("/sut")},
        )
        self.assertEqual(str(local.system.db_path), ":memory:")
        self.assertEqual(
            local.data.reports[0].gates["performance"].path, Path("/r/l.html")
        )

    def test_loads_fixture_config_dir_from_another_cwd(self):
        cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as directory:
            os.chdir(directory)
            try:
                local = load_local_config(
                    CONFIG_DIR / "application/local.yaml", CONFIG_DIR
                )
            finally:
                os.chdir(cwd)
        self.assertEqual(local.system.kb_dir, CONFIG_DIR / "data/kb")
        self.assertTrue(local.system.llm.is_file())
        self.assertTrue(local.system.trace.is_file())
        self.assertTrue(local.system.cicd.is_file())
        for path in [*local.ingestion.mappings.values(), *local.gates.values()]:
            self.assertTrue(path.is_file(), path)
        for report in local.data.reports:
            for gate in report.gates.values():
                self.assertTrue(gate.path.is_file(), gate.path)

    def test_selected_store_requires_its_path(self):
        with self.assertRaisesRegex(ValidationError, "requires system.db_path"):
            LocalConfig.model_validate(config([], system={"store": "sqlite"}))
        local = LocalConfig.model_validate(
            config([], system={"store": "sqlite", "db_path": "x.sqlite3"})
        )
        self.assertEqual(str(local.system.db_path), "x.sqlite3")


if __name__ == "__main__":
    unittest.main()

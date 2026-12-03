import unittest

from pydantic import ValidationError

from src.configs.application.local import LocalConfig

PERFORMANCE = {"path": "locust.html", "source": "locust"}
FUNCTIONALITY = {"path": "mocha.html", "source": "mochawesome"}


def config(reports, mappings=None, system=None, gates=None):
    return {
        "system": system or {"kb_dir": "data/kb"},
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

    def test_llm_defaults_to_openrouter(self):
        local = LocalConfig.model_validate(config([]))
        self.assertEqual(str(local.system.llm), "configs/llm/openrouter.yaml")

    def test_accepts_selected_llm_config(self):
        local = LocalConfig.model_validate(
            config([], system={"kb_dir": "data/kb", "llm": "configs/llm/sglang.yaml"})
        )
        self.assertEqual(str(local.system.llm), "configs/llm/sglang.yaml")

    def test_selected_store_requires_its_path(self):
        with self.assertRaisesRegex(ValidationError, "requires system.db_path"):
            LocalConfig.model_validate(
                config([], system={"store": "sqlite", "kb_dir": "data/kb"})
            )
        local = LocalConfig.model_validate(
            config([], system={"store": "sqlite", "db_path": "x.sqlite3"})
        )
        self.assertEqual(str(local.system.db_path), "x.sqlite3")


if __name__ == "__main__":
    unittest.main()

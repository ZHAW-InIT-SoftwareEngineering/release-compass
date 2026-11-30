import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from src.adapters.outbound.ontology.turtle_kb import TurtleKB
from src.application.use_cases.import_reports import (
    GateInput,
    ReportInput,
    import_reports,
)
from src.domain.gates.functionality.functionality_gate import FunctionalityGate
from src.domain.gates.performance.performance_gate import PerformanceGate
from src.domain.report import Report

STORED_REPORTS = """
SELECT ?id ?sequence ?path WHERE {
    ?report a release-compass:Report ;
            ai2core:has_id ?id ;
            release-compass:ingestion_sequence ?sequence .
    OPTIONAL { ?report release-compass:source_path ?path }
}
"""


def single(path, date=None, time=None):
    return ReportInput({"performance": GateInput(path, "locust")}, date, time)


class ImportReportsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.path = self.directory / "report.html"
        self.path.write_text("first")
        self.tests_path = self.directory / "tests.html"
        self.tests_path.write_text("tests")
        # Timestamps per source file; a missing entry means none in the file.
        self.stamps: dict[Path, tuple[str | None, str | None]] = {}
        self.ingestion = Mock()
        self.ingestion.ingest.side_effect = self.ingest

    def ingest(self, path, source):
        gate = FunctionalityGate() if source == "mochawesome" else PerformanceGate()
        date, time = self.stamps.get(Path(path), (None, None))
        return Report(generated_at_date=date, generated_at_time=time, gates=[gate])

    def inputs(self, time="08:00:00"):
        return [single(self.path, "2026-09-02", time)]

    def paired(self, date=None, time=None):
        return ReportInput(
            {
                "performance": GateInput(self.path, "locust"),
                "functionality": GateInput(self.tests_path, "mochawesome"),
            },
            date,
            time,
        )

    def run_import(self, inputs):
        return import_reports(inputs, self.ingestion, self.open_store())

    def test_stores_new_report_with_sequence_fingerprint_and_path(self):
        (report,) = self.run_import(self.inputs())
        self.assertEqual(report.ingestion_sequence, 1)
        self.assertIsNotNone(report.source_fingerprint)
        self.assertEqual(self.stored(), {str(report.report_id): {str(self.path)}})

    def test_builds_one_report_from_a_file_per_gate(self):
        (report,) = self.run_import([self.paired("2026-09-02", "08:00:00")])
        self.assertEqual(
            [type(gate) for gate in report.gates], [FunctionalityGate, PerformanceGate]
        )
        self.assertEqual(
            self.stored(),
            {str(report.report_id): {str(self.path), str(self.tests_path)}},
        )

    def test_report_uses_latest_source_timestamp(self):
        self.stamps[self.path] = ("2026-09-02", "10:00:00")
        self.stamps[self.tests_path] = ("2026-09-02", "10:30:00")
        (report,) = self.run_import([self.paired("2020-01-01", "00:00:00")])
        self.assertEqual(
            (report.generated_at_date, report.generated_at_time),
            ("2026-09-02", "10:30:00"),
        )

    def test_any_changed_source_file_is_a_new_report(self):
        (first,) = self.run_import([self.paired("2026-09-02", "08:00:00")])
        (reused,) = self.run_import([self.paired("2026-09-02", "09:00:00")])
        self.tests_path.write_text("changed tests")
        (changed,) = self.run_import([self.paired("2026-09-02", "09:00:00")])
        self.assertEqual(reused.report_id, first.report_id)
        self.assertNotEqual(changed.report_id, first.report_id)
        self.assertEqual(self.ingestion.ingest.call_count, 4)

    def test_adding_a_gate_file_is_a_new_report(self):
        (single_report,) = self.run_import(self.inputs())
        (paired,) = self.run_import([self.paired("2026-09-02", "09:00:00")])
        self.assertNotEqual(single_report.report_id, paired.report_id)

    def test_rejects_source_filling_another_gate(self):
        swapped = ReportInput(
            {"functionality": GateInput(self.path, "locust")}, "2026-09-02", "08:00:00"
        )
        with self.assertRaisesRegex(ValueError, "configured as 'functionality'"):
            self.run_import([swapped])
        self.assertEqual(self.stored(), {})

    def test_requires_a_gate_input(self):
        with self.assertRaisesRegex(ValueError, "at least one gate"):
            ReportInput({})

    def test_repeat_and_rename_reuse_uuid_timestamps_and_skip_parser(self):
        (first,) = self.run_import(self.inputs())
        renamed = self.path.with_name("renamed.html")
        renamed.write_bytes(self.path.read_bytes())
        (reused,) = self.run_import([single(renamed, "2020-01-01", "00:00:00")])
        self.assertEqual(reused.report_id, first.report_id)
        self.assertEqual(reused.generated_at_date, "2026-09-02")
        self.assertEqual(reused.generated_at_time, "08:00:00")
        self.assertEqual(reused.ingestion_sequence, first.ingestion_sequence)
        self.assertEqual(self.ingestion.ingest.call_count, 1)
        self.assertEqual(
            self.stored(), {str(first.report_id): {str(self.path), str(renamed)}}
        )

    def test_changed_content_is_new_report_and_ties_use_ingestion_order(self):
        (first,) = self.run_import(self.inputs())
        self.path.write_text("second")
        (second,) = self.run_import(self.inputs())
        self.assertNotEqual(first.report_id, second.report_id)
        self.assertLess(first.ingestion_sequence, second.ingestion_sequence)
        self.assertEqual(len(self.stored()), 2)

    def test_rejects_backdated_batch_without_partial_imports_or_aliases(self):
        (first,) = self.run_import(self.inputs())
        later = self.path.with_name("later.html")
        earlier = self.path.with_name("earlier.html")
        renamed = self.path.with_name("alias.html")
        later.write_text("later")
        earlier.write_text("earlier")
        renamed.write_text("first")
        with self.assertRaisesRegex(ValueError, "Backdated"):
            self.run_import(
                [
                    single(later, "2026-09-02", "09:00:00"),
                    single(renamed),
                    single(earlier, "2026-09-01", "09:00:00"),
                ]
            )
        self.assertEqual(self.stored(), {str(first.report_id): {str(self.path)}})

    def test_html_timestamp_precedes_config(self):
        self.stamps[self.path] = ("2026-09-02", "10:00:00")
        (result,) = self.run_import(self.inputs())
        self.assertEqual(result.generated_at_time, "10:00:00")

    def test_missing_html_and_config_timestamp_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "no complete generated-at"):
            self.run_import([single(self.path)])
        self.assertEqual(self.stored(), {})

    def test_rejects_partial_source_or_config_timestamp(self):
        self.stamps[self.path] = ("2026-09-02", None)
        with self.assertRaisesRegex(ValueError, "both generated-at"):
            self.run_import(self.inputs())
        del self.stamps[self.path]
        with self.assertRaisesRegex(ValueError, "both generated-at"):
            self.run_import([single(self.path, "2026-09-02")])
        self.assertEqual(self.stored(), {})

    def open_store(self) -> TurtleKB:
        return TurtleKB(self.directory / "kb")

    def stored(self) -> dict[str, set[str]]:
        paths: dict[str, set[str]] = {}
        for row in TurtleKB(self.directory / "kb").select(STORED_REPORTS):
            report_paths = paths.setdefault(str(row["id"]), set())
            if "path" in row:
                report_paths.add(str(row["path"]))
        return paths


if __name__ == "__main__":
    unittest.main()

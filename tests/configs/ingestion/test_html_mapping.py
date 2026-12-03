import dataclasses
import unittest
from pathlib import Path

from pydantic import ValidationError

from src.configs.ingestion.html_mapping import (
    FunctionalityGateMapping,
    GateMappings,
    MetricAssessmentMapping,
    MetricSummaryMapping,
    PerformanceGateMapping,
    ReportMapping,
    RequestOutcomesMapping,
    ResponseTimeMetricMapping,
    TestCaseResultMapping,
    TestOutcomesMapping,
    ThresholdConfigurationMapping,
    ThroughputMetricMapping,
    TransactionPerformanceMapping,
    Transform,
    ViolationPeriodMapping,
    load_html_mapping,
)
from src.domain.gates.functionality.functionality_gate import (
    FunctionalityGate,
    TestCaseResult,
    TestOutcomes,
)
from src.domain.gates.performance.performance_gate import (
    MetricAssessment,
    MetricSummary,
    PerformanceGate,
    RequestOutcomes,
    ResponseTimeMetric,
    ThresholdConfiguration,
    ThroughputMetric,
    TransactionPerformance,
    ViolationPeriod,
)
from src.domain.gates.registry import GATE_KINDS
from src.domain.report import Report

CONFIGS = Path(__file__).resolve().parents[3] / "configs/ingestion"
LOCUST_MAPPING = CONFIGS / "locust.yaml"
MOCHAWESOME_MAPPING = CONFIGS / "mochawesome.yaml"


class HtmlMappingTests(unittest.TestCase):
    def test_mapping_fields_exist_on_domain_models(self):
        for mapping, domain in (
            (ThresholdConfigurationMapping, ThresholdConfiguration),
            (MetricAssessmentMapping, MetricAssessment),
            (ViolationPeriodMapping, ViolationPeriod),
            (MetricSummaryMapping, MetricSummary),
            (ResponseTimeMetricMapping, ResponseTimeMetric),
            (RequestOutcomesMapping, RequestOutcomes),
            (ThroughputMetricMapping, ThroughputMetric),
            (TransactionPerformanceMapping, TransactionPerformance),
            (PerformanceGateMapping, PerformanceGate),
            (TestOutcomesMapping, TestOutcomes),
            (TestCaseResultMapping, TestCaseResult),
            (FunctionalityGateMapping, FunctionalityGate),
            (ReportMapping, Report),
        ):
            with self.subTest(mapping=mapping.__name__):
                domain_fields = {field.name for field in dataclasses.fields(domain)}
                self.assertLessEqual(set(mapping.model_fields), domain_fields)

    def test_gate_sections_are_the_registered_gate_types(self):
        self.assertEqual(
            set(GateMappings.model_fields),
            {kind.name for kind in GATE_KINDS.values()},
        )

    def test_loads_locust_mapping(self):
        mapping = load_html_mapping(LOCUST_MAPPING)
        self.assertEqual(mapping.extractor.kind, "js_assignment")
        gate_type, gate = mapping.gates.gate()
        self.assertEqual(gate_type, "performance")
        assert isinstance(gate, PerformanceGateMapping)
        assert gate.throughput is not None
        self.assertIsNone(gate.throughput.target_nfr)

    def test_loads_mochawesome_mapping(self):
        mapping = load_html_mapping(MOCHAWESOME_MAPPING)
        self.assertEqual(mapping.extractor.kind, "attribute")
        self.assertEqual(mapping.gates.gate()[0], "functionality")

    def test_requires_exactly_one_gate(self):
        data = load_html_mapping(LOCUST_MAPPING).model_dump()
        functionality = load_html_mapping(MOCHAWESOME_MAPPING).model_dump()
        both = {
            "performance": data["gates"]["performance"],
            "functionality": functionality["gates"]["functionality"],
        }
        for gates in ({}, {"performance": None}, both):
            with (
                self.subTest(gates=list(gates)),
                self.assertRaisesRegex(ValidationError, "exactly one gate"),
            ):
                type(load_html_mapping(LOCUST_MAPPING)).model_validate(
                    {**data, "gates": gates}
                )

    def test_requires_every_field_to_be_stated(self):
        data = load_html_mapping(LOCUST_MAPPING).model_dump()
        del data["gates"]["performance"]["request_outcomes"]
        with self.assertRaisesRegex(
            ValidationError, "gates.performance.request_outcomes"
        ):
            type(load_html_mapping(LOCUST_MAPPING)).model_validate(data)

    def test_rejects_unknown_fields(self):
        data = load_html_mapping(LOCUST_MAPPING).model_dump()
        data["gates"]["performance"]["detect"] = "Locust"
        with self.assertRaisesRegex(ValidationError, "detect"):
            type(load_html_mapping(LOCUST_MAPPING)).model_validate(data)

    def test_rejects_wrong_transform_arity(self):
        with self.assertRaisesRegex(ValidationError, "percent takes 2"):
            Transform.model_validate({"transform": "percent", "args": ["a"]})


if __name__ == "__main__":
    unittest.main()

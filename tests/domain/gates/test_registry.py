import unittest

from src.domain.gates.functionality.functionality_gate import (
    FunctionalityGate,
    TestCaseResult,
)
from src.domain.gates.gate import Gate
from src.domain.gates.performance.measurements import KIND, performance_measure
from src.domain.gates.performance.performance_gate import PerformanceGate
from src.domain.gates.registry import gate_class, gate_kind, gate_measurements
from tests.adapters.outbound.ontology.examples import performance_gate


class RegistryTests(unittest.TestCase):
    def test_yields_every_supported_measurement(self):
        gate = performance_gate()
        measure = performance_measure(gate)
        expected = [
            (metric, statistic, measurement)
            for metric, statistics in KIND.supported.items()
            for statistic in statistics
            for measurement in measure(metric, statistic)
        ]
        self.assertEqual(list(gate_measurements(gate)), expected)
        self.assertEqual(gate_kind(gate).name, "performance")

    def test_registers_functionality_gate(self):
        gate = FunctionalityGate(
            tests={"t": TestCaseResult("t", True, False, False, False)}
        )
        ((metric, statistic, measurement),) = gate_measurements(gate)
        self.assertEqual(gate_kind(gate).name, "functionality")
        self.assertEqual((metric, statistic), ("test_outcomes", "pass_rate_percent"))
        self.assertEqual(measurement.value, 100.0)

    def test_finds_gate_class_by_type(self):
        self.assertIs(gate_class("performance"), PerformanceGate)
        self.assertIs(gate_class("functionality"), FunctionalityGate)
        with self.assertRaisesRegex(ValueError, "Unsupported gate type 'security'"):
            gate_class("security")

    def test_rejects_unknown_gate_types(self):
        with self.assertRaisesRegex(ValueError, "Unsupported gate type Gate"):
            gate_kind(Gate())


if __name__ == "__main__":
    unittest.main()

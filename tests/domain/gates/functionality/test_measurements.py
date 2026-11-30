import unittest

from src.domain.gates.functionality.functionality_gate import (
    FunctionalityGate,
    TestCaseResult,
)
from src.domain.gates.functionality.measurements import functionality_measure
from src.domain.scoring import Measurement, score_metric
from src.domain.targets import MetricTarget, TargetRange


def result(name, *, passed=False, failed=False, pending=False, skipped=False):
    return TestCaseResult(name, passed, failed, pending, skipped)


def gate(*tests):
    return FunctionalityGate(tests={test.name: test for test in tests})


def target(min_score):
    return MetricTarget(
        "test_outcomes", "pass_rate_percent", "%", TargetRange(100, None), min_score
    )


class FunctionalityMeasureTests(unittest.TestCase):
    def test_measures_each_test_by_name(self):
        measure = functionality_measure(
            gate(
                result("b", failed=True),
                result("a", passed=True),
                result("c", pending=True),
                result("d", skipped=True),
                result("e"),
            )
        )
        self.assertEqual(
            measure("test_outcomes", "pass_rate_percent"),
            [
                Measurement("a", "tests[a].pass_rate_percent", 100.0, "%", 1.0),
                Measurement("b", "tests[b].pass_rate_percent", 0.0, "%", 1.0),
                Measurement("c", "tests[c].pass_rate_percent", None, "%", 0.0),
                Measurement("d", "tests[d].pass_rate_percent", None, "%", 0.0),
                Measurement("e", "tests[e].pass_rate_percent", None, "%", 1.0),
            ],
        )

    def test_score_is_share_of_executed_tests_that_pass(self):
        measurements = functionality_measure(
            gate(
                result("pass 1", passed=True),
                result("pass 2", passed=True),
                result("pass 3", passed=True),
                result("fail", failed=True),
                result("skipped", skipped=True),
            )
        )("test_outcomes", "pass_rate_percent")
        strict = score_metric(measurements, target(1.0))
        self.assertEqual((strict.outcome, strict.score), ("fail", 0.75))
        self.assertEqual(score_metric(measurements, target(0.75)).outcome, "pass")
        (excluded,) = [source for source in strict.sources if source.excluded]
        self.assertEqual(excluded.name, "skipped")

    def test_run_without_executed_tests_is_unknown(self):
        measurements = functionality_measure(gate(result("skipped", skipped=True)))(
            "test_outcomes", "pass_rate_percent"
        )
        self.assertEqual(score_metric(measurements, target(1.0)).outcome, "unknown")
        self.assertEqual(score_metric([], target(1.0)).outcome, "unknown")


if __name__ == "__main__":
    unittest.main()

import unittest

from src.domain.gates.gate import Gate, GateKind
from src.domain.scoring import Measurement


def read(gate: Gate):
    def measure(metric: str, aggregation: str) -> list[Measurement]:
        return [Measurement("overall", f"{metric}.{aggregation}", 1.0, "%", 1)]

    return measure


KIND = GateKind(name="demo", gate=Gate, read=read, supported={"rate": ("mean",)})


class GateKindTests(unittest.TestCase):
    def test_measures_supported_pairs(self):
        self.assertEqual(
            KIND.measure(Gate())("rate", "mean"),
            [Measurement("overall", "rate.mean", 1.0, "%", 1)],
        )

    def test_rejects_unsupported_measures(self):
        measure = KIND.measure(Gate())
        for metric, aggregation in (("cpu", "mean"), ("rate", "p90")):
            with (
                self.subTest(metric=metric, aggregation=aggregation),
                self.assertRaisesRegex(
                    ValueError, f"Unsupported demo measure {metric}.{aggregation}"
                ),
            ):
                measure(metric, aggregation)


if __name__ == "__main__":
    unittest.main()

"""An example system under test for the tests: its config dir and report paths."""

from pathlib import Path

EXAMPLE_SUT = Path(__file__).resolve().parent
CONFIG_DIR = EXAMPLE_SUT / "config_dir"
TEASTORE_REPORTS = (
    EXAMPLE_SUT.parents[1] / "data/raw/reports/example_reports/TeaStoreReports"
)

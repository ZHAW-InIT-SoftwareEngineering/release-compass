import tempfile
import unittest
from pathlib import Path

from src.configs.config_dir import ConfigDir
from tests.example_sut import CONFIG_DIR


class ConfigDirTests(unittest.TestCase):
    def test_open_resolves_root_and_names_fixed_files(self):
        config_dir = ConfigDir.open(CONFIG_DIR / "application" / "..")

        self.assertEqual(config_dir.root, CONFIG_DIR)
        self.assertEqual(config_dir.application, CONFIG_DIR / "application/local.yaml")
        self.assertEqual(config_dir.env_file, CONFIG_DIR / ".env")
        self.assertEqual(
            config_dir.phoenix_log, CONFIG_DIR / "data/harness/phoenix.log"
        )

    def test_open_rejects_folder_without_entry_point(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            self.assertRaisesRegex(FileNotFoundError, "No application/local.yaml"),
        ):
            ConfigDir.open(Path(directory))


if __name__ == "__main__":
    unittest.main()

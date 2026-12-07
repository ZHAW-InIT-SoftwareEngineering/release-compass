"""The folder a system under test provides (ADR 0019).

Everything specific to the assessed application lives there: its config,
reports and `.env`, plus the runtime state Release Compass writes to `data/`.
"""

from dataclasses import dataclass
from pathlib import Path

APPLICATION_CONFIG = Path("application/local.yaml")


@dataclass(frozen=True)
class ConfigDir:
    root: Path

    @classmethod
    def open(cls, path: Path) -> ConfigDir:
        """An absolute config dir; fails unless it holds the entry point."""
        config_dir = cls(path.resolve())
        if not config_dir.application.is_file():
            raise FileNotFoundError(
                f"No {APPLICATION_CONFIG} in {config_dir.root}; --config-dir must "
                "point at the folder the system under test provides, "
                "e.g. TeaStore_internal/.release-compass"
            )
        return config_dir

    @property
    def application(self) -> Path:
        return self.root / APPLICATION_CONFIG

    @property
    def env_file(self) -> Path:
        return self.root / ".env"

    @property
    def phoenix_log(self) -> Path:
        return self.root / "data/harness/phoenix.log"

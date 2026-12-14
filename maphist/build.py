"""Run dbt in its own process: inside this one it would keep the history file locked."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def build(history: Path, variables: str | None = None) -> None:
    """Build every dbt model and run every dbt test on `history`. Raises if one of them fails.

    `variables` overrides dbt variables, as YAML, for the tests' small invented map.
    """
    transform = ROOT / "transform"
    dbt = Path(sys.executable).with_name("dbt")
    settings = {
        "MAPHIST_HISTORY": history.resolve().as_posix(),
        "DBT_TARGET_PATH": (history.resolve().parent / "dbt").as_posix(),
        "DBT_LOG_PATH": (history.resolve().parent / "dbt" / "logs").as_posix(),
    }
    extra = ["--vars", variables] if variables else []
    subprocess.run(
        [dbt, "build", "--project-dir", transform, "--profiles-dir", transform, *extra],
        env=os.environ | settings,
        check=True,
    )

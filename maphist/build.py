"""Run dbt in its own process: inside this one it would keep the history file locked.

dbt reads the history and writes its models into models.duckdb next to it.
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def models_of(history: Path) -> Path:
    return history.parent / "models.duckdb"


def build(history: Path, variables: str | None = None, select: str | None = None) -> None:
    """Build every dbt model and run every dbt test on `history`. Raises if one of them fails.

    `variables` overrides dbt variables, as YAML. `select` builds only those models and their tests.
    """
    transform = ROOT / "transform"
    dbt = Path(sys.executable).with_name("dbt")
    settings = {
        "MAPHIST_HISTORY": history.resolve().as_posix(),
        "MAPHIST_MODELS": models_of(history.resolve()).as_posix(),
        "DBT_TARGET_PATH": (history.resolve().parent / "dbt").as_posix(),
        "DBT_LOG_PATH": (history.resolve().parent / "dbt" / "logs").as_posix(),
    }
    extra = (["--vars", variables] if variables else []) + (["--select", select] if select else [])
    subprocess.run(
        [dbt, "build", "--project-dir", transform, "--profiles-dir", transform, *extra],
        env=os.environ | settings,
        check=True,
    )

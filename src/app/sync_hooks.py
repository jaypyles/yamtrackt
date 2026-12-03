"""Hooks run after background or inline item sync work completes."""

import logging
import os
import subprocess
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

SHELL_SCRIPT_NAME = "shell.sh"


def data_dir() -> Path:
    """Return Yamtrack writable data directory (SQLite, imports, shell.sh)."""
    return Path(settings.BASE_DIR) / "db"


def on_item_sync_job_complete(*, result_message: str | None = None) -> None:
    """Run ``db/shell.sh`` when present after an item sync job finishes."""
    script = data_dir() / SHELL_SCRIPT_NAME
    if not script.is_file():
        logger.debug("Skipping sync hook; %s not found", script)
        return

    env = os.environ.copy()
    if result_message is not None:
        env["YAMTRACK_SYNC_RESULT"] = result_message

    try:
        completed = subprocess.run(
            ["/bin/sh", str(script)],
            cwd=str(data_dir()),
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if completed.returncode != 0:
            logger.warning(
                "sync hook %s exited %s: %s",
                script,
                completed.returncode,
                (completed.stderr or completed.stdout or "").strip(),
            )
        else:
            logger.info("sync hook %s completed", script)
    except subprocess.TimeoutExpired:
        logger.exception("sync hook %s timed out", script)
    except OSError:
        logger.exception("sync hook %s failed to start", script)
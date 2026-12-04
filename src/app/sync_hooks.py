"""Hooks run after background or inline item sync work completes."""

import json
import logging
import os
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

from django.conf import settings

from app import config

logger = logging.getLogger(__name__)

SHELL_SCRIPT_NAME = "shell.sh"
CONTEXT_FILE_NAME = ".sync_hook_context.json"
MAX_ITEMS_IN_CONTEXT = 100
MAX_RELEASE_CHANGES = 40
MAX_IMPORT_ENTRIES = 50
MAX_IMPORT_WARNINGS_CHARS = 900


@dataclass
class ItemSyncJobContext:
    """Structured results passed to the post-sync shell hook."""

    status: str
    result_message: str
    job_type: str = "calendar"
    import_source_label: str = ""
    processed_count: int = 0
    updated_count: int = 0
    events_processed: int = 0
    events_created: int = 0
    events_updated: int = 0
    events_deleted: int = 0
    user_id: int | None = None
    started_at: str = ""
    duration_seconds: float = 0
    processed_items: list[dict[str, object]] = field(default_factory=list)
    updated_items: list[dict[str, object]] = field(default_factory=list)
    release_changes: list[dict[str, object]] = field(default_factory=list)
    release_changes_truncated: bool = False
    import_entries: list[dict[str, object]] = field(default_factory=list)
    import_entries_truncated: bool = False
    import_mode: str = ""
    username: str = ""
    import_created_count: int = 0
    import_updated_count: int = 0
    import_counts_by_type: dict[str, int] = field(default_factory=dict)
    import_warnings: str = ""


def json_safe(value: object) -> object:
    """Coerce hook context values for JSON (e.g. gettext lazy strings)."""
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def data_dir() -> Path:
    """Return Yamtrack writable data directory (SQLite, imports, shell.sh)."""
    return Path(settings.BASE_DIR) / "db"


def item_snapshot(item) -> dict[str, object]:
    """Serialize an Item for the sync hook payload."""
    return {
        "id": item.id,
        "title": str(item),
        "media_type": item.media_type,
        "source": item.source,
        "media_id": item.media_id,
    }


def format_release_label(event) -> str:
    """Human label for a calendar event (safe for all media types)."""
    item = event.item
    if event.content_number is None:
        return str(item)
    try:
        short_unit = config.get_translated_short_unit(item.media_type)
    except KeyError:
        return f"{item} ({event.content_number})"
    else:
        return f"{item} {short_unit}{event.content_number}"


def event_change_snapshot(event, action: str) -> dict[str, object]:
    """Serialize a calendar release create/update for notifications."""
    item = event.item
    return {
        "action": action,
        "label": format_release_label(event),
        "item_title": str(item),
        "content_number": event.content_number,
        "media_type": item.media_type,
        "datetime": event.datetime.isoformat() if event.datetime else "",
    }


def resolve_user_id(user) -> int | None:
    """Normalize fetch_releases user argument to a database id."""
    if user is None:
        return None
    if isinstance(user, int):
        return user
    user_id = getattr(user, "id", None)
    return user_id if isinstance(user_id, int) else None


def on_item_sync_job_complete(
    *,
    context: ItemSyncJobContext | None = None,
    result_message: str | None = None,
) -> None:
    """Run ``db/shell.sh`` when present after an item sync job finishes."""
    root = data_dir().resolve()
    script = (root / SHELL_SCRIPT_NAME).resolve()
    if not script.is_file() or not script.is_relative_to(root):
        logger.debug("Skipping sync hook; %s not found", script)
        return

    env = os.environ.copy()
    context_path = root / CONTEXT_FILE_NAME

    if context is not None:
        env["YAMTRACK_SYNC_RESULT"] = context.result_message
        env["YAMTRACK_SYNC_STATUS"] = context.status
        env["YAMTRACK_SYNC_JOB_TYPE"] = context.job_type
        if context.import_source_label:
            env["YAMTRACK_SYNC_IMPORT_SOURCE"] = context.import_source_label
        env["YAMTRACK_SYNC_PROCESSED_COUNT"] = str(context.processed_count)
        env["YAMTRACK_SYNC_UPDATED_COUNT"] = str(context.updated_count)
        env["YAMTRACK_SYNC_EVENTS_PROCESSED"] = str(context.events_processed)
        env["YAMTRACK_SYNC_EVENTS_CREATED"] = str(context.events_created)
        env["YAMTRACK_SYNC_EVENTS_UPDATED"] = str(context.events_updated)
        env["YAMTRACK_SYNC_EVENTS_DELETED"] = str(context.events_deleted)
        if context.user_id is not None:
            env["YAMTRACK_SYNC_USER_ID"] = str(context.user_id)
        env["YAMTRACK_SYNC_STARTED_AT"] = context.started_at
        env["YAMTRACK_SYNC_DURATION_SECONDS"] = str(context.duration_seconds)
        try:
            context_json = json.dumps(
                json_safe(asdict(context)),
                ensure_ascii=False,
            )
            context_path.write_text(context_json, encoding="utf-8")
            env["YAMTRACK_SYNC_CONTEXT_FILE"] = str(context_path)
            env["YAMTRACK_SYNC_JSON"] = context_json
        except OSError:
            logger.exception("Failed to write sync hook context file")
    elif result_message is not None:
        env["YAMTRACK_SYNC_RESULT"] = result_message

    try:
        completed = subprocess.run(  # noqa: S603
            ["/bin/sh", str(script)],
            cwd=str(root),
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
    finally:
        context_path.unlink(missing_ok=True)

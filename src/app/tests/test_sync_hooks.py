import json
import stat
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from django.utils.translation import gettext_lazy as _

from app.sync_hooks import (
    ItemSyncJobContext,
    data_dir,
    event_change_snapshot,
    json_safe,
    on_item_sync_job_complete,
)


class _ItemStub:
    def __init__(self, title: str, media_type: str = "anime") -> None:
        self.title = title
        self.media_type = media_type

    def __str__(self) -> str:
        return self.title


class _EventStub:
    def __init__(self, item: _ItemStub, content_number: int | None, label: str) -> None:
        self.item = item
        self.content_number = content_number
        self.datetime = None
        self._label = label

    def __str__(self) -> str:
        return self._label


class SyncHooksTests(SimpleTestCase):
    """Tests for post-sync shell hook."""

    def test_json_safe_coerces_lazy_dict_keys(self):
        """gettext lazy labels must not break hook JSON serialization."""
        payload = {_("Anime"): 2, "nested": [{"label": _("TV Show")}]}
        safe = json_safe(payload)
        encoded = json.dumps(safe, ensure_ascii=False)
        self.assertIn("Anime", encoded)
        self.assertEqual(safe["Anime"], 2)

    def test_skips_when_shell_sh_missing(self):
        """Do not invoke subprocess when shell.sh is absent."""
        with patch("app.sync_hooks.subprocess.run") as mock_run:
            on_item_sync_job_complete(result_message="ok")
        mock_run.assert_not_called()

    def test_event_change_snapshot(self):
        """Event changes carry human labels for Discord."""
        item = _ItemStub("Jujutsu Kaisen", media_type="anime")
        event = _EventStub(item, 31, "Jujutsu Kaisen Ep31")
        snap = event_change_snapshot(event, "created")
        self.assertEqual(snap["action"], "created")
        self.assertIn("Jujutsu Kaisen", snap["label"])
        self.assertIn("31", snap["label"])

    def test_runs_shell_sh_when_present(self):
        """Invoke /bin/sh on db/shell.sh and pass structured sync context."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with override_settings(BASE_DIR=base):
                db_path = data_dir()
                db_path.mkdir(parents=True, exist_ok=True)
                script = db_path / "shell.sh"
                script.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
                script.chmod(script.stat().st_mode | stat.S_IXUSR)

                context = ItemSyncJobContext(
                    status="completed",
                    result_message="done",
                    processed_count=3,
                    updated_count=2,
                    events_created=1,
                    release_changes=[
                        {
                            "action": "created",
                            "label": "Show Ep2",
                            "item_title": "Show",
                        },
                    ],
                )

                with patch("app.sync_hooks.subprocess.run") as mock_run:
                    mock_run.return_value.returncode = 0
                    on_item_sync_job_complete(context=context)

                mock_run.assert_called_once()
                _args, kwargs = mock_run.call_args
                self.assertEqual(_args[0], ["/bin/sh", str(script)])
                parsed = json.loads(kwargs["env"]["YAMTRACK_SYNC_JSON"])
                self.assertEqual(parsed["release_changes"][0]["label"], "Show Ep2")
                self.assertEqual(kwargs["cwd"], str(db_path))
                self.assertFalse((db_path / ".sync_hook_context.json").exists())

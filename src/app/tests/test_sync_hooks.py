import json
import stat
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from app.sync_hooks import ItemSyncJobContext, data_dir, on_item_sync_job_complete


class SyncHooksTests(SimpleTestCase):
    """Tests for post-sync shell hook."""

    def test_skips_when_shell_sh_missing(self):
        """Do not invoke subprocess when shell.sh is absent."""
        with patch("app.sync_hooks.subprocess.run") as mock_run:
            on_item_sync_job_complete(result_message="ok")
        mock_run.assert_not_called()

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
                )

                with patch("app.sync_hooks.subprocess.run") as mock_run:
                    mock_run.return_value.returncode = 0
                    on_item_sync_job_complete(context=context)

                mock_run.assert_called_once()
                _args, kwargs = mock_run.call_args
                self.assertEqual(_args[0], ["/bin/sh", str(script)])
                self.assertEqual(kwargs["env"]["YAMTRACK_SYNC_STATUS"], "completed")
                self.assertEqual(kwargs["env"]["YAMTRACK_SYNC_PROCESSED_COUNT"], "3")
                self.assertEqual(kwargs["env"]["YAMTRACK_SYNC_UPDATED_COUNT"], "2")
                parsed = json.loads(kwargs["env"]["YAMTRACK_SYNC_JSON"])
                self.assertEqual(parsed["processed_count"], 3)
                self.assertEqual(kwargs["cwd"], str(db_path))
                self.assertFalse((db_path / ".sync_hook_context.json").exists())

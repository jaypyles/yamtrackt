import os
import stat
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from app.sync_hooks import data_dir, on_item_sync_job_complete


class SyncHooksTests(SimpleTestCase):
    """Tests for post-sync shell hook."""

    def test_skips_when_shell_sh_missing(self):
        with patch("app.sync_hooks.subprocess.run") as mock_run:
            on_item_sync_job_complete(result_message="ok")
        mock_run.assert_not_called()

    @override_settings(BASE_DIR="/tmp/yamtrack-test-base")
    def test_runs_shell_sh_when_present(self):
        db_path = data_dir()
        db_path.mkdir(parents=True, exist_ok=True)
        script = db_path / "shell.sh"
        script.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)

        try:
            with patch("app.sync_hooks.subprocess.run") as mock_run:
                mock_run.return_value.returncode = 0
                on_item_sync_job_complete(result_message="done")

            mock_run.assert_called_once()
            _args, kwargs = mock_run.call_args
            self.assertEqual(_args[0], ["/bin/sh", str(script)])
            self.assertEqual(kwargs["env"]["YAMTRACK_SYNC_RESULT"], "done")
            self.assertEqual(kwargs["cwd"], str(db_path))
        finally:
            script.unlink(missing_ok=True)
            db_path.rmdir()
            if os.path.isdir("/tmp/yamtrack-test-base"):
                os.rmdir("/tmp/yamtrack-test-base")
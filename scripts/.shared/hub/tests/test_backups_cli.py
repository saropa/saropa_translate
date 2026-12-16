"""``backups`` subcommand: preview and apply over a temporary backup folder (never the real one)."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub import cli  # noqa: E402
from hub.write.backup import MANIFEST  # noqa: E402


def _make(root: Path, project: str, n: int) -> None:
    """One backup folder, *n* orders its age."""
    folder = root / project / f"projconf-save-20260101T0000{n:02d}Z-{n:08x}"
    folder.mkdir(parents=True)
    (folder / "f.txt").write_text("x" * 10, encoding="utf-8")
    (folder / MANIFEST).write_text("{}", encoding="utf-8")
    os.utime(folder / MANIFEST, (1_000_000 + n, 1_000_000 + n))


class BackupsCliTests(unittest.TestCase):
    """The document the Settings card reads."""

    def _run(self, *argv: str) -> tuple[int, dict]:
        """Run the command with --json and parse its one document."""
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["backups", "--json", *argv])
        return code, json.loads(out.getvalue())

    def test_preview_then_apply(self) -> None:
        """Without --apply nothing goes; with it the older backups are removed and counted."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "backups"
            for n in range(4):
                _make(root, "proj", n)
            code, doc = self._run("--backup-root", str(root), "--keep", "2")
            self.assertEqual((code, doc["schema"], doc["removed"], doc["applied"]), (0, "backups.v1", 2, False))
            self.assertEqual(len(list((root / "proj").iterdir())), 4)
            code, doc = self._run("--backup-root", str(root), "--keep", "2", "--apply")
            self.assertEqual((code, doc["kept"], doc["removed"], doc["applied"]), (0, 2, 2, True))
            self.assertGreater(doc["freed_bytes"], 0)
            self.assertEqual(doc["projects"][0]["folder"], str(root / "proj"))
            self.assertEqual(len(list((root / "proj").iterdir())), 2)

    def test_keep_run_protects_an_undo_target(self) -> None:
        """A named run stays beyond the newest N."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "backups"
            for n in range(4):
                _make(root, "proj", n)
            oldest = f"projconf-save-20260101T000000Z-{0:08x}"
            code, doc = self._run("--backup-root", str(root), "--keep", "1", "--apply", "--keep-run", f"proj/{oldest}")
            self.assertEqual((code, doc["kept"], doc["removed"]), (0, 2, 2))
            self.assertTrue((root / "proj" / oldest).is_dir())

    def test_bad_keep_run_is_a_usage_error(self) -> None:
        """A value that is not PROJECT/ID safe names is refused before anything is touched."""
        with tempfile.TemporaryDirectory() as tmp:
            err = io.StringIO()
            from contextlib import redirect_stderr
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = cli.main(["backups", "--backup-root", tmp, "--keep-run", "../x/y"])
            self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()

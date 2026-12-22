"""Static guards: the staged-index export works when the commit is made from a linked git worktree.

Why: in a linked worktree `.git` is a file and the hook runs with GIT_DIR / GIT_INDEX_FILE set, so the
export's `git init` re-initialized the worktree instead of the temp folder and the index copy raised
FileNotFoundError. This builds a throwaway repository with a linked worktree and a staged file.
Nothing here translates, starts a model or touches the network.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule).
_SHARED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

import os  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(_SHARED / "hooks"))
import static_guards  # noqa: E402


def _git(cwd: Path, *args: str, env: dict | None = None) -> str:
    """Run git in *cwd* with the given environment and return stdout; a failure raises with its message."""
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, env=env, check=False)
    if proc.returncode != 0:
        raise AssertionError(f"git {args} failed: {proc.stderr}")
    return proc.stdout


class ExportFromLinkedWorktree(unittest.TestCase):
    """_export_index must build a repository holding the staged index from inside a linked worktree."""

    def test_export_in_linked_worktree(self) -> None:
        """Hook-like environment (GIT_DIR and GIT_INDEX_FILE set) in a linked worktree still exports."""
        root = Path(tempfile.mkdtemp(prefix="saropa_wt_test_"))
        self.addCleanup(shutil.rmtree, root, True)
        main, wt = root / "main", root / "wt"
        main.mkdir()
        base = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        _git(main, "init", "-q", env=base)
        _git(main, "config", "user.email", "t@example.com", env=base)
        _git(main, "config", "user.name", "t", env=base)
        (main / "a.txt").write_text("a\n", encoding="utf-8")
        _git(main, "add", "a.txt", env=base)
        _git(main, "commit", "-q", "-m", "init", env=base)
        _git(main, "worktree", "add", "-q", str(wt), "-b", "side", env=base)
        (wt / "staged.txt").write_text("staged\n", encoding="utf-8")
        _git(wt, "add", "staged.txt", env=base)
        self.assertTrue((wt / ".git").is_file(), "a linked worktree has a .git FILE")

        git_dir = _git(wt, "rev-parse", "--absolute-git-dir", env=base).strip()
        index = _git(wt, "rev-parse", "--git-path", "index", env=base).strip()
        hook_env = {"GIT_DIR": git_dir, "GIT_INDEX_FILE": str((wt / index) if not Path(index).is_absolute() else index)}
        with mock.patch.object(static_guards, "REPO", wt), mock.patch.dict(os.environ, hook_env):
            export = static_guards._export_index()
        self.assertIsNotNone(export, "export must succeed from a linked worktree")
        self.addCleanup(shutil.rmtree, export, True)
        # The exported repository's index lists the staged file, so `git ls-files` there is the commit's file list.
        listed = _git(export, "ls-files", env=base).split()
        self.assertIn("staged.txt", listed)
        self.assertTrue((export / "staged.txt").is_file())


if __name__ == "__main__":
    unittest.main()

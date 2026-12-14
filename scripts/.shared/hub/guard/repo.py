"""Ask git where a folder's work tree and pre-commit hook are.

Git is asked (not the config parsed by hand) because ``core.hooksPath`` can
come from any config level and a linked work tree keeps its hooks in the main
repository. Nothing here changes a repository.
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

HOOK_NAME = "pre-commit"
# Git runs no pre-commit hook for a merge that needs no conflict resolution; it runs this one instead.
MERGE_HOOK_NAME = "pre-merge-commit"
# Set while a git hook or alias runs; inherited, they would point git at another repository.
GIT_LOCATION_VARIABLES = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")


class GitError(RuntimeError):
    """The folder is in a repository but git cannot be run or cannot read it."""


@dataclass(frozen=True)
class Repo:
    """One work tree.

    Fields:
        top: the work tree root, where git starts hooks.
        git_dir: the folder shared by all work trees (``.git``); nothing in it is committed.
        hook: the pre-commit hook file git would run (it need not exist).
    """

    top: Path
    git_dir: Path
    hook: Path

    @property
    def hook_is_private(self) -> bool:
        """True when the hook lives inside the git folder, so it is never committed."""
        return inside(self.hook, self.git_dir)

    @property
    def hook_is_ours_to_edit(self) -> bool:
        """False for a hooks folder outside the repository (a global ``core.hooksPath``)."""
        # Writing there would put the check into every repository on this PC.
        return self.hook_is_private or inside(self.hook, self.top)


def inside(path: Path, folder: Path) -> bool:
    """True when *path* is inside *folder*, after links and ``..`` are resolved."""
    try:
        Path(path).resolve().relative_to(Path(folder).resolve())
    except ValueError:
        return False
    return True


def _git(folder: Path, *args: str) -> str:
    """One ``git rev-parse`` style query in *folder*; its output without the line end."""
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCATION_VARIABLES}
    try:
        done = subprocess.run(["git", *args], cwd=str(folder), env=env, capture_output=True, check=False)
    except OSError as exc:
        raise GitError(str(exc)) from exc
    # A failure here (unsafe directory, damaged repository) leaves the hook location unknown.
    if done.returncode != 0:
        raise GitError(done.stderr.decode("utf-8", "replace").strip())
    return done.stdout.decode("utf-8", "replace").rstrip("\r\n")


def find(folder: Path, hook_name: str = HOOK_NAME) -> Repo | None:
    """The work tree holding *folder*, or None when it is not under git.

    *hook_name* picks which hook file ``Repo.hook`` names; the default keeps every existing caller on the
    pre-commit hook. Raises GitError when there is a repository that git cannot read.
    """
    folder = Path(folder).resolve()
    # Looked for on disk first: a plain folder needs no git program to be recognized.
    if not any((p / ".git").exists() for p in (folder, *folder.parents)):
        return None
    # Inside the git folder itself, or a bare repository: there is no work tree to commit from.
    if _git(folder, "rev-parse", "--is-inside-work-tree") != "true":
        return None
    top = Path(_git(folder, "rev-parse", "--show-toplevel")).resolve()
    # Both answers may be relative to the folder git was started in, so start at the top.
    common = (top / _git(top, "rev-parse", "--git-common-dir")).resolve()
    hooks = (top / _git(top, "rev-parse", "--git-path", "hooks")).resolve()
    return Repo(top, common, hooks / hook_name)

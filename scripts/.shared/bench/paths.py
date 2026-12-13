r"""Where benchmark output may go: never into a project, never into a cache.

Plan 5.9: the harness "never writes any project cache". Rather than list
caches to avoid, the harness allows only three kinds of output location:

1. the tool's ``reports\`` folder (``data_paths.reports_dir``: git-ignored in
   a checkout, in the data folder for a bundled copy);
2. the system temp folder;
3. any folder that is not inside a git work tree at all (such as the scratch folder of
   ``machine_defaults.scratch_dir``, which the commands' usage lines call ``<scratch>``).

Everything else is refused, including any path with a ``.cache`` component
and anything ``target_paths.is_protected`` flags.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import data_paths
from bench import gates

# Never inside an installed extension: an update would delete the run results.
REPORTS_DIR = data_paths.reports_dir()


def _inside(path: Path, root: Path) -> bool:
    """Whether *path* equals or lies under *root* (both resolved)."""
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _git_root(path: Path) -> Path | None:
    """Nearest ancestor (or self) holding a ``.git`` entry, else None."""
    for candidate in (path, *path.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def out_dir_problem(path: Path | str) -> str | None:
    """Why *path* is not an allowed output folder, or None when it is."""
    resolved = Path(path).resolve()
    if any(part.lower() == ".cache" for part in resolved.parts):
        return f"{resolved} is inside a .cache folder"
    if gates.is_protected(resolved):
        return f"{resolved} is inside a protected project"
    if _inside(resolved, REPORTS_DIR.resolve()):
        return None
    if _inside(resolved, Path(tempfile.gettempdir()).resolve()):
        return None
    root = _git_root(resolved)
    if root is not None:
        return (f"{resolved} is inside the git work tree {root}; use {REPORTS_DIR}, "
                "the temp folder, or a folder outside any repository")
    return None


def require_out_dir(path: Path | str, purpose: str) -> Path:
    """Resolved allowed folder (created), or a loud refusal."""
    problem = out_dir_problem(path)
    if problem:
        gates.refuse(f"{purpose}: output refused: {problem}.")
    resolved = Path(path).resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved

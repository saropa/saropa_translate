"""``check`` subcommand: the read-only catalog gate (WS09 task 5, hub plan 3.10).

Commands::

    check <project> --staged            pre-commit: staged catalog files only
    check <project>                     publish: every configured catalog file
    check <project> --fail-on any       ignore the baseline (every hard finding fails)
    check <project> --shrink-baseline   drop fixed entries from the baseline
    check <project> --init-baseline     write the first baseline (refused if one exists)

No model, no daemon, no Ollama, no catalog write (plan 11: audit and check
work without them). The hook line has no bypass flag (D18); there is no
option here that turns a failure into a pass.

``--staged`` reads every configured file from the git index (the bytes the
commit will hold), not from the working tree, and checks the locale files
that are staged or whose English file is staged.

``audit --fail-on new`` is WS07's command; it uses ``hub.write.baseline``
the same way ``check`` does (WS09 plan, "Open items found").

Exit codes: 0 pass, 1 new hard findings, 2 cannot judge (no files,
unreadable file, broken config or baseline, git failure): a commit is
blocked by 1 and by 2.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import TextIO

# Direct runs (before the WS07 dispatcher exists) need scripts/.shared on sys.path.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from hub.adapters import get as get_adapter  # noqa: E402
from hub.l10n import get_localizer  # noqa: E402
from hub.write import baseline as bl  # noqa: E402
from hub.write.project_ref import ProjectConfigError, load_project  # noqa: E402

EXIT_OK, EXIT_FINDINGS, EXIT_ERROR = 0, 1, 2


class GitIndex:
    """Staged paths and index bytes of the project's repository, through ``git``."""

    def __init__(self, root: Path) -> None:
        """Bind to the project root (it may be a folder inside a larger repository)."""
        self.root = Path(root)

    def _git(self, *args: str) -> bytes:
        """Run one git command in the project root; GateError on failure."""
        try:
            done = subprocess.run(["git", *args], cwd=str(self.root), capture_output=True, check=False)
        except OSError as exc:
            raise bl.GateError(f"cannot run git: {exc}") from exc
        # A non-zero exit means the repository state is unknown; never pass.
        if done.returncode != 0:
            raise bl.GateError(done.stderr.decode("utf-8", "replace").strip() or f"git {args[0]} failed")
        return done.stdout

    def staged(self) -> set[str]:
        """Project-relative paths staged for commit (added, copied, modified, renamed)."""
        raw = self._git("diff", "--cached", "--name-only", "--relative", "--diff-filter=ACMR", "-z")
        return {p for p in raw.decode("utf-8").split("\0") if p}

    def read(self, rel: str) -> bytes | None:
        """Index bytes of *rel*, or None when the index has no such file."""
        try:
            return self._git("show", f":./{rel}")
        except bl.GateError:
            # A configured file not in the index is missing from the commit.
            return None


def _parser() -> argparse.ArgumentParser:
    """Arguments of ``check``."""
    p = argparse.ArgumentParser(prog="saropa-translate check")
    p.add_argument("project", type=Path)
    p.add_argument("--staged", action="store_true")
    p.add_argument("--fail-on", dest="fail_on", choices=("new", "any"), default="new")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--shrink-baseline", dest="shrink", action="store_true")
    group.add_argument("--init-baseline", dest="init", action="store_true")
    return p


def main(argv: list[str] | None = None, *, out: TextIO | None = None, git: GitIndex | None = None) -> int:
    """Run ``check``; returns the exit code. *git* is a seam for tests."""
    out = out or sys.stdout
    loc = get_localizer()
    args = _parser().parse_args(argv)
    # Baseline maintenance reads the working tree; at commit time it would
    # let a commit rewrite its own gate.
    if args.staged and (args.init or args.shrink):
        out.write(loc.t("write.check.staged_baseline") + "\n")
        return EXIT_ERROR
    try:
        project = load_project(args.project)
    except ProjectConfigError as exc:
        out.write(loc.t("write.config.error", error=str(exc)) + "\n")
        return EXIT_ERROR
    path = bl.baseline_path(project.root)
    try:
        baseline = bl.load(path)
        if args.staged:
            index = git or GitIndex(project.root)
            staged = index.staged()

            def only(ref, sources):
                """Staged locale files, and every locale of a staged English file."""
                return ref.path in staged or any(s.path in staged for s in sources)

            checked = _count(project, only)
            # Nothing staged that the gate covers: pass fast (the hook runs on every commit).
            if checked == 0:
                out.write(loc.t("write.check.nothing_staged") + "\n")
                return EXIT_OK
            items = bl.scan(project, reader=index.read, only=only)
        else:
            items = bl.scan(project)
            checked = _count(project, None)
        # Baseline maintenance runs on the working tree only, never at commit time.
        if args.init:
            out.write(loc.t("write.check.initialized", count=bl.init(path, items)) + "\n")
            return EXIT_OK
        if args.shrink:
            out.write(loc.t("write.check.shrunk", count=bl.shrink(path, items)) + "\n")
            baseline = bl.load(path)
    except bl.BaselineError as exc:
        out.write(loc.t("write.check.baseline_error", error=str(exc)) + "\n")
        return EXIT_ERROR
    except (bl.GateError, OSError, ValueError, RuntimeError) as exc:
        out.write(loc.t("write.check.error", error=str(exc)) + "\n")
        return EXIT_ERROR
    failing = items if args.fail_on == "any" else bl.new_items(items, baseline)
    if failing:
        for item in failing:
            out.write(item.line() + "\n")
        out.write(loc.t("write.check.failed", count=len(failing)) + "\n")
        return EXIT_FINDINGS
    out.write(loc.t("write.check.ok", count=checked) + "\n")
    return EXIT_OK


def _count(project, only) -> int:
    """Number of locale files the gate selects (for the report line)."""
    total = 0
    for cfg in project.resources:
        refs = get_adapter(cfg["adapter"]).discover(project.root, cfg)
        sources = [r for r in refs if r.is_source]
        total += sum(1 for r in refs if not r.is_source and (only is None or only(r, sources)))
    return total


if __name__ == "__main__":
    raise SystemExit(main())

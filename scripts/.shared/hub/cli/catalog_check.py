"""``catalog_check`` subcommand: the read-only catalog gate (WS09 task 5, hub plan 3.10).

Commands (``scripts/translate.py catalog_check ...``; the hub plan calls it ``check``)::

    catalog_check <project> --staged            pre-commit: staged catalog files only
    catalog_check <project>                     publish: every configured catalog file
    catalog_check <project> --fail-on any       ignore the baseline (every hard finding fails)
    catalog_check <project> --fail-on-missing   also fail on keys a locale file lacks
                                                (config ``english_only`` keys excepted)
    catalog_check <project> --fail-on-orphans   also fail on locale keys the English lacks
    catalog_check <project> --shrink-baseline   drop fixed entries from the baseline
    catalog_check <project> --init-baseline     write the first baseline (refused if one exists);
                                                repeated keys and asked-for missing or orphan keys still fail

No model, no daemon, no Ollama, no catalog write (plan 11: audit and check
work without them). There is no option that turns a failure into a pass, so
the pre-commit line has no bypass (D18).

``--staged`` reads every configured file from the git index (the bytes the
commit will hold), not from the working tree, and checks the locale files
that are staged or whose English file is staged.

``audit --fail-on new`` belongs to WS07's ``audit``; it uses
``hub.write.baseline`` the same way (WS09 plan, "Open items found").

A symbolic key defined in two TypeScript registry files of one bundle
always fails (``--staged``: when one of that resource's registries is
staged). The baseline and ``--fail-on`` do not cover it.

``--fail-on-missing`` is off by default: a project opts in once its locales
are complete. The baseline never covers a missing key.
``--fail-on-orphans`` is opt-in the same way, and the baseline never covers an orphan.

Exit codes: 0 pass, 1 new hard findings, repeated keys or (when asked) missing or orphan keys, 2 cannot judge (no files,
unreadable file, broken config or baseline, git failure). A commit is
blocked by 1 and by 2.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from hub.adapters import get as get_adapter
from hub.l10n import t
from hub.project_config import ConfigError
from hub.settings import registry
from hub.write import baseline as bl
from hub.write.commit import ProjectRef

from . import _common

# "check" is the build.py step that runs the repository checks, so the
# hub subcommand has its own name (translate.py rows are unique).
NAME = "catalog_check"
HELP = "write.check.help"
EXIT_OK, EXIT_FINDINGS, EXIT_ERROR = _common.OK, _common.FAILED, _common.USAGE


class GitIndex:
    """Staged paths and index bytes of the project's repository, through ``git``."""

    def __init__(self, root: Path) -> None:
        """Bind to the project root (it may be a folder inside a larger repository)."""
        self.root = Path(root)

    def _git(self, *args: str) -> bytes:
        """Run one git command in the project root; GateError on failure."""
        try:
            done = subprocess.run(["git", *args], cwd=str(self.root), capture_output=True, check=False)
        except (OSError, RuntimeError) as exc:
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


# Seam for tests (hub tests cannot start git): a callable root -> index.
GIT_FACTORY = GitIndex


def configure(parser) -> None:
    """Arguments of ``check``."""
    parser.add_argument("project", help=t("write.check.opt.project"))
    parser.add_argument("--staged", action="store_true", help=t("write.check.opt.staged"))
    parser.add_argument("--fail-on", dest="fail_on", choices=("new", "any"), default="new",
                        help=t("write.check.opt.fail_on"))
    # Opt-in: existing hooks and publish steps keep passing with partial locales.
    parser.add_argument("--fail-on-missing", dest="fail_on_missing", action="store_true",
                        help=t("write.check.opt.fail_on_missing"))
    # Opt-in for the same reason: stale keys are common in existing catalogs.
    parser.add_argument("--fail-on-orphans", dest="fail_on_orphans", action="store_true",
                        help=t("write.check.opt.fail_on_orphans"))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--shrink-baseline", dest="shrink", action="store_true", help=t("write.check.opt.shrink"))
    group.add_argument("--init-baseline", dest="init", action="store_true", help=t("write.check.opt.init"))


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def run(args) -> int:
    """Run ``check``; returns the exit code."""
    # Baseline maintenance reads the working tree; at commit time it would
    # let a commit rewrite its own gate.
    if args.staged and (args.init or args.shrink):
        _common.err(t("write.check.staged_baseline"))
        return EXIT_ERROR
    try:
        target = _common.resolve_project(args.project, _common.hub_root(args))
        project = ProjectRef.load(target.root, target.name)
    except (LookupError, registry.RegistryError, ConfigError) as exc:
        _common.err(t("write.config.error", error=str(exc)))
        return EXIT_ERROR
    path = bl.baseline_path(project.root)
    # None means "do not look": the default gate says nothing about absent keys.
    missing = [] if args.fail_on_missing else None
    # Same rule as missing: None means "do not look".
    orphaned = [] if args.fail_on_orphans else None
    # Always looked for: a repeated key has no opt-in and no baseline.
    repeated: list = []
    try:
        baseline = bl.load(path)
        if args.staged:
            index = GIT_FACTORY(project.root)
            staged = index.staged()

            def only(ref, sources):
                """Staged locale files, and every locale of a staged English file."""
                return ref.path in staged or any(s.path in staged for s in sources)

            checked = _count(project, only)
            # Nothing staged that the gate covers: pass fast (the hook runs on every commit).
            if checked == 0:
                _say(t("write.check.nothing_staged"))
                return EXIT_OK
            items = bl.scan(project, reader=index.read, only=only, missing=missing, duplicates=repeated,
                            orphans=orphaned)
        else:
            items = bl.scan(project, missing=missing, duplicates=repeated, orphans=orphaned)
            checked = _count(project, None)
        if args.init:
            _say(t("write.check.initialized", count=bl.init(path, items)))
        if args.shrink:
            _say(t("write.check.shrunk", count=bl.shrink(path, items)))
            baseline = bl.load(path)
    except bl.BaselineError as exc:
        _common.err(t("write.check.baseline_error", error=str(exc)))
        return EXIT_ERROR
    except (bl.GateError, OSError, ValueError, RuntimeError) as exc:
        _common.err(t("write.check.error", error=str(exc)))
        return EXIT_ERROR
    # Fix: --init-baseline returned before repeated and missing keys were looked at.
    # The findings just baselined are accepted; what a baseline cannot cover still fails.
    if args.init:
        failing = []
    else:
        failing = items if args.fail_on == "any" else bl.new_items(items, baseline)
    gaps = missing or []
    stale = orphaned or []
    # Findings and gaps are listed together and counted apart, so each total stays exact.
    if failing or gaps or stale or repeated:
        for item in [*failing, *gaps, *stale, *repeated]:
            _say(item.line())
        if failing:
            _say(t("write.check.failed", count=len(failing)))
        if gaps:
            _say(t("write.check.missing", count=len(gaps)))
        if stale:
            _say(t("write.check.orphans", count=len(stale)))
        if repeated:
            _say(t("write.check.repeated", count=len(repeated)))
        return EXIT_FINDINGS
    # After init the "initialized" line is the whole report.
    if not args.init:
        _say(t("write.check.ok", count=checked))
    return EXIT_OK


def _count(project: ProjectRef, only) -> int:
    """Number of locale files the gate selects (for the report line)."""
    total = 0
    for res in project.config.resources:
        refs = get_adapter(res.adapter).discover(project.root, res.cfg)
        sources = [r for r in refs if r.is_source]
        total += sum(1 for r in refs if not r.is_source and (only is None or only(r, sources)))
    return total

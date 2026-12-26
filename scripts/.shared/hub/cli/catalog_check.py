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
    catalog_check <project> --format json       the same run as one catalog-check.v1 document

No model, no daemon, no Ollama, no catalog write (plan 11: audit and check
work without them). There is no option that turns a failure into a pass, so
the pre-commit line has no bypass (D18). ``--init-baseline`` and
``--shrink-baseline`` write the project's ``baseline.json``, so they need a
project named by its registered name whose changes the owner approved
(``hub.write.approval``).

``--staged`` reads every configured file from the git index (the bytes the
commit will hold), not from the working tree, and checks the locale files
that are staged or whose English file is staged. In them it judges only the
texts whose value or English differs from the last commit (``HEAD``), so an
older problem never stops a commit that did not touch it; the run without
``--staged`` (publish) still fails on it, and ``--fail-on any`` judges every
text of the staged files.

``audit --fail-on new`` belongs to WS07's ``audit``; it uses
``hub.write.baseline`` the same way (WS09 plan, "Open items found").

A symbolic key defined in two TypeScript registry files of one bundle
always fails (``--staged``: when one of that resource's registries is
staged). The baseline and ``--fail-on`` do not cover it.

``--fail-on-missing`` is off by default: a project opts in once its locales
are complete. The baseline never covers a missing key.
``--fail-on-orphans`` is opt-in the same way, and the baseline never covers an orphan.

Critical project settings notes fail it too (findings surfacing item 5): only the rules whose severity is
``critical`` run, so a commit does not walk the tree for every rule. With ``--staged`` a note fails only when
its evidence file is staged (a commit is stopped for what it touches, so an old note does not block every
commit); without it (the publish check) every critical note fails. High and lower notes never fail it. The
settings rules read the working tree, as the project check does. The tool's own repository is skipped, as
the project check skips it.

Text lines read ``path:line: error: <text>`` (``path: error: <text>`` without a line), so terminals and logs
link them.

Exit codes: 0 pass, 1 new hard findings, repeated keys, critical settings notes or (when asked) missing or
orphan keys, 2 cannot judge (no files, unreadable file, broken config or baseline, git failure, a critical
settings rule that could not run). A commit is blocked by 1 and by 2.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from hub.adapters import get as get_adapter
from hub.configcheck import runner as config_rules
from hub.health import check as health_check
from hub.health import labels
from hub.health.catalogs import ReadError
from hub.l10n import t
from hub.project_config import ConfigError
from hub.settings import registry
from hub.write import baseline as bl
from hub.write import file_undo
from hub.write.backup import BackupError, default_root
from hub.write.commit import ProjectRef, is_read_only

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

    def committed(self, rel: str) -> bytes | None:
        """Bytes of *rel* in the last commit, or None (a new file, or no commit yet: its texts are all judged)."""
        try:
            return self._git("show", f"HEAD:./{rel}")
        except bl.GateError:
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
    parser.add_argument("--format", choices=("text", "json"), default="text", help=t("write.check.opt.format"))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--shrink-baseline", dest="shrink", action="store_true", help=t("write.check.opt.shrink"))
    group.add_argument("--init-baseline", dest="init", action="store_true", help=t("write.check.opt.init"))
    # Where --init-baseline backs up the known-problems list it writes, so the screen can offer Undo.
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("write.check.opt.backup_root"))


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def _settings(project: ProjectRef, staged: set[str] | None) -> list[dict]:
    """The critical settings notes that fail the gate: ``{rule_id, severity, detail, file, line, evidence}``.

    Only the critical rules run (the gate runs on every commit, so it never walks the tree for every rule).
    *staged* None (the publish check): every critical note. A set (``--staged``): only notes whose evidence
    file is staged, so an old note blocks the commit that touches its file, not every commit.
    A rule that raises is a GateError: "could not judge" must never read as a pass.
    """
    # The tool's own repository is not a user project; the project check skips its settings notes too.
    if health_check.is_hub_repo(project.root):
        return []
    # A commit that stages nothing can touch no evidence file: no tree walk at all.
    if staged is not None and not staged:
        return []
    chosen = [r for r in config_rules.all_rules() if r.severity == "critical"]
    failures: list[tuple[str, str]] = []
    found = config_rules.run(project.root, project.name, rules=chosen, failures=failures)
    # A critical rule that could not run leaves the verdict unknown.
    if failures:
        rule_id, error = failures[0]
        raise bl.GateError(f"settings rule {rule_id} could not run: {error}")
    out: list[dict] = []
    for f in found:
        file, line = config_rules.split_evidence(f.evidence)
        # At commit time only a note on a staged file stops it (the plan's item 5 step 3).
        if staged is not None and file not in staged:
            continue
        out.append({"rule_id": f.rule_id, "severity": f.severity, "detail": f.detail, "file": file, "line": line,
                    "evidence": f.evidence})
    return out


def _settings_line(note: dict) -> str:
    """One gate line of a critical settings note; ``path:line: error:`` like the catalog items."""
    text = f"{note['evidence']} {note['rule_id']}: {note['detail']}"
    # A note always names a file (its evidence); the rule id stands in only if one ever names none.
    return bl.gate_line(note["file"] or note["rule_id"], note["line"], text)


def _document(args, project: ProjectRef, path: Path, *, checked: int, action: dict | None, failing: list,
              missing: list, orphans: list, repeated: list, settings: list | None = None) -> dict:
    """The ``catalog-check.v1`` document (docs/contracts/catalog-check.v1.md).

    The baseline is read again here, so after --init-baseline or
    --shrink-baseline the numbers are those now on disk.
    """
    return {"schema": "catalog-check.v1", "project": project.name,
            # True exactly when the exit code is 0.
            "ok": not (failing or missing or orphans or repeated or settings), "staged": args.staged, "checked": checked,
            "baseline": {"exists": path.exists(), "entries": len(bl.load(path))}, "action": action,
            "counts": {"failing": len(failing), "missing": len(missing), "orphans": len(orphans),
                       "repeated": len(repeated), "settings": len(settings or [])},
            # Every item carries the file and 1-based line an editor or log should open (null when the key
            # is not in the file, as for a missing key); the line comes from the adapter that read the file.
            "failing": [{"resource": i.resource, "key": i.key, "locale": i.locale, "check_id": i.finding.check_id,
                         "detail": i.finding.detail, "file": i.resource, "line": i.at_line} for i in failing],
            "missing": [{"resource": m.resource, "key": m.key, "locale": m.locale, "file": m.resource,
                         "line": m.at_line} for m in missing],
            "orphans": [{"resource": o.resource, "key": o.key, "locale": o.locale, "file": o.resource,
                         "line": o.at_line} for o in orphans],
            # A repeated key points at the last defining file, the one its text line names.
            "repeated": [{"key": d.key, "paths": list(d.paths), "same_text": d.same_text, "file": d.paths[-1],
                          "line": d.at_line} for d in repeated],
            # Critical project settings notes (findings surfacing item 5); file and line from the one evidence parser.
            "settings": [{k: n[k] for k in ("rule_id", "severity", "detail", "file", "line")} for n in settings or []]}


def run(args) -> int:
    """Run ``check``; returns the exit code."""
    as_json = args.format == "json"
    # What --init-baseline or --shrink-baseline did, for the JSON document.
    action = None
    # Baseline maintenance reads the working tree; at commit time it would
    # let a commit rewrite its own gate.
    if args.staged and (args.init or args.shrink):
        _common.err(t("write.check.staged_baseline"))
        return EXIT_ERROR
    try:
        target = _common.resolve_project(args.project, _common.hub_root(args))
        project = ProjectRef.load(target.root, target.name, fallback=target.hub_config)
    except (LookupError, registry.RegistryError, ConfigError) as exc:
        _common.err(t("write.config.error", error=str(exc)))
        return EXIT_ERROR
    # Fix: --init-baseline and --shrink-baseline wrote baseline.json into a read-only project
    # (saropa_lints). Its known-problems list is the project's own file, so it is refused, not moved:
    # the gate of that project reads it from there. The plain gate below still only reads.
    if (args.init or args.shrink) and is_read_only(project.root):
        _common.err(t("write.check.read_only", project=project.name))
        return EXIT_ERROR
    # Fix: the known-problems list was written into any registered project, approved or not. Writing
    # it now needs the owner's approval (hub.write.approval); the gate itself (--staged, the commit
    # hook's call by folder) only reads and is not affected.
    if args.init or args.shrink:
        refusal = _common.write_refusal(target, _common.hub_root(args))
        if refusal:
            _common.err(refusal)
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
            # Baseline maintenance never runs with --staged (refused above), so the notes are always looked at.
            notes = _settings(project, staged)
            # Nothing staged that the gate covers: pass fast (the hook runs on every commit), unless a staged
            # file carries a critical settings note.
            if checked == 0:
                if notes:
                    return _report(args, project, path, as_json, checked=0, action=None, failing=[], gaps=[],
                                   stale=[], repeated=[], notes=notes)
                if as_json:
                    _common.print_json(_document(args, project, path, checked=0, action=None, failing=[],
                                                 missing=[], orphans=[], repeated=[], settings=[]))
                else:
                    _say(t("write.check.nothing_staged"))
                return EXIT_OK
            # Older problems in a staged file must not stop this commit; "any" asks for every text on purpose.
            items = bl.scan(project, reader=index.read, only=only, missing=missing, duplicates=repeated,
                            orphans=orphaned, before=None if args.fail_on == "any" else index.committed)
        else:
            items = bl.scan(project, missing=missing, duplicates=repeated, orphans=orphaned)
            checked = _count(project, None)
            # Baseline maintenance changes the known list only; its run is not the publish check.
            notes = [] if args.init or args.shrink else _settings(project, None)
        # The known-problems list also covers the project check's short-label warnings. They are only
        # listed or kept here: the gate itself never fails on them.
        warned = (labels.baseline_items(project.root, project.config, _common.hub_root(args))
                  if args.init or args.shrink else [])
        # In JSON mode the counts go into "action"; stdout holds the document only.
        if args.init:
            action = _init(args, project, path, items + warned)
            if not as_json:
                _say(t("write.check.initialized", count=action["count"]))
        if args.shrink:
            action = {"type": "shrink", "count": bl.shrink(path, items + warned)}
            if not as_json:
                _say(t("write.check.shrunk", count=action["count"]))
            baseline = bl.load(path)
    except bl.BaselineError as exc:
        _common.err(t("write.check.baseline_error", error=str(exc)))
        return EXIT_ERROR
    except (bl.GateError, ReadError, OSError, ValueError, RuntimeError) as exc:
        _common.err(t("write.check.error", error=str(exc)))
        return EXIT_ERROR
    # Fix: --init-baseline returned before repeated and missing keys were looked at.
    # The findings just baselined are accepted; what a baseline cannot cover still fails.
    if args.init:
        failing = []
    else:
        failing = items if args.fail_on == "any" else bl.new_items(items, baseline)
    return _report(args, project, path, as_json, checked=checked, action=action, failing=failing,
                   gaps=missing or [], stale=orphaned or [], repeated=repeated, notes=notes)


def _report(args, project: ProjectRef, path: Path, as_json: bool, *, checked: int, action: dict | None,
            failing: list, gaps: list, stale: list, repeated: list, notes: list) -> int:
    """Print the verdict (text or catalog-check.v1) and return the exit code; one place for both forms."""
    # Same verdict and exit code as the text form; only the output differs.
    if as_json:
        try:
            doc = _document(args, project, path, checked=checked, action=action, failing=failing, missing=gaps,
                            orphans=stale, repeated=repeated, settings=notes)
        except bl.BaselineError as exc:
            _common.err(t("write.check.baseline_error", error=str(exc)))
            return EXIT_ERROR
        _common.print_json(doc)
        return EXIT_OK if doc["ok"] else EXIT_FINDINGS
    # Findings and gaps are listed together and counted apart, so each total stays exact.
    if failing or gaps or stale or repeated or notes:
        for item in [*failing, *gaps, *stale, *repeated]:
            _say(item.line())
        for note in notes:
            _say(_settings_line(note))
        if failing:
            _say(t("write.check.failed", count=len(failing)))
        if gaps:
            _say(t("write.check.missing", count=len(gaps)))
        if stale:
            _say(t("write.check.orphans", count=len(stale)))
        if repeated:
            _say(t("write.check.repeated", count=len(repeated)))
        if notes:
            _say(t("write.check.settings", count=len(notes)))
        return EXIT_FINDINGS
    # After init the "initialized" line is the whole report.
    if not args.init:
        _say(t("write.check.ok", count=checked))
        # A pass at commit time says what it covered, so it is not read as "the whole catalog is clean".
        if args.staged and args.fail_on == "new":
            _say(t("write.check.changed_only"))
    return EXIT_OK


# The prefix of the run id of a known-problems list write, so the backup list says what wrote it.
INIT_RUN_PREFIX = "known-problems"


def _init(args, project: ProjectRef, path: Path, items: list) -> dict:
    """Write the first known-problems list as a whole-file run, so Undo can take it back.

    Fix (plan 9.8, undo not confirm): Remember Known Problems asked first because nothing could take the list
    back. The list is now backed up (as absent: init only writes a new one) before the write and its content
    recorded after, so ``restore --run`` removes it again, and refuses once a later tidy or edit changed it.
    The action's ``backup_run`` names that run; null when the record could not be kept (no Undo then).
    """
    # An existing list is refused by init itself (shrink only); asked first, so no backup run is left behind.
    if path.exists():
        bl.init(path, items)
    try:
        root = args.backup_root if args.backup_root is not None else default_root()
        relative = path.relative_to(project.root).as_posix()
        run = file_undo.start(Path(root), project.name, Path(project.root), [relative], INIT_RUN_PREFIX)
    except BackupError as exc:
        # Invariant 4: no backup, no write.
        raise bl.BaselineError(str(exc)) from exc
    action = {"type": "init", "count": bl.init(path, items), "backup_run": None}
    try:
        file_undo.finish(run)
        action["backup_run"] = run.run_id
    except BackupError:
        # The list is written; without the record Undo could remove a later change, so none is offered.
        pass
    return action


def _count(project: ProjectRef, only) -> int:
    """Number of locale files the gate selects (for the report line)."""
    total = 0
    for res in project.config.resources:
        refs = get_adapter(res.adapter).discover(project.root, res.cfg)
        sources = [r for r in refs if r.is_source]
        total += sum(1 for r in refs if not r.is_source and (only is None or only(r, sources)))
    return total

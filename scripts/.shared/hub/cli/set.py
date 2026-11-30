"""``set`` subcommand: write one catalog value by hand through ``commit_value`` (WS09 task 7, hub plan 3.11).

Commands (``scripts/translate.py set ...``)::

    set <project> <key> <locale> "<value>" [--resource PATH]
    set <project> <key> <locale> "<value>" --accept-finding <finding-id> --reason "<text>"
    set <project> <key> <locale> --remove --reason "<text>"
    set <project> <key> <locale> --unaccept-finding <finding-id> [--reason "<text>"]

``<project>`` is a registered project name or a folder holding
``.saropa-translate/`` (WS07 ``resolve_project``). A damaged manual value is
refused with the reason, exactly as a machine value is (plan 3.11,
invariant 12). The owner override ``--accept-finding`` needs ``--reason``
and is stored in ``protected.jsonl``; the value is then protected from the
next machine run. ``--unaccept-finding`` undoes that override for the value the
file holds now: it changes no catalog file, the finding is reported again, and
the protection the override had added to a machine value is lifted.

Who runs it: a person at a terminal. Values typed here carry provenance
tier ``manual`` and actor ``owner``. Backups go to ``--backup-root`` or the
``%LOCALAPPDATA%`` default (plan 6.6).
"""
from __future__ import annotations

import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from hub.adapters import get as get_adapter
from hub.l10n import t
from hub.memory._common import StringId
from hub.memory._jsonl import StoreReadError
from hub.memory.protected import ProtectedStore
from hub.memory.provenance import Provenance
from hub.project_config import ConfigError
from hub.settings import registry
from hub.validate import VALIDATOR_VERSION
from hub.write.backup import BackupError
from hub.write.commit import ProjectRef, RefusedWrite, commit_value, end_run

from . import _common

NAME = "set"
HELP = "write.set.help"
# Exit codes (WS07 _common): 0 written or unchanged, 1 refused, 2 usage or config error.
EXIT_OK, EXIT_REFUSED, EXIT_USAGE = _common.OK, _common.FAILED, _common.USAGE


def configure(parser) -> None:
    """Arguments of ``set``."""
    parser.add_argument("project", help=t("write.set.opt.project"))
    parser.add_argument("key", help=t("write.set.opt.key"))
    parser.add_argument("locale", help=t("write.set.opt.locale"))
    parser.add_argument("value", nargs="?", default=None, help=t("write.set.opt.value"))
    parser.add_argument("--resource", metavar="PATH", default=None, help=t("write.set.opt.resource"))
    parser.add_argument("--remove", action="store_true", help=t("write.set.opt.remove"))
    parser.add_argument("--accept-finding", dest="accept_finding", metavar="ID", default=None,
                        help=t("write.set.opt.accept_finding"))
    parser.add_argument("--unaccept-finding", dest="unaccept_finding", metavar="ID", default=None,
                        help=t("write.set.opt.unaccept_finding"))
    parser.add_argument("--reason", default=None, help=t("write.set.opt.reason"))
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("write.set.opt.backup_root"))


def owner_provenance() -> Provenance:
    """Provenance of a value the owner typed (plan 11 tier ``manual``)."""
    return Provenance(tier="manual", engine=None, model=None, model_digest=None, prompt_version=None,
                      validator_version=VALIDATOR_VERSION, actor="owner")


def new_run_id() -> str:
    """A run id for one ``set`` call: time plus a short random part (a safe folder name)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"set-{stamp}-{uuid.uuid4().hex[:8]}"


def _targets(project: ProjectRef, key: str, locale: str):
    """Locale refs of *locale* whose English source has *key* (for the resource choice)."""
    found = []
    for res in project.config.resources:
        adapter = get_adapter(res.adapter)
        refs = adapter.discover(project.root, res.cfg)
        sources = [r for r in refs if r.is_source]
        for ref in refs:
            # Only the requested locale's files can take the value.
            if ref.is_source or ref.locale != locale:
                continue
            for source in sources:
                # Read the English only: a missing locale file still names its path.
                if any(e.key == key for e in adapter.read(project.root, source, source)):
                    found.append(ref)
                    break
    return found


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def _current_value(project: ProjectRef, ref, key: str) -> str | None:
    """The value the locale file holds now for *key*; None when it has none."""
    for res in project.config.resources:
        adapter = get_adapter(res.adapter)
        refs = adapter.discover(project.root, res.cfg)
        # Only the resource that owns this file can read it.
        if not any(r.path == ref.path and r.locale == ref.locale for r in refs):
            continue
        for source in (r for r in refs if r.is_source):
            for entry in adapter.read(project.root, ref, source):
                if entry.key == key:
                    return entry.value
    return None


def _unaccept(args, project: ProjectRef, ref) -> int:
    """``--unaccept-finding``: undo "It's fine" for the current value; no catalog file changes."""
    sid = StringId(ref.path, args.key, args.locale)
    try:
        value = _current_value(project, ref, args.key)
        store = ProtectedStore.for_project(project.root)
        # Accepted findings belong to one exact value: a changed or missing value has none to undo.
        if value is None or args.unaccept_finding not in store.accepted_findings(sid, value):
            _say(t("write.set.not_accepted", finding=args.unaccept_finding, string=args.key, locale=args.locale))
            return EXIT_REFUSED
        store.unaccept_finding(sid, value, args.unaccept_finding, owner_provenance().actor, args.reason or "")
    except (OSError, ValueError, RuntimeError, StoreReadError) as exc:
        # An unreadable file or history is reported; nothing is guessed or rewritten.
        _common.err(t("write.config.error", error=str(exc)))
        return EXIT_USAGE
    _say(t("write.set.unaccepted", finding=args.unaccept_finding, string=args.key, locale=args.locale))
    return EXIT_OK


def run(args) -> int:
    """Run ``set``; returns the exit code."""
    # The undo writes no value, so it takes none and no other write option.
    if args.unaccept_finding:
        if args.value is not None or args.remove or args.accept_finding:
            _common.err(t("write.set.unaccept_alone"))
            return EXIT_USAGE
    # A value and --remove contradict each other; one of them is required.
    elif (args.value is None) == (not args.remove):
        _common.err(t("write.set.value_and_remove"))
        return EXIT_USAGE
    # Plan 3.11: an override without a reason is refused before anything runs.
    if args.accept_finding and not (args.reason and args.reason.strip()):
        _common.err(t("write.set.reason_needed"))
        return EXIT_USAGE
    try:
        target = _common.resolve_project(args.project, _common.hub_root(args))
        project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
        targets = _targets(project, args.key, args.locale)
    except (LookupError, registry.RegistryError, ConfigError, OSError, ValueError, RuntimeError) as exc:
        _common.err(t("write.config.error", error=str(exc)))
        return EXIT_USAGE
    # --resource picks one file when the key exists in several.
    if args.resource:
        targets = [r for r in targets if r.path == args.resource.replace("\\", "/")]
    if not targets:
        _common.err(t("write.set.no_resource", string=args.key, locale=args.locale))
        return EXIT_USAGE
    if len(targets) > 1:
        _common.err(t("write.set.ambiguous", string=args.key, locale=args.locale,
                      paths=", ".join(r.path for r in targets)))
        return EXIT_USAGE
    ref = targets[0]
    if args.unaccept_finding:
        return _unaccept(args, project, ref)
    accept = (args.accept_finding, args.reason) if args.accept_finding else None
    run_id = new_run_id()
    try:
        result = commit_value(project, ref, args.key, args.locale, None if args.remove else args.value,
                              owner_provenance(), run_id=run_id, accept_finding=accept, reason=args.reason)
    except RefusedWrite as exc:
        _say(t("write.set.refused", reason=str(exc)))
        for f in exc.findings:
            _say(t("write.set.finding", check=f.check_id, detail=f.detail))
        end_run(run_id)
        return EXIT_REFUSED
    except BackupError as exc:
        # No backup, no write (invariant 4): typically LOCALAPPDATA unset off Windows.
        _common.err(t("write.set.backup_error", error=str(exc)))
        end_run(run_id)
        return EXIT_USAGE
    report = end_run(run_id)
    for line in report.restored:
        _say(t("write.set.verify_failed", line=line))
    # The run-end check undid the write: report it as refused.
    if not report.ok:
        return EXIT_REFUSED
    if accept:
        _say(t("write.set.accepted", finding=args.accept_finding, string=args.key, locale=args.locale))
    if not result.changed:
        # An override on the current value changes no bytes; say so only without one.
        if not accept:
            _say(t("write.set.unchanged", string=args.key, locale=args.locale))
    elif result.value is None:
        _say(t("write.set.removed", string=args.key, locale=args.locale, path=ref.path))
    else:
        _say(t("write.set.written", string=args.key, locale=args.locale, path=ref.path))
    for f in result.soft_findings:
        _say(t("write.set.soft", check=f.check_id, detail=f.detail))
    return EXIT_OK

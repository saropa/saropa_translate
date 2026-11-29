"""``set`` subcommand: write one catalog value by hand through ``commit_value`` (WS09 task 7, hub plan 3.11).

Commands::

    set <project> <key> <locale> "<value>" [--resource PATH]
    set <project> <key> <locale> "<value>" --accept-finding <finding-id> --reason "<text>"
    set <project> <key> <locale> --remove --reason "<text>"

``<project>`` is the project root folder (the project registry of plan 9.3
is not built yet). A damaged manual value is refused with the reason,
exactly as a machine value is (plan 3.11, invariant 12). The owner override
``--accept-finding`` needs ``--reason`` and is stored in
``protected.jsonl``; the value is protected from the next machine run.

Who runs it: a person at a terminal. Values typed here carry provenance
tier ``manual`` and actor ``owner``.

WS07 owns the dispatcher (``hub/cli/__init__.py``, not merged yet); this
module exposes ``main(argv)`` for it and runs directly until then:
``python scripts/.shared/hub/cli/set.py <project> <key> <locale> "<value>"``.
"""
from __future__ import annotations

import argparse
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

# Direct runs (before the WS07 dispatcher exists) need scripts/.shared on sys.path.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from hub.adapters import get as get_adapter  # noqa: E402
from hub.l10n import get_localizer  # noqa: E402
from hub.memory.provenance import Provenance  # noqa: E402
from hub.validate import VALIDATOR_VERSION  # noqa: E402
from hub.write.commit import RefusedWrite, commit_value, end_run  # noqa: E402
from hub.write.project_ref import ProjectConfigError, load_project  # noqa: E402

# Exit codes: 0 written or unchanged, 1 refused, 2 usage or config error.
EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2


def owner_provenance() -> Provenance:
    """Provenance of a value the owner typed (plan 11 tier ``manual``)."""
    return Provenance(tier="manual", engine=None, model=None, model_digest=None, prompt_version=None,
                      validator_version=VALIDATOR_VERSION, actor="owner")


def new_run_id() -> str:
    """A run id for one ``set`` call: time plus a short random part (a safe folder name)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"set-{stamp}-{uuid.uuid4().hex[:8]}"


def _parser() -> argparse.ArgumentParser:
    """Arguments of ``set``."""
    p = argparse.ArgumentParser(prog="saropa-translate set")
    p.add_argument("project", type=Path)
    p.add_argument("key")
    p.add_argument("locale")
    p.add_argument("value", nargs="?", default=None)
    p.add_argument("--resource", default=None)
    p.add_argument("--remove", action="store_true")
    p.add_argument("--accept-finding", dest="accept_finding", default=None)
    p.add_argument("--reason", default=None)
    p.add_argument("--backup-root", dest="backup_root", type=Path, default=None)
    return p


def _targets(project, key: str, locale: str):
    """Locale refs of *locale* whose English source has *key* (for the resource choice)."""
    found = []
    for cfg in project.resources:
        adapter = get_adapter(cfg["adapter"])
        refs = adapter.discover(project.root, cfg)
        sources = [r for r in refs if r.is_source]
        for ref in refs:
            # Only the requested locale's files can take the value.
            if ref.is_source or ref.locale != locale:
                continue
            for source in sources:
                # Read the English only: a missing locale file still names its path.
                entries = adapter.read(project.root, source, source)
                if any(e.key == key for e in entries):
                    found.append(ref)
                    break
    return found


def main(argv: list[str] | None = None, *, out: TextIO | None = None) -> int:
    """Run ``set``; returns the exit code."""
    out = out or sys.stdout
    loc = get_localizer()
    args = _parser().parse_args(argv)
    # A value and --remove contradict each other; one of them is required.
    if (args.value is None) == (not args.remove):
        out.write(loc.t("write.set.value_and_remove") + "\n")
        return EXIT_USAGE
    # Plan 3.11: an override without a reason is refused before anything runs.
    if args.accept_finding and not (args.reason and args.reason.strip()):
        out.write(loc.t("write.set.reason_needed") + "\n")
        return EXIT_USAGE
    try:
        project = load_project(args.project, args.backup_root)
        targets = _targets(project, args.key, args.locale)
    except (ProjectConfigError, OSError, ValueError, RuntimeError) as exc:
        out.write(loc.t("write.config.error", error=str(exc)) + "\n")
        return EXIT_USAGE
    # --resource picks one file when the key exists in several.
    if args.resource:
        targets = [r for r in targets if r.path == args.resource.replace("\\", "/")]
    if not targets:
        out.write(loc.t("write.set.no_resource", string=args.key, locale=args.locale) + "\n")
        return EXIT_USAGE
    if len(targets) > 1:
        out.write(loc.t("write.set.ambiguous", string=args.key, locale=args.locale,
                        paths=", ".join(r.path for r in targets)) + "\n")
        return EXIT_USAGE
    ref = targets[0]
    accept = (args.accept_finding, args.reason) if args.accept_finding else None
    run_id = new_run_id()
    try:
        result = commit_value(project, ref, args.key, args.locale, None if args.remove else args.value,
                              owner_provenance(), run_id=run_id, accept_finding=accept, reason=args.reason)
    except RefusedWrite as exc:
        out.write(loc.t("write.set.refused", reason=str(exc)) + "\n")
        for f in exc.findings:
            out.write(loc.t("write.set.finding", check=f.check_id, detail=f.detail) + "\n")
        end_run(run_id)
        return EXIT_REFUSED
    report = end_run(run_id)
    for line in report.restored:
        out.write(loc.t("write.set.verify_failed", line=line) + "\n")
    # The run-end check undid the write: report it as refused.
    if not report.ok:
        return EXIT_REFUSED
    if accept:
        out.write(loc.t("write.set.accepted", finding=args.accept_finding, string=args.key, locale=args.locale) + "\n")
    if not result.changed:
        # An override on the current value changes no bytes; say so only without one.
        if not accept:
            out.write(loc.t("write.set.unchanged", string=args.key, locale=args.locale) + "\n")
    elif result.value is None:
        out.write(loc.t("write.set.removed", string=args.key, locale=args.locale, path=ref.path) + "\n")
    else:
        out.write(loc.t("write.set.written", string=args.key, locale=args.locale, path=ref.path) + "\n")
    for f in result.soft_findings:
        out.write(loc.t("write.set.soft", check=f.check_id, detail=f.detail) + "\n")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())

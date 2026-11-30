"""``variants`` subcommand: make the rule-made English locales from the US English source (WS24 task 3).

Commands (``scripts/translate.py variants ...``)::

    variants <project>                      # write en-GB, en-AU, ... for every configured variant locale
    variants <project> --locale en-GB       # one locale (repeatable)
    variants <project> --dry-run            # report only, write nothing
    variants <project> --dry-run --json     # the same as one variants-dry.v1 document

A variant locale is any tag in the project's ``locales`` that the rule
file covers (en-GB, en-AU, en-NZ, en-IE, en-CA). No model runs: the values
come from fixed spelling rules (``hub.variants.english``) and are written
through ``commit_value`` with provenance tier ``rule``. US English is read,
never written.

A configured variant file that does not exist yet is created as an empty
catalog first (``hub.write.create``); ``--dry-run`` only says it would be.
A real run writes only into a project named by its registered name whose
changes the owner approved (``hub.write.approval``).

Exit codes: 0 done (or nothing to do), 1 some value or file was refused,
2 usage or config error, or a project that may not be written.
"""
from __future__ import annotations

import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from hub.l10n import t
from hub.project_config import ConfigError
from hub.settings import registry
from hub.variants import english
from hub.variants.generate import apply_plan, create_missing, plan_variants
from hub.write.backup import BackupError
from hub.write.commit import ProjectRef, end_run

from . import _common

NAME = "variants"
HELP = "variants.help"
EXIT_OK, EXIT_FAILED, EXIT_USAGE = _common.OK, _common.FAILED, _common.USAGE
# How many stale, missing or refused rows to print before summarizing the rest.
SHOW_MAX = 20
# The most changes listed in the variants-dry.v1 document (docs/contracts/variants-dry.v1.md).
JSON_CHANGES_MAX = 200


def configure(parser) -> None:
    """Arguments of ``variants``."""
    parser.add_argument("project", help=t("variants.opt.project"))
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("variants.opt.locale"))
    parser.add_argument("--dry-run", dest="dry_run", action="store_true", help=t("variants.opt.dry_run"))
    parser.add_argument("--json", action="store_true", help=t("variants.opt.json"))
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("variants.opt.backup_root"))


def new_run_id() -> str:
    """A run id for one ``variants`` call: time plus a short random part (a safe folder name)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"variants-{stamp}-{uuid.uuid4().hex[:8]}"


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def _rows(rows, key: str) -> None:
    """Print up to SHOW_MAX rows with catalog *key*, then a count of the rest."""
    for row in rows[:SHOW_MAX]:
        _say(t(key, **row))
    # Long lists are cut so the summary stays readable.
    if len(rows) > SHOW_MAX:
        _say(t("variants.more", count=len(rows) - SHOW_MAX))


def _document(project: ProjectRef, plan) -> dict:
    """The ``variants-dry.v1`` document: what a real run would write."""
    return {"schema": "variants-dry.v1", "project": project.name, "locales": list(plan.locales),
            "writes": len(plan.writes), "unchanged": plan.unchanged, "same_as_us": plan.same_as_us,
            "kept_us": plan.kept_us,
            "changes": [{"resource": w.ref.path, "key": w.key, "locale": w.locale, "previous": w.previous,
                         "value": w.value} for w in plan.writes[:JSON_CHANGES_MAX]],
            # "writes" is the exact count; this says the list was cut.
            "changes_truncated": len(plan.writes) > JSON_CHANGES_MAX,
            "would_create": [{"resource": p, "locale": loc} for p, loc in plan.missing_files],
            "stale": [{"resource": p, "key": k, "locale": loc} for p, k, loc in plan.stale],
            "errors": [{"resource": p, "key": k, "locale": loc, "detail": d} for p, k, loc, d in plan.errors]}


def _write_progress(done: int, total: int) -> None:
    """One ``write`` progress line (contract C-A); silent unless a screen asked."""
    _common.progress(t("variants.progress.write"), done=done, total=total, step="write")


def run(args) -> int:
    """Run ``variants``; returns the exit code."""
    # The document describes a preview; a real run keeps its text output.
    if args.json and not args.dry_run:
        _common.err(t("variants.json_needs_dry_run"))
        return EXIT_USAGE
    # A tag the rules do not cover would silently do nothing.
    unknown = [tag for tag in args.locale if not english.is_rule_locale(tag)]
    if unknown:
        _common.err(t("variants.unknown_locale", tags=", ".join(unknown),
                      known=", ".join(english.load_rules().locales)))
        return EXIT_USAGE
    _common.progress(t("variants.progress.plan"), step="plan")
    try:
        target = _common.resolve_project(args.project, _common.hub_root(args))
        project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
        plan = plan_variants(project, args.locale)
    except (LookupError, registry.RegistryError, ConfigError, OSError, ValueError, RuntimeError) as exc:
        _common.err(t("write.config.error", error=str(exc)))
        return EXIT_USAGE
    # Before the "none configured" text: the document says that with an empty list.
    if args.json:
        _common.print_json(_document(project, plan))
        return EXIT_OK
    # Nothing configured: say how to turn a variant on.
    if not plan.locales:
        _say(t("variants.none_configured"))
        return EXIT_OK
    # Fix: variants created files and wrote values in any registered project, approved or not. A real
    # run now needs the owner's approval of the project (hub.write.approval); a dry run only reads.
    if not args.dry_run:
        refusal = _common.write_refusal(target, _common.hub_root(args))
        if refusal:
            _common.err(refusal)
            return EXIT_USAGE
    if args.dry_run:
        _rows([{"path": p, "locale": loc} for p, loc in plan.missing_files], "variants.would_create")
    elif plan.missing_files:
        created, refused_files = create_missing(project, plan)
        _rows([{"path": p} for p in created], "variants.created")
        _rows([{"path": p, "locale": loc, "reason": r} for p, loc, r in refused_files], "variants.create_refused")
        # Plan again: the first plan had no values for files that did not exist.
        plan = plan_variants(project, args.locale)
    _say(t("variants.summary", locales=", ".join(plan.locales), writes=len(plan.writes),
           unchanged=plan.unchanged, same=plan.same_as_us, kept=plan.kept_us))
    _rows([{"path": p, "string": k, "locale": loc} for p, k, loc in plan.stale], "variants.stale")
    _rows([{"path": p, "string": k, "locale": loc, "detail": d} for p, k, loc, d in plan.errors], "variants.error")
    # After the create step, a file still missing is one the hub could not create.
    failed = bool(plan.missing_files) and not args.dry_run
    if args.dry_run:
        _say(t("variants.dry_run", writes=len(plan.writes)))
        return EXIT_FAILED if failed else EXIT_OK
    run_id = new_run_id()
    total = len(plan.writes)
    done = []
    _write_progress(0, total)

    def wrote(item) -> None:
        """Count one handled value (written or refused) and report it."""
        done.append(item)
        _write_progress(len(done), total)

    try:
        result = apply_plan(project, plan, run_id, on_item=wrote)
    except BackupError as exc:
        # No backup, no write (invariant 4): typically LOCALAPPDATA unset off Windows.
        _common.err(t("write.set.backup_error", error=str(exc)))
        end_run(run_id)
        return EXIT_USAGE
    report = end_run(run_id)
    _rows([{"path": p, "string": k, "locale": loc, "reason": r} for p, k, loc, r in result.refused],
          "variants.refused")
    for line in report.restored:
        _say(t("write.set.verify_failed", line=line))
    _say(t("variants.written", count=result.written))
    return EXIT_FAILED if (failed or result.refused or not report.ok) else EXIT_OK

"""``site <project> <action>``: a website's page texts and pages, built by the tool (saropa.com migration).

Command (``scripts/translate.py site ...``)::

    site <project> status                       what the site has: catalogs in scope, languages and the publish gate
    site <project> extract [--apply]            refresh the English catalogs from the pages and data files
    site <project> build [--apply]              build the localized pages from the translation memory
    site <project> gate                         per language: coverage and whether it ships (the 0.90 bar)
    site <project> sitemap [--apply]            the pages sitemap, hreflang for shipping languages only
    site <project> generate NAME [--apply]      emergency | articles | carousel | feed
    site <project> scope [--set STEM ...]       which catalogs a translation run covers (--set writes the choice)
    site <project> test_run [--verify]          the German test run: its plan and command; --verify judges its result
    ... add --json for the site.v1 document a screen reads

Writing is opt-in: without ``--apply`` every action reports what it would do and writes nothing. ``--apply`` writes
only into a registered project whose changes the owner approved (``hub.write.approval``); the files it wrote are
listed so they are committed by explicit path, and Git undoes them. ``test_run`` NEVER runs the test: a real
translation needs the owner's go-ahead for that one run, so the action hands over the command and starts nothing.
No model, no daemon, no network. Publishing and deploying are not here: they stay in the site's own scripts, run
through After Translating.

Exit: 0 done, 1 something failed or was refused (the document or stderr says what to do), 2 unknown project or bad
settings.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from hub import project_config
from hub.l10n import t
from hub.settings import registry

from . import _common

NAME = "site"
HELP = "site_cli.help"
SCHEMA = "site.v1"
ACTIONS = ("status", "extract", "build", "gate", "sitemap", "generate", "scope", "test_run")
GENERATORS = ("emergency", "articles", "carousel", "feed")


def configure(parser) -> None:
    """The project, the action and its options."""
    parser.add_argument("project", help=t("site_cli.opt.project"))
    parser.add_argument("action", choices=ACTIONS, help=t("site_cli.opt.action"))
    parser.add_argument("name", nargs="?", choices=GENERATORS, default=None, help=t("site_cli.opt.name"))
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("site_cli.opt.locale"))
    parser.add_argument("--catalog", action="append", default=[], metavar="STEM", help=t("site_cli.opt.catalog"))
    parser.add_argument("--include-all", dest="include_all", action="store_true", help=t("site_cli.opt.include_all"))
    parser.add_argument("--apply", action="store_true", help=t("site_cli.opt.apply"))
    parser.add_argument("--update-source", dest="update_source", action="store_true", help=t("site_cli.opt.update_source"))
    parser.add_argument("--force", action="store_true", help=t("site_cli.opt.force"))
    parser.add_argument("--set", dest="set_scope", action="append", default=None, metavar="STEM", help=t("site_cli.opt.set"))
    parser.add_argument("--count", type=int, default=None, metavar="N", help=t("site_cli.opt.count"))
    parser.add_argument("--verify", action="store_true", help=t("site_cli.opt.verify"))
    parser.add_argument("--key", action="append", default=[], metavar="KEY", help=t("site_cli.opt.key"))
    parser.add_argument("--json", action="store_true", help=t("site_cli.opt.json"))


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def _note(item) -> dict:
    """A notice or finding as a document row: the sentence (what, why, what to do) and the file it names."""
    # Notice has .message and a Path; Finding has .text and a str path: both read the same here.
    text = getattr(item, "message", None) or getattr(item, "text", "")
    path = getattr(item, "path", None)
    row = {"text": text, "path": str(path) if path else None}
    fix = getattr(item, "fix", None)
    # A finding may carry a fix sentence of its own (a warning); a problem's text already holds it.
    if fix and fix != getattr(item, "key", "") + ".fix":
        row["fix"] = fix
    return row


def _paths(items) -> list[str]:
    """Paths as text, in the order given."""
    return [str(p) for p in items]


class _Refused(Exception):
    """The action cannot go on; the sentence says what failed, why and what to do."""


class _NotApplicable(Exception):
    """The project has no website: a result, not a failure (exit 0). Carries the project's name for the document."""


def _load(args):
    """``(target, root, site config)``; raises ``_Refused`` with the sentence when the project cannot be used."""
    from hub.site import config as site_config  # noqa: PLC0415 - read only by this command

    try:
        target = _common.resolve_project(args.project, _common.hub_root(args))
        config = project_config.load(target.root, target.name, fallback=target.hub_config)
    except (LookupError, registry.RegistryError, project_config.ConfigError, OSError, ValueError) as exc:
        raise _Refused(t("site_cli.error.config", error=str(exc))) from exc
    if not site_config.has_site(config.extra):
        # No site block is a normal state (an app project), not bad settings: status reports it as "not applicable";
        # every other action cannot work without a site, so it is refused with the exact fields to add.
        if args.action == "status":
            raise _NotApplicable(config.name)
        raise _Refused(t("site_cli.error.no_site"))
    try:
        cfg = site_config.from_project(config.extra)
    except site_config.SiteConfigError as exc:
        raise _Refused(t("site_cli.error.site_config", problems="; ".join(exc.problems))) from exc
    return target, Path(target.root), cfg, config


def _need_write(target, args) -> None:
    """Refuse a write into a project the owner did not approve; the reason is the sentence."""
    refusal = _common.write_refusal(target, _common.hub_root(args))
    if refusal is not None:
        raise _Refused(refusal)


def _scope(cfg, args) -> list[str]:
    """The catalogs this call covers: named ones, else the site's default scope."""
    from hub.site import catalogs  # noqa: PLC0415

    return catalogs.resolve_scope(cfg, only=args.catalog or None, include_all=args.include_all)


def _locales(cfg, args, config) -> list[str] | None:
    """The languages named with ``--locale`` (None: the build decides by the publish gate)."""
    return list(args.locale) or None


def _action_status(args, target, root, cfg, config) -> dict:
    """The one picture a screen draws: scope, catalogs on disk and the gate."""
    from hub.site import catalogs, coverage  # noqa: PLC0415

    included = set(_scope(cfg, args))
    rows = []
    for stem in cfg.all_stems:
        stored = catalogs.read_catalog(root, cfg, stem)
        rows.append({"stem": stem, "in_scope": stem in included, "default_excluded": stem in cfg.default_exclude,
                     "texts": None if stored is None else len(stored), "path": str(catalogs.catalog_path(root, cfg, stem))})
    report = coverage.gate(root, cfg, None)
    return {"catalogs": rows, "bar": report.bar, "gate": [_gate_row(g) for g in report.locales],
            "problems": [_note(p) for p in report.problems]}


def _gate_row(g) -> dict:
    """One language's verdict as a document row."""
    return {"locale": g.locale, "started": g.started, "percent": g.percent, "ships": g.ships,
            "short_by_words": g.short_by_words, "message": g.message}


def _action_extract(args, target, root, cfg, config) -> dict:
    """Extract the catalogs in scope; a plan unless ``--apply``."""
    from hub.site import catalogs  # noqa: PLC0415

    stems = _scope(cfg, args)
    if args.apply:
        _need_write(target, args)
        plans = catalogs.refresh(root, cfg, stems)
    else:
        plans = catalogs.plan(root, cfg, stems)
    rows = [{"stem": p.stem, "path": str(p.path), "texts": p.count, "added": len(p.added), "removed": len(p.removed),
             "changed": p.changed, "written": p.written, "skipped_empty": p.skipped_empty} for p in plans]
    return {"scope": stems, "catalogs": rows, "written": _paths(p.path for p in plans if p.written)}


def _action_build(args, target, root, cfg, config) -> dict:
    """Build the localized pages; a dry run unless ``--apply``."""
    from hub.site import build, catalogs  # noqa: PLC0415

    if args.apply:
        _need_write(target, args)
    stems = None
    if args.catalog:
        # Only page stems are pages; a generated catalog has no page here (the generators build those).
        stems = [s for s in catalogs.resolve_scope(cfg, only=args.catalog) if s in cfg.pages]
    result = build.build_pages(root, cfg, _locales(cfg, args, config), stems, update_source=args.update_source,
                               dry_run=not args.apply, force=args.force)
    return {"built": list(result.built_locales), "forced": list(result.forced_locales), "published": list(result.published),
            "skipped": [_gate_row(g) for g in result.skipped], "by_locale": result.by_locale(),
            "gate": [_gate_row(g) for g in result.gate.locales],
            "written": _paths(result.touched), "would_write": _paths(result.would_touch), "unchanged": result.unchanged,
            "warnings": [_note(w) for w in result.warnings], "problems": [_note(p) for p in result.problems]}


def _action_gate(args, target, root, cfg, config) -> dict:
    """Coverage per language against the publish bar."""
    from hub.site import coverage  # noqa: PLC0415

    report = coverage.gate(root, cfg, _locales(cfg, args, config))
    return {"bar": report.bar, "gate": [_gate_row(g) for g in report.locales], "shipping": list(report.shipping),
            "problems": [_note(p) for p in report.problems]}


def _action_sitemap(args, target, root, cfg, config) -> dict:
    """The pages sitemap; a dry run unless ``--apply``."""
    from hub.site import build  # noqa: PLC0415

    if args.apply:
        _need_write(target, args)
    result = build.build_sitemap(root, cfg, _locales(cfg, args, config), dry_run=not args.apply)
    return {"status": result.status, "path": str(result.path) if result.path else None, "locales": list(result.locales),
            "blocks": result.blocks, "written": _paths([result.path]) if result.status == "written" and result.path else [],
            "warnings": [_note(w) for w in result.warnings], "problems": [_note(p) for p in result.problems]}


def _action_generate(args, target, root, cfg, config) -> dict:
    """One generator (emergency, articles, carousel, feed); a dry run unless ``--apply``."""
    from hub.site import generators  # noqa: PLC0415

    if args.name is None:
        raise _Refused(t("site_cli.error.no_generator", valid=", ".join(GENERATORS)))
    if args.apply:
        _need_write(target, args)
    locales = _locales(cfg, args, config)
    if locales is None:
        # A generator builds the languages the person names; without names, the ones the gate lets ship.
        from hub.site import coverage  # noqa: PLC0415

        locales = list(coverage.gate(root, cfg, None).shipping)
    dry = not args.apply
    if args.name == "emergency":
        result = generators.generate_emergency(root, cfg, locales, dry_run=dry)
    elif args.name == "articles":
        result = generators.generate_articles(root, cfg, locales, update_source=args.update_source, dry_run=dry)
    elif args.name == "carousel":
        result = generators.generate_carousel(root, cfg, locales, dry_run=dry)
    else:
        result = generators.generate_feed(root, cfg, locales, dry_run=dry)
    return {"generator": args.name, "locales": locales, "per_locale": result.per_locale, "kept_english": result.kept_english,
            "written": _paths(result.written) if args.apply else [], "would_write": [] if args.apply else _paths(result.written),
            "unchanged": len(result.unchanged), "warnings": [_note(w) for w in result.warnings],
            "problems": [_note(p) for p in result.problems]}


def _resource_name(config, cfg) -> str:
    """The project's html_tm resource (the one whose runs the scope shapes)."""
    for resource in config.resources:
        if resource.adapter == "html_tm":
            return resource.name
    raise _Refused(t("site_cli.error.no_resource"))


def _projconf(projconf, target, args, action: str, **options) -> tuple[int, dict]:
    """One ``projconf`` action (its lock, backup and checks) with its document captured.

    Why not write the settings here: ``projconf`` is the one writer of a project's settings, so a second writer
    would skip its undo backup and its validation.
    """
    import argparse  # noqa: PLC0415
    import contextlib  # noqa: PLC0415
    import io  # noqa: PLC0415

    ns = argparse.Namespace(folder=str(target.root), action=action, json=True, backup_root=None,
                            settings_dir=getattr(args, "settings_dir", None), **options)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = projconf.run(ns)
    try:
        return code, json.loads(out.getvalue() or "{}")
    except ValueError:
        return code, {"refused": out.getvalue().strip()}


def _action_scope(args, target, root, cfg, config) -> dict:
    """Show which catalogs a translation run covers; ``--set`` writes the choice (the stems a run skips)."""
    from hub.cli import projconf  # noqa: PLC0415 - the one writer of project settings
    from hub.site import catalogs  # noqa: PLC0415

    name = _resource_name(config, cfg)
    # Unset means a run covers every catalog; the config default is only what the project starts from.
    current = sorted(next(r for r in config.resources if r.name == name).cfg.get("exclude_catalogs") or [])
    written = False
    if args.set_scope is not None:
        # ``--set`` with the stems to SKIP; passing ``--set ""`` once clears the list (include everything).
        skip = [s for s in args.set_scope if s]
        catalogs.resolve_scope(cfg, exclude=skip, include_all=True)  # names are checked, hard-excluded refused
        _need_write(target, args)
        value = json.dumps({"resource": name, "exclude": skip})
        code, answer = _projconf(projconf, target, args, "change", op="set-catalog-scope", value=value)
        if code != _common.OK or answer.get("refused"):
            raise _Refused(t("site_cli.error.scope_write", detail=str(answer.get("refused") or answer)))
        # ``change`` only edits the tool's working copy; the project's own file is read first, so the choice takes
        # effect only once it is saved there (the same step as Save to Project on Languages).
        code, answer = _projconf(projconf, target, args, "save", apply=True, preview=False)
        if code != _common.OK:
            raise _Refused(t("site_cli.error.scope_write", detail=str(answer.get("refused") or answer)))
        current, written = sorted(skip), True
    rows = [{"stem": s, "skipped": s in current} for s in cfg.all_stems]
    return {"resource": name, "skipped": current, "default_skipped": list(cfg.default_exclude), "catalogs": rows,
            "written": written}


def _action_test_run(args, target, root, cfg, config) -> dict:
    """The German test run: plan and command (never started), or ``--verify --key K ...`` its result."""
    from hub.site import test_run  # noqa: PLC0415

    locale = (args.locale or [test_run.DEFAULT_LOCALE])[0]
    stem = (args.catalog or [test_run.DEFAULT_STEM])[0]
    try:
        if args.verify:
            # The plan's keys are no longer "missing" once the run has written them, so the caller names them.
            if not args.key:
                raise _Refused(t("site_cli.error.verify_keys"))
            verdict = test_run.verify(root, cfg, list(args.key), locale=locale, stem=stem)
            return {"locale": locale, "stem": stem, "never_started": True, "verdict": {
                "passed": verdict.passed, "checks": [
                    {"key": c.key, "english": c.english, "value": c.value, "passed": c.passed,
                     "reason": t(c.reason) if c.reason else None} for c in verdict.checks]}}
        plan = test_run.plan(root, cfg, config.name, locale=locale, stem=stem, count=args.count or test_run.DEFAULT_COUNT)
    except test_run.TestRunError as exc:
        raise _Refused(t(exc.key, **exc.params)) from exc
    return {"locale": locale, "stem": stem, "never_started": True, "command": plan.command, "run_args": list(plan.run_args),
            "missing_total": plan.missing_total, "keys": list(plan.keys),
            "samples": [{"key": s.key, "english": s.english} for s in plan.samples]}


_ACTIONS = {"status": _action_status, "extract": _action_extract, "build": _action_build, "gate": _action_gate,
            "sitemap": _action_sitemap, "generate": _action_generate, "scope": _action_scope, "test_run": _action_test_run}


def _print(args, doc: dict) -> None:
    """The document (``--json``) or a short readable summary of it."""
    if args.json:
        _common.print_json(doc)
        return
    _say(t("site_cli.done", action=args.action, project=args.project))
    # The "no website" answer carries its own sentence (what it means and where to add a site block).
    if doc.get("message"):
        _say(doc["message"])
    for key in ("written", "would_write"):
        for path in doc.get(key) or []:
            _say(f"{key}: {path}")
    for row in doc.get("gate") or []:
        _say(f"{row['locale']}: {row['percent']}% {'ships' if row['ships'] else 'does not ship'}: {row['message']}")
    if "command" in doc:
        _say(doc["command"])
    for row in (doc.get("problems") or []) + (doc.get("warnings") or []):
        _say(row["text"])


def run(args) -> int:
    """Run one action; 0 done, 1 refused or failed, 2 unknown project or bad settings."""
    try:
        target, root, cfg, config = _load(args)
    except _NotApplicable as exc:
        # Distinct "no website" answer: exit 0 so no caller treats it as an error; the sentence says where to add one.
        doc = {"schema": SCHEMA, "action": args.action, "project": str(exc), "applied": False, "status": "not_applicable",
               "message": t("site_cli.not_applicable"), "catalogs": [], "gate": [], "problems": []}
        _print(args, doc)
        return _common.OK
    except _Refused as exc:
        return _fail(args, str(exc), _common.USAGE)
    try:
        doc = _ACTIONS[args.action](args, target, root, cfg, config)
    except _Refused as exc:
        return _fail(args, str(exc), _common.FAILED)
    except Exception as exc:  # noqa: BLE001 - typed site errors carry their own sentence; others get the dependency hint
        return _fail(args, _explain(exc), _common.FAILED)
    doc = {"schema": SCHEMA, "action": args.action, "project": config.name, "applied": bool(args.apply), **doc}
    _print(args, doc)
    problems = doc.get("problems") or []
    return _common.FAILED if problems else _common.OK


def _explain(exc: Exception) -> str:
    """The sentence for an error from the site modules: their own key and arguments, or the missing-package hint."""
    key = getattr(exc, "key", None)
    if isinstance(key, str):
        return t(key, **getattr(exc, "params", {}))
    return t("site_cli.error.unexpected", error=f"{type(exc).__name__}: {exc}")


def _fail(args, sentence: str, code: int) -> int:
    """Say why nothing (or not everything) was done: in the document under ``--json``, and on stderr."""
    if args.json:
        _common.print_json({"schema": SCHEMA, "action": args.action, "project": args.project, "refused": sentence})
    _common.err(sentence)
    return code

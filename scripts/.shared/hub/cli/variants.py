"""``variants`` subcommand: make the rule-made English locales from the US English source (WS24 task 3).

Commands (``scripts/translate.py variants ...``)::

    variants <project>                      # write en-GB, en-AU, ... for every configured variant locale
    variants <project> --locale en-GB       # one locale (repeatable)
    variants <project> --dry-run            # report only, write nothing
    variants <project> --dry-run --json     # the same as one variants-dry.v1 document
    variants <project> --json               # write; text on stderr, one variants-run.v1 document on stdout
    variants <project> --language pt        # one language's region varieties (repeatable)
    variants <project> --locale pt-PT --adopt-unknown   # also replace that tag's texts of unknown origin
    variants <project> --language pt --remake-adapted   # rules replace that scope's model-adapted texts
    variants <project> --adapt              # rules, then the model adapt pass (owner go-ahead needed)

A variant locale is any tag in the project's ``locales`` that the rule
file covers (en-GB, en-AU, en-NZ, en-IE, en-CA). No model runs: the values
come from fixed spelling rules (``hub.variants.english``) and are written
through ``commit_value`` with provenance tier ``rule``. US English is read,
never written.

WS27 (task 8): the same run also derives the region varieties of other
languages (pt-PT beside pt, fr-CA beside fr, ...) from their bare catalog,
the base, by rules and glossary (``generate.plan_varieties``), for each
language whose config has a ``varieties.<lang>`` block with an explicit
``base``; without one nothing changes. Task 9: the engines now skip those
tags, so engine translations already in a region file are replaced by
texts made from the base (counted first, so a dry run shows how many), and
script varieties (zh-TW, zh-HK of an active zh) get new vocabulary rows
applied to their engine translations.

Task 11: the JSON document gains a ``varieties`` block (per region tag its
base, counts, waiting causes and adapt candidates; per resource its
fallback; per language its written-in detection), and the flags of Design
8: ``--language`` narrows to languages, ``--adopt-unknown`` (needs
``--locale``) treats that tag's texts of unknown origin as machine texts
for this run, ``--remake-adapted`` (needs ``--locale`` or ``--language``; no
model) lets the rules replace that scope's model-adapted texts, and
``--adapt`` runs the model "adapt to variety" pass after the rules
(``hub.variants.adapt``). ``--adapt`` is the only path to a model here: it
needs a language whose config has an explicit ``base`` and ``adapt: true``,
a chosen model, an approved project and the owner's go-ahead
(``SAROPA_TRANSLATE_OWNER_GO`` for that run, checked by
``hub.engines.gate``; an agent session is always refused), all checked
before anything is written. ``--adapt --dry-run`` only counts the texts a
real adapt run would send.

A configured variant file that does not exist yet is created as an empty
catalog first (``hub.write.create``); ``--dry-run`` only says it would be.
A real run writes only into a project named by its registered name whose
changes the owner approved (``hub.write.approval``).

Undo (plan 6b and 9.8): every value goes through ``commit_value`` under one
run id, and a file the run creates is recorded as absent in that run's
backup first, so ``restore <project> --run ID --apply`` takes back the
values and removes the files the run made. ``--json`` on a real run names
that id (``backup_run``, ``docs/contracts/variants-run.v1.md``), so a
screen can offer Undo instead of asking before the click.

Exit codes: 0 done (or nothing to do), 1 some value or file was refused,
2 usage or config error, or a project that may not be written.
"""
from __future__ import annotations

import argparse
import io
import json

import contextlib
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from hub.engines import EngineNotAllowed
from hub.engines.gate import GoAhead, NoGoAhead
from hub.l10n import t
from hub.locale_tags import fold, language_of
from hub.project_config import ConfigError
from hub.settings import registry
from hub.variants import english, ondisk, varieties
from hub.variants.generate import (
    VariantPlan,
    apply_plan,
    apply_varieties,
    create_missing,
    plan_variants,
    plan_varieties,
)
from hub.write.backup import MANIFEST, BackupError, RunBackup, default_root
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
    # WS27 task 11 (Design 8): scope and per-run switches of the region varieties.
    parser.add_argument("--language", action="append", default=[], metavar="LANG", help=t("variants.opt.language"))
    parser.add_argument("--adopt-unknown", dest="adopt_unknown", action="store_true",
                        help=t("variants.opt.adopt_unknown"))
    parser.add_argument("--remake-adapted", dest="remake_adapted", action="store_true",
                        help=t("variants.opt.remake_adapted"))
    parser.add_argument("--adapt", action="store_true", help=t("variants.opt.adapt"))
    # The run the tool starts by itself: never a model, and a project it may not write is left alone without error.
    parser.add_argument("--auto", action="store_true", help=t("variants.opt.auto"))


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


def _locale_row(vplan, tag: str, config) -> dict:
    """One region tag's row of the ``varieties`` block (Design 8 fields)."""
    code = language_of(tag)
    counts = vplan.per_locale.get(tag, {})
    items = [i for i in vplan.items if i.locale == tag]
    settings = config.varieties.get(code)

    def acted(action: str) -> int:
        """Planned items of *action* for this tag."""
        return sum(1 for i in items if i.action == action)

    return {"locale": tag, "language": code, "base": vplan.bases.get(code),
            "adapt": bool(settings is not None and settings.adapt),
            "writes": acted("write"), "copies": acted("copy"), "removals": acted("remove"),
            "revalidations": acted("revalidate"), "outdate_base": acted("outdate_base"),
            "unchanged": counts.get("unchanged", 0), "same_as_base": counts.get("same_as_base", 0),
            # Split by cause (Design 8): each cause has its own fix, never one count under one button.
            "waiting_for_base": dict(sorted(counts.get("waiting", {}).items())),
            "outdated": counts.get("outdated", 0),
            # Task 12: the outdated total split by who made the text, since each kind has its own fix.
            "outdated_adapted": counts.get("outdated_adapted", 0), "outdated_human": counts.get("outdated_human", 0),
            "adapt_candidates": sum(1 for c in vplan.adapt_candidates if c.locale == tag),
            "engine_values": counts.get("engine_values", 0), "unknown_origin": counts.get("unknown_origin", 0),
            "adapted_kept": counts.get("adapted_kept", 0), "human_kept": counts.get("human_kept", 0),
            "stale": sum(1 for _p, _k, loc in vplan.stale if loc == tag)}


def _script_row(vplan, tag: str) -> dict:
    """One script variety's row (zh-TW, zh-HK): rule post-edits and texts needing Translate Again."""
    items = [i for i in vplan.items if i.locale == tag]
    return {"locale": tag, "post_edits": sum(1 for i in items if i.action == "post_edit"),
            "revalidations": sum(1 for i in items if i.action == "revalidate"),
            "rules_changed": sum(1 for _p, _k, loc in vplan.rules_changed if loc == tag)}


def _language_rows(vplan, config) -> dict:
    """Per language: base, switches and the written-in detection with its evidence (Design 6b)."""
    out = {}
    for code, base in vplan.bases.items():
        settings = config.varieties.get(code)
        found = vplan.written_in.get(code)
        out[code] = {"base": base, "adapt": bool(settings is not None and settings.adapt),
                     # The value unstamped bare texts count as written in; null means the user must say.
                     "written_in": {"value": varieties.written_in(config, code, found) if found else None,
                                    "configured": settings.written_in if settings is not None else None,
                                    "result": found.result if found else None,
                                    "source": found.source if found else None,
                                    "name": found.name if found else None,
                                    "evidence": dict(found.evidence) if found else {}}}
    return out


def _varieties_block(project: ProjectRef, vplan) -> dict:
    """The ``varieties`` block of ``variants-dry.v1`` (WS27 task 11; additive, empty when none is active)."""
    config = project.config
    return {"locales": [_locale_row(vplan, tag, config) for tag in vplan.locales],
            "script_locales": [_script_row(vplan, tag) for tag in vplan.script_locales],
            # The fallback is a resource setting (Design 7), so it is reported per resource and tag.
            "resources": [{"resource": name, "locale": tag, "fallback": fallback}
                          for name, tag, fallback in vplan.resources],
            "languages": _language_rows(vplan, config),
            "rules_changed": [{"resource": p, "key": k, "locale": loc} for p, k, loc in vplan.rules_changed],
            "would_create": [{"resource": p, "locale": loc} for p, loc in vplan.missing_files],
            "errors": [{"resource": p, "key": k, "locale": loc, "detail": d} for p, k, loc, d in vplan.errors]}


def _document(project: ProjectRef, plan, vplan=None) -> dict:
    """The ``variants-dry.v1`` document: what a real run would write (English, then the ``varieties`` block)."""
    return {"schema": "variants-dry.v1", "project": project.name, "locales": list(plan.locales),
            "writes": len(plan.writes), "unchanged": plan.unchanged, "same_as_us": plan.same_as_us,
            "kept_us": plan.kept_us,
            "changes": [{"resource": w.ref.path, "key": w.key, "locale": w.locale, "previous": w.previous,
                         "value": w.value} for w in plan.writes[:JSON_CHANGES_MAX]],
            # "writes" is the exact count; this says the list was cut.
            "changes_truncated": len(plan.writes) > JSON_CHANGES_MAX,
            "would_create": [{"resource": p, "locale": loc} for p, loc in plan.missing_files],
            "stale": [{"resource": p, "key": k, "locale": loc} for p, k, loc in plan.stale],
            "errors": [{"resource": p, "key": k, "locale": loc, "detail": d} for p, k, loc, d in plan.errors],
            # Additive (task 11): every reader of the English fields keeps working.
            "varieties": _varieties_block(project, vplan) if vplan is not None else _empty_varieties(),
            # Additive: regional English files found on disk that the settings do not list. Without this the card
            # read "Not set up" for a project whose files exist in a folder the settings never named.
            "found_on_disk": [{"locale": f.locale, "source": f.source, "folder": f.folder, "covered": f.covered}
                              for f in ondisk.found_regional(project.root, project.config)]}


def _empty_varieties() -> dict:
    """The ``varieties`` block with nothing in it."""
    return {"locales": [], "script_locales": [], "resources": [], "languages": {}, "rules_changed": [],
            "would_create": [], "errors": []}


def _known_tag(tag: str) -> bool:
    """True for a tag ``variants`` can make: a rule-made English tag or a region variety of another language."""
    known = varieties.known_variety(tag)
    # English varieties go through WS24's own rule list; other languages through varieties.json.
    return english.is_rule_locale(tag) or (known is not None and known[0].code != varieties.ENGLISH)


def _glossary(args, project: ProjectRef) -> list[dict]:
    """The shared glossary with the project's own over it (as a translation run merges them); [] when unreadable."""
    # Imported here: the runner is only needed for its glossary merge.
    from hub.translate import runner  # noqa: PLC0415

    from hub import settings as hub_settings  # noqa: PLC0415

    root = _common.hub_root(args)
    try:
        shared = (hub_settings.view(root).get("shared") or {}).get("glossary") or []
    except hub_settings.SettingsError:
        # A damaged settings file means no shared glossary, as a translation run reads it.
        shared = []
    own = runner.project_settings(root, project.name).get("glossary") or []
    return runner.merged_glossary(shared, own)


def _variety_lines(vplan, dry_run: bool) -> None:
    """The region-variety summary of a plan (WS27), with its kept, waiting and stale rows."""
    # Script varieties first: their line stands alone when no region tag is derived.
    if vplan.script_locales:
        _say(t("variants.varieties.script", locales=", ".join(vplan.script_locales),
               edits=vplan.count("post_edit"),
               rechecks=sum(1 for i in vplan.items if i.action == "revalidate" and i.provenance is not None)))
    # Each Translate Again candidate is named once, with the command that fixes it.
    if vplan.rules_changed:
        _say(t("variants.varieties.rules_changed", count=len(vplan.rules_changed),
               locales=", ".join(sorted({loc for _p, _k, loc in vplan.rules_changed}))))
        _rows([{"path": p, "string": k, "locale": loc} for p, k, loc in vplan.rules_changed],
              "variants.varieties.rules_changed_row")
    # Nothing derived: say nothing more, so an English-only project reads exactly as before.
    if not vplan.locales:
        _rows([{"path": p, "string": k, "locale": loc, "detail": d} for p, k, loc, d in vplan.errors],
              "variants.error")
        return
    _say(t("variants.varieties.summary", locales=", ".join(vplan.locales), writes=vplan.count("write"),
           copies=vplan.count("copy"), removals=vplan.count("remove"), revalidations=vplan.count("revalidate"),
           outdated=vplan.count("outdate_base"), unchanged=vplan.unchanged, same=vplan.same_as_base))
    waiting = sum(vplan.waiting.values())
    # Each count is shown only when there is one, so a clean run stays one line.
    if waiting:
        _say(t("variants.varieties.waiting", count=waiting,
               causes=", ".join(f"{cause} {n}" for cause, n in sorted(vplan.waiting.items()))))
    # Design 6a: engine translations the run replaces are named before the write, with how to keep them.
    if vplan.engine_values:
        _say(t("variants.varieties.engine_values", count=vplan.engine_values))
    if vplan.unknown_origin or vplan.adapted_kept or vplan.human_kept:
        _say(t("variants.varieties.kept", unknown=vplan.unknown_origin,
               adapted=vplan.adapted_kept, human=vplan.human_kept))
    _rows([{"path": p, "string": k, "locale": loc} for p, k, loc in vplan.stale], "variants.stale")
    _rows([{"path": p, "string": k, "locale": loc, "detail": d} for p, k, loc, d in vplan.errors], "variants.error")
    if dry_run:
        _rows([{"path": p, "locale": loc} for p, loc in vplan.missing_files], "variants.would_create")


def _write_progress(done: int, total: int) -> None:
    """One ``write`` progress line (contract C-A); silent unless a screen asked."""
    _common.progress(t("variants.progress.write"), done=done, total=total, step="write")


def _usage_problem(args) -> str | None:
    """The catalog text of a flag combination ``variants`` refuses, or None (Design 8 rules)."""
    # Unknown-origin texts may be hand-written: adoption is per tag, never project-wide.
    if args.adopt_unknown and not args.locale:
        return t("variants.adopt_unknown_needs_locale")
    # The rules replacing model edits is a narrow, chosen act: a scope is required.
    if args.remake_adapted and not (args.locale or args.language):
        return t("variants.remake_needs_scope")
    # One run either asks the model or lets the rules replace its texts, never both.
    if args.adapt and args.remake_adapted:
        return t("variants.adapt_and_remake")
    unknown_langs = [code for code in args.language
                     if varieties.language(code) is None or fold(code) == varieties.ENGLISH]
    if unknown_langs:
        return t("variants.unknown_language", codes=", ".join(unknown_langs),
                 known=", ".join(c for c in varieties.table() if c != varieties.ENGLISH))
    # A tag neither the English rules nor the variety table cover would silently do nothing.
    unknown = [tag for tag in args.locale if not _known_tag(tag)]
    if unknown:
        return t("variants.unknown_locale", tags=", ".join(unknown),
                 known=", ".join((*english.load_rules().locales, *varieties.all_variety_tags())))
    return None


def _plans(project: ProjectRef, args, glossary):
    """``(English plan, variety plan)`` of this run's scope; ``--language`` alone leaves English out."""
    # English is not a --language choice (its varieties follow WS24), so naming languages skips it,
    # unless --locale names an English rule tag too.
    english_asked = not args.language or any(english.is_rule_locale(tag) for tag in args.locale)
    plan = plan_variants(project, args.locale) if english_asked else VariantPlan()
    vplan = plan_varieties(project, args.locale, glossary=glossary, languages=args.language,
                           adopt_unknown=args.locale if args.adopt_unknown else (),
                           remake_adapted=args.remake_adapted)
    return plan, vplan


def _adapt_scope(project: ProjectRef, vplan) -> list[str]:
    """Languages of this run's scope that the adapt pass may touch (explicit base, enabled, adapt on)."""
    # Imported on use: the adapt module (and its prompt) is needed only with --adapt.
    from hub.variants import adapt  # noqa: PLC0415

    return [code for code in vplan.bases if adapt.adapt_on(project.config, code)]


def _go_ahead() -> GoAhead:
    """The owner's go-ahead for this terminal run (``hub.engines.gate``); raises ``NoGoAhead``."""
    return GoAhead.owner_run()


def _model_for(root: Path, locale: str) -> str | None:
    """The model a translation run would use for *locale* (engine setting, else the model table)."""
    from hub.engines import settings as engine_settings  # noqa: PLC0415

    return engine_settings.model_for(engine_settings.load(root), locale, Path(root) / "models")


def _adapt_backend(root: Path, go: GoAhead):
    """The translation runs' Ollama backend behind *go* (owner's PC only); tests put the fake here."""
    from hub import settings as hub_settings  # noqa: PLC0415
    from hub.engines import settings as engine_settings  # noqa: PLC0415
    from hub.engines.loaded_sizes import LoadedSizes  # noqa: PLC0415
    from hub.engines.ollama import OllamaBackend, OllamaClient  # noqa: PLC0415
    from hub.pc_profile.live import real_resources  # noqa: PLC0415

    settings = engine_settings.load(root)
    # The same client and backend as ``run`` (no new engine, Design 3); the client refuses without *go*.
    from hub.engines import route  # noqa: PLC0415 - @llama.cpp models go to the hub's own llama-server
    client = OllamaClient(go, port=settings.port, timeout=float(settings.timeout_seconds))
    resources = real_resources()
    hub_root = hub_settings.paths.hub_root(root)
    backend = OllamaBackend(client, resources=resources, think_off=settings.think_off,
                            offload_ok=tuple(settings.offload_models), stream=settings.stream,
                            stall_seconds=float(settings.stall_seconds), sizes=LoadedSizes(hub_root))
    return route.wrap(backend, settings, go, resources, hub_root)


def _adapt_preflight(args, project: ProjectRef, vplan, root: Path) -> tuple[str | None, list[str]]:
    """``(refusal text or None, adapt languages)`` for ``--adapt``, checked before anything is written."""
    from hub.engines import require_allowed  # noqa: PLC0415
    from hub.translate import runner  # noqa: PLC0415

    scope = _adapt_scope(project, vplan)
    # Nothing in scope turns adapt on: say which setting does, instead of silently running rules only.
    if not scope:
        return t("variants.adapt_off", codes=", ".join(vplan.bases) or "-"), []
    try:
        require_allowed(runner.ENGINE_NAME, project.name, project.config.extra,
                        runner.project_settings(root, project.name))
    except EngineNotAllowed as exc:
        return t("engine.run.error", error=str(exc)), []
    tags = sorted({tag for tag in vplan.locales if language_of(tag) in scope})
    no_model = [tag for tag in tags if not _model_for(root, tag)]
    # D7: no model chosen means no guess; the run refuses before the rules write anything.
    if no_model:
        return t("variants.adapt_no_model", locales=", ".join(no_model)), []
    return None, scope


def _run_adapt(project: ProjectRef, args, glossary, scope: list[str], go: GoAhead, root: Path,
               run_id: str) -> tuple[object | None, int]:
    """Plan again after the rules, then send each adapt candidate to its model; ``(report, exit code)``."""
    from hub.engines import settings as engine_settings  # noqa: PLC0415
    from hub.translate import loading  # noqa: PLC0415
    from hub.variants import adapt  # noqa: PLC0415

    # Planned after the rule layer wrote, so each candidate's "previous" is the text on disk now.
    _plan, vplan = _plans(project, args, glossary)
    candidates = [c for c in vplan.adapt_candidates if c.code in scope]
    total = len(candidates)
    _common.progress(t("variants.progress.adapt"), done=0, total=total, step="adapt")
    if not candidates:
        return adapt.AdaptReport(), EXIT_OK
    from hub.translate import holding_store  # noqa: PLC0415 - only the model pass stores answers

    # Opened before any model step: a damaged holding database stops the adapt pass.
    try:
        store = holding_store.HoldingStore.open(root, project.name)
    except holding_store.HoldingError as exc:
        from . import run as run_cli  # noqa: PLC0415 - the one wording of this error
        run_cli.report_holding_error(exc, project.name, getattr(args, "settings_dir", None))
        return adapt.AdaptReport(), EXIT_FAILED
    settings = engine_settings.load(root)
    by_model: dict[str, list] = {}
    for cand in candidates:
        by_model.setdefault(_model_for(root, cand.locale) or "", []).append(cand)
    backend = _adapt_backend(root, go)
    merged = adapt.AdaptReport()
    done = [0]
    code = EXIT_OK

    def item(cand, outcome: str, detail: str | None) -> None:
        """Count one answered (or not sent) text and report done of total."""
        done[0] += 1
        _common.progress(t("variants.progress.adapt"), done=done[0], total=total, item=cand.locale, step="adapt")

    for model, group in sorted(by_model.items()):
        try:
            loaded = loading.prepare(backend, model, settings)
        except loading.NoModelLoaded as exc:
            # A model that does not load leaves its texts as the rules made them; the run says so.
            _common.err(t("engine.run.load_refused", error=str(exc)))
            code = EXIT_FAILED
            continue
        try:
            report = adapt.run_adapt(project, group, backend, go=go, model=loaded.model, run_id=run_id,
                                     options={"num_ctx": loaded.num_ctx, "temperature": settings.temperature,
                                              "seed": settings.seed},
                                     keep_alive=settings.keep_alive, on_item=item,
                                     holding=store)
        finally:
            # The model is unloaded when its texts are done, as a translation run does.
            finish = getattr(backend, "finish", None)
            if finish is not None:
                finish()
        for name in ("written", "removed", "revalidated", "unchanged", "sent"):
            setattr(merged, name, getattr(merged, name) + getattr(report, name))
        merged.refused.extend(report.refused)
        # A transient stop ends the whole pass: the next model would meet the same server.
        if report.stopped:
            merged.stopped = report.stopped
            code = EXIT_FAILED
            break
    return merged, code


def make_by_rules(name: str, root: Path) -> dict:
    """Write what the rules owe project *name*, as ``variants <name> --auto`` does; returns its run document.

    Called after a translation run, so region files follow the texts just
    written without a click. Rules only (no ``--adapt``, so no model), with the
    run's own backup for Undo.
    """
    parser = argparse.ArgumentParser()
    configure(parser)
    args = parser.parse_args([name, "--auto", "--json"])
    args.settings_dir = str(root)
    held = io.StringIO()
    # The command answers with one JSON document on stdout; its text lines already go to stderr.
    with contextlib.redirect_stdout(held):
        code = run(args)
    try:
        return json.loads(held.getvalue())
    except ValueError:
        return {"ok": code == EXIT_OK, "written": 0, "backup_run": None}


def run(args) -> int:
    """Run ``variants``; returns the exit code."""
    problem = _usage_problem(args)
    if problem:
        _common.err(problem)
        return EXIT_USAGE
    _common.progress(t("variants.progress.plan"), step="plan")
    root = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.project, root)
        project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
        glossary = _glossary(args, project)
        plan, vplan = _plans(project, args, glossary)
    except (LookupError, registry.RegistryError, ConfigError, OSError, ValueError, RuntimeError) as exc:
        _common.err(t("write.config.error", error=str(exc)))
        return EXIT_USAGE
    # Before the "none configured" text: the document says that with empty lists.
    if args.json and args.dry_run:
        _common.print_json(_document(project, plan, vplan))
        return EXIT_OK
    # --auto: nothing to do in a project that may not be written, so say nothing and fail nothing; the screens
    # word why from the project check (rules_blocked) with their own fix.
    if args.auto and write_refusal(target, root) is not None:
        if args.json:
            _common.print_json(_run_document(project, {}, EXIT_OK))
        return EXIT_OK
    if not args.json:
        return _write(args, target, project, plan, vplan, glossary, root, {})
    # A real run with --json (plan 9.8): the text lines go to stderr (the log), and stdout holds only the
    # variants-run.v1 document, so a screen reads the backup run its Undo restores.
    outcome: dict = {}
    with contextlib.redirect_stdout(sys.stderr):
        code = _write(args, target, project, plan, vplan, glossary, root, outcome)
    _common.print_json(_run_document(project, outcome, code))
    return code


def _backup_run(project: ProjectRef, run_id: str | None) -> str | None:
    """*run_id* when its backup holds anything (a value or a created file), else None: nothing to undo."""
    if run_id is None:
        return None
    try:
        root = project.backup_root if project.backup_root is not None else default_root()
        # The manifest is written with the first file a run backs up, so its absence means nothing was written.
        return run_id if (RunBackup(Path(root), project.name, run_id).folder / MANIFEST).is_file() else None
    except BackupError:
        return None


def _run_document(project: ProjectRef, outcome: dict, code: int) -> dict:
    """The ``variants-run.v1`` document of a real run (docs/contracts/variants-run.v1.md)."""
    written = outcome.get("written", 0)
    created = outcome.get("created", [])
    return {"schema": "variants-run.v1", "project": project.name, "ok": code == EXIT_OK,
            "written": written, "created": created, "refused": outcome.get("refused", 0),
            # The languages handled, so the automatic commit can take their files too (commit after review).
            "locales": outcome.get("locales", []),
            # The run Undo restores (restore --run ID --apply); null when the run changed nothing.
            "backup_run": _backup_run(project, outcome.get("run_id")),
            "summary": t("variants.written", count=written)}


def _write(args, target, project: ProjectRef, plan, vplan, glossary, root: Path, outcome: dict) -> int:
    """The real run (or the text dry run) after planning; fills *outcome* for the JSON document."""
    # Nothing configured (no English variant and no active region variety): say how to turn one on.
    if not plan.locales and not vplan.locales and not vplan.script_locales:
        _say(t("variants.none_configured"))
        return EXIT_OK
    scope: list[str] = []
    go = None
    if args.adapt and args.dry_run:
        # A preview only counts: no model, no go-ahead, so nothing to refuse beyond the flags.
        scope = _adapt_scope(project, vplan)
    elif args.adapt:
        refusal, scope = _adapt_preflight(args, project, vplan, root)
        if refusal:
            _common.err(refusal)
            return EXIT_USAGE
    # Fix: variants created files and wrote values in any registered project, approved or not. A real
    # run now needs the owner's approval of the project (hub.write.approval); a dry run only reads.
    if not args.dry_run:
        refusal = _common.write_refusal(target, root)
        if refusal:
            _common.err(refusal)
            return EXIT_USAGE
        # The adapt pass's go-ahead is checked before the rules write anything, so a refused model
        # run changes nothing (Design 8: --adapt without the owner's go-ahead exits 2, as run does).
        if args.adapt:
            try:
                go = _go_ahead()
            except NoGoAhead as exc:
                _common.err(t("engine.run.no_go", error=str(exc)))
                return EXIT_USAGE
    if args.dry_run:
        _rows([{"path": p, "locale": loc} for p, loc in plan.missing_files], "variants.would_create")
    elif plan.missing_files or vplan.missing_files:
        # The run id is fixed before the first file is made, so each created file is recorded in this run's
        # backup and its Undo removes the file again (plan 9.8).
        run_id = outcome["run_id"] = new_run_id()
        # Every configured file that does not exist is created empty, English and regional alike.
        for current in (plan, vplan):
            try:
                created, refused_files = create_missing(project, current, run_id)
            except BackupError as exc:
                # No backup, no write (invariant 4): the file is not created without its Undo record.
                _common.err(t("write.set.backup_error", error=str(exc)))
                end_run(run_id)
                return EXIT_USAGE
            outcome.setdefault("created", []).extend(created)
            _rows([{"path": p} for p in created], "variants.created")
            _rows([{"path": p, "locale": loc, "reason": r} for p, loc, r in refused_files],
                  "variants.create_refused")
        # Plan again: the first plan had no values for files that did not exist.
        plan, vplan = _plans(project, args, glossary)
    # The English line only when English variants are configured (a varieties-only project has none).
    if plan.locales:
        _say(t("variants.summary", locales=", ".join(plan.locales), writes=len(plan.writes),
               unchanged=plan.unchanged, same=plan.same_as_us, kept=plan.kept_us))
    _rows([{"path": p, "string": k, "locale": loc} for p, k, loc in plan.stale], "variants.stale")
    _rows([{"path": p, "string": k, "locale": loc, "detail": d} for p, k, loc, d in plan.errors], "variants.error")
    _variety_lines(vplan, args.dry_run)
    # After the create step, a file still missing is one the hub could not create.
    failed = bool(plan.missing_files or vplan.missing_files) and not args.dry_run
    if args.dry_run:
        _say(t("variants.dry_run", writes=len(plan.writes) + len(vplan.items)))
        # --adapt --dry-run: the count a real adapt run would send, no model contacted.
        if args.adapt:
            _say(t("variants.adapt_would", count=sum(1 for c in vplan.adapt_candidates if c.code in scope)))
        return EXIT_FAILED if failed else EXIT_OK
    # The run that created files keeps its id, so values and created files are undone together.
    run_id = outcome.get("run_id") or new_run_id()
    outcome["run_id"] = run_id
    total = len(plan.writes) + len(vplan.items)
    done = []
    _write_progress(0, total)

    def wrote(item) -> None:
        """Count one handled value (written or refused) and report it."""
        done.append(item)
        _write_progress(len(done), total)

    areport, acode = None, EXIT_OK
    try:
        result = apply_plan(project, plan, run_id, on_item=wrote)
        vresult = apply_varieties(project, vplan, run_id, on_item=wrote)
        # The model pass only with --adapt, after the rules and with the go-ahead checked above.
        if args.adapt and go is not None:
            areport, acode = _run_adapt(project, args, glossary, scope, go, root, run_id)
    except BackupError as exc:
        # No backup, no write (invariant 4): typically LOCALAPPDATA unset off Windows.
        _common.err(t("write.set.backup_error", error=str(exc)))
        end_run(run_id)
        return EXIT_USAGE
    except NoGoAhead as exc:
        # The go-ahead was withdrawn mid-run: what is written stays (re-verified below), nothing more is sent.
        _common.err(t("engine.run.no_go", error=str(exc)))
        end_run(run_id)
        return EXIT_USAGE
    report = end_run(run_id)
    _rows([{"path": p, "string": k, "locale": loc, "reason": r} for p, k, loc, r in
           (*result.refused, *vresult.refused, *(areport.refused if areport else ()))], "variants.refused")
    for line in report.restored:
        _say(t("write.set.verify_failed", line=line))
    _say(t("variants.written", count=result.written + vresult.written))
    # The variety counts only when a variety was planned, so English-only output is unchanged.
    if vplan.locales or vplan.script_locales:
        _say(t("variants.varieties.done", removed=vresult.removed, revalidated=vresult.revalidated,
               outdated=vresult.outdated))
    if areport is not None:
        _say(t("variants.adapt_done", sent=areport.sent, written=areport.written, removed=areport.removed,
               revalidated=areport.revalidated, refused=len(areport.refused)))
        if areport.stopped:
            _say(t("variants.adapt_stopped", reason=areport.stopped))
    refused = result.refused or vresult.refused or (areport.refused if areport else [])
    outcome.update(written=result.written + vresult.written + (areport.written if areport else 0),
                   locales=sorted({item.locale for item in done}),
                   refused=len(result.refused) + len(vresult.refused) + len(areport.refused if areport else []))
    return EXIT_FAILED if (failed or refused or not report.ok or acode != EXIT_OK) else EXIT_OK

"""``redo``: find translations made by older engines, redo them in place, review old against new.

Command (``scripts/translate.py redo ...``)::

    redo find    <project> [filters] [--old-cache DIR ...] [--format md|csv|json]
    redo check   <project> [--old-cache DIR ...] [--format md|json]
    redo preview <project> --engine E [...] [filters] [--model TAG] [--limit N] [--old-cache DIR ...]
    redo run     <project> --engine E [...] [filters] [--model TAG] [--limit N] [--backup-root DIR]
                 [--pause-file PATH] [--started-at TIME]
    redo review  <project> [--run ID | --all] [--decision D] [--format md|csv|json]
    redo keep    <project> [--number N ...] [--run ID] [--reason TEXT]
    redo restore <project> [--number N ...] [--run ID] [--preview] [--reason TEXT] [--backup-root DIR]
    redo attention <project> [--old-cache DIR ...] [--format md|json]
    redo dismiss <project> --select FILE [--reason TEXT]

Filters: ``--engine`` (qwen, nllb, google, english, hub, unknown, ...),
``--source`` (hub, old_cache, none), ``--old-model GLOB`` (the hub's
recorded model), ``--locale``, ``--key`` (glob), ``--resource``.

* ``find`` (read only) lists each shipped value with the engine behind it
  (``hub.redo.find``). Old caches are found in the project
  (``i18n/.cache``) unless ``--old-cache`` names them; they are read, never
  written. An old Qwen entry cannot tell qwen2.5 from qwen3, and the list
  says so.
* ``check`` (read only) reports whether the project's old generator would
  put its cached values back over the hub's (``hub.redo.generator``).
* ``preview`` (no model, nothing written) shows what ``run`` would redo: the
  count, the model per language, each string with its old engine and value,
  and a warning on each string the old generator would put back.
* ``run`` re-translates the selected strings through the hub's normal run
  (``hub.translate.runner``): each new value goes through ``commit_value``
  and replaces the old one only when it passes validation, so the old value
  stays until then; nothing is cleared first. It needs a registered project
  whose migration the owner approved (``projects approve``) and the owner's
  go-ahead for this run (``SAROPA_TRANSLATE_OWNER_GO``). Every changed string
  is written to the redo journal in the hub folder. ``--pause-file`` pauses
  it as it pauses ``translate.py run`` (exit 1, ``run_paused``); running the
  same command again resumes it, and ``--started-at`` (the moment the redo
  was first started) leaves out the texts its earlier parts already redid.
* ``review`` (read only) shows old and new side by side from the journal.
* ``keep`` records that the new values stay (journal only).
* ``restore`` writes the old values back through ``commit_value`` (as
  imported values, never as the owner's own), after ``--preview``.
* ``attention`` (read only) is the Review page's list: every translation with
  a problem, changed English, an old engine, or a redo not decided yet, each
  with its reasons.
* ``dismiss`` keeps the strings named in ``--select`` as they are (hub
  journal only): they leave the list until their value changes.

Exit codes: 0 done; 1 the command ran and found or reported a problem (a
refused restore, a run that stopped early); 2 usage, an unknown project, a
missing approval or go-ahead.
"""
from __future__ import annotations

import csv
import io
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from hub.audit import levels as audit_levels
from hub.audit.run import AuditError
from hub.engines import EngineNotAllowed, blobs, require_allowed
from hub.engines import settings as engine_settings
from hub.engines.gate import GoAhead, NoGoAhead
from hub.l10n import t
from hub.memory._common import StringId, value_hash
from hub.memory.provenance import Provenance, carry_of_text, latest_by_key
from hub.project_config import ConfigError
from hub.project_config._io import JsonFileError
from hub.redo import find as redo_find
from hub.redo import generator, journal, oldcache
from hub.settings import registry
from hub.translate import holding_store, nearby, runner
from hub.validate import VALIDATOR_VERSION
from hub.write.backup import BackupError
from hub.write.commit import ProjectRef, RefusedWrite, commit_value, end_run

from . import _common
from . import run as run_cli

NAME = "redo"
HELP = "redo.help"
FORMATS = ("md", "csv", "json")
# The levels a redo may replace: values the machine may overwrite. Approved
# levels are left out by plan_run (and refused again by commit_value).
REDO_LEVELS: tuple[str, ...] = ("translated", "outdated", "failed")
# The prefix of the one machine-readable line the VS Code page reads after a
# preview (count, models, project) to name them in its confirmation.
PAGE_FACTS = "page-facts: "


def configure(parser) -> None:
    """The seven actions and their options."""
    actions = parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    for name in ("find", "check", "attention", "preview", "run", "review", "keep", "restore", "dismiss"):
        sub = actions.add_parser(name, help=t(f"redo.{name}.help"))
        sub.add_argument("project", help=t("redo.opt.project"))
        # The old cache folders: read only, found in the project unless given.
        if name in ("find", "check", "attention", "preview", "run"):
            sub.add_argument("--old-cache", dest="old_cache", action="append", default=[], metavar="DIR",
                             type=Path, help=t("redo.opt.old_cache"))
        if name in ("find", "preview", "run"):
            _filters(sub, required_engine=name != "find")
        # The Review page names its chosen strings in a file (a long list would not fit a command line).
        if name in ("find", "preview", "run", "dismiss"):
            sub.add_argument("--select", metavar="FILE", default=None, required=name == "dismiss",
                             help=t("redo.opt.select"))
        if name == "attention":
            sub.add_argument("--format", choices=("md", "json"), default="md", help=t("redo.opt.format"))
        if name in ("find", "check", "review"):
            choices = FORMATS if name != "check" else ("md", "json")
            sub.add_argument("--format", choices=choices, default="md", help=t("redo.opt.format"))
        if name in ("preview", "run"):
            sub.add_argument("--model", default=None, metavar="TAG", help=t("redo.opt.model"))
            sub.add_argument("--limit", type=int, default=None, metavar="N", help=t("redo.opt.limit"))
        if name == "preview":
            sub.add_argument("--page-facts", dest="page_facts", action="store_true", help=t("redo.opt.page_facts"))
        if name in ("run", "restore"):
            sub.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                             help=t("redo.opt.backup_root"))
        if name == "run":
            # W5 (UX redesign): a redo is a translation run on screen, so it pauses as `run` does: the same
            # pause file and words (run.PAUSE_AFTER_LANGUAGE), the same run_paused end.
            sub.add_argument("--pause-file", dest="pause_file", metavar="PATH", type=Path, default=None,
                             help=t("redo.opt.pause_file"))
            # Resume runs the same command again. Unlike `run`, whose finished texts are no longer missing, a
            # redone text still matches the redo's filters (it is now the hub's own value), so the command
            # carries the moment it was first started and leaves out what the hub's engine wrote since.
            sub.add_argument("--started-at", dest="started_at", metavar="TIME", default=None,
                             help=t("redo.opt.started_at"))
        if name in ("review", "keep", "restore"):
            sub.add_argument("--run", dest="run_id", default=None, metavar="ID", help=t("redo.opt.run"))
        if name == "review":
            sub.add_argument("--all", dest="all_runs", action="store_true", help=t("redo.opt.all"))
            sub.add_argument("--decision", choices=(journal.PENDING, *journal.DECISIONS), default=None,
                             help=t("redo.opt.decision"))
        if name == "dismiss":
            sub.add_argument("--reason", default=None, help=t("redo.opt.reason"))
        if name in ("keep", "restore"):
            sub.add_argument("--number", action="append", type=int, default=[], metavar="N",
                             help=t("redo.opt.number"))
            sub.add_argument("--reason", default=None, help=t("redo.opt.reason"))
        if name == "restore":
            sub.add_argument("--preview", action="store_true", help=t("redo.opt.preview"))


def _filters(sub, *, required_engine: bool) -> None:
    """The selection options shared by find, preview and run."""
    # preview and run must name the engines to redo, so nothing is redone by accident.
    sub.add_argument("--engine", action="append", default=[], required=required_engine,
                     choices=redo_find.ENGINES if not required_engine else redo_find.REDOABLE,
                     help=t("redo.opt.engine"))
    sub.add_argument("--source", action="append", default=[], choices=redo_find.SOURCES, help=t("redo.opt.source"))
    sub.add_argument("--old-model", dest="old_model", action="append", default=[], metavar="GLOB",
                     help=t("redo.opt.old_model"))
    sub.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("redo.opt.locale"))
    sub.add_argument("--key", action="append", default=[], metavar="PATTERN", help=t("redo.opt.key"))
    sub.add_argument("--resource", action="append", default=[], metavar="NAME", help=t("redo.opt.resource"))


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


# ---- loading ---------------------------------------------------------------------------


class _Stop(Exception):
    """A refusal with its message and exit code (raised while loading, printed by ``run``)."""

    def __init__(self, message: str, code: int) -> None:
        """Keep the message and the exit code."""
        super().__init__(message)
        self.code = code


def _project(args, root: Path) -> tuple[_common.Target, ProjectRef]:
    """The target and its config; _Stop when unknown or the config is broken."""
    try:
        target = _common.resolve_project(args.project, root)
    except (LookupError, registry.RegistryError) as exc:
        raise _Stop(str(exc), _common.USAGE) from exc
    try:
        project = ProjectRef.load(target.root, target.name, getattr(args, "backup_root", None), fallback=target.hub_config)
    except ConfigError as exc:
        raise _Stop(t("audit.error.config", project=args.project, detail="; ".join(exc.problems)),
                    _common.FAILED) from exc
    return target, project


def _caches(args, project: ProjectRef) -> list[oldcache.OldCache]:
    """The old caches: the folders given, else the ones found in the project (read only)."""
    folders = list(args.old_cache) or oldcache.discover(project.root)
    try:
        return oldcache.load_all(folders)
    except oldcache.OldCacheError as exc:
        raise _Stop(t("redo.error.old_cache", detail=str(exc)), _common.FAILED) from exc


def _found(args, project: ProjectRef, caches, *, progress: bool = False) -> list[redo_find.Found]:
    """Every shipped value with its engine, filtered by the command's options.

    *progress*: one progress line per language file read. Only the read-only ``attention`` list asks for
    it: a redo run's own progress lines count translated texts per language, which these would confuse.
    """
    try:
        # This run's hub folder, so a text accepted there is not offered as failed.
        rows = audit_levels.collect(project.root, project.config, hub=_common.hub_root(args),
                                    on_file=_common.language_progress(project.config) if progress else None)
    except AuditError as exc:
        raise _Stop(str(exc), _common.FAILED) from exc
    try:
        sel = redo_find.Selection(engines=frozenset(getattr(args, "engine", [])),
                                  sources=frozenset(getattr(args, "source", [])),
                                  models=tuple(getattr(args, "old_model", [])),
                                  locales=frozenset(getattr(args, "locale", [])),
                                  keys=tuple(getattr(args, "key", [])),
                                  resources=frozenset(getattr(args, "resource", [])),
                                  selection=_selection(getattr(args, "select", None)))
    except ValueError as exc:
        raise _Stop(str(exc), _common.USAGE) from exc
    return redo_find.select(redo_find.classify(rows, project.root, caches), sel)


def _selection(path: str | None) -> frozenset[tuple[str, str, str]] | None:
    """Strings named in a --select file (a JSON list of {resource, key, locale}, as levels --select takes)."""
    if not path:
        return None
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _Stop(t("redo.error.select", detail=str(exc)), _common.USAGE) from exc
    # Anything but a list of objects with the three fields is refused, never guessed.
    if not isinstance(data, list) or not all(isinstance(x, dict) and {"resource", "key", "locale"} <= set(x)
                                             for x in data):
        raise _Stop(t("redo.error.select", detail="expected a list of {resource, key, locale}"), _common.USAGE)
    return frozenset((str(x["resource"]), str(x["key"]), str(x["locale"])) for x in data)


def _moment(text: str) -> datetime:
    """An ISO time as an aware UTC datetime; _Stop (usage) when it is not one.

    Both spellings meet here: the extension's ``toISOString`` (milliseconds, ``Z``) and the
    hub's ``utc_now`` (microseconds, ``Z``). Compared as text they order wrongly within one
    millisecond, so both are parsed. A time without a zone is read as UTC (the hub writes UTC).
    """
    try:
        moment = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise _Stop(t("redo.error.started_at", value=text), _common.USAGE) from exc
    # A naive time names no zone; UTC is the one every record of the hub uses.
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _not_redone_since(found: list[redo_find.Found], started_at: str | None) -> list[redo_find.Found]:
    """*found* without the values the hub's own engine wrote at or after *started_at* (all of them when None).

    W5: a paused redo resumes by running the same command again. The texts its earlier parts
    redid are now the hub's own values and still pass ``--engine hub`` and ``--select``, so
    without this they were translated a second time on every Resume.
    """
    # A first start names no time, or names its own start, before which this redo wrote nothing.
    if not started_at:
        return found
    since = _moment(started_at)
    kept: list[redo_find.Found] = []
    for f in found:
        # Only a value the hub's engine wrote (the kind a redo writes) with a readable time can be one of ours;
        # an unreadable time is kept, so a damaged record never hides a text from the redo.
        if f.engine == "hub" and f.written:
            try:
                if _moment(f.written) >= since:
                    continue
            except _Stop:
                pass
        kept.append(f)
    return kept


def _write_refusal(target: _common.Target, root: Path) -> str | None:
    """Why this command may not write into the project, or None (D30, protected folders)."""
    from hub.write import approval  # noqa: PLC0415 - the shared write gate, loaded on use

    # The one gate every writing command shares (hub.write.approval); redo keeps its own wording,
    # which names the command that approves or registers the project.
    reason = approval.write_refusal(target, root)
    keys = {approval.NOT_REGISTERED: "redo.error.not_registered", approval.PROTECTED_FOLDER: "redo.error.protected",
            approval.NOT_APPROVED: "redo.error.not_approved"}
    return None if reason is None else t(keys[reason], project=target.name)


# ---- find and check --------------------------------------------------------------------


def _note_words(notes) -> str:
    """The plain words of a row's notes."""
    return "; ".join(t(f"redo.note.{n}") for n in notes)


def _find(args, root: Path) -> int:
    """``find``: list the shipped values with their engines."""
    _target, project = _project(args, root)
    caches = _caches(args, project)
    found = _found(args, project, caches)
    summary = redo_find.summary(found)
    if args.format == "json":
        _common.print_json({"schema": "redo-find.v1", "project": project.name, "summary": summary,
                            "old_caches": [str(c.folder) for c in caches],
                            "qwen_version_note": t("redo.note.qwen_version_unknown"),
                            "rows": [f.as_dict() for f in found]})
        return _common.OK
    if args.format == "csv":
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["resource", "key", "locale", "level", "source", "engine", "model", "notes", "english",
                         "value"])
        for f in found:
            writer.writerow([f.row.resource, f.row.key, f.row.locale, f.row.level, f.source, f.engine, f.model,
                             ";".join(f.notes), f.row.english, f.row.value])
        sys.stdout.write(out.getvalue())
        return _common.OK
    _say(t("redo.find.title", project=project.name, total=summary["total"]))
    _say(t("redo.find.caches", count=len(caches)) if caches else t("redo.find.no_caches"))
    for engine, count in summary["by_engine"].items():
        # Zero rows are left out of the text view; JSON lists every engine.
        if count:
            _say(t("redo.find.engine_row", engine=t(f"redo.engine.{engine}"), count=count))
    # The owner asked for this to be said plainly whenever old Qwen values are listed.
    if summary["by_engine"].get("qwen") and any(f.source == redo_find.SOURCE_OLD_CACHE for f in found):
        _say(t("redo.note.qwen_version_unknown"))
    for f in found:
        _say(t("redo.find.row", resource=f.row.resource, string=f.row.key, locale=f.row.locale,
               engine=t(f"redo.engine.{f.engine}"), model=f.model or "-", source=t(f"redo.source.{f.source}"),
               value=f.row.value))
        if f.notes:
            _say("    " + _note_words(f.notes))
    return _common.OK


def _check(args, root: Path) -> int:
    """``check``: would the project's old generator overwrite the hub's values?"""
    _target, project = _project(args, root)
    report = generator.scan(project.root)
    caches = [Path(p) for p in args.old_cache] or report.caches
    if args.format == "json":
        _common.print_json({"schema": "redo-check.v1", "project": project.name,
                            "would_overwrite": report.would_overwrite, "generator_files": report.files,
                            "old_caches": [str(c) for c in caches], "method": "code_text_scan"})
        return _common.OK
    _say(t("redo.check.title", project=project.name))
    if report.would_overwrite:
        _say(t("redo.check.found", count=len(report.files)))
        for path in report.files:
            _say("  " + path)
    else:
        _say(t("redo.check.none"))
    _say(t("redo.find.caches", count=len(caches)) if caches else t("redo.find.no_caches"))
    for folder in caches:
        _say("  " + str(folder))
    _say(t("redo.check.method"))
    return _common.OK


# ---- preview and run -------------------------------------------------------------------


def _plan(args, root: Path, project: ProjectRef, found: list[redo_find.Found]) -> tuple[
        engine_settings.EngineSettings, runner.RunPlan]:
    """The run plan for the selected strings (no model, no socket), as ``translate.py run`` builds it."""
    settings = engine_settings.load(root)
    # --model is for this redo only; the saved engine settings are not changed.
    if args.model:
        settings = engine_settings.resolve({**settings.data, "model": args.model})
    own = runner.project_settings(root, project.name)
    try:
        require_allowed(runner.ENGINE_NAME, project.name, project.config.extra, own)
    except EngineNotAllowed as exc:
        raise _Stop(str(exc), _common.USAGE) from exc
    models_dir = Path(root) / "models"
    try:
        plan = runner.plan_run(
            project, locales=sorted({f.row.locale for f in found}), settings=settings,
            model_for=lambda loc: engine_settings.model_for(settings, loc, models_dir),
            levels=REDO_LEVELS, rows=[f.row for f in found],
            glossary=runner.merged_glossary(run_cli._shared(root).get("glossary") or [], own.get("glossary") or []),
            skip_locales=run_cli._rule_locales(project), limit=args.limit,
            # The project's nearby texts choice, as a run reads it (extension project settings, default on).
            nearby=nearby.enabled(own))
    except runner.RunRefused as exc:
        raise _Stop(t("engine.run.error", error=str(exc)), _common.USAGE) from exc
    return settings, plan


def _by_id(found: list[redo_find.Found]) -> dict[tuple[str, str, str], redo_find.Found]:
    """Found rows by (resource, key, locale)."""
    return {(f.row.resource, f.row.key, f.row.locale): f for f in found}


def _preview(args, root: Path) -> int:
    """``preview``: what ``run`` would redo; no model, nothing written."""
    target, project = _project(args, root)
    caches = _caches(args, project)
    found = _found(args, project, caches)
    _settings, plan = _plan(args, root, project, found)
    report = generator.scan(project.root)
    index = _by_id(found)
    models = sorted(set(plan.models[i.locale] for i in plan.items))
    _say(t("redo.preview.title", project=project.name, count=len(plan.items)))
    for locale, row in plan.estimate()["locales"].items():
        _say(t("redo.preview.locale", locale=locale, count=row["strings"], model=row["model"]))
    for reason, count in sorted(plan.skipped.items()):
        _say(t("engine.run.skipped", reason=reason, count=count))
    at_risk = 0
    for item in plan.items:
        f = index[(item.ref.path, item.key, item.locale)]
        _say(t("redo.preview.row", resource=item.ref.path, string=item.key, locale=item.locale,
               engine=t(f"redo.engine.{f.engine}"), model=item.request.model, value=f.row.value))
        # The new value is not known before the run; any cached value would come back.
        if report.would_overwrite and oldcache.any_hit(caches, item.locale, f.row.english) is not None:
            at_risk += 1
            _say("    " + t("redo.preview.would_put_back"))
    if report.would_overwrite:
        _say(t("redo.preview.generator_warning", count=len(report.files), at_risk=at_risk))
    if any(f.engine == "qwen" and f.source == redo_find.SOURCE_OLD_CACHE for f in found):
        _say(t("redo.note.qwen_version_unknown"))
    refusal = _write_refusal(target, root)
    if refusal:
        _say(t("redo.preview.cannot_write", reason=refusal))
    _say(t("redo.preview.done"))
    if args.page_facts:
        facts = {"project": project.name, "count": len(plan.items), "models": models,
                 "approved": refusal is None, "at_risk": at_risk}
        _say(PAGE_FACTS + json.dumps(facts, ensure_ascii=False))  # l10n-ignore: machine line the VS Code page reads
    return _common.OK


def _go_ahead() -> GoAhead:
    """The owner's go-ahead for this run (``hub.engines.gate``); NoGoAhead when it is not given."""
    return GoAhead.owner_run()


def _backend(go: GoAhead, settings: engine_settings.EngineSettings, root: Path | None = None):
    """The Ollama backend of a real run, built as ``translate.py run`` builds it (tests replace this)."""
    from hub.engines.loaded_sizes import LoadedSizes  # noqa: PLC0415 - real runs only
    from hub.engines.ollama import OllamaBackend, OllamaClient  # noqa: PLC0415 - real runs only
    from hub.settings import paths  # noqa: PLC0415 - the hub folder rule
    from hub.pc_profile.live import real_resources  # noqa: PLC0415 - WS18 live readers; builds the required context
    from hub.engines import route  # noqa: PLC0415 - @llama.cpp models go to the hub's own llama-server
    client = OllamaClient(go, port=settings.port, timeout=float(settings.timeout_seconds))
    resources = real_resources()
    backend = OllamaBackend(client, resources=resources, think_off=settings.think_off,
                            offload_ok=tuple(settings.offload_models), stream=settings.stream,
                            stall_seconds=float(settings.stall_seconds), sizes=LoadedSizes(paths.hub_root(root)))
    return route.wrap(backend, settings, go, resources, paths.hub_root(root))


def new_run_id() -> str:
    """A redo run id: time plus a short random part (a safe folder name for the backups)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"redo-{stamp}-{uuid.uuid4().hex[:8]}"


def _pending_items(plan, index: dict) -> list[dict]:
    """The pending record of a redo's plan (journal.write_pending): each string's identity and old value."""
    out = []
    for item in plan.items:
        old = index[(item.ref.path, item.key, item.locale)]
        out.append({"resource": item.ref.path, "key": item.key, "locale": item.locale, "english": old.row.english,
                    "old_value": old.row.value, "old_engine": old.engine, "old_source": old.source,
                    "model": plan.models[item.locale]})
    return out


def _journal_changes(root: Path, project: ProjectRef, run_id: str, items: list[dict], *,
                     run_wrote_only: bool = False) -> int:
    """Journal every planned string whose value changed, under *run_id*; returns how many.

    Read from the files again: only values that really changed (and survived
    the run-end check) go into the journal. A string already journaled for the
    run is skipped, so settling the same pending run twice adds nothing twice.

    *run_wrote_only* (settling a cut-off run later, ``_settle_pending``): a
    string is journaled only when its newest provenance record was written by
    *run_id* and still matches the file's value. Fix (finish review): settling
    compared the files with the plan's old values only, and settling can come
    days after the run was stopped, so a value changed since by hand, by a
    normal ``run`` or by a restore was journaled as the redo's, and Undo This
    Run or ``redo restore`` then overwrote that later change.
    """
    # The same hub folder as the rest of the redo (accepted findings are read from it).
    now = {(r.resource, r.key, r.locale): r.value
           for r in audit_levels.collect(project.root, project.config, hub=root)}
    done = journal.journaled(root, project.name, run_id)
    # Newest provenance record per string, read once per language and only when settling (see above).
    newest: dict[str, dict[tuple[str, str], dict]] = {}
    changed = 0
    for item in items:
        ident = (item["resource"], item["key"], item["locale"])
        # Unchanged (never sent, refused, parked or restored by the run-end check), or already recorded.
        if now.get(ident) == item["old_value"] or ident in done:
            continue
        if run_wrote_only:
            locale = item["locale"]
            if locale not in newest:
                newest[locale] = latest_by_key(project.root, locale)
            rec = newest[locale].get((item["resource"], item["key"]))
            # Another writer came last, or the file no longer holds what the redo wrote (edited by hand): the
            # current value is not the redo's, so Undo must not take it back.
            if not rec or rec.get("run_id") != run_id or rec.get("value_hash") != value_hash(now.get(ident)):
                continue
        journal.add_redo(root, project.name, run_id=run_id, resource=item["resource"], key=item["key"],
                         locale=item["locale"], english=item["english"], old_value=item["old_value"],
                         old_engine=item["old_engine"], old_source=item["old_source"], new_value=now.get(ident),
                         model=item["model"])
        changed += 1
    return changed


def _settle_pending(root: Path, project: ProjectRef) -> None:
    """Journal what redo runs cut off before their end wrote (UX redesign W7; see journal's pending runs).

    A pending file whose process still runs belongs to a redo under way: it
    journals its own changes when it ends, so it is left alone. Every other one
    is settled now and removed, so the part that run finished is listed and can
    be undone (Review's earlier redos, the run panel's Undo This Run).
    """
    for path, doc in journal.pending_runs(root, project.name):
        # The owning process still runs (same id AND start time): its own end journals the run.
        if blobs.pid_alive(int(doc.get("pid") or 0), int(doc.get("stamp") or 0)):
            continue
        items = [i for i in doc["items"] if isinstance(i, dict) and {"resource", "key", "locale", "old_value"} <= set(i)]
        try:
            # Only what the cut-off run itself wrote: later changes to its planned strings are not the redo's.
            _journal_changes(root, project, str(doc.get("run_id") or path.stem), [
                {"english": "", "old_engine": "unknown", "old_source": "none", "model": "", **i} for i in items],
                run_wrote_only=True)
        except AuditError as exc:
            # The project's files cannot be read now: the file stays and is settled by a later command.
            _common.err(str(exc))
            continue
        journal.drop_pending(path)


def _run(args, root: Path) -> int:
    """``run``: re-translate the selected strings in place and journal every change."""
    target, project = _project(args, root)
    refusal = _write_refusal(target, root)
    if refusal:
        _common.err(refusal)
        return _common.USAGE
    # W7: an earlier redo cut off before its end (Stop, the editor closing) is journaled first, so its strings
    # are listed as redone before this run picks what to redo.
    _settle_pending(root, project)
    # Same "plan" step as run; run_models below reports the "translate" step.
    run_cli.plan_progress()
    caches = _caches(args, project)
    # A resumed redo leaves out what its earlier parts already redid (--started-at, W5).
    found = _not_redone_since(_found(args, project, caches), args.started_at)
    settings, plan = _plan(args, root, project, found)
    if not plan.items:
        _say(t("engine.run.nothing"))
        return _common.OK
    try:
        go = _go_ahead()
    except NoGoAhead as exc:
        _common.err(t("engine.run.no_go", error=str(exc)))
        return _common.USAGE
    index = _by_id(found)
    # Opened before any model step: a damaged holding database refuses the redo.
    try:
        plan.holding = holding_store.HoldingStore.open(root, project.name)
    except holding_store.HoldingError as exc:
        run_cli.report_holding_error(exc, project.name, getattr(args, "settings_dir", None))
        return _common.USAGE
    run_id = new_run_id()
    items = _pending_items(plan, index)
    # W7: the plan is recorded before anything is written, so a run ended from outside (Stop, the editor closing)
    # still has its finished part journaled by the next redo command (_settle_pending), and that part can be undone.
    pending = journal.write_pending(root, project.name, run_id, items, pid=os.getpid(),
                                    stamp=blobs._process_stamp(os.getpid()) or 0)  # noqa: SLF001 - the one process-start reader
    try:
        # W5: Pause and Pause After This Language reach the redo as they reach `run` (the same file check). A
        # paused redo ends with run_paused (exit 1) after writing the answers it has, and the journal below
        # still records them, so the earlier redos list the paused part too.
        code = run_cli.run_models(plan, settings, _backend(go, settings, root), run_id,
                                  run_cli.pause_requested(args.pause_file),
                                  pause_at_language=run_cli.pause_requested(args.pause_file, run_cli.PAUSE_LANGUAGE))
    except BackupError as exc:
        _common.err(t("engine.run.backup_error", error=str(exc)))
        code = _common.USAGE
    # Fix (W7): a backup failure returned before the journal, so values written before it were never listed. The
    # journal now follows every end of the run; then the pending record has done its job.
    changed = _journal_changes(root, project, run_id, items)
    journal.drop_pending(pending)
    _say(t("redo.run.journal", count=changed, run=run_id))
    return code


# ---- review, keep, restore -------------------------------------------------------------


def _entries(args, root: Path, project: ProjectRef) -> list[journal.Entry]:
    """Journal entries picked by --number and --run (default: the newest run).

    W7: a redo cut off before its end is journaled first (_settle_pending), so
    review, keep and restore (the run panel's Undo This Run) reach its strings.
    """
    _settle_pending(root, project)
    try:
        all_entries = journal.entries(root, project.name)
    except JsonFileError as exc:
        raise _Stop(t("redo.error.journal", detail=str(exc)), _common.FAILED) from exc
    run_id = args.run_id
    # No run named and no numbers: the newest run is what the owner just did.
    if run_id is None and not getattr(args, "number", None) and not getattr(args, "all_runs", False):
        run_id = journal.newest_run(all_entries)
    return journal.pick(all_entries, numbers=getattr(args, "number", []) or [], run_id=run_id,
                        decision=getattr(args, "decision", None))


def _review(args, root: Path) -> int:
    """``review``: old and new value of each redone string, side by side."""
    _target, project = _project(args, root)
    picked = _entries(args, root, project)
    if args.format == "json":
        _common.print_json({"schema": "redo-review.v1", "project": project.name,
                            "entries": [{"number": e.number, "decision": e.decision, **e.record} for e in picked]})
        return _common.OK
    if args.format == "csv":
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["number", "decision", "run_id", "resource", "key", "locale", "english", "old_engine",
                         "old_value", "model", "new_value"])
        for e in picked:
            r = e.record
            writer.writerow([e.number, e.decision, r["run_id"], r["resource"], r["key"], r["locale"], r["english"],
                             r["old_engine"], r["old_value"], r["model"], r["new_value"]])
        sys.stdout.write(out.getvalue())
        return _common.OK
    if not picked:
        _say(t("redo.review.empty", project=project.name))
        return _common.OK
    _say(t("redo.review.title", project=project.name, count=len(picked)))
    for e in picked:
        r = e.record
        _say("")
        _say(t("redo.review.entry", number=e.number, resource=r["resource"], string=r["key"], locale=r["locale"],
               decision=t(f"redo.decision.{e.decision}")))
        _say("  " + t("redo.review.english", value=r["english"]))
        _say("  " + t("redo.review.old", engine=t(f"redo.engine.{r['old_engine']}"), value=r["old_value"]))
        _say("  " + t("redo.review.new", model=r["model"], value=r["new_value"]))
    return _common.OK


def _keep(args, root: Path) -> int:
    """``keep``: record that the new values stay (the journal only; no project file changes)."""
    _target, project = _project(args, root)
    picked = [e for e in _entries(args, root, project) if e.decision != journal.KEPT]
    for e in picked:
        journal.add_decision(root, project.name, e.id, journal.KEPT, args.reason)
    _say(t("redo.keep.done", count=len(picked)))
    return _common.OK


def _restore_provenance(old_engine: str) -> Provenance:
    """Provenance of a restored old value: an imported value with its old engine word, never the owner's own.

    Written as ``import`` / ``legacy`` so the value is not protected as a
    manual value and a later redo can still find it by its old engine.
    """
    return Provenance(tier="legacy", engine=old_engine if old_engine != "unknown" else None, model=None,
                      model_digest=None, prompt_version=None, validator_version=VALIDATOR_VERSION, actor="import")


def _restore(args, root: Path) -> int:
    """``restore``: write the old values back through commit_value (after --preview)."""
    target, project = _project(args, root)
    picked = [e for e in _entries(args, root, project) if e.decision != journal.RESTORED]
    # The same hub folder as the rest of the redo (accepted findings are read from it).
    now = {(r.resource, r.key, r.locale): r.value
           for r in audit_levels.collect(project.root, project.config, hub=root)}
    refs = runner._refs(project)
    if args.preview:
        _say(t("redo.restore.preview_title", count=len(picked)))
        for e in picked:
            r = e.record
            _say(t("redo.restore.preview_row", number=e.number, resource=r["resource"], string=r["key"],
                   locale=r["locale"], new=r["new_value"], old=r["old_value"]))
        refusal = _write_refusal(target, root)
        if refusal:
            _say(t("redo.preview.cannot_write", reason=refusal))
        _say(t("redo.preview.done"))
        return _common.OK
    refusal = _write_refusal(target, root)
    if refusal:
        _common.err(refusal)
        return _common.USAGE
    run_id = new_run_id()
    restored, problems = 0, 0
    for e in picked:
        r = e.record
        ident = (r["resource"], r["key"], r["locale"])
        # Changed again since the redo (by hand or another run): never overwritten blindly.
        if now.get(ident) != r["new_value"]:
            _common.err(t("redo.restore.changed", number=e.number, string=r["key"], locale=r["locale"]))
            problems += 1
            continue
        ref = refs.get((r["resource"], r["locale"]))
        try:
            if ref is None:
                raise RefusedWrite(f"{r['resource']} [{r['locale']}] is not a configured resource")
            # WS27 carried stamps: the old text keeps the variety and base it was written against
            # (Design 5); stamping the current base would call an old text current.
            carry = carry_of_text(project.root, StringId(r["resource"], r["key"], r["locale"]), r["old_value"])
            commit_value(project, ref, r["key"], r["locale"], r["old_value"], _restore_provenance(r["old_engine"]),
                         run_id=run_id, reason=args.reason or "redo restore", carry=carry)
        except RefusedWrite as exc:
            _common.err(t("redo.restore.refused", number=e.number, string=r["key"], locale=r["locale"],
                          reason=", ".join(exc.reasons) or str(exc)))
            problems += 1
            continue
        except BackupError as exc:
            _common.err(t("engine.run.backup_error", error=str(exc)))
            return _common.USAGE
        journal.add_decision(root, project.name, e.id, journal.RESTORED, args.reason)
        restored += 1
    report = end_run(run_id)
    for line in report.restored:
        _say(t("engine.run.restored", line=line))
    _say(t("redo.restore.done", count=restored))
    return _common.FAILED if problems or report.restored else _common.OK


def _attention(args, root: Path) -> int:
    """``attention``: the translations that need a look and why (the Review page's list; read only)."""
    _target, project = _project(args, root)
    # W7: a redo cut off before its end is journaled first, so its strings are listed as redone (pending).
    _settle_pending(root, project)
    caches = _caches(args, project)
    # Review's first step: a long read on a large project, so it says which language it is on.
    found = _found(args, project, caches, progress=True)
    try:
        pending = journal.pick(journal.entries(root, project.name), decision=journal.PENDING)
        kept = journal.dismissed(root, project.name)
    except JsonFileError as exc:
        raise _Stop(t("redo.error.journal", detail=str(exc)), _common.FAILED) from exc
    items = redo_find.attention(found, pending, kept)
    counts = {"reasons": dict.fromkeys(redo_find.REASONS, 0), "locales": {}}
    for item in items:
        for reason in item["reasons"]:
            counts["reasons"][reason] += 1
        counts["locales"][item["locale"]] = counts["locales"].get(item["locale"], 0) + 1
    if args.format == "json":
        _common.print_json({"schema": "redo-attention.v1", "project": project.name, "total": len(items),
                            "counts": counts, "qwen_version_note": t("redo.note.qwen_version_unknown"),
                            "items": items})
        return _common.OK
    _say(t("redo.attention.title", project=project.name, count=len(items)))
    for reason, count in counts["reasons"].items():
        # Zero counts are left out of the text view; JSON lists every reason.
        if count:
            _say(t("redo.find.engine_row", engine=t(f"redo.reason.{reason}"), count=count))
    for item in items:
        _say(t("redo.attention.row", resource=item["resource"], string=item["key"], locale=item["locale"],
               reasons=", ".join(t(f"redo.reason.{r}") for r in item["reasons"]), value=item["value"]))
    return _common.OK


def _dismiss(args, root: Path) -> int:
    """``dismiss``: keep the chosen translations as they are and stop listing them (hub journal only)."""
    _target, project = _project(args, root)
    found = _found(args, project, [])
    for f in found:
        journal.add_dismiss(root, project.name, f.row.resource, f.row.key, f.row.locale,
                            value_hash(f.row.value), args.reason)
    _say(t("redo.dismiss.done", count=len(found)))
    return _common.OK


ACTIONS = {"attention": _attention, "dismiss": _dismiss, "find": _find, "check": _check, "preview": _preview, "run": _run, "review": _review, "keep": _keep,
           "restore": _restore}


def run(args) -> int:
    """Run one ``redo`` action; returns its exit code."""
    root = _common.hub_root(args)
    try:
        return ACTIONS[args.action](args, root)
    except _Stop as stop:
        _common.err(str(stop))
        return stop.code
    except registry.RegistryError as exc:
        _common.err(t("projects.damaged", detail=str(exc)))
        return _common.FAILED

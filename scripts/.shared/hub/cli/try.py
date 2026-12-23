"""``try`` subcommand: a few texts in every language of a project, nothing saved (owner plan, first part).

Command (``scripts/translate.py try ...``)::

    try <project> [--per-language 5|20] [--locale TAG ...] [--json [--partial]]

It runs each language's chosen model on 5 (or 20) of the project's texts, judges the answers with the write
path's checks and reports one verdict per language: works, works with problems, does not work, not tested.
The checks find broken output, not wrong meaning. No project file, translation memory, provenance, parked
list, remembered echo, preview or measured-size record is written.

A real model runs, so the owner's go-ahead for this run is required (exit 7 without it), as for
``engines trial``; a screen's click gives it to the helper job's child only.

``--json`` prints one ``try-texts.v1`` document. ``--partial`` (the screens) prints one line per finished
language instead, each the whole result so far with the texts of the finished languages, then the full
result as the last line: a stopped job keeps the last line, so what was already tried is still shown.

The logic is in ``hub.translate.try_texts``.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from hub import causes
from hub import settings as hub_settings
from hub.engines import EngineNotAllowed, require_allowed
from hub.engines import settings as engine_settings
from hub.engines.gate import GoAhead, NoGoAhead, agent_variables
from hub.engines.loaded_sizes import LoadedSizes
from hub.envelope import EXIT_NO_GO_AHEAD
from hub.l10n import t
from hub.project_config import ConfigError
from hub.project_config.schema import LANGUAGE_NAMES
from hub.settings import registry
from hub.translate import gpu_lock, nearby, runner, try_texts
from hub.write.commit import ProjectRef

from . import _common
from . import run as run_command

NAME = "try"
HELP = "engine.try.help"

# Longest English or answer text kept in the document; the screen shows a sample, not the whole string.
TEXT_MAX = 200
# Most characters of one document. The helper keeps a job's last line up to 512,000 characters
# (daemon/runner.py MAX_JSON_CHARS); past this the texts are left out.
DOCUMENT_MAX = 350_000
# Most characters all the partial lines of a run may take before later ones leave the texts out. The helper reads no
# document from output past 4,000,000 characters (MAX_OUT_CHARS), and the final line must still fit under that.
STREAM_MAX = 3_000_000


class ReadOnlySizes(LoadedSizes):
    """The measured model sizes, read for the memory check and never written: a try saves nothing."""

    def _write(self, models: dict) -> None:
        """Drop the write; the next real run measures and records the size itself."""


def configure(parser) -> None:
    """Arguments of ``try``."""
    parser.add_argument("project", help=t("engine.run.opt.project"))
    parser.add_argument("--per-language", dest="per_language", type=int, choices=try_texts.SIZES,
                        default=try_texts.DEFAULT_SIZE, help=t("engine.try.opt.per_language"))
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("engine.run.opt.locale"))
    parser.add_argument("--json", action="store_true", help=t("engine.try.opt.json"))
    parser.add_argument("--partial", action="store_true", help=t("engine.try.opt.partial"))


def _backend(settings: engine_settings.EngineSettings, go: GoAhead, root: Path):
    """The run backend of a real run, with read-only measured sizes. Tests replace this with a fake."""
    return run_command.build_backend(settings, go, root, sizes=ReadOnlySizes(hub_settings.paths.hub_root(root)))


def _clock12(moment: datetime) -> str:
    """A time on the 12-hour clock ("2:03 PM")."""
    return moment.strftime("%I:%M %p").lstrip("0")


class Progress:
    """The progress lines of one try: language X of N, text X of N, time spent, speed and expected end."""

    def __init__(self, languages: list, names: dict, clock=time.monotonic) -> None:
        """Count over the languages that have texts; *clock* is replaceable in tests."""
        self.order = [lang.locale for lang in languages if lang.items]
        self.total = sum(len(lang.items) for lang in languages)
        self.names, self.clock = names, clock
        self.began = clock()
        self.done = 0
        self.words = 0

    def label(self, locale: str) -> str:
        """The line a screen shows for the text just answered."""
        spent = max(self.clock() - self.began, 0.0)
        facts = {"n": self.order.index(locale) + 1, "total": len(self.order), "language": self.names[locale],
                 "elapsed": f"{int(spent // 60)}:{int(spent % 60):02d}"}
        # No speed or end time until something was answered over a measurable stretch.
        if not self.done or spent < 1:
            return t("engine.try.progress_start", **facts)
        ends = datetime.fromtimestamp(time.time() + spent / self.done * (self.total - self.done))
        return t("engine.try.progress", words=round(self.words * 60 / spent), ends=_clock12(ends), **facts)

    def start(self) -> None:
        """Said before the first model loads, which can take a while."""
        if self.order:
            _common.progress(self.label(self.order[0]), done=0, total=self.total, step="try", words=0)

    def item(self, lang: try_texts.Language, item: runner.WorkItem) -> None:
        """Count one answered text."""
        count = run_command.word_count(item.request.english)
        self.done += 1
        self.words += count
        _common.progress(self.label(lang.locale), done=self.done, total=self.total, item=lang.locale, step="try",
                         words=count)


def _row(lang: try_texts.Language, name: str, ratings: list, texts: bool) -> dict:
    """One language of the document; *texts* adds the English and the answers."""
    reason = lang.reason
    row = {"locale": lang.locale, "name": name, "verdict": lang.verdict(), "reason": reason, "detail": lang.detail,
           "passed": lang.passed(), "tried": len(lang.answers), "planned": len(lang.items), "model": lang.model,
           "rating": try_texts.rating_for(ratings, lang.model, lang.locale), "items": []}
    if texts:
        row["items"] = [{"key": a["key"], "english": a["english"][:TEXT_MAX],
                         "value": None if a["value"] is None else a["value"][:TEXT_MAX],
                         "passed": a["status"] == runner.PREVIEW_OK} for a in lang.answers]
    return row


def _summary(rows: list[dict]) -> str:
    """The one sentence of a whole try."""
    works = sum(1 for r in rows if r["verdict"] == try_texts.WORKS)
    if rows and works == len(rows):
        return t("engine.try.all_work", total=len(rows))
    return t("engine.try.summary", works=works, total=len(rows))


def document(project: str, per_language: int, languages: list, names: dict, ratings: list, *, at: str,
             stopped: bool = False, final: bool = True) -> dict:
    """The ``try-texts.v1`` document; a partial one (*final* False) is the result so far."""
    # Texts go in partial lines too. Fix: after Stop the screen showed the finished languages' verdicts without texts.
    rows = [_row(lang, names[lang.locale], ratings, True) for lang in languages]
    # A language not finished when this line was written reads as cut off, which it is if no later line follows.
    if not final:
        for row in rows:
            if row["verdict"] == try_texts.NOT_TESTED and row["reason"] is None:
                row["reason"] = try_texts.STOPPED
    doc = {"schema": try_texts.SCHEMA, "project": project, "per_language": per_language, "at": at,
           "stopped": stopped or not final, "final": final, "languages": rows, "summary": _summary(rows)}
    if len(json.dumps(doc, ensure_ascii=False)) > DOCUMENT_MAX:
        _omit_texts(doc)
    return doc


def _omit_texts(doc: dict) -> None:
    """Leave the sample texts out of *doc* and say so; the verdicts stay."""
    doc["texts_omitted"] = True
    for row in doc["languages"]:
        row["items"] = []


def _emit_line(doc: dict, out=None) -> int:
    """One document on one line of stdout, flushed, so a killed job keeps the last whole line.

    *out* is the real stdout, held from before the run's own lines were sent to stderr.
    """
    out = out or sys.stdout
    reconfigure = getattr(out, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")
    line = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    # Python and the reader both split on these two; escaped, the document stays one line.
    line = line.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029").replace("\x85", "\\u0085")
    out.write(line + "\n")
    out.flush()
    return len(line) + 1


def _ratings() -> list:
    """The stored model ratings (read only); none when the store cannot be read."""
    from hub.models import model_quality  # noqa: PLC0415 - loaded on use

    try:
        return model_quality.load_store()
    except (OSError, ValueError) as exc:
        # A damaged ratings file costs the ratings only, never the try.
        _common.err(t("engine.try.no_ratings", error=str(exc)))
        return []


def _no_go(args, exc: Exception) -> int:
    """Refused: the plain line, its cause for a screen, and exit 7 (nothing was read by a model or written)."""
    agent = agent_variables(dict(os.environ))
    message = t("engine.try.no_go_agent", names=", ".join(agent)) if agent else t("engine.try.no_go")
    causes.report("agent_session" if agent else "owner_go_missing")
    print(message, file=sys.stderr)
    if args.json:
        _emit_line({"schema": try_texts.SCHEMA, "code": "no_go_ahead", "summary": message})
    return EXIT_NO_GO_AHEAD


def run(args) -> int:
    """Run ``try``; 0 when every language was tried, 1 when something stopped one, 2 a bad call, 7 no go-ahead."""
    # Checked first, so a refused call reads and contacts nothing.
    try:
        go = GoAhead.owner_run()
    except NoGoAhead as exc:
        return _no_go(args, exc)
    root = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.project, root)
        project = ProjectRef.load(target.root, target.name, None, fallback=target.hub_config)
        settings = engine_settings.load(root)
        own = runner.project_settings(root, project.name)
        require_allowed(runner.ENGINE_NAME, project.name, project.config.extra, own)
        unknown = [tag for tag in args.locale if tag not in project.config.locales]
        if unknown:
            raise ValueError(t("engine.run.unknown_locale", tags=", ".join(unknown),
                               known=", ".join(project.config.locales)))
        models_dir = Path(root) / "models"
        languages = try_texts.gather(
            project, settings, Path(root), locales=args.locale or list(project.config.locales),
            per_language=args.per_language,
            model_for=lambda loc: engine_settings.model_for(settings, loc, models_dir),
            skip_locales=run_command._rule_locales(project),  # noqa: SLF001 - one rule for what no model translates
            nearby=nearby.enabled(own))
    except (LookupError, registry.RegistryError, ConfigError, EngineNotAllowed, OSError, ValueError) as exc:
        _common.err(t("engine.try.error", error=str(exc)))
        if args.json:
            _emit_line({"schema": try_texts.SCHEMA, "summary": t("engine.try.error", error=str(exc))})
        return _common.USAGE
    names = {lang.locale: project.config.language_name(lang.locale) or LANGUAGE_NAMES.get(lang.locale) or lang.locale
             for lang in languages}
    ratings = _ratings()
    at = datetime.now().astimezone().isoformat(timespec="seconds")
    partial = args.json and args.partial
    # Held before the redirect below: partial lines written during the run belong on stdout, not with its log.
    stdout = sys.stdout
    refused: list[str] = []

    # Characters the partial lines have taken so far, so a huge try cannot push the output past what the helper reads.
    sent = 0

    def snapshot(_lang=None) -> None:
        """The result so far, for the screens."""
        nonlocal sent
        if partial:
            doc = document(project.name, args.per_language, languages, names, ratings, at=at, final=False)
            if sent + len(json.dumps(doc, ensure_ascii=False)) > STREAM_MAX:
                _omit_texts(doc)
            sent += _emit_line(doc, stdout)

    def refusal(tag: str, error: Exception) -> None:
        """A model that would not load, as data, so the screen words the cause with its fix."""
        refused.append(tag)
        code = getattr(error, "code", "load_failed")
        _common.refusal(code, tag, error.facts() if hasattr(error, "facts") else {})
        causes.report(code, model=tag)
        print(t("engine.run.load_refused", error=str(error)), file=sys.stderr)

    stopped = False
    progress = Progress(languages, names)
    if progress.total:
        # The run's own lines go to stderr under --json, so stdout stays the documents alone.
        with contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext():
            try:
                with gpu_lock.holding():
                    # The first partial line, only once the graphics card is this try's. Fix (review): it was
                    # written before the lock, so a try refused by another run replaced the earlier result on
                    # screen with every language "stopped".
                    snapshot()
                    progress.start()
                    stopped = try_texts.run(project, languages, settings, _backend(settings, go, root),
                                            run_command.new_run_id(), on_item=progress.item,
                                            on_language=snapshot, on_refusal=refusal)
            except gpu_lock.GpuLockHeld as exc:
                who = exc.holder
                _common.err(t("engine.run.gpu_lock_held", name=who.name,
                              holder=who.label or t("engine.run.gpu_lock_other")))
                causes.report("gpu_lock_held", name=who.name, holder=who.label, pid=who.pid or None)
                return _common.FAILED
    doc = document(project.name, args.per_language, languages, names, ratings, at=at, stopped=stopped)
    if args.json:
        _emit_line(doc)
    else:
        _print(doc)
    # A stop, a stopped server or a model that would not load is a failed command, so its fix is shown.
    server = any(lang.reason == try_texts.SERVER_DOWN for lang in languages)
    return _common.FAILED if stopped or server or refused else _common.OK


def _print(doc: dict) -> None:
    """The result for a person at a console."""
    for row in doc["languages"]:
        line = t("engine.try.line", language=row["name"], locale=row["locale"],
                 verdict=t(f"engine.try.verdict.{row['verdict']}"), passed=row["passed"], tried=row["tried"])
        if row["reason"]:
            line += " " + t(f"engine.try.reason.{row['reason']}", detail=row["detail"] or "")
        print(line)
        for item in row["items"]:
            print(t("engine.try.item", english=item["english"],
                    value=item["value"] if item["value"] is not None else t("engine.try.no_answer")))
    print(doc["summary"])
    print(t("engine.try.limits"))

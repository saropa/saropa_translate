"""Try a few texts in every language of a project: the logic of ``translate.py try``.

It answers "does translation work on this PC, for all of my languages?" and saves nothing. There is no
second translation path: the texts come from the project check's own rows, are planned by
``runner.plan_run`` and translated by ``runner.execute`` in its preview form (``keep``), which judges each
answer with the write path's checks and writes, parks and records nothing. It differs from a preview run:

* every language of the project gets a few texts (one limit over the whole plan would let the first
  language take it all);
* a language with too little waiting has already translated texts translated again, only to show the result;
* the translation memory is not asked (a remembered answer says nothing about the model);
* texts held back by an earlier run are tried like any other (the question is what the model does now);
* one language's failure never stops the others (each language is its own ``execute``);
* no preview file is kept, so there is nothing to accept later.

The command line (``hub.cli.try``) owns output, progress and the go-ahead; this module takes the
backend and callbacks, so tests drive it with a fake backend.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from hub import causes, crash
from hub.audit import levels as audit_levels
from hub.engines.settings import EngineSettings
from hub.write.commit import ProjectRef

from . import loading, runner
from .ladder import LadderEngine

# The --json document's schema name (docs/contracts/try-texts.v1.md).
SCHEMA = "try-texts.v1"
# Texts per language: the owner's default, and the one other choice.
SIZES = (5, 20)
DEFAULT_SIZE = 5

# The four verdicts, as stable ids a screen words.
WORKS, PROBLEMS, BROKEN, NOT_TESTED = "works", "problems", "does_not_work", "not_tested"

# Why a language is not tested, or why its verdict is what it is (stable ids a screen words).
NO_MODEL = "no_model"
NOT_DOWNLOADED = "not_downloaded"
LOAD_FAILED = "load_failed"
SERVER_DOWN = "server_down"
STOPPED = "stopped"
TIMED_OUT = "timed_out"
MADE_BY_RULES = "made_by_rules"
NO_TEXTS = "no_texts"
FILE_UNREADABLE = "file_unreadable"
BAD_ENGLISH = "bad_english"
FAILED = "error"


@dataclass
class Language:
    """One language of the project: what will be tried and, after the run, how it went."""

    locale: str
    model: str | None = None
    items: list = field(default_factory=list)
    # None while the language can be tried; else why it was not (or why it stopped early).
    reason: str | None = None
    # One line of the failure's own words, or the file that cannot be read.
    detail: str | None = None
    # The kept answers (runner.preview_row), in the order they were answered.
    answers: list = field(default_factory=list)

    def passed(self) -> int:
        """How many answers passed every check."""
        return sum(1 for row in self.answers if row["status"] == runner.PREVIEW_OK)

    def verdict(self) -> str:
        """Works, works with problems, does not work, or not tested."""
        tried, passed = len(self.answers), self.passed()
        # A model that cannot load at all does not work here, although no text was answered.
        if not tried:
            return BROKEN if self.reason == LOAD_FAILED else NOT_TESTED
        if not passed:
            return BROKEN
        # A language cut off part-way is not "works": not every planned text was seen.
        return WORKS if passed == tried == len(self.items) else PROBLEMS


def gather(project: ProjectRef, settings: EngineSettings, hub: Path, *, locales: Sequence[str], per_language: int,
           model_for: Callable[[str], str | None], skip_locales: Iterable, nearby: bool = False) -> list[Language]:
    """The texts to try per language, in the project's language order; reads only, contacts nothing."""
    skip = set(skip_locales)
    unreadable: list = []
    # check=False: only "waiting or not" matters here, and validating every value of a large project takes minutes.
    rows = audit_levels.collect(project.root, project.config, hub=hub, check=False, unreadable=unreadable)
    damaged = {u.locale: u for u in unreadable}
    by_locale: dict[str, list] = {}
    for row in rows:
        by_locale.setdefault(row.locale, []).append(row)
    out: list[Language] = []
    for locale in locales:
        language = Language(locale)
        out.append(language)
        # A language made from another by fixed rules (English variants) is never sent to a model.
        if locale in skip:
            language.reason = MADE_BY_RULES
            continue
        mine = by_locale.get(locale, [])
        # The run's own skip rules (blocked, kept in English, base-covered), with every level allowed.
        usable = [r for r in mine if runner._skip_reason(r, {r.level}, skip, project.config) is None]  # noqa: SLF001
        if not usable:
            if locale in damaged:
                language.reason, language.detail = FILE_UNREADABLE, damaged[locale].path
            elif mine and all((r.resource_name, r.locale) in skip for r in mine):
                language.reason = MADE_BY_RULES
            else:
                language.reason = NO_TEXTS
            continue
        # Waiting texts first; translated ones fill the rest, so a finished language still shows a result.
        waiting = [r for r in usable if r.level in runner.DEFAULT_LEVELS]
        done = [r for r in usable if r.level not in runner.DEFAULT_LEVELS]
        chosen = (waiting + done)[:per_language]
        language.model = model_for(locale)
        if not language.model:
            language.reason = NO_MODEL
            continue
        try:
            plan = runner.plan_run(project, locales=[locale], settings=settings, model_for=lambda _loc: language.model,
                                   levels={r.level for r in chosen}, rows=chosen, hub=hub, skip_locales=skip,
                                   nearby=nearby, hold=False)
        except runner.RunRefused as exc:
            # An English text the tool cannot parse stops this language only.
            language.reason, language.detail = BAD_ENGLISH, causes.one_line(str(exc))
            continue
        language.items = list(plan.items)
    return out


def run(project: ProjectRef, languages: Sequence[Language], settings: EngineSettings, backend, run_id: str, *,
        on_item: Callable[[Language, runner.WorkItem], None] | None = None,
        on_language: Callable[[Language], None] | None = None,
        on_refusal: Callable[[str, Exception], None] | None = None) -> bool:
    """Translate every language's texts, one model at a time; returns True when the person stopped it.

    *on_item* is told of each answer, *on_language* of each finished language (tried or not), *on_refusal*
    of each model that would not load (tag, its exception). Nothing is written by any path here.
    """
    from hub.engines.ollama import OllamaError, OllamaUnavailable  # noqa: PLC0415 - no socket at import

    ready = [lang for lang in languages if lang.items]
    # Languages that cannot be tried are finished already, so a stopped run still reports them.
    for lang in languages:
        if not lang.items and on_language:
            on_language(lang)
    modes = (project.config.extra or {}).get("placeholder_modes")
    # Each model loads once for all of its languages, in the order the languages first name them.
    models = list(dict.fromkeys(lang.model for lang in ready))
    stop_all: tuple[str, str | None] | None = None
    try:
        for model in models:
            if stop_all:
                break
            group = [lang for lang in ready if lang.model == model]
            try:
                loaded = loading.prepare(backend, model, settings)
            except loading.NoModelLoaded as exc:
                # Not downloaded has its own fix (download it); any other refusal means it cannot run here.
                missing = all(getattr(e, "code", "") == "not_pulled" for e in exc.errors) and bool(exc.errors)
                for (tag, _reason), error in zip(exc.tried, exc.errors):
                    if on_refusal:
                        on_refusal(tag, error)
                for lang in group:
                    lang.reason = NOT_DOWNLOADED if missing else LOAD_FAILED
                    lang.detail = causes.one_line(str(exc))
                    if on_language:
                        on_language(lang)
                continue
            except (OllamaUnavailable, OllamaError) as exc:
                # Without a server no model can load: every language left is not tested, with this cause.
                causes.report_handled(exc)
                stop_all = (SERVER_DOWN, causes.one_line(str(exc)))
                continue
            try:
                for lang in group:
                    if stop_all:
                        break
                    stop_all = _one_language(project, lang, loaded, settings, modes, backend, run_id, on_item)
                    if on_language:
                        on_language(lang)
            finally:
                finish = getattr(backend, "finish", None)
                # The model is unloaded whatever happened, so a failed or stopped try leaves the card free.
                if finish is not None:
                    finish()
    except KeyboardInterrupt:
        # Ctrl+C at a console: what was answered is still shown.
        _mark_rest(ready, STOPPED, None, on_language)
        return True
    if stop_all:
        _mark_rest(ready, stop_all[0], stop_all[1], on_language)
    return False


def _mark_rest(languages: Sequence[Language], reason: str, detail: str | None,
               on_language: Callable[[Language], None] | None) -> None:
    """Give every language not reached the reason the run ended with."""
    for lang in languages:
        if not lang.answers and lang.reason is None:
            lang.reason, lang.detail = reason, detail
            if on_language:
                on_language(lang)


def _one_language(project, lang: Language, loaded, settings, modes, backend, run_id: str,
                  on_item) -> tuple[str, str | None] | None:
    """Translate one language's texts; returns why every later language must stop too, or None to go on."""
    items = [loading.retarget(i, loaded, settings, modes) for i in lang.items]
    lang.items, lang.model = items, loaded.model
    sub = runner.RunPlan(project, items, {}, {lang.locale: loaded.model})
    engine = LadderEngine(backend, retry_temperature=settings.retry_temperature, split_chars=settings.split_chars,
                          keep_alive=settings.keep_alive)
    kept: list[dict] = []
    # The list is the language's own from the start, so an interrupted language keeps what was answered.
    lang.answers = kept
    try:
        report = runner.execute(sub, engine, run_id=run_id, batch_size=int(settings.batch_size), keep=kept,
                                memory=False,
                                on_item=(lambda item, _outcome, _detail: on_item(lang, item)) if on_item else None)
    except Exception as exc:  # noqa: BLE001 - owner requirement: one language failing never stops the others
        crash.note(f"try_texts language {lang.locale}", exc)
        lang.reason, lang.detail = FAILED, causes.one_line(str(exc))
        return None
    if report.stopped == "server_down":
        lang.reason = SERVER_DOWN
        lang.detail = causes.one_line(str(getattr(backend, "last_error", "") or ""))
        # The screen's Start Ollama button comes from this cause line.
        causes.report("ollama_not_running")
        return SERVER_DOWN, lang.detail
    # Any other transient stop (a timeout, a server error) is this language's alone; the next one is still tried.
    if report.stopped:
        lang.reason = TIMED_OUT if report.stopped == "timeout" else FAILED
        lang.detail = causes.one_line(str(getattr(backend, "last_error", "") or report.stopped))
    return None


def rating_for(records: Sequence[dict], model: str | None, locale: str) -> float | None:
    """The newest measured rating out of 10 of *model* for *locale* (its base tag counts too), or None.

    A language the sample texts do not cover (Greek, Bulgarian) has no record, so it reads None and the
    screen says "No rating"; an all-languages figure is never borrowed for one language.
    """
    wanted = {locale.lower(), locale.replace("_", "-").split("-")[0].lower()}
    found = [r for r in records
             if r.get("metric") == "rating_out_of_10" and r.get("source") == "measured"
             and model in (r.get("model_tag"), r.get("model_id"))
             and str(r.get("locale", "")).lower() in wanted and isinstance(r.get("value"), (int, float))]
    # The newest test wins; two tests are never averaged.
    return max(found, key=lambda r: (r.get("test_date") or "", r.get("test_id") or ""))["value"] if found else None


__all__ = ["BROKEN", "DEFAULT_SIZE", "Language", "NOT_TESTED", "PROBLEMS", "SCHEMA", "SIZES", "WORKS",
           "gather", "rating_for", "run"]

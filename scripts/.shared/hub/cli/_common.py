"""Helpers shared by WS07's subcommands: hub root, project lookup, printing.

Not a subcommand (the leading underscore keeps the dispatcher from loading
it as one).
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable, Iterable, MutableMapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from hub.project_folder import project_folder
from hub import causes, project_config, settings
from hub.l10n import t
from hub.settings import paths, registry

# Exit codes, one place: 0 done, 1 the command ran and found a failure
# (damage, unreadable file), 2 the command was used wrongly.
OK = 0
FAILED = 1
USAGE = 2

# Progress lines (contract C-A, docs/contracts/saropa-progress.md): a screen
# turns them on for one child process with this variable; a person at a
# console never sets it, so ordinary output is unchanged.
PROGRESS_ENV = "SAROPA_PROGRESS"
PROGRESS_MODE = "json"
PROGRESS_PREFIX = "saropa-progress: "
PROGRESS_VERSION = 1
# A refused model load, as data (same contract and switch as progress lines).
REFUSAL_PREFIX = "saropa-refusal: "

# The extension's click signal (owner ruling O1): a click on an inline confirm
# button counts as the typed "yes". The extension sets it only for a child that
# click started (extension/src/pageGate.ts holds the same name and value).
CLICK_ENV = "SAROPA_TRANSLATE_CLICK"
CLICK_VALUE = "confirmed"


def click_confirmed(environ: MutableMapping[str, str] | None = None) -> bool:
    """True when this run was started by a confirm click; the signal is used up by reading it.

    An agent session never counts, whatever it sets: the same rule as the owner
    go-ahead. The variable is removed so nothing this command starts (an
    installer, a detached Ollama server) inherits the confirmation.
    """
    # Imported on use: only the four confirming commands need the gate module.
    from hub.engines.gate import agent_variables  # noqa: PLC0415

    env = os.environ if environ is None else environ
    # Popped first, so the signal is gone even when it is then refused.
    value = env.pop(CLICK_ENV, "")
    return value.strip().lower() == CLICK_VALUE and not agent_variables(env)


@dataclass(frozen=True)
class Target:
    """A project to work on: its name (C5 identity) and root folder (never printed into C5)."""

    name: str
    root: Path
    registered: bool
    # The hub-side settings copy, read only when the project has no file of its own.
    hub_config: Path | None = None


def hub_root(args) -> Path:
    """The per-machine hub folder for this invocation."""
    return settings.hub_root(getattr(args, "settings_dir", None))


def resolve_project(arg: str, root: Path) -> Target:
    """A registered project name, or else a folder holding ``.saropa/translate/``.

    Raises LookupError with a localized message when neither matches.
    """
    projects = registry.load(root)
    entry = registry.find(projects, arg)
    # Registered names win, so a folder that happens to share a name is not picked by accident.
    if entry is not None:
        return Target(entry.name, entry.path, True, paths.hub_config_file(root, entry.name))
    folder = Path(arg)
    # A folder that is registered (health registers the open folder) reads that project's settings.
    # Integrator fix: the screens pass the folder, and a registered folder without its own
    # .saropa/translate/ was refused, although its settings are in the tool's data folder.
    # registered stays False: a project given by path never carries a recorded write approval
    # (D30 safety rule; test_cli_levels), so only reads gain from this.
    if folder.is_dir():
        wanted = str(folder.resolve()).casefold()
        for item in projects:
            if str(Path(item.path).resolve()).casefold() == wanted:
                return Target(item.name, item.path, False, paths.hub_config_file(root, item.name))
    if project_folder(folder).is_dir():
        return Target(folder.resolve().name, folder, False)
    raise LookupError(t("cli.error.no_project", project=arg))


def held_settings(folder: Path, root: Path) -> Path | None:
    """The settings copy the tool keeps for the project at *folder*, or None when the folder is not registered.

    For code that is handed a folder, not a command argument (the gates, the progress history). It goes through
    :func:`resolve_project` so those read the same copy, under the same registry name, as every command does.
    """
    try:
        return resolve_project(str(folder), root).hub_config
    except (LookupError, registry.RegistryError, OSError):
        # An unknown folder or an unreadable registry must not stop a read: the project's own file still counts.
        return None


def write_refusal(target: Target, root: Path) -> str | None:
    """The line saying why *target* may not be written, or None when it may (``hub.write.approval``).

    Fix: ``set``, ``import``, ``variants``, ``run`` and the other value
    writers refused only read-only projects, so a registered project whose
    changes the owner had not approved was written anyway. Every command that
    writes into a project's files now asks this one gate first.
    """
    # Imported on use: the read-only commands that import this module never need the write layer.
    from hub.write import approval  # noqa: PLC0415

    reason = approval.write_refusal(target, root)
    # None: allowed.
    if reason is None:
        return None
    # The screens get the reason as a cause code, so each can offer the fix (Allow Changes).
    causes.report(_REFUSAL_CAUSES[reason], project=target.name)
    # The reason's plain line, naming the project.
    return approval.refusal_text(reason, target.name)


# hub.write.approval's reasons as cause codes (contract C-A, "Failure cause").
_REFUSAL_CAUSES = {"not_registered": "project_not_registered", "protected_folder": "project_protected",
                   "not_approved": "changes_not_allowed"}


def err(message: str) -> None:
    """Print one error line to stderr.

    Called inside an ``except`` block, it also sends the caught exception's
    cause when that is a known one (``hub.causes``). Done here, once, so every
    command that catches and words an error tells the screens why, and a new
    command cannot forget to.
    """
    causes.report_handled(sys.exc_info()[1])
    print(message, file=sys.stderr)


def print_json(data: object) -> None:
    """JSON to stdout, UTF-8, two-space indent (the form tests snapshot).

    Fix: only ``health`` switched stdout to UTF-8, so ``repair --json`` sent
    to a file from a console without PYTHONIOENCODING was written in the
    Windows code page (a French accent broke the decode). Every JSON command
    prints through here, so the switch is made here, once, for all of them.
    """
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    # A replaced stdout (a test's StringIO) has no encoding to switch and is text already.
    if reconfigure is not None:
        reconfigure(encoding="utf-8")
    sys.stdout.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def print_json_list(head: dict, name: str, items: Iterable[dict]) -> None:
    """``print_json({**head, name: list(items)})``, byte for byte, without holding the list or the text whole.

    Fix (2026-12-10): ``levels list --format json`` of contacts (744,000 texts) built every row's dict and then
    one string of the whole document, past 6 GB of memory, and the memory watchdog stopped it. Each item is now
    made, written and dropped in turn. The layout is json.dumps's own with ``indent=2``: the head's members at
    one level, the list's items at two (each item's own lines indented by four spaces).
    """
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    # Same switch as print_json: the document is UTF-8 whatever the console's code page.
    if reconfigure is not None:
        reconfigure(encoding="utf-8")
    write = sys.stdout.write
    write("{\n")
    for member, value in head.items():
        # Each head member as json.dumps writes it at depth one: two spaces, its own lines indented the same.
        write("  " + json.dumps(member, ensure_ascii=False) + ": "
              + json.dumps(value, indent=2, ensure_ascii=False).replace("\n", "\n  ") + ",\n")
    write("  " + json.dumps(name, ensure_ascii=False) + ": [")
    first = True
    for item in items:
        # Items are separated by ",", each on new lines at depth two, as json.dumps lays out a list.
        write(("\n" if first else ",\n") + "    " + json.dumps(item, indent=2, ensure_ascii=False).replace("\n", "\n    "))
        first = False
    # An empty list stays "[]" on one line, as json.dumps writes it.
    write("]\n}\n" if first else "\n  ]\n}\n")


def refusal(code: str, model: str, facts: dict) -> None:
    """One refused-load line on stderr when ``SAROPA_PROGRESS=json`` (contract C-A); else nothing.

    A screen words the cause and its fix from these fields; the English error line stays for the console.
    """
    # A person at a console reads the plain error line; the machine line would only be noise there.
    if os.environ.get(PROGRESS_ENV) != PROGRESS_MODE:
        return
    record = {"v": PROGRESS_VERSION, "code": code, "model": model, **facts}
    # ASCII escapes and one write call, for the same reasons as a progress line.
    line = REFUSAL_PREFIX + json.dumps(record, ensure_ascii=True, separators=(",", ":"))
    try:
        sys.stderr.write(line + "\n")  # l10n-ignore: machine output (JSON)
        sys.stderr.flush()
    except (OSError, ValueError):
        # The reader went away: the report never fails the run.
        pass


def progress(label: str, done: int | None = None, total: int | None = None, item: str | None = None,
             step: str = "", words: int | None = None, languages: int | None = None, key: str | None = None,
             run: str | None = None, outcome: str | None = None) -> None:
    """One progress line on stderr when ``SAROPA_PROGRESS=json`` (contract C-A); else nothing.

    stderr, so the ``--json`` document stays the only thing on stdout.
    *label* is text a screen shows (pass it through ``hub.l10n.t``); *step*
    is a stable id for code. A missing *total* means an indeterminate bar.
    *words* (additive) counts the English words of the finished units, so a
    screen can show words per minute; left out when the command does not count them.
    *languages* (additive) is how many languages a translation run still has
    to do in all, so a screen offers "Pause after this language" only when
    another language follows.
    *key* (additive, UX redesign W7) is the text ID of the unit just finished,
    so the run panel shows the current text ("Now: appTitle").
    *run* (additive, W7) is the backup run id of this run (or of this resumed
    part), so the screen's Undo This Run can restore every part of the run.
    *outcome* (additive) is what became of the unit just finished in a
    translation run: ``written``, ``held`` or ``failed`` (left out for an
    unchanged or unsent text). The screen counts these as they come, so a
    part the editor cut off still counts what it wrote (``run_tally`` at the
    end of a part only reaches a screen that is still reading).
    """
    # Read at call time: the variable belongs to this run, not to the import.
    if os.environ.get(PROGRESS_ENV) != PROGRESS_MODE:
        return
    record: dict[str, object] = {"v": PROGRESS_VERSION, "step": step, "label": label}
    # Unknown counts are left out, never sent as 0: 0 of 0 would draw a false bar.
    for name, value in (("done", done), ("total", total), ("item", item), ("words", words), ("languages", languages),
                        ("key", key), ("run", run), ("outcome", outcome)):
        if value is not None:
            record[name] = value
    # ASCII escapes: a child's stderr on Windows can use a code page that cannot
    # hold a language name or a text key, and JSON readers decode the escapes.
    # Escaping also keeps a line break inside a value from splitting the line.
    line = PROGRESS_PREFIX + json.dumps(record, ensure_ascii=True, separators=(",", ":"))
    try:
        # One write call, so another writer's text cannot land inside the line.
        sys.stderr.write(line + "\n")  # l10n-ignore: machine output (JSON)
        sys.stderr.flush()
    except (OSError, ValueError):
        # The reader went away (closed pipe or stream): progress never fails the work.
        pass


# The shortest time between two lines about one language: enough to read the file name, few enough lines
# that a screen is not redrawn for each of a thousand reads.
PART_EVERY_SECONDS = 0.5


def language_progress(config, clock: Callable[[], float] = time.monotonic) -> Callable[[str, int, int, str], None]:
    """The progress sink for a read of *config*'s language files: "Reading Indonesian translations", done of total.

    Fix (owner report 2026-12-10): Review's long reads gave no sign of life for minutes. The read-only list
    commands pass the result as ``on_file`` to ``audit.levels.collect`` and ``preview``. Without ``SAROPA_PROGRESS``
    (a person at a console) it prints nothing, like every progress line. The language is in the label, not in
    ``item``: a run screen counts ``item`` as finished texts of that language.

    Fix: with the English split over many files (saropa.com: 42), the line sat still for a whole language. While
    one language takes several reads the label also names the English file now read, at most every
    ``PART_EVERY_SECONDS``; a new language is always said at once. A name, not a second count: two counts on one
    line read as nonsense. *clock* is for tests.
    """
    # Lazy: only these reads need the name table, and every subcommand imports this module.
    from hub.prompts import languages  # noqa: PLC0415

    # The language of the last line sent, and when it was sent.
    shown: tuple[str, float] | None = None

    def report(locale: str, done: int, total: int, english: str = "") -> None:
        """One line before a read of *locale*; *english* is the English file read, "" when there is only one."""
        nonlocal shown
        now = clock()
        # The same language again, too soon to be read by anyone: left out.
        if shown and shown[0] == locale and now - shown[1] < PART_EVERY_SECONDS:
            return
        shown = (locale, now)
        try:
            # Fix (owner report: "Reading the stored id texts"): the label showed the raw tag. The project's own
            # name for the language wins, as on the language table (health.check).
            name = languages.name(locale, override=config.language_name(locale))
        except languages.UnknownLanguage:
            # No name known: the tag is still an honest label, and progress never fails the work.
            name = locale
        label = (t("audit.progress.language_file", language=name, file=PurePosixPath(english).name) if english
                 else t("audit.progress.language", language=name))
        progress(label, done, total, step="read_language")

    return report

"""``projconf <folder>``: read and change a project's translation settings.

Command (``scripts/translate.py projconf ...``)::

    projconf <folder> show --json
    projconf <folder> change --op OP --value V --json
    projconf <folder> save --preview|--apply --json [--backup-root DIR]
    projconf <folder> manifest-text --preview|--apply --json

Settings UI plan step 8 (section 4.5, ruling O-S2) adds the project choices
shown where they are used: ``set-language-name``, ``set-register``,
``english-variants``, ``add-parity-exception``, ``add-identical-allowed`` and
``add-glossary``. Like every other op they change only the tool's copy;
Save to Project writes them into an approved project.

WS27 task 11 adds the regional variety ops (Design 8): ``set-variety-base``,
``set-variety-adapt``, ``set-variety-enabled``, ``set-variety-written-in``
(each ``LANG=VALUE``), ``set-variety-fallback`` (``RESOURCE=full|base``),
``add-keep-base`` / ``remove-keep-base`` and ``add-variety-phrase`` /
``remove-variety-phrase`` (``LANG=TEXT``, with ``-many`` forms taking a list
or ``-`` for standard input). ``set-variety-base`` and
``set-variety-written-in`` change which bare texts count as written in the
base, so they are refused on a project that does not allow changes, and the
step that puts them in force (Save to Project, or the change itself for a
project whose settings live only in the tool) writes the ``outdate_variety``
level rows for the bare texts they affect, so Translate rewrites them in the
base. ``show`` sends ``variety_settings`` (per language: base, default,
choices, region tags, switches, written-in detection) and
``variety_fallback`` (per resource).

Save to Project keeps a whole-file backup before it writes (UI plan 6b and
9.8): the project's settings file, the tool's copy it removes, and the level
history when the save marks texts outdated. The document names the run
(``backup_run``) that ``restore <project> --run ID --apply`` undoes, so the
screen offers Undo instead of asking first. No backup, no write.

UI plan 9.6 (work item 18) adds ``add-after-step`` (a JSON step: ``name``,
``command``, ``irreversible``, ``note``, ``exit_codes``; the same name
replaces that step in place) and ``remove-after-step`` (the step's name).
They only list steps: ``after_run`` runs a step after the owner enables it.

UI plan 9.4 adds ``set-register-all`` (``formal``, ``informal`` or empty for
Not set): one tone for the whole project, kept as the first, unscoped
``register`` rule, so every ``set-register`` pick is that language's
exception. ``set-register`` also takes the project's own words for a
language (``TAG=TEXT``, one line), and ``fill-register missing`` gives every
listed language with no tone its default (``hub.project_config.tones``);
``show`` sends each language's tone in force as ``config.register_languages``. UI plan 9.5: a project with nothing saved and no language in its
files starts from the default languages for new projects (shared setting
``languages``, row B2); ``show`` says so with ``config.locales_from_defaults``
and ``use-default-languages`` keeps that list as the project's own.

``set-app-description`` and ``set-app-audience`` (text; empty clears) set the
project's ``context``: what the product is and who uses it, sent in every
translation request instead of "a software product". ``show`` sends
``config.context`` with a ``suggestion`` read from the project's own files
(``hub.project_config.describe``, no model) while no description is set.

Documents: ``docs/contracts/project-config*.v1.md``. The output is always
JSON; ``--json`` is accepted because the contract's command lines carry it.

Three places hold settings, in this order of precedence:

1. the tool's copy, ``<data>/project_configs/<name>.json`` (unsaved changes);
2. the project's file, ``<folder>/.saropa/translate/config.yaml``;
3. what ``project_config.detect`` finds on disk.

``show`` writes nothing. ``change`` writes only the tool's data folder (and
registers the folder there the first time). ``save --apply`` is the one write
into the project, refused unless the owner approved that project (ruling D30)
and always refused for protected folders.
"""
from __future__ import annotations

import contextlib
import copy
import dataclasses
import re
import datetime as _dt
import json
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from hub.project_folder import keep_committed, project_folder
from hub import project_config
from hub.project_config import vendored
from hub.engines.gate import _target_paths
from hub.l10n import t
from hub.locale_tags import fold, language_of
from hub.memory._common import STATE_FOLDER
from hub.memory.levels import FILE_NAME as LEVELS_FILE
from hub.project_config import detect
from hub.project_config._io import JsonFileError, read_object, write_json_atomic
from hub.project_config import manifest_text, tones
from hub.project_config.schema import AFTER_RUN_KEYS, LANGUAGE_NAMES, MAX_AUDIENCE, MAX_DESCRIPTION
# The suggested description is read from the project's own files (no model), only for ``show``.
from hub.project_config import describe
from hub.prompts import languages
from hub.settings import lock, paths, register, registry
# ``show`` reports which plural checks each language gets (Setup > Languages), read from the validator's own tables.
from hub.validate import cldr_plurals
# The variety code that reads catalogs lives apart: this module writes settings files and must not import adapters.
from hub.variants import ondisk, settings_rows
from hub.write import file_undo
from hub.write.backup import BackupError, default_root

from . import _common

NAME = "projconf"
HELP = "projconf.help"
# The changes ``change --op`` accepts (contract C-D).
CHANGE_OPS = ("add-locale", "remove-locale", "add-dnt", "remove-dnt", "add-english-only",
              "remove-english-only", "set-source", "add-resource",
              # Settings UI plan step 8: the project choices placed on Overview, Problems, Review and Translate.
              "set-language-name", "set-register", "english-variants", "add-parity-exception",
              "add-identical-allowed", "add-glossary",
              # UI plan 9.4: one project-wide tone (per-language set-register picks stay its exceptions).
              # UI plan 9.5: keep the language list a new project started from the default languages.
              "set-register-all", "use-default-languages",
              # Every language's tone visible and editable: fill the languages that have none with their default.
              "fill-register",
              # WS27 task 11 (Design 8): regional varieties of every language.
              "set-variety-base", "set-variety-adapt", "set-variety-enabled", "set-variety-written-in",
              "set-variety-fallback", "add-keep-base", "remove-keep-base", "add-keep-base-many",
              "add-variety-phrase", "remove-variety-phrase", "add-variety-phrase-many",
              # WS27 task 12 (Design 10): turn an old variety name on a bare tag into variety settings.
              "convert-language-name",
              # UI plan 9.6 (work item 18): the project's own steps after a translation run.
              "add-after-step", "remove-after-step",
              # UI plan 9.8: several left-out manifest files in one change (one per line), so Add All and Add to
              # Settings are one backup run that one Undo takes back.
              "add-resources",
              # Setup checks (Problems): point a resource that sits in an example or dependency folder at the
              # project's own folder, and add the languages found on disk to the project's list; each one change.
              "point-resource", "add-locales",
              # Regional English files found in a folder no resource reads: add a file set for that folder and
              # the found languages in one change (one backup run, one Undo).
              "add-folder-set",
              # What the product is and who uses it, sent in every translation request (``context``).
              "set-app-description", "set-app-audience",
              # A website project: the catalogs a translation run skips (resource ``exclude_catalogs``).
              "set-catalog-scope",
              # Setup > Languages: a person settles which file is THE language list when the project's files compete
              # (one file per ambiguity, one per line); stored as the project's explicit ``locale_lists``.
              "set-locale-lists")
# The context ops -> the part of ``context`` each one sets.
CONTEXT_OPS = {"set-app-description": "description", "set-app-audience": "audience"}
# Variety ops that change which bare texts count as written in the base: they need Allow Changes and
# write outdate_variety level rows when they take effect (Design 6, 6b). Task 12 adds two:
# set-variety-enabled, because turning a language back on puts a base switched while it was off into
# force (the rows are written then), and convert-language-name, which sets the base and written_in.
VARIETY_SWITCH_OPS = ("set-variety-base", "set-variety-written-in", "set-variety-enabled", "convert-language-name")
# Variety list ops -> (list name in the varieties block, add or remove, many).
_VARIETY_LISTS = {
    "add-keep-base": ("keep_base_keys", "add", False), "remove-keep-base": ("keep_base_keys", "remove", False),
    "add-keep-base-many": ("keep_base_keys", "add", True),
    "add-variety-phrase": ("protected_phrases", "add", False),
    "remove-variety-phrase": ("protected_phrases", "remove", False),
    "add-variety-phrase-many": ("protected_phrases", "add", True),
}
# The on and off words of the switch ops.
_SWITCH = {"on": True, "off": False}
# Tones a screen offers per language (plan 4.5 "Tone"); "" in a set-register value means "Not set".
REGISTERS = ("formal", "informal")
# The english-variants actions: switch the rules on or off, or add and remove one pattern or phrase.
VARIANT_ACTIONS = ("enable", "disable", "add-keep", "remove-keep", "add-phrase", "remove-phrase",
                   # Many at once (one process for thousands of entries); the text after the colon is the
                   # list, or "-" to read it from standard input (a command line cannot hold thousands).
                   "add-keep-many", "add-phrase-many")
# The value that makes a many-action read its list from standard input.
STDIN_LIST = "-"
# Longest single entry a many-action keeps; a longer line is skipped and counted, not stored.
_MAX_ENTRY = 200


def _offered_names() -> dict[str, tuple[str, ...]]:
    """Languages whose bare tag does not say which variety, with the names the old picker offered.

    Task 12 moved the table into ``hub/variants/varieties.json`` (``offered_names``), the one place
    the variety data lives; ``projconf show`` still sends it as ``config.varieties`` and Convert
    (Design 10) reads it to recognize an old name.
    """
    from hub.variants import varieties  # noqa: PLC0415 - the one table of varieties

    return {code: row.offered_names for code, row in varieties.table().items() if row.offered_names}


# Kept as a module name for readers of the old table; filled from varieties.json at import.
VARIETIES = _offered_names()
# Longest language name a screen or the CLI may store (it goes inside the prompt's first sentence).
_MAX_NAME = 60

# Document schema ids, one place each.
VIEW_SCHEMA = "project-config.v1"
CHANGE_SCHEMA = "project-config-change.v1"
SAVE_SCHEMA = "project-config-save.v1"
# The refusal ids of the contracts; their English text is in projconf.json.
NOT_APPROVED = "projconf.refused.not_approved"
PROTECTED = "projconf.refused.protected"
INVALID = "projconf.refused.invalid_value"
UNREADABLE = "projconf.refused.unreadable"
CHANGED = "projconf.refused.changed"
NO_DIGEST = "projconf.refused.no_digest"
NO_BACKUP = "projconf.refused.no_backup"
# The backup run prefix of Save to Project (the backup list names the kind of write).
SAVE_RUN_PREFIX = "projconf-save"
# The label of the tool's own settings copy in a save's backup (a file outside the project).
HUB_COPY_LABEL = "hub-config"
# The backup run prefix of a change to the tool's copy that the screen offers Undo for.
CHANGE_RUN_PREFIX = "projconf-change"
# Changes that run on their click with Undo instead of a question (UI plan 6b and 9.8): they change only the
# tool's copy of the settings, so a whole-file backup of that copy takes them back exactly.
# add-resource and add-resources joined them (plan 9.8): Add to Settings and Add All asked first although the
# change is the same kind of tool-copy edit.
UNDO_CHANGE_OPS = ("remove-locale", "add-resource", "add-resources", "point-resource", "add-locales",
                   "add-folder-set", "set-locale-lists",
                   # Use This File takes the other English sets off the list, so it can be taken back too.
                   "set-source")
# The project's level history (project-relative), which a save that marks texts outdated appends to.
SAVE_LEVELS = f"{STATE_FOLDER}/{LEVELS_FILE}"
# The parts of a settings file these commands change. A save replaces only
# these, so every other key of the project's file survives.
MANAGED = ("locales", "resources", "dnt_terms", "english_only",
           # Plan step 8: the project choices the new ops change (glossary is a reserved key, stored as is).
           "parity_exceptions", "identical_allowed", "register", "language_names", "english_variants",
           "glossary",
           # WS27 task 11: the regional variety settings.
           "varieties",
           # UI plan 9.6: the project's own steps after a translation run.
           "after_run",
           # The product description and audience of every translation request.
           "context",
           # Legacy import: English texts allowed to stay the same (by value), and the key classes whose English
           # echo is right; both are written by ``legacy_import`` and must reach the project on Save to Project.
           "identical_allowed_values", "echo_key_patterns",
           # The project's own language lists (explicit override of detection), written by set-locale-lists.
           "locale_lists")
# Managed keys an op can remove entirely (no rule left): absent from the copy means removed on save.
# ``context`` too: clearing the description and audience removes the key, and the save must remove it as well.
_REMOVABLE = ("register", "context")


def configure(parser) -> None:
    """The folder, then show, change or save."""
    parser.add_argument("folder", help=t("projconf.opt.folder"))
    actions = parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    show = actions.add_parser("show", help=t("projconf.show.help"))
    show.add_argument("--json", action="store_true", help=t("projconf.opt.json"))
    change = actions.add_parser("change", help=t("projconf.change.help"))
    change.add_argument("--op", required=True, choices=CHANGE_OPS, help=t("projconf.opt.op"))
    change.add_argument("--value", required=True, help=t("projconf.opt.value"))
    change.add_argument("--json", action="store_true", help=t("projconf.opt.json"))
    # Read-only preview of the change: the same op on an in-memory copy, with nothing written and no backup.
    change.add_argument("--dry-run", dest="dry_run", action="store_true", help=t("projconf.opt.dry_run"))
    # Where an undoable change keeps its backup (default under LOCALAPPDATA, where restore looks).
    change.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("projconf.opt.backup_root"))
    save = actions.add_parser("save", help=t("projconf.save.help"))
    # Exactly one of the two: a save without a flag must not write into the project.
    mode = save.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true", help=t("projconf.opt.preview"))
    mode.add_argument("--apply", action="store_true", help=t("projconf.opt.apply"))
    save.add_argument("--json", action="store_true", help=t("projconf.opt.json"))
    # Where the save's backup goes (default under LOCALAPPDATA, where restore looks); tests pass a temp folder.
    save.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                      help=t("projconf.opt.backup_root"))
    # The one-click fix of literal manifest text: a preview (the diff), then the approved write.
    text = actions.add_parser("manifest-text", help=t("projconf.manifest_text.help"))
    text_mode = text.add_mutually_exclusive_group(required=True)
    text_mode.add_argument("--preview", action="store_true", help=t("projconf.opt.preview"))
    text_mode.add_argument("--apply", action="store_true", help=t("projconf.opt.apply"))
    # The digest of the preview the owner saw: required with --apply, and a write of any other plan is refused,
    # so the files that change are always the ones that were shown.
    text.add_argument("--expect", metavar="DIGEST", default=None, help=t("projconf.opt.expect"))
    text.add_argument("--json", action="store_true", help=t("projconf.opt.json"))


# ---- what is on disk and in the tool's data folder -----------------------------------


@dataclass
class _State:
    """Everything the three actions read about one folder."""

    folder: Path
    hub: Path
    entry: registry.RegisteredProject | None
    # The project's settings file, or None.
    file: Path | None = None
    # Parsed contents of that file and of the tool's copy; None when absent.
    saved: dict | None = None
    held: dict | None = None
    # True when either of the two exists and cannot be used.
    unreadable: bool = False
    # The tool's copy when it is the damaged one; None when the project's file is (or nothing is).
    damaged_copy: Path | None = None
    # What is wrong with the damaged file (``_problem``); empty when nothing is.
    problem: dict = field(default_factory=dict)

    @property
    def name(self) -> str:
        """The registry name, or the one the folder would be registered under."""
        return self.entry.name if self.entry else _safe_name(self.folder.name)


def _safe_name(text: str) -> str:
    """A registry name made from a folder name (spaces and other characters become ``_``)."""
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", text).replace("..", "_").strip("._-")
    # A folder named only with other characters leaves nothing to use.
    return name if registry.valid_name(name) else "project"


def _entry_for(hub: Path, folder: Path) -> registry.RegisteredProject | None:
    """The registry entry of *folder*, matched by path (two projects may share a folder name)."""
    wanted = str(folder).casefold()
    return next((p for p in registry.load(hub) if str(p.path.resolve()).casefold() == wanted), None)


def _read_config(path: Path, name: str, label: str) -> dict | None:
    """A settings file that also passes the schema; None when absent; raises when unusable."""
    data = read_object(path, label=label)
    # Valid JSON that the audit would refuse is as unusable as damaged JSON.
    if data is not None:
        project_config.parse(data, name, label=label)
    return data


def _load(hub: Path, folder: Path) -> _State:
    """Read the registry entry, the project's file and the tool's copy."""
    state = _State(folder, hub, _entry_for(hub, folder))
    state.file = project_config.config_path(folder)
    # Set only once the project's own file was read, so a failure says which of the two is damaged.
    copy_read = None
    try:
        if state.file is not None:
            state.saved = _read_config(state.file, state.name, _relative(state, state.file))
        # Only a registered folder has a copy: an unregistered one must not
        # pick up the copy of another project with the same folder name.
        if state.entry is not None:
            copy_read = paths.hub_config_file(hub, state.entry.name)
            state.held = _read_config(copy_read, state.name, copy_read.name)
            _refresh_stale_copy(state)
    except (JsonFileError, project_config.ConfigError) as exc:
        state.unreadable = True
        state.damaged_copy = copy_read
        state.problem = _problem(exc)
    return state


def _refresh_stale_copy(state: _State) -> None:
    """Fill the tool's copy with the parts of the project's file it does not mention and never removed.

    Bug fixed: a copy made before the project's file existed (from the detected files) lacked the tones and
    language names the file holds. A removable part absent from the copy used to mean "the person removed it",
    so Save to Project listed the tones as removed and the Languages screen offered "1 change is not saved yet"
    although nobody changed anything. A removal is now recorded by name (``_mark_removals``), so every other
    absent part is the file's own and is copied in memory here (nothing is written to disk).
    """
    if state.saved is None or state.held is None:
        return
    removed = _removed(state.held)
    for key in MANAGED:
        if key not in state.held and key in state.saved and key not in removed:
            state.held[key] = copy.deepcopy(state.saved[key])


# The copy's own record of the removable parts the person removed (never written to the project's file).
REMOVED_KEY = "removed_keys"


def _removed(data: Mapping) -> list[str]:
    """The removable parts the copy records as removed by the person."""
    raw = data.get(REMOVED_KEY)
    return [k for k in raw if k in _REMOVABLE] if isinstance(raw, list) else []


def _mark_removals(data: dict, saved: dict | None) -> None:
    """Record, by name, each removable part an op removed from a project that has the part in its file.

    A part merely absent from a copy is not a removal (an older copy never held it), so the removal must be
    told apart: it is listed under ``removed_keys`` and a part that is back is taken off the list again.
    """
    removed = [k for k in _REMOVABLE if k not in data and (k in _removed(data) or (saved is not None and k in saved))]
    if removed:
        data[REMOVED_KEY] = removed
    else:
        data.pop(REMOVED_KEY, None)


def _problem(exc: JsonFileError | project_config.ConfigError) -> dict:
    """``{problems, line, column}`` of a settings file that cannot be used.

    A schema refusal lists every problem and has no line (the checks run on
    the parsed object); ``line`` and ``column`` are present only when the
    JSON reader gave them, so no screen ever marks a guessed line.
    """
    if isinstance(exc, project_config.ConfigError):
        return {"problems": list(exc.problems)}
    out: dict = {"problems": [exc.detail] if exc.detail else []}
    # Both come from the same parser answer, so they are present or absent together.
    if exc.line is not None:
        out.update(line=exc.line, column=exc.column)
    return out


def _relative(state: _State, path: Path) -> str:
    """A project-relative path with forward slashes (documents hold no absolute path but ``error.copy_path``)."""
    return path.relative_to(state.folder).as_posix()


# ---- detection ---------------------------------------------------------------------


def _detected(folder: Path) -> list[detect.Detected]:
    """The catalog sets on disk: those with translations and the manifest beside them, else the English-only ones."""
    found = detect.detect(folder)
    for item, name in zip(found, detect._resource_names(found)):
        item.name = name
    # Fix: the manifest without translations was dropped here too (detect.kept says why).
    # An English-only project still needs its sets listed, so a first language can be added.
    return detect.kept(found) or found


def _resource_entry(item: detect.Detected) -> dict:
    """One detected set as a settings-file resource (without a language list)."""
    # Page texts (saropa.com) name their English by the "catalogs" glob; every other set by its "source" file.
    entry: dict = {"name": item.name, "adapter": item.adapter, **detect.resource_fields(item),
                   "pattern": item.pattern}
    spelled = {hub: tag for hub, tag in item.locales.items() if hub != tag}
    # Only recorded where the file spelling differs from the hub's tag.
    if spelled:
        entry["file_tags"] = spelled
    return entry


def _detected_config(name: str, found: list[detect.Detected], folder: Path | None = None) -> dict:
    """The settings detection proposes; for English-only sets, a shell with no language yet.

    *folder* lets saropa.com's page texts bring the site's own do-not-translate names.
    """
    built = detect.build_config(name, found, folder)
    if built is not None:
        return built
    return {"schema": project_config.SCHEMA, "name": name, "locales": [],
            "resources": [_resource_entry(d) for d in found]}


def _working(state: _State, found: list[detect.Detected]) -> dict:
    """The settings in force: the tool's copy, else the project file, else the detected ones."""
    data = state.held if state.held is not None else state.saved
    return copy.deepcopy(data) if data is not None else _detected_config(state.name, found, state.folder)


def _default_languages(hub: Path) -> list[str]:
    """The default languages for new projects (settings row B2, ``shared.languages``); [] when unreadable."""
    # Imported on use: only a project with no language list of its own needs the shared settings.
    from hub import settings as hub_settings  # noqa: PLC0415

    try:
        value = hub_settings.stored_section(hub, "languages")
    except hub_settings.SettingsError:
        # A damaged settings file proposes nothing rather than stopping the project view.
        return []
    return [str(tag) for tag in value] if isinstance(value, list) else []


def _seeded(state: _State, found: list[detect.Detected], data: dict) -> bool:
    """Start a new project's empty language list from the default languages (UI plan 9.5); True when done.

    Only a project with nothing saved anywhere (no tool copy, no project
    file), translation files found on disk and no language among them gets
    the defaults: any list of its own, even one found in its files, wins.
    Each default goes through the same add as a picked language, so file
    spellings follow the project's format; English (the source) and tags
    the tool does not know are skipped.
    """
    # A saved or held list, or one found in the files, is the project's own choice.
    if state.held is not None or state.saved is not None or not found or data.get("locales"):
        return False
    for tag in _default_languages(state.hub):
        # English is the source language of every project, never a target.
        if fold(tag) == "en":
            continue
        try:
            _add_locale(data, tag, found)
        except _Invalid:
            # A tag no table knows is left out instead of refusing the whole list.
            continue
    return bool(data.get("locales"))


# ---- the view ------------------------------------------------------------------------


def _language(tag: str) -> str:
    """The English name of *tag*; the tag itself when no table knows it."""
    known = next((name for key, name in LANGUAGE_NAMES.items() if fold(key) == fold(tag)), None)
    if known:
        return known
    try:
        return languages.name(tag)
    except languages.UnknownLanguage:
        return tag


def _keys(data: Mapping) -> list[str]:
    """The ``english_only`` key patterns, each once, in file order."""
    return list(dict.fromkeys(item["key"] for item in data.get("english_only", [])))


def _sources(data: Mapping) -> list[str]:
    """The English files of the settings, in resource order (a page-texts set by its catalogs glob)."""
    return [r.get("source") or _catalogs_glob(r) or r.get("pattern") or r["name"] for r in data.get("resources", [])]


def _catalogs_glob(resource: Mapping) -> str | None:
    """The first ``catalogs`` glob of a page-texts resource (saropa.com), else None.

    Detection names a page-texts set by that glob (``Detected.source``), so
    comparing it with a resource tells whether the settings already list the set.
    """
    raw = resource.get("catalogs")
    # One glob or a list of them (the adapter accepts both); the first names the set.
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list) and raw and isinstance(raw[0], str):
        return raw[0]
    return None


def _page_counts(folder: Path, item: detect.Detected) -> dict:
    """``{"pages", "texts"}`` of a page-texts set: catalog files and distinct texts over them.

    Setup > Languages says "Page texts: 42 pages, 19,535 texts", so the owner
    sees that the tool read the whole site. A text used on several pages counts
    once, as the run translates it once. An unreadable catalog is left out of
    the count; the project check reports it.
    """
    pages = 0
    keys: set[str] = set()
    for path in sorted(folder.glob(item.source)):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        # Only an object is a catalog; anything else is not counted.
        if isinstance(data, dict):
            pages += 1
            keys.update(data)
    return {"pages": pages, "texts": len(keys)}


def _plain_rule(rule: object) -> str | None:
    """The one locale of a register rule a screen made (value and one locale only), else None."""
    # Rules written by hand (a key or resource scope, several locales) are kept and never shown as a pick.
    if (isinstance(rule, Mapping) and set(rule) == {"value", "locales"} and isinstance(rule["locales"], list)
            and len(rule["locales"]) == 1 and isinstance(rule["locales"][0], str)):
        return rule["locales"][0]
    return None


def _register_view(data: Mapping) -> tuple[dict[str, str], str | None]:
    """``(tone per language, tone for every text)`` as the screen shows them (plan 4.5 "Tone")."""
    register = data.get("register")
    # The plain form is one tone for every string of the project.
    if isinstance(register, str):
        return {}, register
    per: dict[str, str] = {}
    general = None
    for rule in register if isinstance(register, list) else []:
        tag = _plain_rule(rule)
        if tag is not None:
            per[tag] = rule["value"]
        # A rule with no scope at all is the tone for every text (the first of them, as written).
        elif isinstance(rule, Mapping) and set(rule) == {"value"} and general is None:
            general = rule["value"]
    return per, general


def _variants_view(data: Mapping) -> dict:
    """The ``english_variants`` choices with their defaults filled in (plan 4.5 English variants row)."""
    raw = data.get("english_variants") if isinstance(data.get("english_variants"), Mapping) else {}
    return {"enabled": raw.get("enabled", True) is not False, "keep_us_keys": list(raw.get("keep_us_keys", [])),
            "protected_phrases": list(raw.get("protected_phrases", []))}


def _glossary_view(data: Mapping) -> list[dict]:
    """The project's glossary entries, each with its term, translations and note (reserved key)."""
    rows = data.get("glossary") if isinstance(data.get("glossary"), list) else []
    return [{"term": r.get("term", ""), "translations": dict(r.get("translations") or {}), "note": r.get("note", "")}
            for r in rows if isinstance(r, Mapping)]


def _varieties(listed: list[str]) -> dict[str, list[str]]:
    """For each listed language whose tag alone is ambiguous, the variety names a screen offers."""
    # Only the bare tag is ambiguous: pt-BR already says which Portuguese.
    return {tag: list(VARIETIES[fold(tag)]) for tag in listed if fold(tag) in VARIETIES}


def _variety_settings_view(folder: Path, name: str, data: Mapping) -> dict:
    """Per language with varieties that the project lists: base, default, choices, tags and written-in.

    The written-in detection reads the bare catalog (read only, no model);
    settings that do not parse send each language's stored choices only.
    """
    from hub.variants import varieties  # noqa: PLC0415

    listed = list(data.get("locales", []))
    project = settings_rows.settings_view(folder, data, name)
    blocks = data.get("varieties") if isinstance(data.get("varieties"), Mapping) else {}
    out: dict = {}
    for code, row in varieties.table().items():
        tags = [tag for tag in listed if language_of(tag) == code]
        # English follows english_variants, and a language the project does not list has nothing to choose.
        if code == varieties.ENGLISH or not tags:
            continue
        block = blocks.get(code) if isinstance(blocks.get(code), Mapping) else {}
        view = {"base": block.get("base") or (varieties.base_for(project.config, code) if project else row.default_base),
                "explicit": bool(block.get("base")), "default": row.default_base,
                "choices": list(row.allowed_bases()), "varieties": list(row.varieties),
                "listed": tags, "bare_listed": any(fold(tag) == code for tag in tags),
                "active": bool(project and varieties.active(project.config, code)),
                "adapt": bool(block.get("adapt", False)), "enabled": block.get("enabled", True) is not False,
                "keep_base_keys": list(block.get("keep_base_keys", [])),
                "protected_phrases": list(block.get("protected_phrases", [])),
                "written_in": {"configured": block.get("written_in"), "value": block.get("written_in"),
                               "result": None, "source": None, "name": None, "evidence": {}},
                # Task 12 (Design 10): an old variety name on the bare tag, with what Convert would write.
                "name": name_conversion(data, code)}
        # Detection needs parsed settings and a bare catalog; without them the evidence stays empty.
        if project is not None and view["bare_listed"]:
            found = varieties.detect_written_in(project, code)
            view["written_in"].update(result=found.result, source=found.source, name=found.name,
                                      evidence=dict(found.evidence),
                                      value=varieties.written_in(project.config, code, found))
        out[code] = view
    return out


def _resources_view(data: Mapping) -> list[dict]:
    """``{name, adapter, source, pattern}`` of each resource in force that names its language files.

    Fix: the extension told changed translation files apart by detection alone, which knows only the
    layouts it can guess from file names. Sets listed by hand (``strings.en.json`` beside
    ``strings.fr.json``, ``locales/{file_tag}/cli.json``) were missed, so Finish said every
    translation file matched the last commit while Git showed them changed.
    """
    rows = data.get("resources")
    out: list[dict] = []
    # Hand-edited settings can hold a non-list or a non-object row; the view must still answer.
    for row in rows if isinstance(rows, list) else []:
        # Without a pattern no language file can be named, so there is nothing to match.
        if not isinstance(row, Mapping) or not isinstance(row.get("pattern"), str):
            continue
        source = row.get("source")
        view = {"name": str(row.get("name") or ""), "adapter": str(row.get("adapter") or ""),
                # Some formats keep English elsewhere and name no source file.
                "source": source if isinstance(source, str) else "", "pattern": row["pattern"]}
        glob = _catalogs_glob(row)
        # Page texts (saropa.com) name their English by a glob; Commit offers each language's made-by file too.
        if glob is not None:
            view["catalogs"] = glob
        out.append(view)
    return out


def _empty_config() -> dict:
    """The ``config`` block with nothing in it (unreadable settings, or nothing found)."""
    return {"locales": [], "dnt_terms": [], "english_only": [], "language_names": {}, "register": {},
            "register_all": None, "register_languages": {}, "register_missing": {},
            "register_max": tones.MAX_TONE, "english_variants": _variants_view({}),
            "parity_exceptions": [],
            "identical_allowed": [], "glossary": [], "varieties": {},
            # WS27 task 11: per-language variety settings and per-resource fallback (additive).
            "variety_settings": {}, "variety_fallback": [],
            # The translation files of the settings in force (Translate > Finish lists changes by these).
            "resources": [],
            # UI plan 9.5: nothing shown, so nothing came from the default languages.
            "locales_from_defaults": False}


def _candidates(data: Mapping, found: list[detect.Detected]) -> list[dict]:
    """The possible English files when there is more than one set; exactly one is ``likely``."""
    # The manifest is a companion of the code's texts, never an alternative to them: choosing it
    # as "the English file" would drop the bundle, so it is not offered.
    found = [d for d in found if not detect.widened(d)]
    # Fix: English files inside dependency, example, build or test-data folders (for example
    # dependency_overrides/arb_translate/example_l10n/app_en.arb) were offered as a second English set, so a
    # project with one real set got a "Two sets of English files" warning. The folder list lives in
    # project_config.vendored (also used by the setup check), so it is not repeated here.
    found = [d for d in found if vendored.vendored_part(d.source) is None]
    # One set (or none) leaves nothing to choose; after the filter above a lone real set ends the warning.
    if len(found) < 2:
        return []
    used = set(_sources(data))
    # Prefer a file the settings already use, then the one with the most languages;
    # max keeps the first of equals, which is walk order.
    best = max(found, key=lambda d: (d.source in used, len(d.locales)))
    # ``reason`` says why the marked file is in use, so the card can state it plainly instead of guessing:
    # "settings" when the project's settings already name it, else "languages" (it holds the most languages).
    return [{"file": d.source, "likely": d is best,
             "reason": ("settings" if d.source in used else "languages") if d is best else ""} for d in found]


def unlisted(data: Mapping, found: list[detect.Detected]) -> list[detect.Detected]:
    """Manifest sets on disk that the settings do not list (``add-resource`` adds one).

    Shown, never added silently: the project's settings change only by the
    owner's choice (``detect.unlisted`` says why they can be missing).
    """
    return detect.unlisted(found, _sources(data))


def _approved(state: _State) -> bool:
    """True when the owner approved writing into this folder and it is not protected (D30)."""
    return bool(state.entry and state.entry.migration_approved) and not _target_paths().is_protected(state.folder)


def _reason(key: str) -> dict:
    """One refusal: the stable id and its text."""
    return {"reason_key": key, "reason": t(key)}


def _view_error(state: _State) -> dict | None:
    """The view's ``error``: the refusal, what is wrong where, and the tool's copy's path when that copy is damaged."""
    if not state.unreadable:
        return None
    error = {**_reason(UNREADABLE), **state.problem}
    # The one absolute path in the document: the copy lives outside the project, and a screen opens it.
    if state.damaged_copy is not None:
        error["copy_path"] = str(state.damaged_copy)
    return error


def _view(state: _State) -> dict:
    """The ``project-config.v1`` document."""
    doc: dict = {
        "schema": VIEW_SCHEMA,
        "error": _view_error(state),
        # The name the background helper's jobs go by, which can differ from the folder name.
        "registered_name": state.entry.name if state.entry else None,
        "saved": {"exists": state.file is not None,
                  "file": _relative(state, state.file) if state.file else None,
                  "in_hub": state.entry is not None
                  and paths.hub_config_file(state.hub, state.entry.name).is_file()},
        "detected": {"locales": [], "resources": [], "candidates": [], "unlisted": []},
        "config": _empty_config(),
        "names": {},
        # Filled beside "names" below; empty for unreadable settings, so every document has the same keys.
        "plural_checks": {},
        "available": sorted(({"locale": tag, "name": name} for tag, name in LANGUAGE_NAMES.items()),
                            key=lambda row: row["name"]),
        "disagreements": [],
        "approved": _approved(state),
    }
    # Unreadable settings: show nothing rather than detected values that look like the saved ones.
    if state.unreadable:
        return doc
    found = _detected(state.folder)
    data = _working(state, found)
    # UI plan 9.5: a project with no list of its own is shown starting from the default languages.
    from_defaults = _seeded(state, found, data)
    on_disk = sorted({tag for d in found for tag in d.locales})
    listed = list(data.get("locales", []))
    doc["detected"] = {
        "locales": on_disk,
        "resources": [_detected_view(state.folder, d) for d in found],
        "candidates": _candidates(data, found),
        # Each with the step that adds it, so the CLI reader is told what to do next.
        "unlisted": [{"file": d.source, "adapter": d.adapter, "locales": list(d.locales),
                      "next": t("projconf.unlisted.next", folder=str(state.folder), file=d.source)}
                     for d in unlisted(data, found)],
    }
    per_language, general = _register_view(data)
    doc["config"] = {"locales": listed, "dnt_terms": list(data.get("dnt_terms", [])), "english_only": _keys(data),
                     # Plan step 8: the project choices shown on Overview, Problems, Review and Translate.
                     "language_names": dict(data.get("language_names") or {}), "register": per_language,
                     "register_all": general,
                     # Each listed language's tone in force and where it comes from (own, base language,
                     # whole project or none), with its default, so no language is silently without a tone.
                     "register_languages": tones.languages_view(data),
                     # What Fill Missing Tones would write ({tag: default}), and the longest tone a screen may send.
                     "register_missing": tones.missing(data), "register_max": tones.MAX_TONE,
                     "english_variants": _variants_view(data),
                     "parity_exceptions": list(dict.fromkeys(i.get("key", "")
                                                             for i in data.get("parity_exceptions", []))),
                     "identical_allowed": list(dict.fromkeys(i.get("key", "")
                                                             for i in data.get("identical_allowed", []))),
                     "glossary": _glossary_view(data), "varieties": _varieties(listed),
                     # WS27 task 11 (Design 8): what the Overview row and the Translate card need.
                     "variety_settings": _variety_settings_view(state.folder, state.name, data),
                     "variety_fallback": settings_rows.fallback_view(data),
                     "resources": _resources_view(data),
                     # UI plan 9.5 (additive): true while the list is the defaults, not yet kept for the
                     # project; a screen says "From your default languages" and Keep sends
                     # use-default-languages (any other language change keeps it too).
                     "locales_from_defaults": from_defaults,
                     # Additive: the product description and audience, with a suggestion from the project's
                     # files while no description is set (set-app-description, set-app-audience).
                     "context": _context_view(state.folder, data)}
    # Where the settings spell a language differently in file names, so the extension can tie a changed file
    # to the language a run wrote (its automatic commit takes only those). Left out when no spelling differs.
    spellings = _file_spellings(data)
    if spellings:
        doc["config"]["file_tags"] = spellings
    doc["names"] = {tag: _language(tag) for tag in sorted(set(on_disk) | set(listed))}
    # Setup > Languages says per language whether its plural and ordinal forms are checked. Read from the
    # same tables the checks use, so the screen can never claim a check the validator skips.
    doc["plural_checks"] = {tag: _plural_checks(tag) for tag in doc["names"]}
    # Nothing detected (formats added by hand) says nothing about which languages exist.
    if found:
        disk, wanted = {fold(x) for x in on_disk}, {fold(x) for x in listed}
        doc["disagreements"] = (
            [{"kind": "on_disk_not_listed", "locale": x} for x in on_disk if fold(x) not in wanted]
            + [{"kind": "listed_not_on_disk", "locale": x} for x in listed if fold(x) not in disk])
    return doc


def _detected_view(folder: Path, item: detect.Detected) -> dict:
    """One detected set as the view sends it; page texts also with their glob and page and text counts."""
    view = {"name": item.name, "adapter": item.adapter, "source": item.source, "pattern": item.pattern,
            "locales": list(item.locales)}
    # Page texts (saropa.com): Setup > Languages names them with their folder and counts, not as one file.
    if item.catalogs:
        view.update(catalogs=item.source, **_page_counts(folder, item))
    return view


def _plural_checks(tag: str) -> dict[str, bool]:
    """``{plural, ordinal}`` for *tag*: whether plural and ordinal blocks are checked for it.

    Only the two validation checks are sent. ``ordinal_wording`` is prompt wording, not a check, so a
    screen must not show its absence as a gap. ``flutter`` is left out: test_locale_list_sync keeps it
    present for every offered language, so it never differs from ``plural`` there.
    """
    checks = cldr_plurals.locale_checks(tag)
    return {"plural": checks.plural, "ordinal": checks.ordinal}


def _file_spellings(data: Mapping) -> dict[str, list[str]]:
    """``{hub tag: [file tags]}`` from every resource's ``file_tags``, only where the two differ."""
    found: dict[str, set[str]] = {}
    resources = data.get("resources")
    # Fix: hand-edited settings can hold a non-list here; the view must still answer, and the
    # settings check reports the damage, so nothing is read from it.
    if not isinstance(resources, list):
        return {}
    for resource in resources:
        # A non-mapping entry has no file_tags to read (and no .get): the settings check reports it.
        if not isinstance(resource, Mapping):
            continue
        tags = resource.get("file_tags")
        # A malformed file_tags is the adapter's error to report; nothing to read here.
        if not isinstance(tags, Mapping):
            continue
        for hub, tag in tags.items():
            # Only a real, different spelling: an empty file tag names no file, and the same tag adds nothing.
            if isinstance(tag, str) and tag and tag != hub:
                found.setdefault(str(hub), set()).add(tag)
    return {hub: sorted(tags) for hub, tags in sorted(found.items())}


# ---- changes -------------------------------------------------------------------------


class _Invalid(ValueError):
    """The value cannot be used for this change."""


class _Refused(_Invalid):
    """The value cannot be used, and the refusal has its own plain sentence (*key* with *params*).

    Why: the generic "This value cannot be used" does not tell a person which file to edit; a language-list
    choice that detection still cannot settle must name that file (the refusal says what to do and where).
    """

    def __init__(self, key: str, **params: str) -> None:
        super().__init__(key)
        self.key = key
        self.params = params


def _file_tag(resource: Mapping, locale: str, found: list[detect.Detected]) -> str:
    """How *resource*'s files spell *locale*: as found on disk, else by the format's convention."""
    for item in found:
        # A page-texts set (saropa.com) is named by its catalogs glob, every other set by its English file.
        if item.source == (resource.get("source") or _catalogs_glob(resource)):
            for tag, spelled in item.locales.items():
                if fold(tag) == fold(locale):
                    return spelled
    # No file shows it: the format's own convention (one definition, shared with detection).
    return detect.convention_tag(str(resource.get("adapter") or ""), locale)


def _add_locale(data: dict, value: str, found: list[detect.Detected]) -> None:
    """Add a language picked from the list, or one found on disk."""
    # The tool's spelling of the tag wins over the caller's letter case.
    offered = list(LANGUAGE_NAMES) + [tag for d in found for tag in d.locales]
    locale = next((tag for tag in offered if fold(tag) == fold(value)), None)
    if locale is None:
        raise _Invalid(value)
    if any(fold(tag) == fold(locale) for tag in data.get("locales", [])):
        return
    data["locales"] = [*data.get("locales", []), locale]
    for resource in data.get("resources", []):
        # A set whose list was chosen for it alone (a folder of regional files) must not gain the language: that
        # would make stray files in its folder.
        if resource.get("locales_fixed") is True:
            continue
        # A resource with its own list would otherwise silently skip the new language.
        if "locales" in resource:
            resource["locales"] = [*resource["locales"], locale]
        spelled = _file_tag(resource, locale, found)
        if spelled != locale:
            resource["file_tags"] = {**resource.get("file_tags", {}), locale: spelled}


def _point_resource(data: dict, value: str, found: list[detect.Detected]) -> None:
    """``NAME=FILE``: move the settings resource NAME to the detected set whose English file is FILE.

    Only a resource whose English file sits in a vendored, example or build folder may be moved, and only to a
    set outside such folders, in the same format, that no other resource already uses. Anything else is refused
    (nothing changes), so the op cannot be turned into a general "edit any path". The resource keeps its name and
    every other setting; its language list is untouched (a later check offers the languages found there).
    """
    name, sep, wanted = value.partition("=")
    name, wanted = name.strip(), wanted.strip().replace("\\", "/")
    resource = next((r for r in data.get("resources", []) if r.get("name") == name), None)
    # Without "=" or a known resource there is nothing to move.
    if not sep or resource is None or not isinstance(resource.get("source"), str):
        raise _Invalid(value)
    # Only a resource in a vendored folder is a mistake this op corrects.
    if vendored.vendored_part(resource["source"]) is None:
        raise _Invalid(value)
    target = next((d for d in found if d.source == wanted), None)
    # The target must be a set detection found, in the same format, outside vendored folders.
    if (target is None or target.adapter != resource.get("adapter") or target.catalogs
            or vendored.vendored_part(target.source) is not None):
        raise _Invalid(value)
    # Two resources may not read one file: the schema would accept it and the check would count every text twice.
    if any(r is not resource and r.get("source") == target.source for r in data.get("resources", [])):
        raise _Invalid(value)
    resource["source"], resource["pattern"] = target.source, target.pattern
    # File spellings of the old folder do not apply to the new one; the new files' own spelling is recorded.
    resource.pop("file_tags", None)
    spelled = {loc: _file_tag(resource, loc, [target]) for loc in data.get("locales", [])}
    spelled = {loc: tag for loc, tag in spelled.items() if tag != loc}
    if spelled:
        resource["file_tags"] = spelled


def _remove_locale(data: dict, value: str) -> None:
    """Remove a language from the settings; its files stay on disk."""
    # Nothing to remove: leave the data as it is, so the answer is "already so".
    if not any(fold(tag) == fold(value) for tag in data.get("locales", [])):
        return
    data["locales"] = [tag for tag in data["locales"] if fold(tag) != fold(value)]
    for resource in data.get("resources", []):
        if "locales" in resource:
            resource["locales"] = [tag for tag in resource["locales"] if fold(tag) != fold(value)]


def _word(value: str) -> str:
    """A trimmed one-line word or key pattern."""
    text = value.strip()
    # Empty, or holding a line break or other control character: not a word or a key.
    if not text or not text.isprintable():
        raise _Invalid(value)
    return text


def _derive_set(folder: Path, value: str) -> detect.Detected:
    """The catalog set whose English file is *value* (project-relative); raises when it is none."""
    relative = value.strip().replace("\\", "/")
    path = folder / relative
    # Only a file inside the project: no absolute path and no ".." escape.
    if (not relative or Path(relative).is_absolute() or ".." in Path(relative).parts
            or not path.is_file() or not path.resolve().is_relative_to(folder)):
        raise _Invalid(value)
    for item in _detected(folder):
        # A page-texts set (saropa.com) answers for any of its catalogs: the person picks one page's file.
        if item.source == relative or (item.catalogs and PurePosixPath(relative).match(item.source)):
            return item
    # Not found by the walk (skipped or deep folder, or English alone): go by its name.
    parent = path.parent.relative_to(folder).as_posix()
    prefix_dir = "" if parent == "." else f"{parent}/"
    names = sorted(p.name for p in path.parent.iterdir() if p.is_file())
    name = path.name
    if name.endswith("_en.arb"):
        stem = name[:-len("en.arb")]
        adapter, pattern, found = "arb", stem + "{file_tag}.arb", detect._tags(names, stem, ".arb")
        label = stem.rstrip("_")
    # The manifest of the root, or of a subfolder that is itself an extension (as detection finds it).
    elif name == detect.MANIFEST_SOURCE and (not prefix_dir or detect._is_vscode_extension(path.parent)):
        adapter, pattern, label = "vscode_nls", "package.nls.{file_tag}.json", "manifest"
        found = detect._tags(names, "package.nls.", ".json")
    elif name == "bundle.l10n.json":
        adapter, pattern, label = "vscode_l10n_bundle", "bundle.l10n.{file_tag}.json", "bundle"
        found = detect._tags(names, "bundle.l10n.", ".json")
    elif name == "en.json":
        adapter = "vscode_en_json" if detect._is_vscode_extension(folder) else "web_json"
        pattern, label, found = "{file_tag}.json", path.parent.name or "strings", detect._tags(names, "", ".json")
    else:
        raise _Invalid(value)
    item = detect.Detected(adapter, relative, prefix_dir + pattern, found, label)
    item.name = detect._resource_names([item])[0]
    return item


def _text_keys(path: Path) -> set[tuple[str, ...]]:
    """The keys of the texts in the JSON or ARB file at *path*; empty when it is not one that can be read."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        # Unreadable, or not JSON (a code file): no claim that it holds the same texts.
        return set()

    def walk(node: object, at: tuple[str, ...]):
        """Each leaf's path; ARB ``@`` entries describe a text and are not one."""
        if not isinstance(node, dict):
            yield at
            return
        for key, child in node.items():
            if not key.startswith("@"):
                yield from walk(child, (*at, key))

    return set(walk(data, ())) if isinstance(data, dict) else set()


def _set_source(data: dict, value: str, folder: Path) -> None:
    """Make *value* the English file: it replaces the other English sets, and every other entry stays.

    Replaced are the entries that are rivals of the picked file: any other set detected on disk, a catalog holding
    mostly the same texts, and an entry whose English file is gone. The file's name alone decides nothing. A
    companion (the manifest, ``package.nls.json``) is never a rival. Fix: the list was cut to the picked file
    alone, so Use This File silently dropped the manifest and its texts stopped being checked.
    """
    item = _derive_set(folder, value)
    resources = data.get("resources", [])
    # Keep the entry already written for this file: it may carry settings detection cannot know.
    entry = next((r for r in resources if (r.get("source") or _catalogs_glob(r)) == item.source), None)
    # Picking a companion file replaces nothing: it is no alternative to the code's texts.
    replaces = not detect.widened(item)
    # Every set on disk counts, also one with no translation files yet (_detected leaves those out).
    detected = {d.source for d in detect.detect(folder) if not detect.widened(d)}

    def rival(resource: Mapping, source: str) -> bool:
        if not replaces or resource.get("adapter") in detect.WIDENED_ADAPTERS:
            return False
        # An English file alone (no translations) is not detected, so it is told by what it holds: another version
        # of the same English file shares most of its texts' keys. An unrelated file of the same name stays.
        if source in detected:
            return True
        held, chosen = _text_keys(folder / source), _text_keys(folder / item.source)
        return bool(held and chosen) and 2 * len(held & chosen) > min(len(held), len(chosen))

    def stays(resource: Mapping) -> bool:
        source = resource.get("source") or _catalogs_glob(resource)
        if source == item.source or rival(resource, source):
            return False
        # A glob (page texts) names no one file; a plain path that is gone would leave a broken entry.
        return not resource.get("source") or (folder / source).is_file()

    others = [r for r in resources if stays(r)]
    picked = entry or _resource_entry(item)
    taken = {r.get("name") for r in others}
    base, number = picked["name"], 2
    # Two resources may not share a name (the schema refuses it).
    while picked["name"] in taken:
        picked["name"], number = f"{base}_{number}", number + 1
    data["resources"] = [picked, *others]
    # The person's language list stays; only an empty one takes what the files show.
    if not data.get("locales"):
        data["locales"] = list(item.locales)


def _add_resource(data: dict, value: str, found: list[detect.Detected]) -> None:
    """Add a detected manifest set the settings leave out; it takes every language of the settings.

    Only a set ``unlisted`` names can be added, so a typo or a file that is
    not a manifest is refused rather than written into the settings.
    """
    relative = value.strip().replace("\\", "/")
    # Already listed: nothing to do, so the answer is "already so".
    if relative in set(_sources(data)):
        return
    item = next((d for d in unlisted(data, found) if d.source == relative), None)
    if item is None:
        raise _Invalid(value)
    entry = _resource_entry(item)
    taken = {r.get("name") for r in data.get("resources", [])}
    base, number = entry["name"], 2
    # Two resources may not share a name (the schema refuses it).
    while entry["name"] in taken:
        entry["name"], number = f"{base}_{number}", number + 1
    # Every language of the settings, each spelled as on disk or by VS Code's convention.
    spelled = {loc: _file_tag(entry, loc, found) for loc in data.get("locales", [])}
    spelled = {loc: tag for loc, tag in spelled.items() if tag != loc}
    # Only recorded where the file spelling differs from the hub's tag.
    if spelled:
        entry["file_tags"] = spelled
    else:
        entry.pop("file_tags", None)
    data["resources"] = [*data.get("resources", []), entry]


def _add_folder_set(data: dict, value: str, folder: Path) -> None:
    """``FOLDER``: add a file set for a folder of regional English files no resource reads, and those languages.

    Only a folder the tool itself reports as found and uncovered (``ondisk.folder_set``) is accepted, so a typo or
    any other path is refused rather than written into the settings. The set takes the file-name shape of what is
    on disk or of the project's own resources, and reads only the found languages: the project's other resources
    are given their current language list first, so the new languages are not also made in their folders.
    """
    config = project_config.parse(data, str(data.get("name") or "project"), label=NAME)
    spec = ondisk.folder_set(folder, config, value.strip())
    # Not found, already covered, or no file-name shape to copy: nothing to add.
    if spec is None:
        raise _Invalid(value)
    item = detect.Detected(spec.adapter, spec.source, spec.pattern, dict(spec.file_tags), spec.label, spec.catalogs)
    entry = _resource_entry(item)
    # The set's name: the detected naming rule, then the folder's own name, then a number, so two never clash.
    taken = {r.get("name") for r in data.get("resources", [])}
    base = detect._resource_names([item])[0]
    if base in taken and spec.folder:
        suffix = re.sub(r"[^A-Za-z0-9_.-]", "_", PurePosixPath(spec.folder).name).strip("._-")
        base = f"{base}_{suffix}" if suffix else base
    entry["name"], number = base, 2
    while entry["name"] in taken:
        entry["name"], number = f"{base}_{number}", number + 1
    # The new set reads only the found languages; every other set keeps the languages it had.
    previous = list(data.get("locales", []))
    if previous:
        for resource in data.get("resources", []):
            resource.setdefault("locales", list(previous))
    entry["locales"] = list(spec.locales)
    # The list belongs to this folder alone: a language added later is not appended to it (see _add_locale).
    entry["locales_fixed"] = True
    data["resources"] = [*data.get("resources", []), entry]
    have = {fold(x) for x in previous}
    data["locales"] = [*previous, *(tag for tag in spec.locales if fold(tag) not in have)]


def _pair(value: str) -> tuple[str, str]:
    """``TAG=TEXT`` split at the first ``=``; both trimmed (the text may be empty)."""
    tag, sep, text = value.partition("=")
    # Without "=" there is no way to tell the language from the text.
    if not sep or not tag.strip():
        raise _Invalid(value)
    return tag.strip(), text.strip()


def _listed(data: Mapping, tag: str) -> str:
    """The settings' own spelling of *tag*; refused when the project does not list that language."""
    found = next((x for x in data.get("locales", []) if fold(x) == fold(tag)), None)
    # A choice for a language the project does not translate would never apply and hide a typo.
    if found is None:
        raise _Invalid(tag)
    return found


def _set_language_name(data: dict, value: str) -> None:
    """``TAG=Name``: the variety the prompt names for a language; ``TAG=`` goes back to the tool's name."""
    tag, name = _pair(value)
    tag = _listed(data, tag)
    names = {k: v for k, v in (data.get("language_names") or {}).items() if fold(k) != fold(tag)}
    if name:
        # One printable line: the name goes inside the prompt's first sentence.
        if len(name) > _MAX_NAME or not name.isprintable():
            raise _Invalid(value)
        names[tag] = name
    # An empty map is still written, so a save never keeps a name the person removed.
    data["language_names"] = names


def _set_register(data: dict, value: str) -> None:
    """``TAG=formal|informal|TEXT``, or ``TAG=`` for Not set: one rule per language, hand-written rules kept.

    Fix: only the two named tones were taken, so a language's tone in the project's own words could
    only be written by hand. Any one-line text up to ``tones.MAX_TONE`` characters is now taken.
    """
    tag, tone = _pair(value)
    tag = _listed(data, tag)
    # One printable line: the text goes into the prompt's single "Register:" line.
    if tone and not tones.valid_tone(tone):
        raise _Invalid(value)
    register = data.get("register")
    # The plain form becomes the first, general rule, so per-language rules can follow it.
    rules = [{"value": register}] if isinstance(register, str) else list(register or [])
    rules = [r for r in rules if _plain_rule(r) is None or fold(_plain_rule(r)) != fold(tag)]
    if tone:
        rules.append({"value": tone, "locales": [tag]})
    # Back to the simplest form: no rule removes the key, one general rule is the plain text again.
    _store_register(data, rules)


def _store_register(data: dict, rules: list) -> None:
    """Write *rules* back in the simplest form: no rule removes the key, one general rule is plain text."""
    # One writer for both tone ops, so a project-wide tone and the per-language picks never disagree on form.
    if not rules:
        data.pop("register", None)
    elif len(rules) == 1 and set(rules[0]) == {"value"}:
        data["register"] = rules[0]["value"]
    else:
        data["register"] = rules


def _fill_register(data: dict, value: str) -> None:
    """``missing``: give every listed language with no tone its default, as that language's own pick.

    Languages with any tone (their own, their base language's or the whole
    project's) are left as they are, and so is every hand-written rule.
    """
    # One word names the action, so a typo never fills anything.
    if value.strip() != "missing":
        raise _Invalid(value)
    filled = tones.missing(data)
    # Nothing missing: the settings stay equal, so the answer is "already so".
    if not filled:
        return
    register = data.get("register")
    rules = [{"value": register}] if isinstance(register, str) else list(register or [])
    # Appended after every rule, so each fill is that language's own pick, as set-register writes it.
    rules.extend({"value": tone, "locales": [tag]} for tag, tone in filled.items())
    _store_register(data, rules)


def _set_register_all(data: dict, value: str) -> None:
    """``formal|informal`` sets the project-wide tone; an empty value goes back to Not set (plan 9.4).

    The tone is the unscoped rule of ``register``. It is put first, because
    ``ProjectConfig.register_for`` takes the last matching rule: every
    per-language pick after it stays that language's exception. Hand-written
    scoped rules (a key or resource scope) are kept as they are.
    """
    tone = value.strip()
    # Only the tones the screen offers; anything else would reach the prompt as an unknown word.
    if tone and tone not in REGISTERS:
        raise _Invalid(value)
    register = data.get("register")
    rules = [{"value": register}] if isinstance(register, str) else list(register or [])
    # Every earlier project-wide rule goes, so the project has one tone, not a first one and hidden others.
    rules = [r for r in rules if not (isinstance(r, Mapping) and set(r) == {"value"})]
    if tone:
        rules.insert(0, {"value": tone})
    _store_register(data, rules)


def _set_context(data: dict, part: str, value: str) -> None:
    """``set-app-description`` / ``set-app-audience``: one part of ``context``; an empty value clears it.

    The text is made one line (pasted line breaks become spaces) because it
    becomes one line of every translation request; the length limit is the
    schema's, checked when the change is parsed. No part left removes the
    key, so a cleared project writes no empty ``context`` into its file.
    """
    text = " ".join(value.split())
    # Control characters other than whitespace would reach the prompt unseen.
    if text and not text.isprintable():
        raise _Invalid(value)
    block = dict(data.get("context") or {}) if isinstance(data.get("context"), Mapping) else {}
    if text:
        block[part] = text
    else:
        block.pop(part, None)
    if block:
        data["context"] = block
    else:
        data.pop("context", None)


def _context_view(folder: Path, data: Mapping) -> dict:
    """The ``config.context`` part of ``show``: what is set, and a suggestion read from the project's files.

    The suggestion is offered only while no description is set, so a screen
    never proposes replacing the person's own words.
    """
    block = data.get("context") if isinstance(data.get("context"), Mapping) else {}
    description = block.get("description") if isinstance(block.get("description"), str) else ""
    audience = block.get("audience") if isinstance(block.get("audience"), str) else ""
    return {"description": description, "audience": audience,
            "max_description": MAX_DESCRIPTION, "max_audience": MAX_AUDIENCE,
            "suggestion": None if description else describe.suggest(folder)}


def _split_entries(text: str) -> list[str]:
    """The entries of a pasted list: one per line, else comma separated; trimmed, empties dropped."""
    # A list with line breaks is split on lines only, so a phrase that holds a comma stays whole;
    # a single line is the comma form (the paste-many box of the screen).
    parts = text.splitlines() if ("\n" in text or "\r" in text) else text.split(",")
    return [p.strip() for p in parts if p.strip()]


def _add_many(variants: dict, action: str, text: str) -> dict:
    """Add every entry of *text* to one list; returns how many were added, already there, or skipped."""
    name = "keep_us_keys" if action == "add-keep-many" else "protected_phrases"
    items = list(variants.get(name, []))
    # A set makes thousands of membership tests cheap; the list keeps the stored order.
    seen = set(items)
    added = already = skipped = 0
    for entry in _split_entries(text):
        # Not printable (control characters) or too long: counted, never stored.
        if not entry.isprintable() or len(entry) > _MAX_ENTRY:
            skipped += 1
        elif entry in seen:
            already += 1
        else:
            seen.add(entry)
            items.append(entry)
            added += 1
    variants[name] = items
    return {"added": added, "already": already, "skipped": skipped}


def _english_variants(data: dict, value: str) -> dict | None:
    """``enable``, ``disable``, or ``add-keep|remove-keep|add-phrase|remove-phrase:TEXT`` (WS24 settings).

    The ``-many`` actions take a whole list and return their counts (else None).
    """
    action, _sep, text = value.partition(":")
    action = action.strip()
    if action not in VARIANT_ACTIONS:
        raise _Invalid(value)
    current = data.get("english_variants")
    variants = dict(current) if isinstance(current, Mapping) else {}
    counts = None
    if action.endswith("-many"):
        counts = _add_many(variants, action, text)
    elif action in ("enable", "disable"):
        # Stored even when it is the default, so a save always carries the person's choice.
        variants["enabled"] = action == "enable"
    else:
        item = _word(text)
        name = "keep_us_keys" if action.endswith("-keep") else "protected_phrases"
        items = list(variants.get(name, []))
        if action.startswith("add-") and item not in items:
            items.append(item)
        elif action.startswith("remove-"):
            items = [x for x in items if x != item]
        variants[name] = items
    data["english_variants"] = variants
    return counts


def _json_object(value: str) -> dict:
    """The op's value as a JSON object; refused when it is anything else."""
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise _Invalid(value) from exc
    if not isinstance(parsed, dict):
        raise _Invalid(value)
    return parsed


def _scoped_entry(value: str, extra: tuple[str, ...] = ()) -> dict:
    """``{"key", "resource"?, "locales"?}`` from a JSON value; fields other than these and *extra* are refused."""
    raw = _json_object(value)
    # A typo in a field name would otherwise widen the entry to every resource or language.
    if any(name not in ("key", "resource", "locales", *extra) for name in raw):
        raise _Invalid(value)
    entry: dict = {"key": _word(str(raw.get("key", "")))}
    if raw.get("resource") is not None:
        entry["resource"] = _word(str(raw["resource"]))
    # An empty list means every language, so it is left out rather than written.
    if raw.get("locales"):
        if not isinstance(raw["locales"], list):
            raise _Invalid(value)
        entry["locales"] = [_word(str(x)) for x in raw["locales"]]
    return entry


def _add_parity_exception(data: dict, value: str, today: _dt.date) -> None:
    """``{"key", "reason", "resource"?, "locales"?}``: allow one span difference; the tool dates it."""
    raw = _json_object(value)
    scope = _scoped_entry(value, extra=("reason",))
    # The reason is the record of why the difference was allowed (plan 3.8), so it is required.
    reason = _word(str(raw.get("reason", "")))
    existing = data.get("parity_exceptions", [])
    # The same key and scope already allowed: nothing to add, so the answer is "already so".
    if any({k: v for k, v in item.items() if k not in ("reason", "approved_on")} == scope for item in existing):
        return
    # The date is the tool's, never the caller's: it records when the person allowed it (plan 4.5).
    data["parity_exceptions"] = [*existing, {**scope, "approved_on": today.isoformat(), "reason": reason}]


def _add_identical_allowed(data: dict, value: str) -> None:
    """``{"key", "resource"?, "locales"?}``: a text allowed to match English."""
    entry = _scoped_entry(value)
    # The same entry twice changes nothing, so the answer is "already so".
    if entry not in data.get("identical_allowed", []):
        data["identical_allowed"] = [*data.get("identical_allowed", []), entry]


def _add_glossary(data: dict, value: str) -> None:
    """``{"term", "translations"?, "note"?}``: one fixed translation; the same term merges its translations."""
    # Imported on use: the shared glossary rules are the one definition of a glossary entry.
    from hub.settings import fields  # noqa: PLC0415

    entry = _json_object(value)
    if fields._glossary([entry], "glossary"):
        raise _Invalid(value)
    entry = {**entry, "term": entry["term"].strip()}
    rows = [dict(r) for r in data.get("glossary", []) if isinstance(r, Mapping)]
    same = next((r for r in rows if r.get("term") == entry["term"]), None)
    if same is None:
        rows.append(entry)
    else:
        # A new translation for one language replaces that language only; a new note replaces the note.
        merged = {**(same.get("translations") or {}), **(entry.get("translations") or {})}
        if merged:
            same["translations"] = merged
        if entry.get("note"):
            same["note"] = entry["note"]
    data["glossary"] = rows


# ---- regional varieties (WS27 task 11; Design 1, 6, 6b, 7, 8) ---------------------------


def _variety_language(code: str) -> str:
    """The canonical language code of a varieties op; refused for English and languages without varieties."""
    from hub.variants import varieties  # noqa: PLC0415 - the one table of varieties

    row = varieties.language(code.strip())
    # English varieties follow english_variants (WS24); an unknown language has nothing to pick.
    if row is None or row.code == varieties.ENGLISH:
        raise _Invalid(code)
    return row.code


def _variety_block(data: dict, code: str) -> dict:
    """The ``varieties.<code>`` block of *data* as a fresh dict (created empty when absent)."""
    current = data.get("varieties")
    blocks = dict(current) if isinstance(current, Mapping) else {}
    block = dict(blocks.get(code) or {}) if isinstance(blocks.get(code), Mapping) else {}
    blocks[code] = block
    data["varieties"] = blocks
    return block


def _canonical_variety(code: str, tag: str) -> str:
    """The table's spelling of variety *tag* of language *code*; refused when it is not one."""
    from hub.variants import varieties  # noqa: PLC0415

    row = varieties.language(code)
    found = row.canonical(tag.strip()) if row is not None else None
    if found is None:
        raise _Invalid(tag)
    return found


def _move_name_to_written_in(data: dict, code: str, block: dict) -> None:
    """Drop a bare-tag ``language_names`` entry that names known varieties, keeping its evidence (Design 3).

    The prompt ignores such a name once the base is set, and the name is the
    only record of what the bare texts were asked for: one variety becomes
    an absent ``written_in`` before the name goes. A joined name ("European
    French and Canadian French") says the texts are mixed, so it sets
    nothing; a hand-written name is left for the owner (Remove Name).
    """
    from hub.variants import varieties  # noqa: PLC0415

    names = dict(data.get("language_names") or {})
    tag = next((t for t in names if fold(t) == code), None)
    # No name on the bare tag: nothing to move.
    if tag is None:
        return
    row = varieties.language(code)
    known = varieties._name_tags(row)
    parts = [part.strip().lower() for part in str(names[tag]).split(" and ")]
    # A hand-written name stays: removing it would lose the owner's own words.
    if not all(part in known for part in parts):
        return
    if len(parts) == 1 and not block.get("written_in"):
        block["written_in"] = known[parts[0]]
    names.pop(tag)
    data["language_names"] = names


def _set_variety_base(data: dict, value: str) -> None:
    """``LANG=TAG``: the variety the bare catalog is written in (an allowed base of that language)."""
    from hub.variants import varieties  # noqa: PLC0415

    lang, tag = _pair(value)
    code = _variety_language(lang)
    base = _canonical_variety(code, tag)
    # A base in another script would fail the script check on every bare text (Design 1).
    if base not in varieties.language(code).allowed_bases():
        raise _Invalid(value)
    block = _variety_block(data, code)
    _move_name_to_written_in(data, code, block)
    block["base"] = base


def _set_variety_switch(data: dict, value: str, name: str) -> None:
    """``LANG=on|off`` for ``adapt`` or ``enabled``; stored even at its default, as the person chose it."""
    lang, word = _pair(value)
    code = _variety_language(lang)
    if word.lower() not in _SWITCH:
        raise _Invalid(value)
    _variety_block(data, code)[name] = _SWITCH[word.lower()]


def _set_variety_written_in(data: dict, value: str) -> None:
    """``LANG=TAG`` (the variety the unstamped bare texts are written in) or ``LANG=`` (detected again)."""
    lang, tag = _pair(value)
    code = _variety_language(lang)
    block = _variety_block(data, code)
    # Empty: back to detection (Design 6b), so the key goes rather than holding an empty value.
    if not tag:
        block.pop("written_in", None)
        return
    block["written_in"] = _canonical_variety(code, tag)


def _set_variety_fallback(data: dict, value: str) -> None:
    """``RESOURCE=full|base``, or ``RESOURCE=`` for the format's default (Design 7)."""
    from hub.variants import varieties  # noqa: PLC0415

    name, word = _pair(value)
    resource = next((r for r in data.get("resources", []) if r.get("name") == name), None)
    # A resource the settings do not hold would never apply and would hide a typo.
    if resource is None or (word and word not in varieties.FALLBACKS):
        raise _Invalid(value)
    if word:
        resource["variety_fallback"] = word
    else:
        resource.pop("variety_fallback", None)


def _variety_list(data: dict, op: str, value: str) -> dict | None:
    """``LANG=TEXT`` add or remove one keep-base pattern or protected phrase; ``-many`` takes a list."""
    name, how, many = _VARIETY_LISTS[op]
    lang, _sep, text = value.partition("=")
    # Without "=" there is no way to tell the language from the text.
    if not _sep or not lang.strip():
        raise _Invalid(value)
    block = _variety_block(data, _variety_language(lang))
    if many:
        # The english-variants list helper, reused on this block's list (one rule for pasted lists).
        holder = {"keep_us_keys" if name == "keep_base_keys" else "protected_phrases": list(block.get(name, []))}
        counts = _add_many(holder, "add-keep-many" if name == "keep_base_keys" else "add-phrase-many", text)
        block[name] = next(iter(holder.values()))
        return counts
    item = _word(text)
    items = list(block.get(name, []))
    if how == "add" and item not in items:
        items.append(item)
    elif how == "remove":
        items = [x for x in items if x != item]
    block[name] = items
    return None


def name_conversion(data: Mapping, code: str) -> dict | None:
    """What an old variety name on language *code*'s bare tag means (Design 10), or None without a name.

    ``{tag, text, kind, convert}``: *kind* is ``single`` (one variety name the old picker offered),
    ``joined`` (several joined with " and ") or ``custom`` (hand-written; prompts ignore it once the
    base is set, Design 3, so its fix is Remove Name). *convert* (single and joined only) is what
    Convert writes: ``{base, written_in, add_locales}``. A name whose variety cannot be the base
    (Traditional Chinese on ``zh``, Design 1) keeps the default base and adds that variety's tag, so
    the bare texts are marked outdated and rewritten in the base.
    """
    from hub.variants import varieties  # noqa: PLC0415

    row = varieties.language(code)
    names = data.get("language_names") or {}
    tag = next((t for t in names if fold(t) == code), None) if isinstance(names, Mapping) else None
    # No row (English, no varieties) or no name on the bare tag: nothing to convert.
    if row is None or row.code == varieties.ENGLISH or tag is None:
        return None
    text = str(names[tag])
    known = varieties._name_tags(row)
    parts = [part.strip().lower() for part in text.split(" and ")]
    # A hand-written name is not ours to rewrite: the screen offers Remove Name instead.
    if not parts or not all(part in known for part in parts):
        return {"tag": tag, "text": text, "kind": "custom", "convert": None}
    tags = list(dict.fromkeys(known[part] for part in parts))
    allowed = row.allowed_bases()
    # The first named variety that may be a base wins; none (Traditional only) keeps the default.
    base = next((t for t in tags if t in allowed), row.default_base)
    listed = {fold(x) for x in data.get("locales", [])}
    add = [t for t in tags if t != base and fold(t) not in listed]
    # One name says what the bare texts were asked for; a joined name says they are mixed, so
    # detection and the person decide (as set-variety-base does with such a name).
    written = tags[0] if len(tags) == 1 else None
    return {"tag": tag, "text": text, "kind": "single" if len(parts) == 1 else "joined",
            "convert": {"base": base, "written_in": written, "add_locales": add}}


def _convert_language_name(data: dict, value: str, found: list[detect.Detected]) -> None:
    """``LANG``: write the variety settings an old name on the bare tag stood for, then drop the name."""
    code = _variety_language(value)
    plan = name_conversion(data, code)
    # No name, or a hand-written one: nothing Convert may do (Remove Name is set-language-name TAG=).
    if plan is None or plan["convert"] is None:
        raise _Invalid(value)
    convert = plan["convert"]
    for tag in convert["add_locales"]:
        # The same path as Add Language, so the region file gets the project's own file naming.
        _add_locale(data, tag, found)
    block = _variety_block(data, code)
    block["base"] = convert["base"]
    # A written_in the person already chose is theirs; Convert only fills an absent one.
    if convert["written_in"] and not block.get("written_in"):
        block["written_in"] = convert["written_in"]
    names = {k: v for k, v in (data.get("language_names") or {}).items() if k != plan["tag"]}
    data["language_names"] = names


def _add_after_step(data: dict, value: str) -> None:
    """``{"name", "command" or "script", "irreversible"?, "note"?, "exit_codes"?, "when"?, "args"?, "cwd"?,
    "requires_python"?}``: add a step, or replace the one of that name.

    Only listed here: a step never runs until the owner enables it on this PC
    (``hub.after_run.steps``), and a replaced command needs enabling again.
    The schema check in ``_change`` refuses anything it would not run.
    """
    entry = _json_object(value)
    # A field the schema does not know is refused before it is stored (a typo would drop the inline confirm).
    if any(name not in AFTER_RUN_KEYS for name in entry) or not isinstance(entry.get("name"), str):
        raise _Invalid(value)
    entry["name"] = entry["name"].strip()
    rows = [dict(r) for r in data.get("after_run", []) if isinstance(r, Mapping)]
    wanted = entry["name"].casefold()
    at = next((i for i, r in enumerate(rows) if str(r.get("name", "")).strip().casefold() == wanted), None)
    # The same name edits that step in place, so its position in the run order is kept.
    if at is None:
        rows.append(entry)
    else:
        rows[at] = entry
    data["after_run"] = rows


def _set_catalog_scope(data: dict, value: str) -> None:
    """``{"resource": NAME, "exclude": [STEM, ...]}``: set the catalogs that resource's runs skip.

    Why: the website's article texts (12,823 segments) are left out of a normal run; the person turns them on or
    off from the Website screen. An empty list removes the key, so "include everything" leaves the settings as if
    the choice had never been made.
    """
    entry = _json_object(value)
    name = entry.get("resource")
    stems = entry.get("exclude")
    if (set(entry) - {"resource", "exclude"} or not isinstance(name, str)
            or not isinstance(stems, list) or not all(isinstance(x, str) and x.strip() for x in stems)):
        raise _Invalid(value)
    rows = data.get("resources", [])
    row = next((r for r in rows if isinstance(r, dict) and r.get("name") == name), None)
    # A resource that does not exist is a mistake, not "already so".
    if row is None:
        raise _Invalid(value)
    wanted = sorted(dict.fromkeys(x.strip() for x in stems))
    if wanted:
        row["exclude_catalogs"] = wanted
    else:
        row.pop("exclude_catalogs", None)


def _remove_after_step(data: dict, value: str) -> None:
    """Remove the step called *value* (case does not matter); absent already is "already so"."""
    wanted = value.strip().casefold()
    rows = data.get("after_run", [])
    kept = [r for r in rows if not (isinstance(r, Mapping) and str(r.get("name", "")).strip().casefold() == wanted)]
    # Only written when something went, so an already-absent step leaves the settings equal.
    if len(kept) != len(rows):
        data["after_run"] = kept


def _apply_op(data: dict, op: str, value: str, folder: Path, found: list[detect.Detected]) -> dict | None:
    """Change *data* in place; an already-true change leaves it equal. Returns counts for a many-op, else None."""
    # UI plan 9.6: the after-run steps.
    if op == "add-after-step":
        _add_after_step(data, value)
        return None
    if op == "remove-after-step":
        _remove_after_step(data, value)
        return None
    if op == "set-catalog-scope":
        _set_catalog_scope(data, value)
        return None
    # WS27 task 11: the regional variety ops (Design 8).
    if op == "set-variety-base":
        _set_variety_base(data, value)
        return None
    if op in ("set-variety-adapt", "set-variety-enabled"):
        _set_variety_switch(data, value, "adapt" if op == "set-variety-adapt" else "enabled")
        return None
    if op == "set-variety-written-in":
        _set_variety_written_in(data, value)
        return None
    if op == "set-variety-fallback":
        _set_variety_fallback(data, value)
        return None
    if op in _VARIETY_LISTS:
        return _variety_list(data, op, value)
    if op == "convert-language-name":
        _convert_language_name(data, value, found)
        return None
    # Settings UI plan step 8: the project choices placed where they are used.
    if op == "set-language-name":
        _set_language_name(data, value)
    elif op == "set-register":
        _set_register(data, value)
    elif op == "set-register-all":
        _set_register_all(data, value)
    # The product description and audience every translation request carries (``context``).
    elif op in CONTEXT_OPS:
        _set_context(data, CONTEXT_OPS[op], value)
    elif op == "fill-register":
        _fill_register(data, value)
    elif op == "use-default-languages":
        # The list was already started from the defaults when the project had none (_seeded), so the
        # op only has to keep it: the caller compares with the unseeded settings and writes the copy.
        if not data.get("locales"):
            raise _Invalid(value)
    elif op == "english-variants":
        return _english_variants(data, value)
    elif op == "add-parity-exception":
        _add_parity_exception(data, value, _dt.date.today())
    elif op == "add-identical-allowed":
        _add_identical_allowed(data, value)
    elif op == "add-glossary":
        _add_glossary(data, value)
    elif op == "add-resource":
        _add_resource(data, value, found)
    elif op == "add-resources":
        files = _resource_lines(value)
        # An empty list is a mistake, not "already so": nothing would be added and nothing said.
        if not files:
            raise _Invalid(value)
        # All or nothing: one file the tool did not report refuses the whole change (data is a copy until written).
        for file in files:
            _add_resource(data, file, found)
    elif op == "add-locale":
        _add_locale(data, value.strip(), found)
    elif op == "add-locales":
        tags = _resource_lines(value)
        # An empty list is a mistake, not "already so": nothing would be added and nothing said.
        if not tags:
            raise _Invalid(value)
        # All or nothing, like add-resources: one tag that is neither a known language nor on disk refuses the lot.
        for tag in tags:
            _add_locale(data, tag, found)
    elif op == "add-folder-set":
        _add_folder_set(data, value, folder)
    elif op == "point-resource":
        _point_resource(data, value, found)
    elif op == "remove-locale":
        _remove_locale(data, value.strip())
    elif op == "set-source":
        _set_source(data, value, folder)
    elif op == "set-locale-lists":
        _set_locale_lists(data, value, folder)
    elif op == "add-dnt":
        word = _word(value)
        if word not in data.get("dnt_terms", []):
            data["dnt_terms"] = [*data.get("dnt_terms", []), word]
    elif op == "remove-dnt":
        word = _word(value)
        if word in data.get("dnt_terms", []):
            data["dnt_terms"] = [x for x in data["dnt_terms"] if x != word]
    elif op == "add-english-only":
        key = _word(value)
        # A scoped entry covers only part of the project, so it does not count as present.
        if not any(item == {"key": key} for item in data.get("english_only", [])):
            data["english_only"] = [*data.get("english_only", []), {"key": key}]
    else:  # remove-english-only (argparse allows no other value)
        key = _word(value)
        # Every entry of the pattern goes, scoped ones too: the screen shows them as one.
        if key in _keys(data):
            data["english_only"] = [x for x in data["english_only"] if x["key"] != key]
    return None


def _set_locale_lists(data: dict, value: str, folder: Path) -> None:
    """Store the language lists detection finds once the person picked *value* (one project file per line).

    Why: when several files each look like THE language list, the tool keeps the likeliest one; a person who wants
    another one says so here. The picker on Setup > Languages sends the chosen file(s); detection is run
    again with them settled, and only a clean answer is stored, as the project's explicit ``locale_lists``
    (the existing override, which wins over detection from then on). Anything still unclear is refused with
    the file to edit, so a pick can never store a list the tool would not write into.

    The value ``auto`` is the Fix button of a skipped language: the lists the tool can write are stored and a list it
    cannot write is left out, so that list no longer holds languages back. Nothing is stored when nothing holds them
    back any more (the caller then only translates again).
    """
    from hub.write import locale_detect  # noqa: PLC0415 - the write layer's reader, loaded on use only
    if value.strip() == LISTS_AUTO:
        now = locale_detect.lists_for(folder, project_config.parse(data, folder.name, label=NAME))
        if now.state == locale_detect.UNCLEAR:
            data["locale_lists"] = _list_rows(now.entries)
        return
    picks = _resource_lines(value)
    # An empty pick is a mistake, not "already so": nothing would be stored and nothing said.
    if not picks:
        raise _Invalid(value)
    found = locale_detect.resolve(folder, data.get("locales", []), picks)
    if found.state == locale_detect.UNCLEAR:
        raise _Refused("projconf.refused.lists_unclear", file=found.file or picks[0], why=found.detail)
    # A pick that is not one of the files found would be ignored in silence: refused, naming it.
    missed = next((p for p in picks if p.replace("\\", "/").removeprefix("./") not in {e.file for e in found.entries}), None)
    if missed:
        raise _Refused("projconf.refused.not_a_list", file=missed)
    data["locale_lists"] = _list_rows(found.entries)


# The ``set-locale-lists`` value that lets the tool settle the lists by itself (the Fix button).
LISTS_AUTO = "auto"


def _list_rows(entries) -> list[dict]:
    """Detected lists as ``locale_lists`` settings rows."""
    rows = []
    for entry in entries:
        row = {"file": entry.file, "format": entry.format}
        # Optional keys are written only when set, so the file holds what the schema reads and nothing else.
        if entry.name:
            row["name"] = entry.name
        if entry.tier:
            row["tier"] = entry.tier
        rows.append(row)
    return rows


def _resource_lines(value: str) -> list[str]:
    """The files of an ``add-resources`` value: one per line, blanks dropped, each once, in the order given."""
    seen: list[str] = []
    for line in value.splitlines():
        file = line.strip()
        if file and file not in seen:
            seen.append(file)
    return seen


def _register(state: _State) -> str:
    """The registry name of the folder, registering it in the tool's data folder first if needed."""
    if state.entry is not None:
        return state.entry.name
    taken = {p.name for p in registry.load(state.hub)}
    base, name, number = state.name, state.name, 2
    # Another folder already has this name: number it, so its copy is not shared.
    while name in taken:
        name, number = f"{base}_{number}", number + 1
    result = register.add(state.hub, state.folder, name, hub_config=True)
    state.entry = _entry_for(state.hub, state.folder)
    return result.name


def _preview(before: Mapping, after: Mapping) -> dict:
    """What a change adds, from the settings before and after it (a dry run's ``preview``).

    Only the parts a file-set change touches are listed: the file sets that are new, the existing sets whose
    language list the change pinned (or changed), and the languages added to the project. ``lines`` is the same
    content as text, one settings line per entry, so every screen shows the one wording the tool made and none
    rebuilds it. A change that adds nothing gives empty lists and no lines.
    """
    old = {r.get("name"): r for r in before.get("resources", []) if isinstance(r, Mapping)}
    added, pinned = [], []
    for res in after.get("resources", []):
        if not isinstance(res, Mapping):
            continue
        earlier = old.get(res.get("name"))
        # A set the settings did not have: shown whole, as it would be written.
        if earlier is None:
            added.append(dict(res))
        # An existing set whose language list differs: the list it would keep (the pin that stops stray files).
        elif earlier.get("locales") != res.get("locales") and res.get("locales") is not None:
            pinned.append({"name": res.get("name"), "locales": list(res["locales"])})
    seen = {fold(x) for x in before.get("locales", [])}
    locales = [x for x in after.get("locales", []) if fold(x) not in seen]
    lines: list[str] = []
    for res in added:
        lines.append("+ resources:")
        lines.extend("+   " + line for line in json.dumps(res, indent=2, ensure_ascii=False).splitlines())
    for res in pinned:
        lines.append(f"~ resources[{res['name']}].locales: {json.dumps(res['locales'], ensure_ascii=False)}")
    for tag in locales:
        lines.append(f"+ locales: {json.dumps(tag, ensure_ascii=False)}")
    return {"resources_added": added, "resources_pinned": pinned, "locales_added": locales, "lines": lines}


def _needs_save(state: _State, op: str, value: str) -> bool:
    """True while this change is only in the tool's copy of a project that has its own settings file.

    The check reads the project's file first, so such a change has no effect before Save to Project.
    A project without a file of its own is checked from the tool's copy: nothing to save.
    """
    if state.saved is None or state.held is None:
        return False
    # A resource the project's file already lists needs no save, whatever else the copy changed.
    if op == "add-resource":
        return value.strip().replace("\\", "/") not in _sources(state.saved)
    # Several files: a save is needed while any one of them is only in the copy.
    if op == "add-resources":
        return any(f.replace("\\", "/") not in _sources(state.saved) for f in _resource_lines(value))
    return True


def _change(state: _State, op: str, value: str, shown: str | None = None,
            backup_root: Path | None = None, *, own_undo: bool = True, dry_run: bool = False) -> tuple[dict, int]:
    """``change``: edit the tool's copy; the project is not written.

    *shown* is the value the document echoes when *value* was read from standard input (a list of
    thousands is not echoed back). An op of ``UNDO_CHANGE_OPS`` backs up the tool's copy first and names
    the run (``backup_run``) that ``restore --run ID --apply`` undoes; no backup, no change.

    *dry_run* runs the same op on the in-memory copy (the one place the change is made, so a preview can never
    differ from the real change) and then stops: nothing is registered, backed up or written, and the document
    carries ``preview`` (what the change would add) instead of ``applied``.
    """
    applied, refused, counts, outdated, preview = False, [], None, None, None
    removed: list[str] = []
    run = None
    backup_run = None
    if state.unreadable:
        refused.append(_reason(UNREADABLE))
    elif op in VARIETY_SWITCH_OPS and not _approved(state):
        # WS27 Design 8: a base or written-in change marks bare texts outdated, which is a change to the
        # project's own records, so it needs Allow Changes like a save (the view's "approved" says so).
        refused.append(_reason(NOT_APPROVED))
    else:
        found = _detected(state.folder)
        before = _working(state, found)
        data = copy.deepcopy(before)
        # UI plan 9.5: a new project's change starts from the list the view showed (the default languages),
        # so the first change keeps them with it; `before` stays unseeded, so that difference is written.
        _seeded(state, found, data)
        try:
            counts = _apply_op(data, op, value, state.folder, found)
            # The English files Use This File took off the list, so the screen names them: none leaves silently.
            if op == "set-source":
                removed = [s for s in _sources(before) if s not in set(_sources(data))]
            # A part the op removed is kept as its empty value, so Save to Project removes it from the file
            # while a part the copy never held (an older copy) is not mistaken for a removal.
            _mark_removals(data, state.saved)
            if data != before and dry_run:
                # Checked like a real change, so a preview never shows a change the audit would refuse. Nothing
                # below this branch runs: no registration, no backup, no write.
                project_config.parse(data, state.name, label=NAME)
                preview = _preview(before, data)
            elif dry_run:
                # Already so: the preview exists and is empty, so a screen can say there is nothing to add.
                preview = _preview(before, data)
            elif data != before:
                # Checked before it is kept, so the copy is never one the audit refuses.
                project_config.parse(data, state.name, label=NAME)
                name = _register(state)
                held = paths.hub_config_file(state.hub, name)
                # Fix (plan 6b and 9.8): Remove Language asked first although only the tool's copy changes. The
                # copy (or its absence) is backed up before the write, so the screen offers Undo instead.
                # own_undo False: the caller (Fix All) already backed up the copy in its own run, which one Undo
                # takes back whole; a second run per change would only make Undo of that run refuse as "changed".
                if op in UNDO_CHANGE_OPS and own_undo:
                    root = backup_root if backup_root is not None else default_root()
                    run = file_undo.start(root, name, state.folder, [], CHANGE_RUN_PREFIX, {HUB_COPY_LABEL: held})
                # Back to what the project holds: there is nothing unsaved, so no copy.
                if data == state.saved:
                    held.unlink(missing_ok=True)
                    state.held = None
                else:
                    write_json_atomic(held, data)
                    state.held = data
                applied = True
                # Without a settings file of its own the project runs on this copy, so the change is in
                # force now: its outdate_variety rows are written in the same step (Design 6, 6b).
                if op in VARIETY_SWITCH_OPS and state.saved is None:
                    outdated = settings_rows.outdate_variety_rows(state.folder, state.name, before, data)
        except _Refused as exc:
            # A refusal with its own sentence (names the file to edit).
            refused.append({"reason_key": exc.key, "reason": t(exc.key, **exc.params)})
        except (_Invalid, project_config.ConfigError):
            refused.append(_reason(INVALID))
        except BackupError as exc:
            # No backup, no change: the copy is left as it was, and the refusal says why.
            refused.append({**_reason(NO_BACKUP), "detail": str(exc)})
        if run is not None and applied:
            try:
                file_undo.finish(run)
                backup_run = run.run_id
            except BackupError as exc:
                # Changed, but without the record Undo cannot tell a later change from this one.
                _common.err(t("projconf.save.no_undo", error=str(exc)))
    doc = {"schema": CHANGE_SCHEMA, "applied": applied, "op": op, "value": shown if shown is not None else value,
           "refused": refused, "view": _view(state),
           # Said from the files as they are after this change, so a screen never calls it done early.
           "needs_save": _needs_save(state, op, value)}
    # Only a list op reports counts (added, already there, skipped); other documents are unchanged.
    if counts is not None:
        doc["counts"] = counts
    # Only Use This File takes entries off the list; named only for a change that was made.
    if applied and removed:
        doc["removed"] = removed
    # Only a variety switch that took effect now reports how many bare texts it marked outdated.
    if outdated is not None:
        doc["outdated"] = outdated
    # Additive (plan 9.8): an undoable change that was applied names the run that takes it back.
    if backup_run is not None:
        doc["backup_run"] = backup_run
    # Additive: a dry run says so and carries what the change would add; a real change never has these fields.
    if dry_run:
        doc["dry_run"] = True
        if preview is not None:
            doc["preview"] = preview
    return doc, _common.FAILED if refused else _common.OK


# ---- save ----------------------------------------------------------------------------


def _merged(state: _State) -> dict | None:
    """What the project's file would hold after a save; None when there is nothing to write."""
    # A file and no unsaved change: nothing differs.
    if state.saved is not None and state.held is None:
        return None
    working = _working(state, [] if state.held is not None else _detected(state.folder))
    if state.saved is None:
        try:
            project_config.parse(working, state.name, label=NAME)
        except project_config.ConfigError:
            # Nothing found, or English only: there are no settings to write yet.
            return None
        return working
    merged = copy.deepcopy(state.saved)
    # A part the copy does not mention is kept as the project wrote it.
    merged.update({key: working[key] for key in MANAGED if key in working})
    # A key an op removed (the last tone rule) is held as its empty value (``_mark_removals``): it is removed
    # from the file too. A key merely absent from the copy is the project's own and stays (no phantom removal).
    if state.held is not None:
        for key in _REMOVABLE:
            if key not in working and key in _removed(working):
                merged.pop(key, None)
    return merged


def _tone_lines(data: Mapping) -> list[str]:
    """The tones as ``tag: tone`` lines (``*`` for every text), for the save preview."""
    per, general = _register_view(data)
    lines = [f"*: {general}"] if general else []
    return lines + [f"{tag}: {tone}" for tag, tone in per.items()]


def _variant_lines(data: Mapping) -> list[str]:
    """The English variant choices as lines, for the save preview."""
    view = _variants_view(data)
    return ([f"enabled: {str(view['enabled']).lower()}"] + [f"keep: {x}" for x in view["keep_us_keys"]]
            + [f"phrase: {x}" for x in view["protected_phrases"]])


def _variety_lines(data: Mapping) -> list[str]:
    """The ``varieties`` choices as ``lang.setting: value`` lines, for the save preview."""
    blocks = data.get("varieties") if isinstance(data.get("varieties"), Mapping) else {}
    return [f"{code}.{key}: {value}" for code, block in sorted(blocks.items()) if isinstance(block, Mapping)
            for key, value in sorted(block.items())]


# Plan step 8: the save preview lists the new project choices too, each as plain lines.
def _identical_value_lines(block: object) -> list[str]:
    """The ``identical_allowed_values`` setting as lines for the save preview: ``text`` or ``tag: text``."""
    if not isinstance(block, Mapping):
        return []
    lines = [str(text) for text in block.get("universal") or []]
    for tag, texts in (block.get("by_locale") or {}).items():
        lines += [f"{tag}: {text}" for text in texts]
    return lines


_CHOICE_DIFFS = (
    ("language_names", lambda d: [f"{k}: {v}" for k, v in (d.get("language_names") or {}).items()]),
    ("register", _tone_lines),
    ("english_variants", _variant_lines),
    ("parity_exceptions", lambda d: [i.get("key", "") for i in d.get("parity_exceptions", [])]),
    ("identical_allowed", lambda d: [i.get("key", "") for i in d.get("identical_allowed", [])]),
    # Legacy import: the allowed English texts (every language first, then one line per language and text) and the
    # key classes whose English echo is right. Without an entry here a save of only these would find nothing to
    # write, and would then remove the tool's copy that holds them.
    ("identical_allowed_values", lambda d: _identical_value_lines(d.get("identical_allowed_values"))),
    ("echo_key_patterns", lambda d: [str(p) for p in d.get("echo_key_patterns") or []]),
    # The language list files a person settled (Setup > Languages); one line per file and list.
    ("locale_lists", lambda d: [f"{r.get('file', '')} ({r.get('name') or r.get('format', '')})"
                                for r in d.get("locale_lists") or [] if isinstance(r, Mapping)]
     # An explicit empty list is a choice of its own (keep no list); without a line the save would drop it.
     or (["[]"] if d.get("locale_lists") == [] else [])),
    ("glossary", lambda d: [r.get("term", "") for r in _glossary_view(d)]),
    # WS27 task 11: the regional variety choices, one line per setting.
    ("varieties", lambda d: _variety_lines(d)),
    ("variety_fallback", lambda d: [f"{r.get('name')}: {r['variety_fallback']}" for r in d.get("resources", [])
                                    if r.get("variety_fallback")]),
    # A website's catalog scope: without this entry a save of only the scope would find nothing to write
    # (the diff reads only the listed parts), so the choice would never reach the project's own file.
    ("catalog_scope", lambda d: [f"{r.get('name')}: {', '.join(r['exclude_catalogs'])}" for r in d.get("resources", [])
                                 if isinstance(r, Mapping) and r.get("exclude_catalogs")]),
    # UI plan 9.6: each after-run step as "name: command", so the save preview shows what would run.
    # A project script (18b) shows its script and arguments, since it has no command; when, if not after.
    ("after_run", lambda d: [f"{r.get('name')}: {r.get('command') or [r.get('script'), *r.get('args', [])]}"
                             + (f" ({r['when']})" if r.get("when") not in (None, "after") else "")
                             for r in d.get("after_run", []) if isinstance(r, Mapping)]),
    # The product description and audience; without this entry a save of only them would find nothing to write.
    ("context", lambda d: [f"{k}: {v}" for k, v in (d.get("context") or {}).items()]
                if isinstance(d.get("context"), Mapping) else []),
)


def _diff(state: _State, after: dict | None, target: str) -> list[dict]:
    """The ``diff`` list: each differing part, whole lists before and after."""
    if after is None:
        return []
    before = state.saved or {}
    rows: list[dict] = []
    if state.saved is None:
        rows.append({"field": "file", "before": [], "after": [target]})
    for field, read in (("locales", lambda d: list(d.get("locales", []))),
                        ("dnt_terms", lambda d: list(d.get("dnt_terms", []))),
                        ("english_only", _keys), ("source", _sources), *_CHOICE_DIFFS):
        old, new = read(before), read(after)
        # A new file is described by its path and lists; its English files are not a change.
        if old != new and not (field == "source" and state.saved is None):
            rows.append({"field": field, "before": old, "after": new})
    return rows


def _save_backup(state: _State, target: Path, backup_root: Path | None) -> file_undo.FileRun:
    """Back up what Save to Project changes, before it writes; BackupError means nothing may be written.

    The project's settings file (absent when the save creates it) and the tool's copy the save removes (a file
    outside the project). The level history is copied too when the save can mark texts outdated (a settings file
    existed before), and is added to what Undo checks only when it does.
    """
    relative = target.resolve().relative_to(state.folder).as_posix()
    outside = {}
    # Only a registered project has a copy in the tool's data folder; the save removes it once saved.
    if state.held is not None and state.entry is not None:
        outside[HUB_COPY_LABEL] = paths.hub_config_file(state.hub, state.entry.name)
    root = backup_root if backup_root is not None else default_root()
    run = file_undo.start(root, state.name, state.folder, [relative], SAVE_RUN_PREFIX, outside)
    # Without a file before, the copy was already in force and its change wrote the rows, so this save writes
    # none and the history (which can be large) is not copied.
    if state.saved is not None:
        run.backup.ensure(state.folder, SAVE_LEVELS)
    return run


def _save(state: _State, apply: bool, backup_root: Path | None = None) -> tuple[dict, int]:
    """``save``: preview, or write the settings into an approved project (with a backup Undo restores)."""
    # An existing file keeps its name (config.yaml or config.json).
    target = state.file or project_folder(state.folder) / project_config.CONFIG_NAMES[0]
    relative = _relative(state, target)
    refused: list[dict] = []
    diff: list[dict] = []
    written = None
    outdated = 0
    # The backup run of this save; None when nothing was written (or the Undo record could not be kept).
    backup_run = None
    run = None
    if state.unreadable:
        refused.append(_reason(UNREADABLE))
    else:
        after = _merged(state)
        diff = _diff(state, after, relative)
        if diff:
            # A linked .saropa/translate folder could lead somewhere else, so the
            # real destination must be inside the project and unprotected.
            real = target.resolve()
            if (_target_paths().is_protected(state.folder) or _target_paths().is_protected(real)
                    or not real.is_relative_to(state.folder)):
                refused.append(_reason(PROTECTED))
            elif not _approved(state):
                refused.append(_reason(NOT_APPROVED))
            elif apply:
                # The merge of two valid files can still be invalid (an exception
                # naming a resource the new source dropped).
                try:
                    project_config.parse(after, state.name, label=NAME)
                except project_config.ConfigError:
                    refused.append(_reason(UNREADABLE))
                else:
                    # Fix (UI plan 6b and 9.8): the save had no backup, so it kept its confirm. The files it
                    # changes are copied first (no backup, no write), and the document names the run Undo restores.
                    try:
                        run = _save_backup(state, target, backup_root)
                    except (BackupError, ValueError) as exc:
                        refused.append({**_reason(NO_BACKUP), "detail": str(exc)})
                if run is not None:
                    write_json_atomic(target, after)
                    # The saved file must not be hidden by an ignored .saropa/ folder.
                    keep_committed(state.folder)
                    written = relative
                    # WS27: a base or written-in change takes effect with this write, so its
                    # outdate_variety rows are written in the same step (Design 6, 6b). Without a
                    # file before, the copy was already in force and its change wrote them.
                    outdated = settings_rows.outdate_variety_rows(state.folder, state.name,
                                                    state.saved if state.saved is not None else after, after)
                    # Rows written: Undo puts the level history back with the settings, so the texts are no
                    # longer marked outdated for a base the project no longer has.
                    if outdated:
                        run = dataclasses.replace(run, paths=(*run.paths, SAVE_LEVELS))
        # Saved (or already equal): the copy has nothing the file lacks.
        if apply and not refused and state.held is not None and state.entry is not None:
            paths.hub_config_file(state.hub, state.entry.name).unlink(missing_ok=True)
        if run is not None:
            try:
                file_undo.finish(run)
                backup_run = run.run_id
            except BackupError as exc:
                # The save is done, but without the record Undo cannot tell a later change from this one.
                _common.err(t("projconf.save.no_undo", error=str(exc)))
    doc = {"schema": SAVE_SCHEMA, "diff": diff, "written": written, "refused": refused}
    # Additive (plan 9.8): a written save names the backup run that undoes it (null when none could be kept).
    if written:
        doc["backup_run"] = backup_run
    # Additive (WS27): only a save that marked bare texts outdated says how many.
    if outdated:
        doc["outdated"] = outdated
    # A preview succeeds even when applying would be refused (contract).
    return doc, _common.FAILED if apply and refused else _common.OK


def _manifest_text(state: _State, apply: bool, expect: str | None = None) -> tuple[dict, int]:
    """``manifest-text``: preview, or write, the %key% fix of literal text in extension manifests."""
    document = manifest_text.plan(state.folder)
    refused: list[dict] = []
    written: list[str] = []
    if apply and not expect:
        # No path may write a plan nobody previewed: a missing (or empty) digest is refused before anything
        # else is looked at, even when the plan holds nothing to write, so the rule has no exception to learn.
        refused.append(_reason(NO_DIGEST))
    elif document["changes"]:
        # The same gate as Save to Project: a protected folder is never written, and an unapproved project
        # is refused. A preview still reports it, so a screen can offer Allow Changes before the click.
        outside = any(not path.resolve().is_relative_to(state.folder) for path, _text in document["_write"])
        if _target_paths().is_protected(state.folder) or outside:
            refused.append(_reason(PROTECTED))
        elif not _approved(state):
            refused.append(_reason(NOT_APPROVED))
        elif apply and expect != document["digest"]:
            # The files changed after the preview (or the digest is not the preview's): nothing is written.
            refused.append(_reason(CHANGED))
        elif apply:
            written = manifest_text.apply(state.folder, document)
    # The new file texts are for the writer only; they never reach the JSON.
    public = {k: v for k, v in document.items() if k != "_write"}
    public.update(written=written, refused=refused)
    return public, _common.FAILED if apply and refused else _common.OK


def run(args) -> int:
    """0 done, 1 refused or unreadable (document printed), 2 not a folder or cannot run."""
    folder = Path(args.folder)
    if not folder.is_dir():
        _common.err(t("projconf.error.not_folder", folder=args.folder))
        return _common.USAGE
    try:
        hub = _common.hub_root(args)
        # Every action but show writes: the settings are read and written back under the hub's write lock,
        # so two changes made at once never drop each other.
        # A change --dry-run writes nothing either, so it needs no lock (it only reads what a change would start from).
        read_only = args.action == "show" or (args.action == "change" and getattr(args, "dry_run", False))
        guard = contextlib.nullcontext() if read_only else lock.writing(hub)
        with guard:
            state = _load(hub, folder.resolve())
            doc, code = _act(state, args)
    except registry.RegistryError as exc:
        # The tool's own list of projects is damaged: nothing can be decided safely.
        _common.err(t("projects.damaged", detail=str(exc)))
        return _common.USAGE
    except lock.HubBusy as exc:
        # Another change held the lock for the whole wait; nothing was written.
        _common.err(str(exc))
        return _common.USAGE
    except OSError as exc:
        # A locked or read-only file; the atomic write left the old one in place.
        _common.err(t("projconf.error.write", detail=exc.strerror or type(exc).__name__))
        return _common.USAGE
    _common.print_json(doc)
    return code


def _act(state: _State, args) -> tuple[dict, int]:
    """One action on the loaded project: ``(document, exit code)``."""
    if args.action == "show":
        doc, code = _view(state), _common.FAILED if state.unreadable else _common.OK
    elif args.action == "change":
        value, shown = args.value, None
        # A many-action whose list is "-" reads it from standard input: thousands of entries do not
        # fit a command line, and one process then adds them all.
        action, sep, text = value.partition(":")
        if args.op == "english-variants" and action.strip().endswith("-many") and text == STDIN_LIST:
            shown = value
            # UTF-8 with or without a BOM, whatever the console's code page is.
            value = f"{action}:" + sys.stdin.buffer.read().decode("utf-8-sig", errors="replace")
        # WS27: the variety list ops take LANG=- the same way (LANG=LIST otherwise).
        lang, eq, listed = value.partition("=")
        if args.op.endswith("-many") and args.op in _VARIETY_LISTS and eq and listed == STDIN_LIST:
            shown = value
            value = f"{lang}=" + sys.stdin.buffer.read().decode("utf-8-sig", errors="replace")
        doc, code = _change(state, args.op, value, shown, args.backup_root, dry_run=getattr(args, "dry_run", False))
    elif args.action == "manifest-text":
        doc, code = _manifest_text(state, args.apply, args.expect)
    else:
        doc, code = _save(state, args.apply, args.backup_root)
    return doc, code

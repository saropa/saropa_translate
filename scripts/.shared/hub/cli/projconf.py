"""``projconf <folder>``: read and change a project's translation settings.

Command (``scripts/translate.py projconf ...``)::

    projconf <folder> show --json
    projconf <folder> change --op OP --value V --json
    projconf <folder> save --preview|--apply --json

Documents: ``docs/contracts/project-config*.v1.md``. The output is always
JSON; ``--json`` is accepted because the contract's command lines carry it.

Three places hold settings, in this order of precedence:

1. the tool's copy, ``<data>/project_configs/<name>.json`` (unsaved changes);
2. the project's file, ``<folder>/.saropa-translate/config.yaml``;
3. what ``project_config.detect`` finds on disk.

``show`` writes nothing. ``change`` writes only the tool's data folder (and
registers the folder there the first time). ``save --apply`` is the one write
into the project, refused unless the owner approved that project (ruling D30)
and always refused for protected folders.
"""
from __future__ import annotations

import copy
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from hub import project_config
from hub.engines.gate import _target_paths
from hub.l10n import t
from hub.locale_tags import fold
from hub.project_config import detect
from hub.project_config._io import JsonFileError, read_object, write_json_atomic
from hub.project_config.schema import LANGUAGE_NAMES
from hub.prompts import languages
from hub.settings import paths, register, registry

from . import _common

NAME = "projconf"
HELP = "projconf.help"
# The changes ``change --op`` accepts (contract C-D).
CHANGE_OPS = ("add-locale", "remove-locale", "add-dnt", "remove-dnt", "add-english-only",
              "remove-english-only", "set-source", "add-resource")

# Document schema ids, one place each.
VIEW_SCHEMA = "project-config.v1"
CHANGE_SCHEMA = "project-config-change.v1"
SAVE_SCHEMA = "project-config-save.v1"
# The refusal ids of the contracts; their English text is in projconf.json.
NOT_APPROVED = "projconf.refused.not_approved"
PROTECTED = "projconf.refused.protected"
INVALID = "projconf.refused.invalid_value"
UNREADABLE = "projconf.refused.unreadable"
# The parts of a settings file these commands change. A save replaces only
# these, so every other key of the project's file survives.
MANAGED = ("locales", "resources", "dnt_terms", "english_only")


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
    save = actions.add_parser("save", help=t("projconf.save.help"))
    # Exactly one of the two: a save without a flag must not write into the project.
    mode = save.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true", help=t("projconf.opt.preview"))
    mode.add_argument("--apply", action="store_true", help=t("projconf.opt.apply"))
    save.add_argument("--json", action="store_true", help=t("projconf.opt.json"))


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
    try:
        if state.file is not None:
            state.saved = _read_config(state.file, state.name, _relative(state, state.file))
        # Only a registered folder has a copy: an unregistered one must not
        # pick up the copy of another project with the same folder name.
        if state.entry is not None:
            held = paths.hub_config_file(hub, state.entry.name)
            state.held = _read_config(held, state.name, held.name)
    except (JsonFileError, project_config.ConfigError):
        state.unreadable = True
    return state


def _relative(state: _State, path: Path) -> str:
    """A project-relative path with forward slashes (documents never hold absolute paths)."""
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
    entry: dict = {"name": item.name, "adapter": item.adapter, "source": item.source, "pattern": item.pattern}
    spelled = {hub: tag for hub, tag in item.locales.items() if hub != tag}
    # Only recorded where the file spelling differs from the hub's tag.
    if spelled:
        entry["file_tags"] = spelled
    return entry


def _detected_config(name: str, found: list[detect.Detected]) -> dict:
    """The settings detection proposes; for English-only sets, a shell with no language yet."""
    built = detect.build_config(name, found)
    if built is not None:
        return built
    return {"schema": project_config.SCHEMA, "name": name, "locales": [],
            "resources": [_resource_entry(d) for d in found]}


def _working(state: _State, found: list[detect.Detected]) -> dict:
    """The settings in force: the tool's copy, else the project file, else the detected ones."""
    data = state.held if state.held is not None else state.saved
    return copy.deepcopy(data) if data is not None else _detected_config(state.name, found)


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
    """The English files of the settings, in resource order."""
    return [r.get("source") or r.get("pattern") or r["name"] for r in data.get("resources", [])]


def _candidates(data: Mapping, found: list[detect.Detected]) -> list[dict]:
    """The possible English files when there is more than one set; exactly one is ``likely``."""
    # The manifest is a companion of the code's texts, never an alternative to them: choosing it
    # as "the English file" would drop the bundle, so it is not offered.
    found = [d for d in found if not detect.widened(d)]
    # One set (or none) leaves nothing to choose.
    if len(found) < 2:
        return []
    used = set(_sources(data))
    # Prefer a file the settings already use, then the one with the most languages;
    # max keeps the first of equals, which is walk order.
    best = max(found, key=lambda d: (d.source in used, len(d.locales)))
    return [{"file": d.source, "likely": d is best} for d in found]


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


def _view(state: _State) -> dict:
    """The ``project-config.v1`` document."""
    doc: dict = {
        "schema": VIEW_SCHEMA,
        "error": _reason(UNREADABLE) if state.unreadable else None,
        "saved": {"exists": state.file is not None,
                  "file": _relative(state, state.file) if state.file else None,
                  "in_hub": state.entry is not None
                  and paths.hub_config_file(state.hub, state.entry.name).is_file()},
        "detected": {"locales": [], "resources": [], "candidates": [], "unlisted": []},
        "config": {"locales": [], "dnt_terms": [], "english_only": []},
        "names": {},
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
    on_disk = sorted({tag for d in found for tag in d.locales})
    listed = list(data.get("locales", []))
    doc["detected"] = {
        "locales": on_disk,
        "resources": [{"name": d.name, "adapter": d.adapter, "source": d.source, "pattern": d.pattern,
                       "locales": list(d.locales)} for d in found],
        "candidates": _candidates(data, found),
        # Each with the step that adds it, so the CLI reader is told what to do next.
        "unlisted": [{"file": d.source, "adapter": d.adapter, "locales": list(d.locales),
                      "next": t("projconf.unlisted.next", folder=str(state.folder), file=d.source)}
                     for d in unlisted(data, found)],
    }
    doc["config"] = {"locales": listed, "dnt_terms": list(data.get("dnt_terms", [])), "english_only": _keys(data)}
    doc["names"] = {tag: _language(tag) for tag in sorted(set(on_disk) | set(listed))}
    # Nothing detected (formats added by hand) says nothing about which languages exist.
    if found:
        disk, wanted = {fold(x) for x in on_disk}, {fold(x) for x in listed}
        doc["disagreements"] = (
            [{"kind": "on_disk_not_listed", "locale": x} for x in on_disk if fold(x) not in wanted]
            + [{"kind": "listed_not_on_disk", "locale": x} for x in listed if fold(x) not in disk])
    return doc


# ---- changes -------------------------------------------------------------------------


class _Invalid(ValueError):
    """The value cannot be used for this change."""


def _file_tag(resource: Mapping, locale: str, found: list[detect.Detected]) -> str:
    """How *resource*'s files spell *locale*: as found on disk, else by the format's convention."""
    for item in found:
        if item.source == resource.get("source"):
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
        # A resource with its own list would otherwise silently skip the new language.
        if "locales" in resource:
            resource["locales"] = [*resource["locales"], locale]
        spelled = _file_tag(resource, locale, found)
        if spelled != locale:
            resource["file_tags"] = {**resource.get("file_tags", {}), locale: spelled}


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
        if item.source == relative:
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


def _set_source(data: dict, value: str, folder: Path) -> None:
    """Make *value* the English file: the settings then hold that one set."""
    item = _derive_set(folder, value)
    # Keep the entry already written for this file: it may carry settings detection cannot know.
    entry = next((r for r in data.get("resources", []) if r.get("source") == item.source), None)
    data["resources"] = [entry or _resource_entry(item)]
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


def _apply_op(data: dict, op: str, value: str, folder: Path, found: list[detect.Detected]) -> None:
    """Change *data* in place; an already-true change leaves it equal."""
    if op == "add-resource":
        _add_resource(data, value, found)
    elif op == "add-locale":
        _add_locale(data, value.strip(), found)
    elif op == "remove-locale":
        _remove_locale(data, value.strip())
    elif op == "set-source":
        _set_source(data, value, folder)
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


def _change(state: _State, op: str, value: str) -> tuple[dict, int]:
    """``change``: edit the tool's copy; the project is not written."""
    applied, refused = False, []
    if state.unreadable:
        refused.append(_reason(UNREADABLE))
    else:
        found = _detected(state.folder)
        before = _working(state, found)
        data = copy.deepcopy(before)
        try:
            _apply_op(data, op, value, state.folder, found)
            if data != before:
                # Checked before it is kept, so the copy is never one the audit refuses.
                project_config.parse(data, state.name, label=NAME)
                held = paths.hub_config_file(state.hub, _register(state))
                # Back to what the project holds: there is nothing unsaved, so no copy.
                if data == state.saved:
                    held.unlink(missing_ok=True)
                    state.held = None
                else:
                    write_json_atomic(held, data)
                    state.held = data
                applied = True
        except (_Invalid, project_config.ConfigError):
            refused.append(_reason(INVALID))
    doc = {"schema": CHANGE_SCHEMA, "applied": applied, "op": op, "value": value, "refused": refused,
           "view": _view(state)}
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
    return merged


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
                        ("english_only", _keys), ("source", _sources)):
        old, new = read(before), read(after)
        # A new file is described by its path and lists; its English files are not a change.
        if old != new and not (field == "source" and state.saved is None):
            rows.append({"field": field, "before": old, "after": new})
    return rows


def _save(state: _State, apply: bool) -> tuple[dict, int]:
    """``save``: preview, or write the settings into an approved project."""
    # An existing file keeps its name (config.yaml or config.json).
    target = state.file or state.folder / project_config.CONFIG_DIR / project_config.CONFIG_NAMES[0]
    relative = _relative(state, target)
    refused: list[dict] = []
    diff: list[dict] = []
    written = None
    if state.unreadable:
        refused.append(_reason(UNREADABLE))
    else:
        after = _merged(state)
        diff = _diff(state, after, relative)
        if diff:
            # A linked .saropa-translate folder could lead somewhere else, so the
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
                    write_json_atomic(target, after)
                    written = relative
        # Saved (or already equal): the copy has nothing the file lacks.
        if apply and not refused and state.held is not None and state.entry is not None:
            paths.hub_config_file(state.hub, state.entry.name).unlink(missing_ok=True)
    doc = {"schema": SAVE_SCHEMA, "diff": diff, "written": written, "refused": refused}
    # A preview succeeds even when applying would be refused (contract).
    return doc, _common.FAILED if apply and refused else _common.OK


def run(args) -> int:
    """0 done, 1 refused or unreadable (document printed), 2 not a folder or cannot run."""
    folder = Path(args.folder)
    if not folder.is_dir():
        _common.err(t("projconf.error.not_folder", folder=args.folder))
        return _common.USAGE
    try:
        state = _load(_common.hub_root(args), folder.resolve())
        if args.action == "show":
            doc, code = _view(state), _common.FAILED if state.unreadable else _common.OK
        elif args.action == "change":
            doc, code = _change(state, args.op, args.value)
        else:
            doc, code = _save(state, args.apply)
    except registry.RegistryError as exc:
        # The tool's own list of projects is damaged: nothing can be decided safely.
        _common.err(t("projects.damaged", detail=str(exc)))
        return _common.USAGE
    except OSError as exc:
        # A locked or read-only file; the atomic write left the old one in place.
        _common.err(t("projconf.error.write", detail=exc.strerror or type(exc).__name__))
        return _common.USAGE
    _common.print_json(doc)
    return code

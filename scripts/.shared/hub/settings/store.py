"""Contract C15: the ``settings.v1`` read view and change requests (WS07 task 9, owner ruling R28).

``view(root)`` joins the shared settings, every registered project's
settings, the model choice (``hub.models``) and key status (C13) into one
JSON-ready object. ``apply_change(request, root)`` validates one change
request and, when allowed, writes it atomically to the hub settings files
and appends a history record (who, when, old, new, reason).

Where project settings come from: the project's own
``.saropa/translate/config.yaml`` (read only), overlaid with the hub-side
file ``settings/projects/<name>.json``. Writes go to that hub-side file
only, and only for a project whose migration the owner approved
(``migration_approved`` in the registry, ruling D30). For any other project
the change is refused and returned as a change set that the owner's session
files as a bug (ruling D35); nothing is written. This library never writes
into another project's folder.

Exception (settings UI ruling O-S2): the copies of the project-file fields
(``catalog.PROJECT_COPIES``: languages, glossary, words kept in English,
allowed differences) are written to the hub-side file only while the
project is NOT approved, and refused once it is, because the project's own
file is then their home.
"""
from __future__ import annotations

import copy
import datetime as _dt
from collections.abc import Mapping
from dataclasses import dataclass, field

from hub import project_config
from hub.project_config._io import (
    JsonFileError,
    append_jsonl,
    read_jsonl,
    read_object,
    write_json_atomic,
)

from hub.l10n import t

from . import catalog, fields, keys_bridge, models_bridge, overrides, paths, registry
from .lock import writing

SCHEMA = "settings.v1"
SHARED_FILE_SCHEMA = "settings-shared.v1"
PROJECT_FILE_SCHEMA = "settings-project.v1"
SHARED_SCOPE = "shared"
PROJECT_SCOPE_PREFIX = "project:"
CHANGE_SET_KIND = "settings.change_set"
NOT_APPROVED = "migration not approved"
# Result statuses of apply_change, in one place.
APPLIED = "applied"
UNCHANGED = "unchanged"
INVALID = "invalid"
REFUSED = "refused"
CHANGE_SET = "change_set"
# Path heads per scope (they mirror the view: shared.*, projects[].settings.*). Spelled once in the
# catalog, whose rows name their settings set paths with the same heads (plan step 3).
_SHARED_HEAD = catalog.SHARED_HEAD
_PROJECT_HEAD = catalog.PROJECT_HEAD
_TOP_FIELDS = tuple(fields.TOP)
_KEYS_HEAD = "keys"
# Shared sections whose change can move the translation memory database (WS12).
_TM_SECTIONS = ("tm", "storage")


class SettingsError(RuntimeError):
    """A hub settings file is damaged; the view refuses to show defaults over it."""


@dataclass
class ChangeResult:
    """Outcome of one change request (JSON-ready through ``as_dict``).

    ``status`` is ``applied``, ``unchanged`` (value already set; nothing
    written), ``invalid`` (problems listed), ``refused`` (never allowed here,
    such as keys) or ``change_set`` (project not editable; ``change_set``
    holds what the owner's session files as a bug).
    """

    status: str
    scope: str
    path: str
    problems: list[str] = field(default_factory=list)
    old: object = None
    new: object = None
    change_set: dict | None = None

    def as_dict(self) -> dict:
        """JSON-ready form for the CLI, the dashboard and the extension bridge."""
        return {"status": self.status, "scope": self.scope, "path": self.path, "problems": list(self.problems),
                "old": self.old, "new": self.new, "change_set": self.change_set}


# ----- reading ----------------------------------------------------------


def _shared_doc(root) -> dict:
    """The shared settings file, or an empty one; a damaged file raises SettingsError."""
    path = paths.shared_file(root)
    try:
        data = read_object(path, label=f"{paths.SETTINGS_FOLDER}/{paths.SHARED_FILE}")
    except JsonFileError as exc:
        raise SettingsError(str(exc)) from exc
    # First run: nothing stored yet, so every section shows its default.
    if data is None:
        return {"schema": SHARED_FILE_SCHEMA, "shared": {}}
    if data.get("schema") != SHARED_FILE_SCHEMA or not isinstance(data.get("shared", {}), dict):
        raise SettingsError(f"{paths.SHARED_FILE}: schema must be {SHARED_FILE_SCHEMA!r} with a shared object")
    data.setdefault("shared", {})
    return data


def _project_doc(root, name: str) -> dict:
    """The hub-side override file of one project, or an empty one."""
    label = f"{paths.SETTINGS_FOLDER}/{paths.PROJECTS_FOLDER}/{name}.json"
    try:
        data = read_object(paths.project_file(root, name), label=label)
    except JsonFileError as exc:
        raise SettingsError(str(exc)) from exc
    # No overrides stored for this project yet.
    if data is None:
        return {"schema": PROJECT_FILE_SCHEMA, "project": name, "settings": {}}
    if data.get("schema") != PROJECT_FILE_SCHEMA or not isinstance(data.get("settings", {}), dict):
        raise SettingsError(f"{label}: schema must be {PROJECT_FILE_SCHEMA!r} with a settings object")
    data.setdefault("settings", {})
    return data


def _shared_view(root) -> tuple[dict, object]:
    """``(shared block, ui_locale)`` with defaults for every section not stored."""
    doc = _shared_doc(root)
    stored = doc["shared"]
    shared = {name: copy.deepcopy(stored[name]) if name in stored else fields.default(fields.SHARED, name)
              for name in fields.SHARED}
    # The model choice lives in hub.models (WS17), never in shared.json.
    shared["model_selection"] = models_bridge.read(root)
    return shared, doc.get("ui_locale", fields.default(fields.TOP, "ui_locale"))


def _parity_as_data(item: project_config.ParityException) -> dict:
    """A parsed parity exception back in its config form (dates as text, empty scopes left out)."""
    out: dict = {"key": item.key, "approved_on": item.approved_on.isoformat()}
    # Optional fields appear only when set, as the owner wrote them.
    if item.resource is not None:
        out["resource"] = item.resource
    if item.locales:
        out["locales"] = list(item.locales)
    if item.reason:
        out["reason"] = item.reason
    return out


def _from_config(root, entry: registry.RegisteredProject) -> tuple[dict, list[dict], set[str]]:
    """``(settings, config_findings, resource names)`` read from the project's own config."""
    settings = {name: fields.default(fields.PROJECT, name) for name in fields.PROJECT}
    # A registered root that is gone is reported, not treated as an empty project.
    if not entry.path.is_dir():
        return settings, [{"rule_id": "project.root_missing", "severity": "high",
                           "detail": "the registered project folder does not exist"}], set()
    try:
        cfg = project_config.load(entry.path, entry.name, fallback=paths.hub_config_file(root, entry.name))
    except project_config.ConfigError as exc:
        return settings, [{"rule_id": "config.invalid", "severity": "high", "detail": p}
                          for p in exc.problems], set()
    settings["locales"] = list(cfg.locales)
    settings["do_not_translate"] = list(cfg.dnt_terms)
    settings["parity_exceptions"] = [_parity_as_data(p) for p in cfg.parity_exceptions]
    return settings, [], {r.name for r in cfg.resources}


def _project_view(root, entry: registry.RegisteredProject) -> dict:
    """One ``projects[]`` item of the view."""
    settings, findings, _ = _from_config(root, entry)
    overrides = _project_doc(root, entry.name)["settings"]
    for name, value in overrides.items():
        # Only known sections are shown; a stray key in the file is ignored, not echoed.
        if name in fields.PROJECT:
            settings[name] = copy.deepcopy(value)
    return {"name": entry.name, "editable": entry.migration_approved,
            "editable_reason": None if entry.migration_approved else NOT_APPROVED,
            # Settings UI plan step 8 (ruling O-S2): the tool's copies of the project-file fields are written
            # only while changes to the project are not allowed; the screen says which home is in use.
            "copy_editable": not entry.migration_approved,
            # The project list fields shown where they are used (rows E1 and E3): runs and their languages.
            "active": entry.active, "run_locales": list(entry.locales),
            "settings": settings, "config_findings": findings}


def view(root=None, *, key_store=None, environ=None) -> dict:
    """The ``settings.v1`` view (contract C15) for the hub root *root*.

    Raises SettingsError for a damaged hub settings file or registry; a
    damaged project config is reported in that project's ``config_findings``.
    *key_store* replaces the WS20 store under the root (tests only).
    *environ* replaces ``os.environ`` for the environment scan (tests only).
    """
    base = paths.hub_root(root)
    shared, ui_locale = _shared_view(base)
    try:
        entries = registry.load(base)
    except registry.RegistryError as exc:
        raise SettingsError(str(exc)) from exc
    keys, key_source = keys_bridge.read(base, models_bridge.keyed_engines(), key_store)
    # Settings UI plan step 1: every setting with its explanation, and the value in use for each tool-side
    # shared setting. The doc is read again (cheap) so "saved" means saved, not filled in with defaults.
    doc = _shared_doc(base)
    # Plan step 2: the PC variables that are set and what they replace; key values never leave the scan.
    found = overrides.scan(environ, t)
    in_use = catalog.effective(doc["shared"], doc, shared["model_selection"], models_bridge.read_per_language(base),
                               found)
    return {"schema": SCHEMA, "ui_locale": ui_locale, "shared": shared,
            "projects": [_project_view(base, e) for e in entries], "keys": keys,
            "source": {"shared": "hub settings folder", "projects": "per project", "keys": key_source},
            "catalog": catalog.as_data(t), "effective": in_use, "overrides": found,
            # UI plan 9.7 (additive): the "Pause when the PC is busy" word the nine saved thresholds match
            # (sooner, recommended, later), or null when they were set one by one; `settings pause-preset`
            # writes a word.
            "pause_preset": _pause_preset(shared)}


def _pause_preset(shared: Mapping) -> str | None:
    """The preset word of the saved busy thresholds (``daemon.admission.preset_of``), or None for custom."""
    # Imported on use, as fields.py does for the daemon section: only the view needs the admission module.
    from daemon import admission  # noqa: PLC0415

    daemon = shared.get("daemon") if isinstance(shared.get("daemon"), Mapping) else {}
    pause = daemon.get("auto_pause") if isinstance(daemon.get("auto_pause"), Mapping) else {}
    return admission.preset_of(admission.upgraded(pause))


def history(root=None) -> list[dict]:
    """Every history record, oldest first."""
    base = paths.hub_root(root)
    try:
        return read_jsonl(paths.history_file(base), label=f"{paths.SETTINGS_FOLDER}/{paths.HISTORY_FILE}")
    except JsonFileError as exc:
        raise SettingsError(str(exc)) from exc


def stored_section(root, name: str, *, project: str | None = None) -> object:
    """One section as stored (or its default), without building the whole view.

    For readers that need one value often, such as the agent access level
    (WS25), where ``view`` would also read the registry, models and keys.
    *project* picks that project's hub-side overrides; its own config file
    is not read (sections read here are hub-only). Raises SettingsError for
    a damaged file.
    """
    base = paths.hub_root(root)
    if project is None:
        stored = _shared_doc(base)["shared"]
        return copy.deepcopy(stored[name]) if name in stored else fields.default(fields.SHARED, name)
    stored = _project_doc(base, project)["settings"]
    return copy.deepcopy(stored[name]) if name in stored else fields.default(fields.PROJECT, name)


# ----- changing ---------------------------------------------------------


_MISSING = object()


def _get(container: Mapping, parts: list[str]) -> object:
    """Value at *parts* under *container*, or ``None`` when absent."""
    node: object = container
    for part in parts:
        # A missing step means the value is not set.
        if not isinstance(node, Mapping) or part not in node:
            return None
        node = node[part]
    return copy.deepcopy(node)


def _set(container: dict, parts: list[str], value: object) -> str | None:
    """Set (or, for None, remove) the value at *parts*; returns a problem or None."""
    node = container
    for part in parts[:-1]:
        child = node.get(part, _MISSING)
        # Intermediate objects are created, so a nested field can be set first.
        if child is _MISSING or child is None:
            child = node[part] = {}
        if not isinstance(child, dict):
            return f"{part}: is not an object; set the whole value instead"
        node = child
    # None removes a nested field (back to unset); a top-level None is handled by the caller.
    if value is None:
        node.pop(parts[-1], None)
    else:
        node[parts[-1]] = copy.deepcopy(value)
    return None


def _parse_request(request: Mapping) -> tuple[str, list[str], object, str, list[str]]:
    """``(scope, path parts, value, reason, problems)`` from a raw request."""
    problems: list[str] = []
    scope = request.get("scope")
    path = request.get("path")
    reason = request.get("reason", "")
    if not isinstance(scope, str) or not (scope == SHARED_SCOPE or scope.startswith(PROJECT_SCOPE_PREFIX)):
        problems.append("scope: must be 'shared' or 'project:<name>'")
    if not isinstance(path, str) or not path or any(not p for p in path.split(".")):
        problems.append("path: must be a dotted path such as 'shared.languages'")
    if "value" not in request:
        problems.append("value: required (null resets the field)")
    if not isinstance(reason, str):
        problems.append("reason: must be text")
        reason = ""
    for key in request:
        # Unknown fields would be dropped silently; refuse them instead.
        if key not in ("scope", "path", "value", "reason"):
            problems.append(f"{key}: unknown field")
    parts = path.split(".") if isinstance(path, str) else []
    return (scope if isinstance(scope, str) else ""), parts, request.get("value"), reason, problems


def _now(now: _dt.datetime | None) -> _dt.datetime:
    """The current UTC time, or the injected one (tests)."""
    return now if now is not None else _dt.datetime.now(_dt.timezone.utc)


def _stamp(moment: _dt.datetime) -> str:
    """ISO 8601 UTC with a ``Z`` suffix, seconds precision."""
    return moment.astimezone(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _record(base, actor: str, moment: _dt.datetime, scope: str, path: str, old: object, new: object,
            reason: str) -> None:
    """Append one history record (C15: who, when, old, new, reason)."""
    append_jsonl(paths.history_file(base), {"when": _stamp(moment), "who": actor, "scope": scope, "path": path,
                                            "old": old, "new": new, "reason": reason})


def apply_change(request: Mapping, root=None, *, actor: str = "cli",
                 now: _dt.datetime | None = None) -> ChangeResult:
    """Validate and apply one C15 change request; see :class:`ChangeResult` for outcomes.

    Nothing is written unless the result is ``applied``. *actor* is the
    "who" of the history record (``cli``, ``extension``, ``dashboard``); it
    is a role name, never a user name (contributor rule 3.4).
    """
    base = paths.hub_root(root)
    scope, parts, value, reason, problems = _parse_request(request)
    path = ".".join(parts)
    if problems:
        return ChangeResult(INVALID, scope, path, problems)
    # Keys never pass through settings (C13, owner ruling R26).
    if parts[0] == _KEYS_HEAD or (len(parts) > 1 and parts[1] == _KEYS_HEAD):
        return ChangeResult(REFUSED, scope, path, ["API keys change only through the key store (C13)"])
    # One writer at a time from the read to the write, or a change made in between would be lost.
    with writing(base):
        if scope == SHARED_SCOPE:
            return _apply_shared(base, parts, value, reason, actor, _now(now))
        return _apply_project(base, scope[len(PROJECT_SCOPE_PREFIX):], parts, value, reason, actor, _now(now))


def _apply_shared(base, parts: list[str], value: object, reason: str, actor: str,
                  moment: _dt.datetime) -> ChangeResult:
    """A change to ``ui_locale`` or a ``shared.<section>`` field."""
    path = ".".join(parts)
    doc = _shared_doc(base)
    # ui_locale is the one top-level field (WS21 settings.ui_locale).
    if parts[0] in _TOP_FIELDS and len(parts) == 1:
        old = doc.get(parts[0], fields.default(fields.TOP, parts[0]))
        problems = fields.TOP[parts[0]][1](value, path)
        if problems:
            return ChangeResult(INVALID, SHARED_SCOPE, path, problems, old, value)
        if old == value:
            return ChangeResult(UNCHANGED, SHARED_SCOPE, path, [], old, value)
        doc[parts[0]] = value
        write_json_atomic(paths.shared_file(base), doc)
        _record(base, actor, moment, SHARED_SCOPE, path, old, value, reason)
        return ChangeResult(APPLIED, SHARED_SCOPE, path, [], old, value)
    if parts[0] != _SHARED_HEAD or len(parts) < 2 or parts[1] not in fields.SHARED:
        known = ", ".join([*_TOP_FIELDS, *(f"{_SHARED_HEAD}.{n}" for n in fields.SHARED)])
        return ChangeResult(INVALID, SHARED_SCOPE, path, [f"path: unknown setting; known: {known}"])
    section = parts[1]
    shared, _ = _shared_view(base)
    current = shared[section]
    updated, problem = _updated(current, parts[2:], value, fields.default(fields.SHARED, section))
    if problem:
        return ChangeResult(INVALID, SHARED_SCOPE, path, [problem], _get(shared, parts[1:]), value)
    problems = fields.SHARED[section][1](updated, f"{_SHARED_HEAD}.{section}")
    old = _get(shared, parts[1:])
    if problems:
        return ChangeResult(INVALID, SHARED_SCOPE, path, problems, old, value)
    new = _get({section: updated}, parts[1:])
    if updated == current:
        return ChangeResult(UNCHANGED, SHARED_SCOPE, path, [], old, new)
    # The model choice is written by hub.models (C15), not into shared.json.
    if section == "model_selection":
        found, resolved = models_bridge.check(updated, base)
        if found:
            return ChangeResult(INVALID, SHARED_SCOPE, path, found, old, value)
        stored = models_bridge.write(base, resolved, moment.date())
        new = _get({section: stored}, parts[1:])
        _record(base, actor, moment, SHARED_SCOPE, path, old, new, reason)
        return ChangeResult(APPLIED, SHARED_SCOPE, path, [], old, new)
    # Both sections can move the translation memory database: a move must never lead
    # to an empty database where one is expected (WS12 task 8, plan 7.6).
    if section in _TM_SECTIONS:
        from hub.memory import tm_settings  # noqa: PLC0415  (loaded only for these sections)
        found = tm_settings.change_problems(base, shared, {**shared, section: updated})
        if found:
            return ChangeResult(INVALID, SHARED_SCOPE, path, found, old, value)
    doc["shared"][section] = updated
    write_json_atomic(paths.shared_file(base), doc)
    _record(base, actor, moment, SHARED_SCOPE, path, old, new, reason)
    return ChangeResult(APPLIED, SHARED_SCOPE, path, [], old, new)


def _updated(current: object, rest: list[str], value: object, default: object) -> tuple[object, str | None]:
    """The section after setting *value* at *rest* inside it; ``(section, problem)``."""
    # Whole-section change: null resets to the default.
    if not rest:
        return (copy.deepcopy(default) if value is None else copy.deepcopy(value)), None
    # Lists are replaced whole; a dotted path cannot address an item.
    if not isinstance(current, dict):
        return current, "path: this setting is a list; set the whole list"
    section = copy.deepcopy(current)
    problem = _set(section, rest, value)
    return section, problem


def _apply_project(base, name: str, parts: list[str], value: object, reason: str, actor: str,
                   moment: _dt.datetime) -> ChangeResult:
    """A change to ``settings.<section>`` of one registered project."""
    scope = f"{PROJECT_SCOPE_PREFIX}{name}"
    path = ".".join(parts)
    try:
        entry = registry.find(registry.load(base), name)
    except registry.RegistryError as exc:
        raise SettingsError(str(exc)) from exc
    # Only registered projects have settings.
    if entry is None:
        return ChangeResult(INVALID, scope, path, [f"scope: project {name!r} is not registered"])
    if parts[0] != _PROJECT_HEAD or len(parts) < 2 or parts[1] not in fields.PROJECT:
        known = ", ".join(f"{_PROJECT_HEAD}.{n}" for n in fields.PROJECT)
        return ChangeResult(INVALID, scope, path, [f"path: unknown project setting; known: {known}"])
    section = parts[1]
    # Ruling O-S2: the project's own file is the home of its languages, words, glossary and allowed
    # differences. The tool keeps its copy only while changes to the project are not allowed, so once they
    # are, the copy is no longer written and the change belongs in the project's file (projconf).
    copy_section = section in catalog.PROJECT_COPIES
    if copy_section and entry.migration_approved:
        return ChangeResult(INVALID, scope, path, [t("cli.settings.project_home", path=path, name=name)])
    current_view = _project_view(base, entry)["settings"]
    current = current_view[section]
    updated, problem = _updated(current, parts[2:], value, fields.default(fields.PROJECT, section))
    old = _get(current_view, parts[1:])
    if problem:
        return ChangeResult(INVALID, scope, path, [problem], old, value)
    where = f"{_PROJECT_HEAD}.{section}"
    if section == "parity_exceptions":
        _, _, resources = _from_config(base, entry)
        problems = fields._parity_exceptions(updated, where, resources)
    else:
        problems = fields.PROJECT[section][1](updated, where)
    if problems:
        return ChangeResult(INVALID, scope, path, problems, old, value)
    new = _get({section: updated}, parts[1:])
    if updated == current:
        return ChangeResult(UNCHANGED, scope, path, [], old, new)
    # Not approved for migration: nothing is written; the owner's session
    # files the change set as a bug in the hub (D35). The copies of O-S2 are the exception: the tool's
    # folder is exactly where they are kept while the project does not allow changes.
    if not entry.migration_approved and not copy_section:
        change_set = {"kind": CHANGE_SET_KIND, "project": name, "path": path, "old": old, "new": new,
                      "reason": reason, "requested_at": _stamp(moment), "requested_by": actor,
                      "why": NOT_APPROVED}
        return ChangeResult(CHANGE_SET, scope, path, [NOT_APPROVED], old, new, change_set)
    doc = _project_doc(base, name)
    doc["settings"][section] = updated
    write_json_atomic(paths.project_file(base, name), doc)
    _record(base, actor, moment, scope, path, old, new, reason)
    return ChangeResult(APPLIED, scope, path, [], old, new)

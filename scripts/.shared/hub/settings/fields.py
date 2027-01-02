"""Fields of the C15 settings view: defaults and validation (WS07 task 9).

Each settings section has a default and a validator that returns a list of
problems (empty when valid). A change request is applied to a copy of its
section and the whole section is validated afterwards, so a change at a
nested path (``shared.schedule.overnight.start``) is checked in context.

Shared sections (``shared.<name>``): ``languages`` (WS21: the language list,
default ``["fr"]``), ``model_selection`` (written through ``hub.models``),
``glossary``, ``do_not_translate``, ``schedule`` and ``limits`` (read by
WS11), ``storage``, ``daemon`` (WS11) and ``tm`` (WS12). ``ui_locale`` sits at the top of the view (WS21
``settings.ui_locale``): null means "OS locale if a catalog exists, else
English", resolved by ``hub.l10n``.

Project sections (``settings.<name>`` under one project): ``locales``,
``glossary``, ``do_not_translate``, ``parity_exceptions`` and
``allow_cloud_engines`` (WS20 opt-in, default false) and ``tm`` (WS12
cross-project reuse, default ``exact``) and ``nearby_texts`` (nearby texts as reference, default
true) and ``format_json`` (format the JSON language files after a run and in Repair, default true). The shared ``tm`` section (WS12)
holds the translation memory database file and export repository, and
``keys_from_env`` (WS20 open item 2, default false) lets the key store also
read an engine key from an environment variable.
"""
from __future__ import annotations

import copy
import math
import re
from collections.abc import Callable
from pathlib import Path

import data_paths as _data_paths
from hub.keystore import optin as _cloud
from hub.keystore import store as _keystore
from hub.memory import removals as _removals
from hub.project_config import schema as _config_schema
from hub.translate import nearby as _nearby
from hub.write import json_format as _json_format
from hub.write import backup_retention as _retention

LOCALE_TAG = _config_schema.LOCALE_TAG
# Weekday names as plan 9.3 writes them.
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_CLOCK = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")

Validator = Callable[[object, str], list[str]]


def _locale_list(value: object, where: str) -> list[str]:
    """Distinct target locale tags (English excluded: it is the source)."""
    if not isinstance(value, list):
        return [f"{where}: must be a list of locale tags"]
    problems: list[str] = []
    seen: set[str] = set()
    for i, tag in enumerate(value):
        if not isinstance(tag, str) or not LOCALE_TAG.match(tag):
            problems.append(f"{where}[{i}]: {tag!r} is not a locale tag such as 'de' or 'pt-BR'")
        elif tag.lower() in seen:
            problems.append(f"{where}[{i}]: {tag!r} is listed twice")
        elif tag.lower() == "en":
            # English is the source and always available, never a target.
            problems.append(f"{where}[{i}]: 'en' is the source language, not a target")
        else:
            seen.add(tag.lower())
    return problems


def _ui_locale(value: object, where: str) -> list[str]:
    """Null (follow the OS) or one locale tag."""
    # Null is the documented default: OS locale, then English.
    if value is None:
        return []
    if not isinstance(value, str) or not LOCALE_TAG.match(value):
        return [f"{where}: must be null or a locale tag such as 'fr'"]
    return []


def _text_list(value: object, where: str) -> list[str]:
    """Distinct non-empty strings (do-not-translate terms)."""
    if not isinstance(value, list):
        return [f"{where}: must be a list of terms"]
    problems: list[str] = []
    seen: set[str] = set()
    for i, term in enumerate(value):
        if not isinstance(term, str) or not term.strip():
            problems.append(f"{where}[{i}]: must be non-empty text")
        elif term in seen:
            problems.append(f"{where}[{i}]: {term!r} is listed twice")
        else:
            seen.add(term)
    return problems


def _glossary(value: object, where: str) -> list[str]:
    """Entries ``{"term", "translations": {locale: text}, "note"}``; ``term`` required."""
    if not isinstance(value, list):
        return [f"{where}: must be a list of entries"]
    problems: list[str] = []
    for i, item in enumerate(value):
        at = f"{where}[{i}]"
        if not isinstance(item, dict):
            problems.append(f"{at}: must be an object")
            continue
        for key in item:
            # Typos would drop a translation silently.
            if key not in ("term", "translations", "note"):
                problems.append(f"{at}.{key}: unknown key")
        term = item.get("term")
        if not isinstance(term, str) or not term.strip():
            problems.append(f"{at}.term: must be non-empty text")
        translations = item.get("translations", {})
        if not isinstance(translations, dict):
            problems.append(f"{at}.translations: must map locale tags to text")
        else:
            for tag, text in translations.items():
                if not LOCALE_TAG.match(tag) or not isinstance(text, str) or not text.strip():
                    problems.append(f"{at}.translations.{tag}: needs a locale tag and non-empty text")
        if "note" in item and not isinstance(item["note"], str):
            problems.append(f"{at}.note: must be text")
    return problems


def _schedule(value: object, where: str) -> list[str]:
    """``{"overnight": {"start", "stop_by", "days"}, "max_gpu_hours_per_night"}`` (plan 9.3)."""
    if not isinstance(value, dict):
        return [f"{where}: must be an object"]
    problems: list[str] = []
    for key in value:
        if key not in ("overnight", "max_gpu_hours_per_night"):
            problems.append(f"{where}.{key}: unknown key")
    window = value.get("overnight")
    if window is not None:
        if not isinstance(window, dict):
            problems.append(f"{where}.overnight: must be an object")
        else:
            for key in window:
                if key not in ("start", "stop_by", "days"):
                    problems.append(f"{where}.overnight.{key}: unknown key")
            for key in ("start", "stop_by"):
                # Missing ends are allowed while a window is being built up field by field.
                if key in window and (not isinstance(window[key], str) or not _CLOCK.match(window[key])):
                    problems.append(f"{where}.overnight.{key}: must be a time written HH:MM")
            days = window.get("days")
            if days is not None and (not isinstance(days, list) or not days
                                     or any(d not in DAYS for d in days) or len(set(days)) != len(days)):
                problems.append(f"{where}.overnight.days: must be distinct days from {', '.join(DAYS)}")
    hours = value.get("max_gpu_hours_per_night")
    if hours is not None and (isinstance(hours, bool) or not isinstance(hours, (int, float))
                              or not 0 <= hours <= 24):
        problems.append(f"{where}.max_gpu_hours_per_night: must be a number of 0 (no limit) or more and at most 24")
    return problems


# Limits of plan 6.9: name -> (number type, description for the error).
_LIMITS = {"max_strings": int, "max_hours": float, "max_validation_failures": int}


def _limits(value: object, where: str) -> list[str]:
    """Job limits (plan 6.9); each is null (no limit) or a positive number."""
    if not isinstance(value, dict):
        return [f"{where}: must be an object"]
    problems: list[str] = []
    for key, number in value.items():
        kind = _LIMITS.get(key)
        if kind is None:
            problems.append(f"{where}.{key}: unknown limit; known: {', '.join(_LIMITS)}")
            continue
        # Null clears a limit.
        if number is None:
            continue
        ok_type = isinstance(number, int) if kind is int else isinstance(number, (int, float))
        # Infinity passes "> 0" but is not JSON: the saved file could no longer be read by the screens.
        if isinstance(number, bool) or not ok_type or number <= 0 or not math.isfinite(number):
            problems.append(f"{where}.{key}: must be a positive {'whole number' if kind is int else 'number'}")
    return problems


# Storage roles of plan 11.2: engine model files, cache, translation memory.
_STORAGE = ("models", "cache", "tm")


def _storage(value: object, where: str) -> list[str]:
    """Folders per role; each is null (default) or a non-empty path on this machine."""
    if not isinstance(value, dict):
        return [f"{where}: must be an object"]
    problems: list[str] = []
    for key, folder in value.items():
        if key not in _STORAGE:
            problems.append(f"{where}.{key}: unknown storage role; known: {', '.join(_STORAGE)}")
        elif folder is not None and (not isinstance(folder, str) or not folder.strip()):
            problems.append(f"{where}.{key}: must be a folder path or null")
    return problems


def _model_selection(value: object, where: str) -> list[str]:
    """Shape only; the model id and version are checked against the registry in ``models_bridge``."""
    if not isinstance(value, dict):
        return [f"{where}: must be an object with model and version"]
    problems: list[str] = []
    for key in value:
        if key not in ("model", "version", "use", "territory"):
            problems.append(f"{where}.{key}: unknown key")
    for key in ("model", "version"):
        if not isinstance(value.get(key), str) or not value[key].strip():
            problems.append(f"{where}.{key}: required text")
    return problems


def _parity_exceptions(value: object, where: str, resources: set[str] | None = None) -> list[str]:
    """Same rules as the project config (approval date required)."""
    problems: list[str] = []
    found = _config_schema._parity(value, resources or set(), problems)
    del found  # only the problems matter here
    # The config validator labels problems with its own key name; relabel to the settings path.
    return [p.replace("parity_exceptions", where, 1) for p in problems]


def _protected_folders(value: object, where: str) -> list[str]:
    """Distinct absolute folder paths the tool must never change (settings UI ruling O-S5).

    Absolute only: a relative path would protect a different folder depending
    on where the tool runs. The list only adds protection; saropa_lints is
    protected in code whether or not it is listed here.
    """
    if not isinstance(value, list):
        return [f"{where}: must be a list of folder paths"]
    problems: list[str] = []
    seen: set[str] = set()
    for i, folder in enumerate(value):
        if not isinstance(folder, str) or not folder.strip() or not folder.isprintable():
            problems.append(f"{where}[{i}]: must be a folder path")
        elif not Path(folder.strip()).is_absolute():
            # Fix: the example named the owner's source folder, which the package check refuses as a
            # machine path in a bundled tool file; the data folder example is one it accepts.
            problems.append(f"{where}[{i}]: {folder!r} must be a full path such as D:\\data\\project")
        elif folder.strip().casefold() in seen:
            # Windows folder names ignore case, so two spellings are one folder.
            problems.append(f"{where}[{i}]: {folder!r} is listed twice")
        else:
            seen.add(folder.strip().casefold())
    return problems


def _backups(value: object, where: str) -> list[str]:
    """The backup retention section: ``{"keep": N}`` with N a whole number from 1 (owner ruling: default 5, minimum 1)."""
    if not isinstance(value, dict):
        return [f"{where}: must be an object"]
    problems = [f"{where}.{key}: unknown key" for key in value if key != _retention.SETTING_KEY]
    keep = value.get(_retention.SETTING_KEY, _retention.DEFAULT_KEEP)
    # bool is an int in Python; true must not pass as 1. Below the minimum would let a pass remove every backup.
    if isinstance(keep, bool) or not isinstance(keep, int) or not _retention.MIN_KEEP <= keep <= _retention.MAX_KEEP:
        problems.append(f"{where}.keep: must be a whole number from {_retention.MIN_KEEP} to {_retention.MAX_KEEP}")
    return problems


def _flag(value: object, where: str) -> list[str]:
    """A real boolean; the strings "true" and "false" are refused (WS20 opt-in reads ``is True``)."""
    if not isinstance(value, bool):
        return [f"{where}: must be true or false"]
    return []


def _daemon(value: object, where: str) -> list[str]:
    """The daemon's own settings (WS11 task 7); validated by ``daemon.settings.check``."""
    # Imported here: hub.settings must not load the daemon package unless this section is checked.
    from daemon import settings as daemon_settings  # noqa: PLC0415
    return daemon_settings.check(value, where)


def _engine(value: object, where: str) -> list[str]:
    """The engine settings (WS10): model (D7), placeholder modes (D8), Ollama options."""
    # Imported here: hub.settings must not load the engine package unless this section is checked.
    from hub.engines import settings as engine_settings  # noqa: PLC0415
    return engine_settings.check(value, where)


def _tm(value: object, where: str) -> list[str]:
    """Translation memory locations (WS12 task 8); validated by ``hub.memory.tm_settings``."""
    # Imported here, as for the daemon: only a check of this section loads it.
    from hub.memory import tm_settings  # noqa: PLC0415
    return tm_settings.check_shared(value, where)


def _tm_project(value: object, where: str) -> list[str]:
    """Cross-project reuse of one project (WS12 task 8, D21); validated by ``hub.memory.tm_settings``."""
    from hub.memory import tm_settings  # noqa: PLC0415
    return tm_settings.check_project(value, where)


def _agents(value: object, where: str) -> list[str]:
    """Agent access of the hub (WS25, ruling D36); validated by ``hub.mcp.access``."""
    # Imported here, as for the daemon: only a check of this section loads it.
    from hub.mcp import access  # noqa: PLC0415
    return access.check_shared(value, where)


def _agents_project(value: object, where: str) -> list[str]:
    """Agent access override and unattended caps of one project (WS25, D36)."""
    from hub.mcp import access  # noqa: PLC0415
    return access.check_project(value, where)


# Shared sections: name -> (default, validator). The one place they are listed.
SHARED: dict[str, tuple[object, Validator]] = {
    "languages": (["fr"], _locale_list),
    "model_selection": ({}, _model_selection),
    "glossary": ([], _glossary),
    "do_not_translate": ([], _text_list),
    "schedule": ({}, _schedule),
    "limits": ({}, _limits),
    "storage": ({}, _storage),
    # WS11 task 7: daily cap, keep-awake, auto-pause thresholds, job alerts, logs.
    "daemon": ({}, _daemon),
    # WS10: model (D7) and placeholder modes (D8) as settings, so E1b sets them without a code change.
    "engine": ({}, _engine),
    # WS12 task 8 (D20): database file and export repository; null means the default.
    "tm": ({"database": None, "export_repo": None}, _tm),
    # WS20 open item 2 (owner guidance R32): also read an engine key from an
    # environment variable; default off. Name and default live in the key store.
    _keystore.ENV_SETTING: (_keystore.ENV_DEFAULT, _flag),
    # WS25 (ruling D36): what LLM agents may do through translate.py mcp; default user_directed.
    "agents": ({"access": "user_directed"}, _agents),
    # Settings UI ruling O-S5: more folders never changed by the tool, read by target_paths.is_protected
    # through data_paths (which names the setting, since it is read before the hub package is importable).
    _data_paths.PROTECTED_SETTING: ([], _protected_folders),
    # Contract C12 points 1-2 (owner ruling 2026-12-13): remove a value failing a hard check as soon as a
    # check finds it; default off, so only the owner's click removes. Name and default live in hub.memory.removals.
    _removals.SETTING: (_removals.DEFAULT, _flag),
    # Owner ruling: keep the newest N backups per project (default 5, minimum 1); older ones are removed after
    # each backup. Name, default and limits live in hub.write.backup_retention.
    _retention.SETTING_SECTION: ({_retention.SETTING_KEY: _retention.DEFAULT_KEEP}, _backups),
}
# Top-level fields of the shared settings file outside ``shared``.
TOP: dict[str, tuple[object, Validator]] = {"ui_locale": (None, _ui_locale)}
# Project sections. parity_exceptions needs the project's resource names, so
# store.py calls _parity_exceptions with them.
PROJECT: dict[str, tuple[object, Validator]] = {
    "locales": ([], _locale_list),
    "glossary": ([], _glossary),
    "do_not_translate": ([], _text_list),
    "parity_exceptions": ([], _parity_exceptions),
    # WS20 task 7 (owner guidance R32): cloud-API engines may send this
    # project's strings only when this is true; default off. The screen
    # shows hub.keystore.disclosure() before it can be switched on.
    _cloud.SETTING: (_cloud.DEFAULT, _flag),
    # WS12 task 8 (D21): cross-project reuse per project and locale; default
    # "exact" shares exact hits, "off" keeps lookups to this project's rows.
    "tm": ({"share": "exact", "locales": {}}, _tm_project),
    # WS25 (D36): this project's own agent access (null uses the shared one) and its
    # unattended caps (null: unattended is refused for the project, the default).
    "agents": ({"access": None, "unattended": None}, _agents_project),
    # Issue 4 of the prompt review (owner choice): send each text with a few finished translations of its
    # screen as reference only; default on. Name and default live in hub.translate.nearby.
    _nearby.SETTING: (_nearby.DEFAULT, _flag),
    # Owner request: after a run and in Repair, the project's JSON language files are checked (always) and formatted
    # in the tool's one JSON convention (this switch); default on. Name and default live in hub.write.json_format.
    _json_format.SETTING: (_json_format.DEFAULT, _flag),
}


def default(table: dict, name: str) -> object:
    """A fresh copy of a section's default, so callers can never mutate the table."""
    return copy.deepcopy(table[name][0])

"""Configuration pages from the C15 settings view (WS08 tasks 7, 9 and 11; owner ruling R28).

Input: a ``settings.v1`` view (``hub.settings.view``, WS07). Output: one
view model with the shared sections, each project's sections (editable or
not, with the reason), the API key rows (present or absent only, C13), the
language picker (WS21 task 3) and the configuration-check findings.

Edits leave the page only as C15 change requests built by
``change_request``; the page never writes a file. Keys never travel through
settings: their rows carry only a status and the allowed actions, and the
page sends a key value only to the key store action (C13, owner ruling
R26). Nothing here reads or holds a key value.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping

from hub.keystore import CLOUD_SETTING, PRESENT, disclosure
from hub.settings import keys_bridge

SHARED_SCOPE = "shared"
PROJECT_SCOPE_PREFIX = "project:"
# Actions per key status, the same rule as WS20 ``KeyStore.status_view``.
KEY_ACTIONS = {PRESENT: ("replace", "delete")}
ABSENT_ACTIONS = ("set",)
# Shared sections edited by the dedicated pickers rather than the generic editor.
LANGUAGES = "languages"
MODEL_SELECTION = "model_selection"


def change_request(scope: str, path: str, value: object, reason: str = "") -> dict:
    """One C15 change request, exactly the four fields ``hub.settings.apply_change`` accepts."""
    return {"scope": scope, "path": path, "value": value, "reason": reason}


def key_rows(keys: Iterable[Mapping]) -> list[dict]:
    """Key rows for the page: engine, status and actions; any other field is dropped.

    Only ``engine_id``, ``status`` and ``stored`` are read, so even a view that
    carried more could not put a value on the page.
    """
    rows = []
    for item in keys:
        status = item.get("status")
        # Anything but "present" shows as absent (C15 passes only the two statuses).
        state = PRESENT if status == PRESENT else "absent"
        # A key present only through an environment variable is not in the file: the tool can
        # neither replace nor delete it, so it offers "set" (store one that wins), the same rule
        # as KeyStore.status_view. Rows without "stored" (older views) count a present key as stored.
        stored = bool(item.get("stored", state == PRESENT))
        actions = KEY_ACTIONS.get(state, ABSENT_ACTIONS) if stored else ABSENT_ACTIONS
        rows.append({"engine": str(item.get("engine_id") or ""), "status": state,
                     "actions": list(actions)})
    rows.sort(key=lambda r: r["engine"])
    return rows


def _sections(values: Mapping, head: str, scope: str) -> list[dict]:
    """One row per settings section: its name, value, C15 path and scope."""
    return [{"section": name, "path": f"{head}.{name}", "scope": scope, "value": value}
            for name, value in values.items()]


def _language_choices(view: Mapping) -> list[str]:
    """Locales the picker offers: every locale already chosen anywhere, from data only.

    No language list is written in code (WS21 task 3 grep test); the page
    adds a free-text field for a locale not listed yet.
    """
    found = set(view["shared"].get(LANGUAGES) or [])
    for project in view["projects"]:
        found.update(project["settings"].get("locales") or [])
    return sorted(found)


def config_view(view: Mapping, *, ui_locales: Iterable[str] = (),
                audit_config_findings: Mapping[str, list] | None = None) -> dict:
    """The configuration page model from a C15 view.

    *ui_locales* are the hub's catalog locales (``hub.l10n.available_locales``)
    for the UI language picker. *audit_config_findings* maps project names to
    C5 ``config_findings``, shown next to the settings' own findings.
    """
    audit_findings = audit_config_findings or {}
    projects = []
    for project in view["projects"]:
        scope = PROJECT_SCOPE_PREFIX + project["name"]
        projects.append({
            "name": project["name"], "editable": bool(project["editable"]),
            "editable_reason": project.get("editable_reason"),
            "sections": _sections(project["settings"], "settings", scope),
            "cloud_engines": project["settings"].get(CLOUD_SETTING) is True,
            "config_findings": list(project.get("config_findings") or [])
            + list(audit_findings.get(project["name"]) or []),
        })
    shared = {k: v for k, v in view["shared"].items() if k not in (LANGUAGES, MODEL_SELECTION)}
    return {
        "schema": view.get("schema"),
        "shared": _sections(shared, "shared", SHARED_SCOPE),
        "languages": {"path": f"shared.{LANGUAGES}", "scope": SHARED_SCOPE,
                      "value": list(view["shared"].get(LANGUAGES) or []), "choices": _language_choices(view)},
        "ui_locale": {"path": "ui_locale", "scope": SHARED_SCOPE, "value": view.get("ui_locale"),
                      "choices": sorted(set(ui_locales))},
        "model_selection": dict(view["shared"].get(MODEL_SELECTION) or {}),
        "projects": projects,
        "keys": key_rows(view.get("keys") or []),
        "keys_source": (view.get("source") or {}).get("keys", ""),
        # The page shows "key store not available" instead of "no keys" when it could not be read.
        "keys_available": (view.get("source") or {}).get("keys") != keys_bridge.UNAVAILABLE,
        "cloud_disclosure": disclosure(),
        "error": None,
    }


def config_error(detail: str) -> dict:
    """The configuration page's error state (a damaged hub settings file, C15 ``SettingsError``)."""
    return {"error": detail, "shared": [], "projects": [], "keys": [], "languages": None, "ui_locale": None,
            "model_selection": {}, "keys_source": "", "keys_available": False, "cloud_disclosure": disclosure(), "schema": None}

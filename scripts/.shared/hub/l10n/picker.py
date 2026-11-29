"""Language picker contract for the configuration screens (WS21 task 3, ruling R29).

The dashboard (WS08) and the extension (WS13) show two language choices,
and both read and write them only through the C15 settings library:

``ui_locale`` (top level of ``settings.v1``)
    The language of the hub's own messages. Null means "follow the
    system": the OS locale when a catalog exists for it, else English
    (``resolve``). The choices are the catalog folders that exist, so a
    language appears in the picker only once its catalog is written.

``shared.languages`` (list, default ``["fr"]``)
    The target languages the hub translates projects into. Free locale
    tags, validated by ``hub.settings.fields``; English is the source and
    is never a target.

:func:`language_picker` turns a ``settings.v1`` view into the data a
picker needs, and :func:`change_request` builds the C15 request a picker
sends back through ``hub.settings.apply_change``. No language list lives
in code: the defaults are in ``hub.settings.fields`` and the UI choices
come from ``locales/``.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from .catalog import available_locales
from .resolve import ENGLISH, match_catalog, requested_locale

SCHEMA = "language-picker.v1"
# C15 paths of the two fields; the one place a screen learns them.
UI_LOCALE_PATH = "ui_locale"
LANGUAGES_PATH = "shared.languages"
# The settings scope both fields live in (shared, not per project).
SCOPE = "shared"


def ui_choices(root: Path | None = None) -> list[str]:
    """UI languages a picker offers: English first, then every catalog folder."""
    found = [tag for tag in available_locales(root) if tag.lower() != ENGLISH]
    # English is always available: it is the source and the per-key fallback.
    return [ENGLISH, *found]


def language_picker(view: Mapping, root: Path | None = None, *, environ: Mapping[str, str] | None = None,
                    system_locale: str | None = None, read_os: bool = True) -> dict:
    """Picker data from a ``settings.v1`` view (``hub.settings.view()``).

    ``ui_locale.effective`` is the catalog the hub uses now, resolved the
    same way ``t()`` resolves it, so a screen can show "System (Français)".
    ``environ`` and ``system_locale`` are injected by tests.
    """
    setting = view.get("ui_locale")
    shared = view.get("shared") or {}
    requested = requested_locale(None, setting, environ, system_locale, read_os=read_os)
    choices = ui_choices(root)
    return {
        "schema": SCHEMA,
        "ui_locale": {"path": UI_LOCALE_PATH, "setting": setting,
                      # Null is its own choice in the picker ("follow the system").
                      "follows_system": setting is None,
                      "effective": match_catalog(requested, choices), "choices": choices},
        "languages": {"path": LANGUAGES_PATH, "setting": list(shared.get("languages") or [])},
    }


def change_request(path: str, value: object, reason: str = "") -> dict:
    """The C15 change request for one picker field; refuses any other path."""
    # The picker edits exactly these two fields; anything else is a caller bug.
    if path not in (UI_LOCALE_PATH, LANGUAGES_PATH):
        raise ValueError(f"not a language picker field: {path!r}")
    return {"scope": SCOPE, "path": path, "value": value, "reason": reason}

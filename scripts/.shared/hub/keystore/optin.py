"""Per-project opt-in for cloud-API engines (WS20 task 7, open item 5, owner guidance R32).

A cloud-API engine sends a project's strings to an outside service. That
needs the project setting ``allow_cloud_engines``, a user setting whose
default is off. The settings code (C15, WS07) reads the value; engine code
(WS10) calls ``require_cloud_opt_in`` before it sends anything, and the
screen shows ``disclosure()`` before the toggle can be switched on.
"""
from __future__ import annotations

from typing import Mapping

from hub.l10n import t

# The setting name and its default, one literal each (C15 field).
SETTING = "allow_cloud_engines"
DEFAULT = False


class CloudEngineRefused(Exception):
    """A cloud-API engine was asked to send strings for a project without the opt-in."""


def cloud_allowed(project_settings: Mapping[str, object] | None) -> bool:
    """True only when the project's settings hold ``allow_cloud_engines`` set to the boolean True.

    A missing setting, missing settings, or any other value (the string
    ``"true"``, ``1``) counts as off: sending strings outside needs an
    unambiguous yes.
    """
    if not project_settings:
        return DEFAULT
    return project_settings.get(SETTING, DEFAULT) is True


def require_cloud_opt_in(project_id: str, project_settings: Mapping[str, object] | None) -> None:
    """Raise ``CloudEngineRefused`` unless the project opted in; engines call this before any request."""
    if not cloud_allowed(project_settings):
        raise CloudEngineRefused(t("keys.cloud.refused", project=project_id))


def disclosure() -> str:
    """The text the screen shows before the toggle can be switched on."""
    return t("keys.cloud.disclosure")

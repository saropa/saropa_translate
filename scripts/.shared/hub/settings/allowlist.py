"""Allow-list of ``settings set``: which settings a request may change, from the catalog (plan step 3).

Why this exists: ``settings set`` used to accept any path its section
validators understood, including values the screens show as read only
(benchmark results, the engine address, the project-file copies) and
changes that widen what the tool may do without any confirmation. The
catalog (``hub.settings.catalog``) now decides: a request may change a row
the catalog marks changeable, or a parent path whose every row is
changeable. The extension's ``cleanValue`` reads the same rows from
``settings show`` (``set_path``), so the screen and the command cannot
drift apart.

Confirm-marked rows (catalog ``confirm``) need the person's confirmation
when the new value widens what the tool may do (anything but the row's
default or null); the caller (``hub.cli.settings``) asks for it, the same
way as a project approval.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from hub.l10n import t

from . import catalog, store


@dataclass(frozen=True)
class Verdict:
    """Outcome of one allow-list check.

    Fields:
        problems: localized lines; non-empty means the request is refused before anything is read or written.
        confirm: changeable rows whose new value widens what the tool may do and needs a confirmation.
    """

    problems: tuple[str, ...] = ()
    confirm: tuple[catalog.Row, ...] = ()


def _scope_kind(scope: object) -> str | None:
    """``catalog.SET_SHARED`` / ``SET_PROJECT`` for a request scope; None for a malformed one."""
    # Request scopes are spelled by the store (C15): "shared" or "project:<name>".
    if scope == store.SHARED_SCOPE:
        return catalog.SET_SHARED
    if isinstance(scope, str) and scope.startswith(store.PROJECT_SCOPE_PREFIX):
        return catalog.SET_PROJECT
    # A malformed scope is reported by store.apply_change with its own wording.
    return None


def _widens(row: catalog.Row, value: object) -> bool:
    """True when *value* for a confirm-marked row is more than its default (null and the default narrow)."""
    return row.confirm is not None and value is not None and value != row.default


def _blocked(rows: list[catalog.Row], path: str) -> list[str]:
    """One refusal line per read-only row, with the reason the screens show beside it."""
    return [t("cli.settings.allow.read_only", path=r.set_path or path,
              reason=t(r.reason_key) if r.reason_key else "") for r in rows if not r.changeable]


def _walk(path: str, value: object, rows: list[catalog.Row], touched: dict, problems: list[str]) -> None:
    """Map an object written at parent *path* onto catalog rows; unknown keys become problems.

    *touched* collects ``{row id: (row, new value)}`` for the confirm check (rows hold lists, so they
    cannot be dict keys themselves). A null
    under a parent resets that part to its defaults, which never widens.
    """
    if value is None:
        return
    if not isinstance(value, Mapping):
        problems.append(t("cli.settings.allow.not_object", path=path))
        return
    for key, sub in value.items():
        child = f"{path}.{key}"
        row = next((r for r in rows if r.set_path == child), None)
        # A key that is a setting: its value is checked by the section validator later.
        if row is not None:
            touched[row.id] = (row, sub)
            continue
        # A key that holds more settings: walk into it.
        if any(r.set_path.startswith(child + ".") for r in rows):
            _walk(child, sub, rows, touched, problems)
            continue
        problems.append(t("cli.settings.allow.unknown", path=child))


def check(scope: object, path: object, value: object) -> Verdict:
    """Whether ``settings set <scope> <path> <value>`` may proceed, and which rows need a confirmation.

    A malformed scope or path is left to ``store.apply_change``, which
    already words those problems; this check only decides which settings
    may be written at all.
    """
    kind = _scope_kind(scope)
    if kind is None or not isinstance(path, str) or not path:
        return Verdict()
    rows = [r for r in catalog.rows() if r.set_scope == kind and r.set_path]
    exact = next((r for r in rows if r.set_path == path), None)
    # The path names one setting.
    if exact is not None:
        if not exact.changeable:
            return Verdict(tuple(_blocked([exact], path)))
        return Verdict(confirm=(exact,) if _widens(exact, value) else ())
    # The path reaches inside one setting (one language of a per-language map): that setting decides.
    owner = next((r for r in rows if path.startswith(r.set_path + ".")), None)
    if owner is not None:
        if not owner.changeable:
            return Verdict(tuple(_blocked([owner], path)))
        # Part of a confirm-marked value: anything but a reset counts as widening.
        return Verdict(confirm=(owner,) if owner.confirm is not None and value is not None else ())
    # The path is a parent of several settings: every one of them must be changeable.
    under = [r for r in rows if r.set_path.startswith(path + ".")]
    if not under:
        return Verdict((t("cli.settings.allow.unknown", path=path),))
    blocked = _blocked(under, path)
    if blocked:
        return Verdict(tuple(blocked))
    problems: list[str] = []
    touched: dict = {}
    _walk(path, value, under, touched, problems)
    if problems:
        return Verdict(tuple(problems))
    return Verdict(confirm=tuple(r for r, v in touched.values() if _widens(r, v)))


def confirm_text(rows: tuple[catalog.Row, ...]) -> str:
    """The confirm sentences of *rows*, joined (the same text the screen's inline bar shows)."""
    # Joint rows share one sentence (the unattended caps), so each sentence appears once.
    sentences = dict.fromkeys(t(r.confirm_key) for r in rows if r.confirm_key)
    return " ".join(sentences)

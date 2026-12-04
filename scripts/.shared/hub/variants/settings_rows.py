"""What a project's variety settings mean for its catalogs: fallback defaults and ``outdate_variety`` rows.

Why a module of its own: this code needs the catalog adapters (to read the
bare catalogs and each adapter's fallback default), while ``hub.cli.projconf``
writes settings files. One module doing both is the pattern the source scan
refuses (plan 3.9, incident T20), so the adapter side lives here, where no
file is written: level rows go through ``hub.memory.levels``.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from hub import project_config
from hub.l10n import t

# The command whose settings these are: labels parse errors and signs the level rows.
_LABEL = _SOURCE = "projconf"


def fallback_view(data: Mapping) -> list[dict]:
    """Per resource: its ``variety_fallback`` (null when unset) and the adapter's default (Design 7)."""
    from hub import adapters  # noqa: PLC0415

    rows = []
    for res in data.get("resources", []):
        adapter = res.get("adapter")
        # An unknown adapter is the schema's error to report; its default is simply unknown here.
        default = adapters.get(adapter).variety_fallback_default if adapter in adapters.NAMES else None
        rows.append({"resource": res.get("name"), "value": res.get("variety_fallback"), "default": default})
    return rows


def settings_view(folder: Path, data: Mapping | None, name: str):
    """A read-only ``(root, config)`` view of *data* for the varieties module, or None when it does not parse."""
    from types import SimpleNamespace  # noqa: PLC0415

    if data is None:
        return None
    try:
        return SimpleNamespace(root=folder, config=project_config.parse(data, name, label=_LABEL))
    except project_config.ConfigError:
        # Settings that do not parse decide nothing; the change itself is refused elsewhere.
        return None


def _bare_values(project, code: str):
    """``(StringId, value, newest record)`` of every bare-catalog value of language *code*."""
    from hub import adapters  # noqa: PLC0415
    from hub.adapters import base as adapter_base  # noqa: PLC0415
    from hub.memory import provenance as prov  # noqa: PLC0415
    from hub.memory._common import StringId  # noqa: PLC0415
    from hub.variants import varieties  # noqa: PLC0415

    newest: dict[str, dict] = {}
    for res in project.config.resources:
        bare = varieties.bare_tag(res, code)
        # A resource without the bare tag has no bare catalog of this language.
        if bare is None:
            continue
        newest.setdefault(bare, prov.latest_by_key(project.root, bare))
        adapter = adapters.get(res.adapter)
        refs = adapter.discover(project.root, res.cfg)
        sources = [r for r in refs if r.is_source]
        for ref in refs:
            if ref.is_source or ref.locale != bare:
                continue
            for source in sources:
                try:
                    entries = adapter.read(project.root, ref, source)
                except adapter_base.AdapterError:
                    # A missing or unreadable bare file holds no text to mark.
                    continue
                for entry in entries:
                    if entry.value is not None:
                        yield StringId(ref.path, entry.key, bare), entry.value, newest[bare].get((ref.path, entry.key))


def _stamp(value: str, rec: dict | None) -> str | None:
    """The ``variety`` stamp that speaks for *value* (the newest record of exactly this text), else None."""
    from hub.memory._common import value_hash  # noqa: PLC0415

    return rec.get("variety") if rec is not None and rec.get("value_hash") == value_hash(value) else None


def outdate_variety_rows(folder: Path, name: str, before: Mapping | None, after: Mapping | None) -> int:
    """Write the ``outdate_variety`` rows a settings change puts in force (Design 6, 6b); returns the count.

    Per language active in *after* (explicit base, enabled):

    * the base changed while the language was already active: every bare
      text not stamped with the new base is marked outdated (it was
      written for the old base), so Translate rewrites it;
    * ``written_in`` now names a variety other than the base: every
      unstamped bare text is marked outdated.

    Nothing is deleted or rewritten. A text whose level the row does not
    take (missing, failed, outdated, blocked) is skipped: it is already
    waiting for Translate or the owner.
    """
    from hub.memory.levels import OUTDATE_VARIETY, LevelStore, TransitionRefused  # noqa: PLC0415
    from hub.variants import varieties  # noqa: PLC0415

    old, new = settings_view(folder, before, name), settings_view(folder, after, name)
    # Without settings in force afterwards, no language is active and nothing changes.
    if new is None:
        return 0
    store = LevelStore.for_project(folder)
    count = 0
    for code in new.config.varieties:
        if not varieties.active(new.config, code):
            continue
        new_base = varieties.base_for(new.config, code)
        was_active = old is not None and varieties.active(old.config, code)
        old_base = varieties.base_for(old.config, code) if was_active else None
        old_settings = old.config.varieties.get(code) if old is not None else None
        old_written = old_settings.written_in if old_settings is not None else None
        new_written = new.config.varieties[code].written_in
        base_switched = was_active and old_base != new_base
        # Fix (task 12): a base switched while the language was off (enabled: false) wrote no rows, since
        # only an active language is judged, and turning it back on wrote none either, because it was not
        # active before. Texts stamped with another variety then stayed "translated" and Translate never
        # picked them. Becoming active now marks every text stamped with a variety other than the base;
        # a first activation has no stamps (only active languages are stamped), so it marks nothing here.
        reactivated = not was_active
        written_moved = bool(new_written) and new_written != old_written and new_written != new_base
        # None of the three changes: the bare texts keep their standing.
        if not (base_switched or written_moved or reactivated):
            continue
        for sid, value, rec in list(_bare_values(new, code)):
            stamp = _stamp(value, rec)
            if base_switched and stamp != new_base:
                before_tag = stamp or old_written or old_base or "unknown"
            elif reactivated and stamp is not None and stamp != new_base:
                # A text written for the base in force before the language was turned off.
                before_tag = stamp
            elif written_moved and stamp is None:
                before_tag = new_written
            else:
                continue
            try:
                store.transition(sid, OUTDATE_VARIETY, "owner", _SOURCE,
                                 reason=t("projconf.variety.outdate_reason", before=before_tag, after=new_base),
                                 value_before=value, value_after=value, initial="translated",
                                 variety_before=before_tag, variety_after=new_base)
            except TransitionRefused:
                # Missing, failed, outdated or blocked: already waiting; the row does not apply.
                continue
            count += 1
    return count

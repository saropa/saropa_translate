"""The target project's files as the importers that write per-text records see them (read only).

Known-bad records and override rows belong to one text of one language file, so an importer must know which files
of the project hold which keys. This module reads that once per run (the English files' keys and the language
files' paths; the language files themselves are not read) and keeps it in the context.
"""
from __future__ import annotations

from hub.adapters import get as get_adapter
from hub.adapters.base import AdapterError
from hub.locale_tags import fold
from hub.project_config import ConfigError
from hub.write.commit import ProjectRef

from ._base import Context

_KEY = "project_ref"
_FILES = "locale_files"


class ProjectUnavailable(Exception):
    """The project's settings or files cannot be read; ``detail`` is the cause for the person."""

    def __init__(self, detail: str) -> None:
        """Keep the cause; the message is the same text."""
        super().__init__(detail)
        self.detail = detail


def project_ref(ctx: Context) -> ProjectRef:
    """The project as the write path loads it (settings in the project, else the tool's copy); cached per run."""
    if _KEY in ctx.extras:
        return ctx.extras[_KEY]
    try:
        ref = ProjectRef.load(ctx.root, ctx.project, fallback=ctx.hub_config)
    except (ConfigError, OSError, ValueError) as exc:
        raise ProjectUnavailable(str(exc)) from exc
    ctx.extras[_KEY] = ref
    return ref


def locale_files(ctx: Context) -> dict[str, list[tuple[str, frozenset[str], str]]]:
    """Folded locale tag -> ``[(project-relative language file, keys the English file holds, hub locale)]``.

    The file tag counts as a name of the language too (a project may spell ``he`` as ``iw`` on disk), so a ledger
    written with either spelling finds its files. The hub locale is the one a string's identity carries.
    """
    if _FILES in ctx.extras:
        return ctx.extras[_FILES]
    project = project_ref(ctx)
    found: dict[str, list[tuple[str, frozenset[str], str]]] = {}
    for res in project.config.resources:
        try:
            adapter = get_adapter(res.adapter)
            refs = adapter.discover(project.root, res.cfg)
            for source in (r for r in refs if r.is_source):
                keys = frozenset(e.key for e in adapter.read(project.root, source, source))
                for ref in (r for r in refs if not r.is_source):
                    row = (ref.path, keys, ref.locale)
                    for tag in {fold(ref.locale), fold(ref.file_tag)}:
                        # One file under one name once, even when two English files share it.
                        if all(path != ref.path for path, _k, _l in found.get(tag, [])):
                            found.setdefault(tag, []).append(row)
        except AdapterError as exc:
            raise ProjectUnavailable(str(exc)) from exc
    ctx.extras[_FILES] = found
    return found

"""``create_locale_file``: make an empty locale catalog so values can be written into it (WS24, WS09 open item 4).

``commit_value`` refuses a value for a locale whose file does not exist
(``missing_file``), because creating a file is a separate step from
writing a value. This module is that step, kept inside ``hub/write/`` so
the rule "no catalog write outside hub/write" (plan 3.9) still holds.

What it does, and why:

* Only a configured, non-source locale file of the project can be
  created: the ref must be one the adapter discovers from the config
  (the same check ``commit_value`` makes), so nothing is written outside
  the configured catalogs, and the US English source is never touched.
* An existing file is never replaced; the call returns None.
* The content is an empty JSON object, plus ``@@locale`` for ARB (the
  adapter checks that tag against the file name). Line endings follow the
  US English source, so the new file matches the project's style.
* After the atomic write the adapter reads the file back against the
  source. If it cannot (a format whose locale file is not a JSON object),
  the file is deleted again and ``RefusedWrite`` is raised, so a file the
  hub cannot read is never left behind.
* With a *run_id*, the file is first recorded as absent in that run's
  backup (the same ``RunBackup`` ``commit_value`` fills), so
  ``restore --run`` of the run removes the file again once its values are
  taken back (plan 6b and 9.8: Undo of Create Regional English takes away
  the files it made).
"""
from __future__ import annotations

import json
from pathlib import Path

from hub.adapters import base as adapter_base

from .atomic import atomic_write_bytes
from .commit import (
    MISSING_FILE,
    PROTECTED_FOLDER,
    SOURCE_LOCALE,
    ProjectRef,
    RefusedWrite,
    _backup,
    _resolve,
    _run,
    is_read_only,
)

# The ARB key naming the file's locale (hub.adapters.arb.LOCALE_KEY); kept
# here as text so this module does not reach into one adapter's internals.
_ARB_LOCALE_KEY = "@@locale"


def refuse_array_shape(adapter_name: str, source_bytes: bytes, source_path: str) -> None:
    """Refuse creating a ``static_json`` file whose English source holds an array.

    Fix: a new file starts as ``{}`` and the adapter's insert builds an object for every missing step, so
    an English array (``[{"title": ...}]``) came out as ``{"0": {"title": ...}}``: wrong shape, yet it
    read back fine, so nothing caught it. The new file cannot keep the English shape from an empty start,
    so it is not created; the message says what to do instead. Other formats are unaffected.

    The message names only the English file (*source_path*, project-relative). Why: the file that was not
    created does not exist, so the extension's path finder (extension/src/pathLinks.ts, style guide 7.15)
    could not make it a link, while the English file exists and is turned into a clickable link in the card
    that shows the refusal. The new file is described in words ("this language's file"), not by a raw path.
    """
    if adapter_name != "static_json":
        return
    try:
        root = json.loads(source_bytes.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        # An unreadable English file is reported by the adapter's own read; nothing to judge here.
        return
    # Iterative walk: a list anywhere (top level or nested) is a shape the insert would turn into an object.
    stack = [root]
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            raise RefusedWrite(
                f"This language's file was not created because the English file {source_path} contains a "
                "list, and a new file cannot keep that shape. Copy the English file, give the copy this "
                "language's file name, then translate from the copy.",
                reasons=[MISSING_FILE])
        if isinstance(node, dict):
            stack.extend(node.values())


def empty_catalog(adapter_name: str, ref: adapter_base.ResourceRef, newline: str) -> bytes:
    """Bytes of an empty locale catalog for *adapter_name* (UTF-8, trailing newline)."""
    body: dict[str, str] = {}
    # ARB files name their locale; the adapter refuses a file whose tag disagrees.
    if adapter_name == "arb":
        body[_ARB_LOCALE_KEY] = ref.file_tag
    text = json.dumps(body, ensure_ascii=False, indent=2) + "\n"
    return text.replace("\n", newline).encode("utf-8")


def create_locale_file(project: ProjectRef, resource: adapter_base.ResourceRef,
                       run_id: str | None = None) -> Path | None:
    """Create *resource*'s empty file; returns its path, or None when it already exists.

    *run_id* names the run the file belongs to: the file is recorded as absent in that run's backup before it
    is written, so an Undo of the run knows it made the file. BackupError (no backup) stops before the write.

    Raises RefusedWrite for the source file, for a ref the config does not
    name, and when the adapter cannot read the new file.
    """
    # Fix: a read-only project (saropa_lints) had a new catalog file created in it, since this second
    # write path asked nothing about protection; it is refused the way commit_value refuses it.
    if is_read_only(project.root):
        raise RefusedWrite(f"{project.name} is read only (protected); nothing is written into it",
                           reasons=[PROTECTED_FOLDER])
    # The US English file is the source; it is never created or replaced here.
    if resource.is_source:
        raise RefusedWrite(f"{resource.path} is the source file", reasons=[SOURCE_LOCALE])
    adapter, sources, _res = _resolve(project, resource)
    path = Path(project.root) / resource.path
    # Never replace a file: its values may be human work.
    if path.exists():
        return None
    # No source, nothing to read the new file against.
    if not sources:
        raise RefusedWrite(f"{resource.path}: the resource has no source file", reasons=[MISSING_FILE])
    source_bytes = adapter_base.read_bytes(project.root, sources[0])
    newline = "\r\n" if b"\r\n" in source_bytes else "\n"
    # Refuse before anything is written when the new file could not keep the English shape.
    refuse_array_shape(resource.adapter, source_bytes, sources[0].path)
    # Fix (plan 9.8): a created file was not in the run's backup, so an Undo of the run put the values back but
    # left the new file behind. Recorded as absent first (in the run's own backup object, so commit_value's
    # later copies of other files keep this record), the restore of the run knows to take the file away.
    if run_id is not None:
        _backup(_run(run_id), project).ensure(project.root, resource.path)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, empty_catalog(resource.adapter, resource, newline))
    try:
        adapter.read(project.root, resource, sources[0])
    except adapter_base.AdapterError as exc:
        # The format's locale file is not a plain JSON object: undo the create.
        path.unlink(missing_ok=True)
        raise RefusedWrite(f"cannot create {resource.path}: {exc}", reasons=[MISSING_FILE]) from exc
    return path

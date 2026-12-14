"""``readiness``: proves each link of the Translate path without translating (read only).

Command (``scripts/translate.py readiness ...``)::

    readiness <project-or-folder> [--extension-version X] [--json]     # readiness.v1

It reads and reports; it starts no model, opens no connection, writes no file and never sets or reads the
owner go-ahead. The extension runs it as an automatic check (kind ``readiness``) with the SAME child
environment a Translate click spawns with, so the ``guard`` block is the proof that a click would not be
refused as an AI agent session. The other blocks:

* ``scope``: the open project resolved to the name the helper's queue accepts (the registry name, never a
  path or a display name). ``queue_name_ok`` false means the job is queued tool-wide (``scope.project`` null),
  which still runs; ``registered`` false means the project check has not registered the folder yet.
* ``locks``: the machine-wide GPU lock (``hub.translate.gpu_lock``): free, held by a live process, or a stale
  record left by a process that is gone (replaced by the next run on its own).
* ``versions``: this tool's version and the extension's, so a window running newer or older files than the
  extension expects is named (``compatible``: null when either version is unknown).

Exit codes: 0 always when the document could be built (a failed link is data in it), 2 usage.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from hub.l10n import t
from hub.settings import registry

from . import _common

NAME = "readiness"
HELP = "cli.readiness.help"
SCHEMA = "readiness.v1"
# The helper's queue accepts only this shape as a project name (daemon/schema.py _NAME). Kept as a literal here
# too so the hub never imports the daemon for a read; a test compares the two so they cannot drift.
QUEUE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")


def configure(parser) -> None:
    """The project (name or folder), the extension's version and the output option."""
    parser.add_argument("project", help=t("cli.readiness.opt.project"))
    parser.add_argument("--extension-version", dest="extension_version", default=None,
                        help=t("cli.readiness.opt.extension_version"))
    parser.add_argument("--json", action="store_true", help=t("cli.readiness.opt.json"))


def guard_block(environ=None) -> dict:
    """The agent-session markers this process carries; ``ok`` is false when the gate would refuse a run from it."""
    # Imported on use: the gate module loads the engine layer, which a plain status read never needs.
    from hub.engines.gate import agent_variables  # noqa: PLC0415

    found = agent_variables(os.environ if environ is None else environ)
    return {"ok": not found, "markers": found}


def scope_block(arg: str, root: Path) -> dict:
    """How the project *arg* (a name or a folder) resolves to a registry name, and whether the queue takes it."""
    out = {"arg": arg, "state": "ok", "name": None, "registered": False, "queue_name_ok": False, "approved": False,
           "detail": None}
    try:
        projects = registry.load(root)
    except registry.RegistryError as exc:
        # A damaged registry is its own state: no project can be named until it is repaired.
        out.update(state="registry_damaged", detail=str(exc))
        return out
    try:
        target = _common.resolve_project(arg, root)
    except LookupError as exc:
        # Neither a registered name nor a project folder: the project check registers the open folder.
        out.update(state="unknown_project", detail=str(exc))
        return out
    entry = registry.find(projects, target.name)
    out["name"] = target.name
    # Registered is judged by the registry itself: a project resolved by its folder reports registered false there.
    out["registered"] = entry is not None
    out["approved"] = bool(entry and entry.migration_approved)
    out["queue_name_ok"] = bool(QUEUE_NAME.match(target.name))
    if entry is None:
        out["state"] = "not_registered"
    return out


def locks_block() -> dict:
    """The GPU lock's state: free, held by a live process, or a stale record (read only, nothing is replaced)."""
    from hub.translate import gpu_lock  # noqa: PLC0415 - loaded on use

    name = gpu_lock.lock_name()
    path = gpu_lock.lock_path(name)
    record = gpu_lock._read(path)  # noqa: SLF001 - the one reader of the record's file
    if record is None:
        return {"gpu": {"state": "free", "label": "", "pid": 0}}
    holder = gpu_lock.holder_of(path, name)
    if holder is None:
        # Fix: this process's own lock (a nested use) read as "stale, pid 0", which told the caller its live lock
        # would be replaced. It is held, by this process, and says so with this process's id.
        if record.get("pid") == os.getpid():
            return {"gpu": {"state": "held", "label": str(record.get("label") or ""), "pid": os.getpid()}}
        # A record whose process is gone: the next acquire replaces it.
        return {"gpu": {"state": "stale", "label": str(record.get("label") or ""), "pid": 0}}
    return {"gpu": {"state": "held", "label": holder.label, "pid": holder.pid}}


def versions_block(extension_version: str | None) -> dict:
    """This tool's version, the extension's, and whether they match on major.minor (None when one is unknown)."""
    from hub.tool_info import tool_version  # noqa: PLC0415 - loaded on use

    tool = tool_version()
    compatible = None
    if tool and extension_version:
        # Patch releases never change the contract between the two; a different major.minor does.
        compatible = tool.split(".")[:2] == extension_version.split(".")[:2]
    return {"tool": tool, "extension": extension_version, "compatible": compatible}


def document(arg: str, root: Path, extension_version: str | None = None, environ=None) -> dict:
    """The readiness.v1 document for project *arg*."""
    return {"schema": SCHEMA, "guard": guard_block(environ), "scope": scope_block(arg, root), "locks": locks_block(),
            "versions": versions_block(extension_version)}


def run(args) -> int:
    """Print the document (JSON) or one plain line per link; always 0 once the document exists."""
    root = _common.hub_root(args)
    doc = document(args.project, root, args.extension_version)
    if args.json:
        _common.print_json(doc)
        return _common.OK
    guard, scope, versions = doc["guard"], doc["scope"], doc["versions"]
    print(t("cli.readiness.guard_ok") if guard["ok"] else t("cli.readiness.guard_refused", markers=", ".join(guard["markers"])))
    print(t("cli.readiness.scope", state=scope["state"], name=scope["name"] or "-"))
    print(t("cli.readiness.gpu", state=doc["locks"]["gpu"]["state"]))
    print(t("cli.readiness.versions", tool=versions["tool"] or "?", extension=versions["extension"] or "?"))
    return _common.OK

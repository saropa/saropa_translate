"""``engines ollama-data`` (sizes and cleanup) and ``engines ollama-data-move`` (move, undo, recover).

The command bodies of ``hub.cli.engines``, kept apart so that module does not grow further. The work is in
``hub.engines.data_clean`` and ``hub.engines.data_move``; this module words the results and asks for the owner go-ahead
before anything that closes or starts Ollama. JSON shapes: docs/CLI_REFERENCE.md.
"""
from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

from hub.engines import blobs, commands, data_clean, data_move, eventlog, program_move
from hub.engines.gate import GoAhead, NoGoAhead
from hub.l10n import t

from . import _common

MB = 1_000_000

# ---- seams: tests replace these; the real ones touch this PC --------------------------------


def data_source() -> Path | None:
    """The folder Ollama keeps its logs and downloads in (``%LOCALAPPDATA%\\Ollama``)."""
    return data_move.default_source()


def state_dir(root: Path) -> Path:
    """The tool's own folder for the move's journal and the list of old copies (never inside Ollama's folder)."""
    return Path(root) / "models" / "ollama_data"


def machine(root: Path, which) -> data_move.Machine:
    """The live machine, starting Ollama with the same command the Start Ollama button runs."""
    argv = commands.ollama_commands(commands.platform_name(), which)[commands.STEP_START]["argv"]
    return data_move.real_machine(root, argv)


def is_protected(path: Path) -> bool:
    """``target_paths.is_protected``: the folders nothing may be written into."""
    from hub.engines.gate import _target_paths  # noqa: PLC0415

    return _target_paths().is_protected(path)


# ---- reading ----------------------------------------------------------------------------------


def size_text(n: int | None) -> str:
    """Bytes in the largest unit that does not round to zero (logs range from bytes to gigabytes)."""
    n = int(n or 0)
    if n >= 1_000_000_000:
        return f"{n / 1e9:.1f} GB"
    if n >= MB:
        return f"{n / 1e6:.0f} MB"
    return f"{n / 1e3:.0f} KB" if n >= 1000 else f"{n} B"


def sizes(folder: Path | None, locked: Callable[[Path], bool] | None = None) -> dict:
    """``data_clean.scan`` with every size also in words."""
    found = data_clean.scan(folder, locked or data_move.file_locked)
    for key in ("total", "logs", "downloads", "cleanable"):
        found[key] = size_text(found[f"{key}_bytes"])
    for row in found["files"]:
        row["size"] = size_text(row["bytes"])
    for row in found["large_in_use"]:
        row["size"] = size_text(row["bytes"])
    return found


def _copy_row(path: str) -> dict:
    """One old copy with its size (0 when it cannot be read)."""
    try:
        files, _links = data_move.manifest(Path(path))
    except OSError:
        files = {}
    return {"path": path, "bytes": sum(files.values()), "size": size_text(sum(files.values()))}


def overview(root: Path, windows: bool) -> dict:
    """What the Engine page shows, read only: where the folder is, its sizes, old copies and an unfinished move."""
    source = data_source() if windows else None
    target = data_move.link_target(source) if source else None
    folder = state_dir(root)
    found = sizes(source) if source else None
    return {"windows": windows, "folder": str(source) if source else None,
            "linked_to": str(target) if target else None,
            "target_missing": bool(target) and not target.is_dir(),
            "unfinished": data_move.load_journal(folder),
            "copies": [_copy_row(p) for p in data_move.copies(folder)],
            "sizes": found, "server_logs": _server_logs(found) if found else None}


def _server_logs(found: dict) -> dict:
    """Where Ollama's server logs are: still on the system drive (movable or held by a running Ollama) and in the tool's folder.

    ``held``: a server log the running Ollama has open, which means Ollama was not started through the tool (the tray
    app writes it); the page then offers Start Ollama Through Saropa. Also folds the tool-folder logs into
    ``found["logs"]`` so the "Ollama program and its logs" size line reads the new location, not just the old one.
    """
    rows = [r for r in found["files"] if data_move.SERVER_LOG.fullmatch(r["rel"])]
    waiting = [r for r in rows if not r["in_use"]]
    held = [r for r in rows if r["in_use"]]
    tool_bytes = data_move.tool_server_log_bytes()
    # Fix: the size line summed only %LOCALAPPDATA%\Ollama, so it read 0 after the logs moved and hid their size.
    found["logs_bytes"] += tool_bytes
    found["logs"] = size_text(found["logs_bytes"])
    return {"folder": str(data_move.server_logs_dest()), "tool_bytes": tool_bytes, "tool_size": size_text(tool_bytes),
            "waiting_bytes": sum(r["bytes"] for r in waiting), "waiting_size": size_text(sum(r["bytes"] for r in waiting)),
            "waiting_count": len(waiting), "held": [r["path"] for r in held],
            "held_size": size_text(sum(r["bytes"] for r in held))}


# ---- printing ---------------------------------------------------------------------------------


def _doc(args, schema: str, doc: dict, code: int) -> int:
    """Print the one JSON document (or its summary line) and return *code*."""
    if args.format == "json":
        _common.print_json({"schema": schema, **doc})
    else:
        sys.stdout.write(doc["summary"] + "\n")
    return code


def _refused(args, schema: str, exc) -> int:
    """A refusal: nothing changed; the page draws the fix for ``code`` in the same card."""
    eventlog.write("engines.ollama_data.refused", {"code": exc.code, "detail": exc.detail})
    params = {"detail": exc.detail}
    # Space refusals carry "need|free" in bytes; the sentence words them as sizes.
    if exc.code.endswith("low_space") and "|" in exc.detail:
        need, free = exc.detail.split("|", 1)
        params.update(need=size_text(int(need)), free=size_text(int(free)))
    return _doc(args, schema, {"state": "refused", "code": exc.code, "detail": exc.detail,
                               "summary": t(f"engines.data.refused.{exc.code}", **params)}, _common.USAGE)


def _failed(args, schema: str, exc) -> int:
    """A run that stopped after it began: what failed, and whether the earlier state is back."""
    eventlog.write("engines.ollama_data.failed", {"code": exc.code, "detail": exc.detail, "recovered": exc.recovered})
    said = t(f"engines.data.failed.{exc.code}", detail=exc.detail)
    if exc.recovered is True:
        said += " " + t("engines.data.back")
    elif exc.recovered is False:
        said += " " + t("engines.data.not_back")
    return _doc(args, schema, {"state": "failed", "code": exc.code, "detail": exc.detail, "recovered": exc.recovered,
                               "summary": said}, _common.FAILED)


def _reporter(the_machine) -> data_move.Report:
    """The run bar's line per step; while copying it carries done of total, percent, elapsed and start time."""
    started = program_move.clock_text(the_machine.now())
    began = the_machine.clock()
    last = [-1]

    def report(step: str, done: int | None, total: int | None) -> None:
        """One progress line (contract C-A)."""
        label = t(f"engines.progress.data_{step}")
        if step == "copy" and done is not None and total:
            percent = min(100, int(done * 100 / total))
            # One line per whole percent: a line per megabyte would flood the run bar.
            if percent == last[0]:
                return
            last[0] = percent
            item = t("engines.data.progress", done=size_text(done), total=size_text(total), percent=percent,
                     elapsed=program_move.elapsed_text(the_machine.clock() - began), started=started)
            _common.progress(label, done=done // MB, total=max(1, total // MB), item=item, step="data_copy")
            return
        _common.progress(label, item=t("engines.move.started_at", started=started), step=f"data_{step}")

    return report


def _go_ahead(args, no_go) -> bool:
    """True when the owner's go-ahead for this run is there; else the refusal is said."""
    try:
        GoAhead.owner_run()
    except NoGoAhead as exc:
        no_go(args, exc)
        return False
    return True


# ---- ollama-data-move -------------------------------------------------------------------------


def move(args, root: Path, *, windows: bool, which, no_go) -> int:
    """``ollama-data-move``: status (no flag), move (``--to``), ``--undo``, ``--recover`` or ``--delete-copy``."""
    schema = data_move.SCHEMA
    folder = state_dir(root)
    source = data_source() if windows else None
    journal = data_move.load_journal(folder)
    # The read-only status: where the files are and whether a run stopped part way.
    if not (args.to or args.undo or args.recover or args.delete_copy):
        seen = overview(root, windows)
        seen.pop("sizes")
        said = (t("engines.data.unfinished") if journal
                else t("engines.data.linked", folder=seen["folder"], target=seen["linked_to"]) if seen["linked_to"]
                else t("engines.data.idle", folder=seen["folder"] or "-"))
        return _doc(args, schema, {"state": "idle", **seen, "summary": said}, _common.OK)
    try:
        if args.recover:
            return _recover(args, root, folder, journal, which, no_go)
        if args.delete_copy:
            with blobs.changing_folders(root):
                result = data_move.delete_copy(source, args.delete_copy, folder)
            eventlog.write("engines.ollama_data.copy_deleted", result)
            said = t("engines.data.copy_deleted", path=result["deleted"], size=size_text(result["freed_bytes"]))
            return _doc(args, schema, {"state": "copy_deleted", **result, "summary": said}, _common.OK)
        # A stopped run must be repaired first: a second one would lose track of which folder is the real one.
        if journal:
            raise data_move.Refused("unfinished", journal["source"])
        the_machine = machine(root, which)
        if args.undo:
            return _undo(args, root, folder, source, the_machine, windows, no_go)
        return _move(args, root, folder, source, the_machine, windows, no_go)
    except (data_move.Refused, blobs.Refused) as exc:
        return _refused(args, schema, exc)
    except data_move.Failed as exc:
        return _failed(args, schema, exc)
    except OSError as exc:
        # The tool's own record could not be written, or a folder vanished between two looks.
        return _failed(args, schema, data_move.Failed("unreadable", str(exc)))


def _move(args, root: Path, folder: Path, source: Path | None, the_machine, windows: bool, no_go) -> int:
    """``--to FOLDER``: check, and unless ``--dry-run``, move."""
    from hub.pc_profile import model_store  # noqa: PLC0415

    the_plan = data_move.plan(source, args.to, machine=the_machine, is_protected=is_protected,
                              in_project=model_store.inside_git_repo, windows=windows)
    facts = {"source": the_plan.source, "target": the_plan.target, "size": size_text(the_plan.size_bytes)}
    if args.dry_run:
        said = t("engines.data.ready", size=facts["size"], old=the_plan.source, new=the_plan.target)
        return _doc(args, data_move.SCHEMA, {"state": "ready", **facts, "summary": said}, _common.OK)
    if not _go_ahead(args, no_go):
        return _common.USAGE
    with blobs.changing_folders(root):
        result = data_move.run_move(the_machine, the_plan, folder, _reporter(the_machine))
    eventlog.write("engines.ollama_data.moved", result)
    said = t("engines.data.moved", size=facts["size"], new=result["target"], backup=result["backup"])
    return _doc(args, data_move.SCHEMA, {"state": "moved", **result, "summary": said}, _common.OK)


def _undo(args, root: Path, folder: Path, source: Path | None, the_machine, windows: bool, no_go) -> int:
    """``--undo``: check, and unless ``--dry-run``, move the files back."""
    the_plan = data_move.plan_undo(source, folder, machine=the_machine, windows=windows)
    if args.dry_run:
        said = t("engines.data.undo_ready", old=the_plan.source, new=the_plan.target)
        return _doc(args, data_move.SCHEMA, {"state": "ready", "source": the_plan.source, "target": the_plan.target,
                                             "summary": said}, _common.OK)
    if not _go_ahead(args, no_go):
        return _common.USAGE
    with blobs.changing_folders(root):
        result = data_move.run_undo(the_machine, the_plan, folder, _reporter(the_machine))
    eventlog.write("engines.ollama_data.undone", result)
    said = (t("engines.data.undone_backup", old=result["source"]) if result["from_backup"]
            else t("engines.data.undone", old=result["source"], left=result["left"]))
    return _doc(args, data_move.SCHEMA, {"state": "undone", **result, "summary": said}, _common.OK)


def _recover(args, root: Path, folder: Path, journal: dict | None, which, no_go) -> int:
    """``--recover``: repair a run that was stopped part way (it starts Ollama: owner go-ahead)."""
    if not journal:
        return _doc(args, data_move.SCHEMA, {"state": "idle", "summary": t("engines.data.recovered_nothing")}, _common.OK)
    if args.dry_run:
        return _doc(args, data_move.SCHEMA, {"state": "unfinished", "unfinished": journal,
                                             "summary": t("engines.data.unfinished")}, _common.OK)
    if not _go_ahead(args, no_go):
        return _common.USAGE
    with blobs.changing_folders(root):
        result = data_move.recover(machine(root, which), folder)
    eventlog.write("engines.ollama_data.recovered", result)
    said = t(f"engines.data.recovered.{result['recovered']}", old=result.get("source", ""), new=result.get("target", ""))
    return _doc(args, data_move.SCHEMA, {"state": "recovered", **result, "summary": said}, _common.OK)


# ---- ollama-data ------------------------------------------------------------------------------


def data(args, root: Path, *, windows: bool, which, no_go) -> int:
    """``ollama-data``: sizes (no flag), ``--clean`` to delete old logs and downloads, ``--current-logs`` too."""
    schema = data_clean.SCHEMA
    source = data_source() if windows else None
    try:
        if not windows:
            raise data_move.Refused("not_windows")
        if source is None or not source.is_dir():
            raise data_move.Refused("no_source", str(source or ""))
        if args.move_logs or args.through_saropa:
            return _server_logs_run(args, root, source, which, no_go)
        if not args.clean:
            found = sizes(source)
            said = t("engines.data.sizes", folder=str(source), total=found["total"], logs=found["logs"],
                     downloads=found["downloads"])
            if args.format != "json":
                for row in found["files"]:
                    sys.stdout.write(t("engines.data.file", size=row["size"], path=row["path"]) + "\n")
            return _doc(args, schema, {"state": "sizes", "folder": str(source), **found, "summary": said}, _common.OK)
        if args.dry_run:
            found = sizes(source)
            return _doc(args, schema, {"state": "preview", "folder": str(source), **found,
                                       "summary": t("engines.data.preview", size=found["cleanable"])}, _common.OK)
        # A move that stopped part way may still be copying these files: repair it first.
        journal = data_move.load_journal(state_dir(root))
        if journal:
            raise data_move.Refused("unfinished", journal["source"])
        if args.current_logs:
            # Closing and starting Ollama needs the owner's go-ahead, as every start does.
            if not _go_ahead(args, no_go):
                return _common.USAGE
            _common.progress(t("engines.progress.data_clean"), step="data_clean")
            with blobs.changing_folders(root):
                result = data_clean.clean_with_restart(machine(root, which), source)
        else:
            _common.progress(t("engines.progress.data_clean"), step="data_clean")
            with blobs.changing_folders(root):
                result = data_clean.clean(source, data_move.file_locked)
    except (data_move.Refused, blobs.Refused) as exc:
        return _refused(args, schema, exc)
    except data_move.Failed as exc:
        return _failed(args, schema, exc)
    return _cleaned(args, result)


def _server_logs_run(args, root: Path, source: Path, which, no_go) -> int:
    """``--move-logs`` / ``--through-saropa``: move Ollama's server logs into the tool's logs folder."""
    dest = data_move.server_logs_dest()
    schema = data_clean.SCHEMA
    # A move that stopped part way may still be copying these files: repair it first.
    journal = data_move.load_journal(state_dir(root))
    if journal:
        raise data_move.Refused("unfinished", journal["source"])
    if args.dry_run:
        found = sizes(source)
        rows = [r for r in found["files"] if data_move.SERVER_LOG.fullmatch(r["rel"])]
        size = sum(r["bytes"] for r in rows)
        return _doc(args, schema, {"state": "preview", "folder": str(source), "dest": str(dest),
                                   "files": [r["path"] for r in rows],
                                   "summary": t("engines.data.logs_preview", count=len(rows), size=size_text(size),
                                                dest=str(dest))}, _common.OK)
    # Closing and starting Ollama needs the owner's go-ahead; a plain move only copies and deletes log files.
    if args.through_saropa and not _go_ahead(args, no_go):
        return _common.USAGE
    _common.progress(t("engines.progress.data_logs"), step="data_logs")
    with blobs.changing_folders(root):
        if args.through_saropa:
            result = data_move.restart_through_tool(machine(root, which), source, dest)
        else:
            result = data_move.move_server_logs(source, dest, data_move.file_locked)
    eventlog.write("engines.ollama_data.logs_moved", {"moved": len(result["moved"]), "locked": len(result["locked"]),
                                                      "failed": len(result["failed"])})
    moved = sum(r["bytes"] for r in result["moved"])
    said = [t("engines.data.logs_moved", count=len(result["moved"]), size=size_text(moved), dest=str(dest))
            if result["moved"] else t("engines.data.logs_none")]
    if result["linked"]:
        said = [t("engines.data.logs_linked", folder=str(source))]
    for row in result["locked"]:
        said.append(t("engines.data.kept_in_use", path=row["path"], size=size_text(row["bytes"])))
    for row in result["failed"]:
        said.append(t("engines.data.kept_failed", path=row["path"], error=row["error"]))
    stopped = result.get("started") is False
    if stopped:
        said.append(t("engines.data.not_started"))
    ok = not stopped and not result["failed"]
    doc = {"state": "logs_moved" if ok else "failed", "code": None if ok else "not_started" if stopped else "kept",
           "moved": [r["path"] for r in result["moved"]], "moved_bytes": moved, "dest": str(dest),
           "kept": [r["path"] for r in [*result["locked"], *result["failed"]]], "linked": result["linked"],
           "summary": " ".join(said)}
    return _doc(args, schema, doc, _common.OK if ok else _common.FAILED)


def _cleaned(args, result: dict) -> int:
    """Say how much was freed, what was kept and why; a failure when a delete failed or Ollama stayed closed."""
    freed = size_text(result["freed_bytes"])
    eventlog.write("engines.ollama_data.cleaned", {"freed_bytes": result["freed_bytes"],
                                                   "count": len(result["deleted"])})
    said = [t("engines.data.cleaned", size=freed) if result["deleted"] else t("engines.data.cleaned_nothing")]
    for row in result["in_use"]:
        said.append(t("engines.data.kept_in_use", path=row["path"], size=size_text(row["bytes"])))
    for row in result["failed"]:
        said.append(t("engines.data.kept_failed", path=row["path"], error=row["error"]))
    stopped = result.get("restarted") is False
    if stopped:
        said.append(t("engines.data.not_started"))
    ok = not stopped and not result["failed"]
    doc = {"state": "cleaned" if ok else "failed", "code": None if ok else "not_started" if stopped else "kept",
           "freed_bytes": result["freed_bytes"], "freed": freed, "deleted": result["deleted"],
           "kept": [r["path"] for r in [*result["in_use"], *result["failed"]]], "summary": " ".join(said)}
    return _doc(args, data_clean.SCHEMA, doc, _common.OK if ok else _common.FAILED)

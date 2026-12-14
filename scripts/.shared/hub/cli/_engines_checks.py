"""``engines check-model`` and the checks that follow a model install (the glue; the checks are in
``hub.engines.install_checks``).

Why a module of its own: ``engines.py`` is already the largest CLI file, and these steps are shared by
three entry points: ``engines check-model TAG`` (the Check This Model button), ``engines pull`` (after the
download finishes) and ``llamacpp download`` (after the files are in place). Each passes its own seams, so
tests run the whole flow on fakes and nothing here reaches a real engine on its own.

The owner go-ahead is not handled here: the callers pass the clients they already built from
``GoAhead.owner_run()``; the install is the go-ahead for these checks (owner ruling), through the same
mechanism the download used.
"""
from __future__ import annotations

import json
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from hub.engines import install_checks
from hub.l10n import t

from . import _common

# The status file key the Engine screen reads (``engines status --format json``).
STATUS_KEY = "install_checks"


def display_name(tag: str, models: list[dict]) -> str:
    """The model's plain name and size for sentences ("Qwen 3.5, 9B"), the tag when the list does not know it."""
    from hub.engines import upgrade  # noqa: PLC0415 - read on use
    from hub.engines.llamacpp import catalog  # noqa: PLC0415
    from hub.models import model_registry  # noqa: PLC0415

    entry = catalog.find(tag) if catalog.is_llamacpp(tag) else None
    if entry is not None:
        return entry.name
    model, _version = model_registry.find_version(models, tag)
    return upgrade.version_text((model or {}).get("name"), tag)


def attach_to_status(status: dict, root: Path) -> None:
    """Add every kept result to the status document (read only: one small file)."""
    status[STATUS_KEY] = install_checks.CheckStore(root).records()


def _log(path: Path | None) -> Callable[[str], None]:
    """Append one line to the run's log file; a log that cannot be written never stops the checks."""
    def write(line: str) -> None:
        """Write one line."""
        if path is None:
            return
        try:
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass
    return write


def _log_path(tag: str) -> Path | None:
    """A new dated log under the hub's reports (UI guide 2.6); None when no folder can be made."""
    try:
        import log_layout  # noqa: PLC0415 - scripts/.shared, on sys.path wherever the hub runs

        return log_layout.log_path(log_layout.hub_reports(), t("engines.checks.log_name", tag=install_checks.safe_name(tag)))
    except OSError:
        return None


def _emitter(fmt: str) -> Callable[[dict], None]:
    """Step events as JSON lines (``jsonl``) or one text line; the run bar gets every one (contract C-A)."""
    def emit(event: dict) -> None:
        """Print one event and flush so the screen's line moves at once."""
        label = t("engines.checks.progress", name=event["tag"])
        item = t("engines.checks.progress_line", step=event["step"], done=event["done"], total=event["total"],
                 percent=event["percent"], elapsed=event["elapsed_text"])
        _common.progress(label, done=int(event["done"]), total=int(event["total"]), item=item, step="check")
        if fmt == "jsonl":
            sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")  # l10n-ignore: machine output
        elif event["event"] == "progress":
            sys.stdout.write(item + "\n")
        sys.stdout.flush()
    return emit


def execute(tag: str, root: Path, *, fmt: str, name: str, client, resources, settings,
            now: Callable[[], datetime], shared_gpu=install_checks.read_shared_gpu) -> dict:
    """Run the checks for one model (Ollama or llama.cpp); returns the stored record. Never raises."""
    from hub.engines import route  # noqa: PLC0415
    from hub.engines.gate import GoAhead  # noqa: PLC0415
    from hub.engines.llamacpp import catalog  # noqa: PLC0415
    from hub.engines.loaded_sizes import LoadedSizes  # noqa: PLC0415
    from hub.engines.ollama import VRAM_HEADROOM, OllamaBackend  # noqa: PLC0415

    store = install_checks.CheckStore(root)
    path = _log_path(tag)
    emit, log = _emitter(fmt), _log(path)
    log(f"checks for {tag} started")
    if catalog.is_llamacpp(tag):
        make = route.llamacpp_maker(settings, GoAhead.owner_run(), resources, root)
        record = install_checks.run_llamacpp(tag, name=name, make_backend=make, resources=resources, store=store,
                                             num_ctx=int(settings.num_ctx), emit=emit, now=now, shared_gpu=shared_gpu,
                                             log=log, log_path=str(path) if path else None)
    else:
        sizes = LoadedSizes(root)
        # measuring: the install checks load the model even when it does not fit (the load is the measurement).
        backend = OllamaBackend(client, resources=resources, think_off=settings.think_off,
                                offload_ok=tuple(settings.offload_models), stream=False, sizes=sizes, measuring=True)
        record = install_checks.run_ollama(tag, name=name, backend=backend, client=client, resources=resources,
                                           store=store, num_ctx=int(settings.num_ctx), keep_alive=settings.keep_alive,
                                           offload_ok=tuple(settings.offload_models), sizes=sizes,
                                           headroom=VRAM_HEADROOM, emit=emit, now=now, log=log,
                                           log_path=str(path) if path else None)
    log(f"verdict: {record['state']}: {record['headline']}")
    summarize(fmt, record)
    return record


def summarize(fmt: str, record: dict) -> None:
    """The result as the run's last output: one JSON line, or the verdict, each row and what to do next."""
    if fmt == "jsonl":
        sys.stdout.write(json.dumps({"schema": install_checks.EVENT_SCHEMA, "event": "done", "tag": record["tag"],
                                     "record": record}, ensure_ascii=False) + "\n")  # l10n-ignore: machine output
        sys.stdout.flush()
        return
    sys.stdout.write(t("engines.checks.done", name=record["name"], headline=record["headline"], next=record["next"]) + "\n")
    for item in record["checks"]:
        sys.stdout.write(t("engines.checks.cli_row", label=item["label"], value=item["value"]) + "\n")
        if item.get("fix"):
            sys.stdout.write(t("engines.checks.cli_fix", fix=item["fix"]) + "\n")
    sys.stdout.flush()

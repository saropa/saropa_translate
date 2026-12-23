"""``llamacpp``: set up and check the hub's own llama.cpp server for ``@llama.cpp`` models.

Command (``scripts/translate.py llamacpp ...``)::

    llamacpp status   [--model ID] [--format text|json]
    llamacpp install  [--format text|jsonl]
    llamacpp download [--model ID] [--quant Q] [--format text|jsonl]
    llamacpp folder   [--set FOLDER | --default] [--format text|json]
    llamacpp move     [--format text|json]
    llamacpp quant    (--set QUANT | --default) [--model ID] [--format text|json]

* ``status`` (read only, offline): the PC's card and memory, the quant that
  fits (or why none does) with its expert split, every quant with its
  memory need and whether it is on disk, the installed llama-server build,
  the drive of the llama.cpp folder (NVMe or not) and the one next step
  (``hub.engines.llamacpp.status``).
* ``install`` installs or upgrades llama.cpp from the latest GitHub release
  (Windows CUDA build for this driver, with its CUDA runtime) into the folder
  the program belongs in (``hub.engines.llamacpp.places``), keeping the old
  build until the new one is in place; a build installed elsewhere is removed
  after that. Owner go-ahead for that run.
  Every attempt writes ``<hub folder>/logs/llamacpp-install-<time>.log``; its
  full path is printed and is the ``log`` field of the final jsonl event. An
  installed program that reports no build number is a failure, not "done".
* ``download`` downloads the chosen quant's files from Hugging Face
  (resumable, size- and sha256-checked), after checking the drive has room.
  Owner go-ahead for that run. When the files are complete, the install checks run in the same
  process (``hub.engines.install_checks``: memory, speed, split and cache trials); their result shows on
  Setup > Engine > Model checks, and ``engines check-model`` runs them again.
* ``folder`` says where the model files go, chooses that folder (``--set``) or
  goes back to the default (``--default``): a subfolder of the model folder
  Ollama uses (``hub.engines.llamacpp.places``). A change takes the installed
  program along (as ``move`` does); model files are not moved, nothing is
  downloaded.
* ``move`` brings a program installed elsewhere into the folder it belongs in:
  copy, verify, then remove the old copy; with nothing to move it removes old
  files earlier moves left, in every folder noted (codes ``cleaned``,
  ``clean_running``, ``clean_processes_unknown``, ``clean_kept``). Refused
  while llama-server runs (``hub.engines.llamacpp.relocate``). No network and
  no go-ahead.
* ``quant`` stores the model size the person picked on the Engine page
  (``engine.llamacpp_quant``), or with ``--default`` goes back to the
  automatic one (``fit.default``: fits free memory now, on disk first).
  Nothing is downloaded or started.
* ``install`` and ``folder --set`` refuse a folder whose ``bin`` (or
  ``bin.old``) is not a llama.cpp install (code and reason ``foreign_bin``),
  so a person's own files are never replaced; so do ``install`` and ``move``
  when ``bin.new`` or ``bin.moving`` there was not made by the tool (its
  staging folders carry a marker file). ``download``, ``folder`` and ``move``
  note the folders that hold model files, so they are still searched after a
  folder change; ``status`` writes nothing.

To translate with the model, choose it like any other:
``translate.py settings set shared shared.engine.model '"qwen4-35b-a3b@llama.cpp"'``, or Use
This Model on the Engine page (``in_use`` in the status says whether it is chosen). Exit codes: 0 done; 1 the action ran and
failed; 2 usage, a refusal or a missing go-ahead.
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

from hub.engines import settings as engine_settings
from hub.engines.gate import GoAhead, NoGoAhead
from hub.engines.llamacpp import build, catalog, download, files, places, relocate, sources, status
from hub.engines.llamacpp.install_log import InstallLog
from hub.l10n import t

from . import _common

NAME = "llamacpp"
HELP = "llamacpp.help"
ACTIONS = ("status", "install", "download", "folder", "move", "quant")
DEFAULT_MODEL = "qwen4-35b-a3b@llama.cpp"


def configure(parser) -> None:
    """The actions and their options."""
    sub = parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    for name in ACTIONS:
        p = sub.add_parser(name, help=t(f"llamacpp.{name}.help"))
        streams = name in ("install", "download")
        p.add_argument("--format", choices=("text", "jsonl") if streams else ("text", "json"), default="text",
                       help=t("llamacpp.opt.format"))
        if name in ("status", "download"):
            p.add_argument("--model", default=DEFAULT_MODEL, help=t("llamacpp.opt.model"))
        if name == "download":
            p.add_argument("--quant", default=None, help=t("llamacpp.opt.quant"))
        if name == "quant":
            # The person's size choice (Engine page picker): one change per call.
            p.add_argument("--model", default=DEFAULT_MODEL, help=t("llamacpp.opt.model"))
            change = p.add_mutually_exclusive_group(required=True)
            change.add_argument("--set", metavar="QUANT", default=None, help=t("llamacpp.opt.quant_set"))
            change.add_argument("--default", action="store_true", help=t("llamacpp.opt.quant_default"))
        if name == "folder":
            # One change per call; neither option only reads.
            change = p.add_mutually_exclusive_group()
            change.add_argument("--set", metavar="FOLDER", default=None, help=t("llamacpp.opt.set"))
            change.add_argument("--default", action="store_true", help=t("llamacpp.opt.default"))


# ---- shared pieces ---------------------------------------------------------------------------


def _root(args) -> Path:
    """The hub folder (``--settings-dir`` or the default)."""
    from hub.settings import paths  # noqa: PLC0415
    return paths.hub_root(getattr(args, "settings_dir", None))


def _settings(root: Path) -> engine_settings.EngineSettings:
    """The engine settings (a damaged file gives the defaults)."""
    return engine_settings.load(root)


def _ollama_folders() -> list[Path]:
    """The folders Ollama names, the one it uses first (tests replace this: it reads this PC's Ollama)."""
    return places.ollama_folders()


def _places(settings: engine_settings.EngineSettings, root: Path) -> places.Places:
    """Where the server program and the model files go (``hub.engines.llamacpp.places``)."""
    return places.resolve(settings.llamacpp_folder, root, _ollama_folders)


def _resources():
    """The WS18 live readers (tests replace this)."""
    from hub.pc_profile.live import real_resources  # noqa: PLC0415
    return real_resources()


def _opener():
    """The download opener (tests replace this)."""
    return download.urllib_opener


def _runner():
    """The program runner for ``--version`` and ``nvidia-smi`` (tests replace this)."""
    return build.subprocess_runner


def _lister():
    """The running llama-server programs (tests replace this)."""
    return relocate.running_servers


def _go() -> GoAhead:
    """The owner's go-ahead for this run (``NoGoAhead`` otherwise)."""
    return GoAhead.owner_run()


def _model(args) -> catalog.Model | None:
    """The model named by ``--model``; an unknown id is said and None returned."""
    model = catalog.find(args.model)
    if model is None:
        _common.err(t("llamacpp.unknown_model", model=args.model,
                      known=", ".join(m.id for m in catalog.models())))
    return model


def _emit_progress(fmt: str):
    """A progress callback: JSON lines on stdout for jsonl, a line per 10 percent on stderr for text."""
    last: dict[str, int] = {}

    def emit(name: str, done: int, total: int | None) -> None:
        # The screens' run bar reads the shared progress line (contract C-A); it prints only for them.
        _common.progress(t("llamacpp.progress_label", file=name), done, total, item=name, step="download")
        if fmt == "jsonl":
            print(json.dumps({"event": "progress", "file": name, "done": done, "total": total}), flush=True)
            return
        # Text: one line each time another tenth is done, so a console is not flooded.
        tenth = (done * 10 // total) if total else 0
        if total and tenth != last.get(name):
            last[name] = tenth
            print(t("llamacpp.progress", file=name, percent=tenth * 10, done=round(done / 1e9, 1),
                    total=round(total / 1e9, 1)), file=sys.stderr, flush=True)
    return emit


def _done(fmt: str, event: dict, text: str) -> None:
    """The final line: a JSON event for jsonl, the sentence for text."""
    if fmt == "jsonl":
        print(json.dumps(event), flush=True)
    else:
        print(text)


def _refused(fmt: str, code: str, text: str, *, log: str | None = None) -> None:
    """A refusal: a JSON event for jsonl and the sentence on stderr."""
    if fmt == "jsonl":
        event = {"event": "refused", "code": code, "detail": text}
        # Only an install keeps its own log; its path travels with the refusal.
        if log:
            event["log"] = log
        print(json.dumps(event), flush=True)
    _common.err(text)


# ---- actions ---------------------------------------------------------------------------------


def _note_model_folders(root: Path, where: places.Places, resources, extra: tuple[Path, ...] = ()) -> None:
    """Note the folders holding model files (plus *extra*) in the relocate record; a refused write changes nothing.

    Fix: after Ollama's model folder or the chosen folder changed, files already downloaded were not found and the
    30 GB download was offered again.
    """
    try:
        relocate.remember_models(root, [*places.holding_folders(where, catalog.models(), resources), *extra])
    except OSError:
        # The note is a help for later searches; a read-only hub folder must not fail the command.
        pass


def _status(args, root: Path) -> int:
    """``status``: read only (see the module doc)."""
    model = _model(args)
    if model is None:
        return _common.USAGE
    settings = _settings(root)
    where = _places(settings, root)
    resources = _resources()
    # Fix: the status wrote the relocate record (noting model folders) on every check. It is read-only now; the
    # folders are noted by download, folder change and move, which also keeps downloaded files findable.
    doc = status.report(model, where, resources, quant_setting=settings.llamacpp_quant,
                        version_runner=_runner(), record=relocate.load(root))
    # The Engine page's Use button turns into "in use" once the engine setting names this model.
    doc["in_use"] = settings.model == model.id
    if args.format == "json":
        _common.print_json(doc)
        return _common.OK
    print(t("llamacpp.status.title", name=doc["name"]))
    print(t("llamacpp.status.pc", card=doc["card"]["name"] or "-", card_gb=doc["card"]["total_gb"] or "-",
            ram_gb=doc["ram"]["total_gb"] or "-"))
    for q in doc["quants"]:
        key = "llamacpp.status.quant_fits" if q["fits"] else "llamacpp.status.quant_no"
        mark = "*" if q["chosen"] else " "
        # Whether it fits the free memory now: the same verdict the load and the Engine page use.
        now = "" if q.get("fits_now") is None else " " + t(
            "llamacpp.status.fits_now" if q["fits_now"] else "llamacpp.status.short_now", need=q["need_now_gb"],
            free=doc["ram"]["free_gb"] if doc["ram"]["free_gb"] is not None else "-")
        print(mark + " " + t(key, quant=q["quant"], download=q["download_gb"], ram=q["ram_need_gb"],
                             layers=q["n_cpu_moe"]) + (" " + t("llamacpp.status.on_disk") if q["downloaded"] else "") + now)
    server = doc["server"]
    print(t("llamacpp.status.server", build=server["build"] if server["build"] is not None else "-",
            min=server["min_build"]))
    print(t("llamacpp.status.disk." + doc["disk"]["kind"], folder=doc["folder"]))
    # A chosen folder that is not where the files are used from is said once, with the folder new files go to.
    if doc["files_elsewhere"] and doc["folder_source"] == places.SOURCE_SETTING:
        print(t("llamacpp.status.files_elsewhere", folder=doc["folder"], target=doc["target"]))
    program = doc["program"]
    if program["found"]:
        print(t("llamacpp.status.program", folder=program["folder"]))
    # Each state that `move` clears is said with that command.
    if program["elsewhere"]:
        print(t("llamacpp.status.program_elsewhere", folder=program["target"]))
    if program["error"]:
        print(_move_text(relocate.Result(program["error"]["code"], Path(program["folder"]), program["error"])))
    # Every folder still holding old files is said (an older document names one).
    for old in program.get("leftovers") or ([program["leftover"]] if program["leftover"] else []):
        print(t("llamacpp.move.leftover", folder=program["folder"], old=old))
    print(t("llamacpp.status.next." + doc["next"]))
    return _common.OK


def _install(args, root: Path) -> int:
    """``install``: install or upgrade llama.cpp (owner go-ahead). Every attempt leaves a log and says where."""
    log = InstallLog(root)
    # The disk refused the log file: said here, in the command's words, and the install still runs.
    if log.error is not None:
        path, detail = log.error
        _common.err(t("llamacpp.install.log_unwritable", path=str(path), detail=detail))
    # Said first, on stderr, so the failure sentence stays the last line the screens quote.
    if log.path is not None:
        print(t("llamacpp.install.log", path=str(log.path)), file=sys.stderr, flush=True)
    try:
        return _run_install(args, root, log)
    except Exception as exc:  # noqa: BLE001 - a damaged archive or a hung program must reach the log and the card
        log.line(traceback.format_exc())
        _fail(args.format, log, "failed", t("llamacpp.install.failed", detail=f"{type(exc).__name__}: {exc}"))
        return _common.FAILED


def _fail(fmt: str, log: InstallLog, code: str, text: str) -> None:
    """An install refusal: written to the log, then said with the log's path."""
    log.line(f"refused ({code}): {text}")
    _refused(fmt, code, text, log=str(log.path) if log.path else None)


def _ok(fmt: str, log: InstallLog, event: dict, text: str) -> int:
    """A finished install: the sentence in the log and in the event, so the screen shows it, not a bare "Finished."."""
    log.line(f"done: {text}")
    _done(fmt, {**event, "detail": text, "log": str(log.path) if log.path else None}, text)
    return _common.OK


def _run_install(args, root: Path, log: InstallLog) -> int:
    """The steps of one install attempt, each noted in *log*."""
    try:
        _go()
    except NoGoAhead as exc:
        _fail(args.format, log, "no_go_ahead", t("llamacpp.no_go", detail=str(exc)))
        return _common.USAGE
    where = _places(_settings(root), root)
    folder = where.target
    log.line(f"llama.cpp folder: {folder}")
    # Fix (data loss): a bin of the person's own in a chosen folder was replaced; refused before any download.
    foreign = files.foreign_bin(folder)
    if foreign is not None:
        _fail(args.format, log, "foreign_bin", t("llamacpp.install.foreign_bin", path=str(foreign)))
        return _common.USAGE
    try:
        cuda = sources.driver_cuda(_runner())
        log.line(f"highest CUDA the driver supports: {cuda or 'unknown'}")
        release = sources.latest(folder, cuda, _opener())
        log.line(f"newest release for this PC: b{release.build}, {release.main.url}")
        before, said = build.probe(files.server_exe(where.program), _runner())
        log.line(f"installed build before: {before}; --version said: {said.strip() or '(not installed)'}")
        if before is not None and before >= release.build:
            return _ok(args.format, log, {"event": "done", "build": before, "changed": False},
                       t("llamacpp.install.current", build=before))
        exe = sources.install(folder, release, _opener(), _emit_progress(args.format))
        log.line(f"downloaded and unpacked: {exe}")
    except sources.NoBuild as exc:
        _fail(args.format, log, "no_build", t("llamacpp.install.no_build", detail=str(exc)))
        return _common.FAILED
    except sources.ForeignBin as exc:
        # A folder made while the download ran: the same refusal, nothing replaced.
        _fail(args.format, log, "foreign_bin", t("llamacpp.install.foreign_bin", path=str(exc.path)))
        return _common.USAGE
    except (download.DownloadError, OSError) as exc:
        log.line(traceback.format_exc())
        _fail(args.format, log, "failed", t("llamacpp.install.failed", detail=str(exc)))
        return _common.FAILED
    after, said = build.probe(exe, _runner())
    log.line(f"installed build after: {after}; --version said: {said.strip()}")
    # The program is the proof: with no readable build the status would still say "not installed", so never "done".
    if after is None:
        first = (said.strip().splitlines() or ["-"])[0]
        _fail(args.format, log, "unreadable", t("llamacpp.install.unreadable", path=str(exe), output=first))
        return _common.FAILED
    sentence = t("llamacpp.install.done", build=after, path=str(exe))
    note = _after_install(root, where, log)
    return _ok(args.format, log, {"event": "done", "build": after, "changed": True, "cuda": "%d.%d" % release.cuda},
               f"{sentence} {note}" if note else sentence)


def _after_install(root: Path, where: places.Places, log: InstallLog) -> str:
    """Note where the new build is and remove a build it replaced elsewhere; a sentence only when that failed."""
    try:
        if not where.elsewhere:
            relocate.remember(root, where.target)
            return ""
        kept = relocate.discard(root, where.program, relocate.program_files(where.program), where.target, _lister())
    except OSError as exc:
        # The new build works either way (the target is searched first); only the note or the cleanup failed.
        log.line(traceback.format_exc())
        return t("llamacpp.install.not_noted", detail=str(exc))
    log.line(f"old copy in {where.program}: {len(kept)} files left")
    return t("llamacpp.move.leftover", folder=str(where.target), old=str(where.program)) if kept else ""


def _download(args, root: Path) -> int:
    """``download``: the chosen quant's files (owner go-ahead, room checked first)."""
    model = _model(args)
    if model is None:
        return _common.USAGE
    try:
        _go()
    except NoGoAhead as exc:
        _refused(args.format, "no_go_ahead", t("llamacpp.no_go", detail=str(exc)))
        return _common.USAGE
    settings = _settings(root)
    where = _places(settings, root)
    resources = _resources()
    quant_name = args.quant or settings.llamacpp_quant
    if not quant_name:
        doc = status.report(model, where, resources, version_runner=_runner())
        quant_name = doc["quant"]
        if quant_name is None:
            _refused(args.format, "no_fit", t("llamacpp.download.no_fit", reason=doc["fit_reason"]))
            return _common.USAGE
    if model.quant(quant_name) is None:
        _refused(args.format, "unknown_quant", t("llamacpp.download.unknown_quant", quant=quant_name,
                                                 known=", ".join(q.quant for q in model.quants)))
        return _common.USAGE
    # A copy or a started download in an earlier folder is used there, so nothing is fetched twice.
    folder = where.holding(model.hf_repo, quant_name, model.quant(quant_name).download_bytes, resources)
    try:
        items = sources.model_files(model.hf_repo, quant_name, folder, _opener())
        if not items:
            _refused(args.format, "not_listed", t("llamacpp.download.not_listed", quant=quant_name, repo=model.hf_repo))
            return _common.FAILED
        left = sources.remaining_bytes(items)
        disk = places.free_disk(resources, folder)
        # Unknown free space refuses, like every other download in the hub.
        if not disk.ok or disk.free < left + places.DISK_SPARE_BYTES:
            free = round(disk.free / 1e9, 1) if disk.ok else "?"
            _refused(args.format, "disk", t("llamacpp.download.no_room",
                                            need=round((left + places.DISK_SPARE_BYTES) / 1e9, 1),
                                            free=free, folder=str(folder)))
            return _common.USAGE
        # Noted before the first byte, so a stopped download is continued there even after a folder change.
        try:
            relocate.remember_models(root, [folder])
        except OSError:
            # Only the note failed; the download itself can still run.
            pass
        sources.download_models(items, _opener(), _emit_progress(args.format))
    except (download.DownloadError, OSError) as exc:
        _refused(args.format, "failed", t("llamacpp.download.failed", detail=str(exc)))
        return _common.FAILED
    got = files.find(folder, model.hf_repo, quant_name)
    _done(args.format, {"event": "done", "quant": quant_name, "complete": got.complete},
          t("llamacpp.download.done", quant=quant_name, folder=str(files.repo_folder(folder, model.hf_repo))))
    # The files are in place: the install checks (memory, speed, split and cache trials) run in this same run;
    # the download click is their go-ahead, and a check that cannot run never turns the download into a failure.
    if got.complete:
        _install_checks(args, root, model, resources, settings)
    return _common.OK if got.complete else _common.FAILED


def _install_checks(args, root: Path, model: catalog.Model, resources, settings) -> None:
    """Run the llama.cpp model's install checks after its download (owner ruling: the install runs them itself)."""
    from datetime import datetime  # noqa: PLC0415

    from . import _engines_checks  # noqa: PLC0415 - shared with ``engines check-model``

    try:
        _engines_checks.execute(model.id, root, fmt=args.format, name=model.name, client=None, resources=resources,
                                settings=settings, now=lambda: datetime.now().astimezone())
    except Exception as exc:  # noqa: BLE001 - the download already succeeded; the checks' own rows report what went wrong
        # Logged (was silent): the checks' rows may not exist if the failure came before they were built.
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note(f"llamacpp install checks after download of {model.id}", exc)


def _move_text(result: relocate.Result) -> str:
    """The sentence of a move's result."""
    facts = result.facts
    return t("llamacpp.move." + result.code, folder=str(result.folder), to=facts.get("to", ""),
             old=facts.get("old", ""), detail=facts.get("detail", ""), need=facts.get("need_gb", "?"),
             free=facts.get("free_gb", "?"))


# Move codes that are a refusal to try later (exit 2), shared by ``move`` and ``folder`` so both split alike.
_MOVE_REFUSED = (relocate.RUNNING, relocate.UNKNOWN_PROCESSES, relocate.BUSY, relocate.CLEAN_RUNNING,
                 relocate.CLEAN_UNKNOWN)


def _bring_program(root: Path) -> relocate.Result:
    """Move the program to the folder it belongs in (``relocate.move``), with this command's live readers."""
    where = _places(_settings(root), root)
    resources = _resources()

    def free_bytes(folder: Path) -> int | None:
        """Free space on the destination's drive, None when it cannot be read."""
        reading = places.free_disk(resources, folder)
        return reading.free if reading.ok else None

    def progress(done: int, total: int, name: str) -> None:
        """The screens' run bar reads the shared progress line."""
        _common.progress(t("llamacpp.move.progress_label"), done, total, item=name, step="move")

    return relocate.move(where.program, where.target, root, free_bytes=free_bytes, lister=_lister(),
                         runner=_runner(), progress=progress)


def _move(args, root: Path) -> int:
    """``move``: bring the installed program into its folder, or remove an old copy (see the module doc)."""
    # The folders holding model files are noted here (a change path), not by the read-only status, so they stay
    # searched after a later folder change.
    _note_model_folders(root, _places(_settings(root), root), _resources())
    result = _bring_program(root)
    text = _move_text(result)
    if args.format == "json":
        _common.print_json({"ok": result.ok, "code": result.code, "folder": str(result.folder),
                            "recorded": result.recorded, "summary": text})
    elif result.ok:
        print(text)
    if result.ok:
        return _common.OK
    _common.err(text)
    # A running server or another change is a refusal to try later; everything else ran and failed.
    return _common.USAGE if result.code in _MOVE_REFUSED else _common.FAILED


def _choose_folder(args, root: Path) -> int:
    """``folder``: say, choose or reset the llama.cpp folder. The program follows; model files are not moved."""
    from hub.settings import store as settings_store  # noqa: PLC0415

    changing = args.default or args.set is not None
    if args.set is not None:
        why = places.refusal(Path(args.set))
        if why:
            _common.err(t("llamacpp.folder.refused." + why, folder=args.set))
            return _common.USAGE
    if changing:
        before = _places(_settings(root), root)
        # The folders holding model files now are noted first, so the new setting still finds them.
        _note_model_folders(root, before, _resources())
        # Noted before the change, so the program stays findable even if moving it fails.
        if files.server_exe(before.program).is_file():
            try:
                relocate.remember(root, before.program)
            except OSError as exc:
                _common.err(t("llamacpp.folder.not_saved", detail=str(exc)))
                return _common.FAILED
        result = settings_store.apply_change({"scope": "shared", "path": "shared.engine.llamacpp_folder",
                                              "value": args.set, "reason": "chosen on This PC > Engine"}, root)
        if result.status not in (settings_store.APPLIED, settings_store.UNCHANGED):
            _common.err(t("llamacpp.folder.not_saved", detail="; ".join(result.problems)))
            return _common.FAILED
    moved = _bring_program(root) if changing and _places(_settings(root), root).elsewhere else None
    where = _places(_settings(root), root)
    doc = {"folder": str(where.target), "source": where.source, "program": str(where.program)}
    doc["summary"] = t("llamacpp.folder.target", folder=doc["folder"])
    # Fix (review): a program that could not follow exited 0, so the Engine card treated the change as a success and
    # said nothing. The folder is saved either way; ``ok`` and the exit code now say whether the program followed,
    # and ``recorded`` whether the status will report the failure with its fix (so the card need not say it twice).
    doc["ok"] = moved is None or moved.ok
    if moved is not None:
        doc["move"] = moved.code
        doc["recorded"] = moved.recorded
        doc["summary"] += " " + _move_text(moved)
    if args.format == "json":
        _common.print_json(doc)
    elif doc["ok"]:
        print(doc["summary"])
    else:
        _common.err(doc["summary"])
    if doc["ok"]:
        return _common.OK
    # Same split as ``move``: a running server or another change is a refusal to try later; the rest ran and failed.
    return _common.USAGE if moved.code in _MOVE_REFUSED else _common.FAILED


def _choose_quant(args, root: Path) -> int:
    """``quant``: store the size the person picked (``--set``), or go back to the automatic one (``--default``).

    Only a quant the model list names is accepted. Nothing is downloaded or started: the Engine page then
    offers Download for a size that is not on this PC.
    """
    from hub.settings import store as settings_store  # noqa: PLC0415

    model = _model(args)
    if model is None:
        return _common.USAGE
    value = None
    if args.set is not None:
        quant = model.quant(args.set)
        # An unknown size is refused with the list, so a typo never becomes a setting no load can use.
        if quant is None:
            _common.err(t("llamacpp.download.unknown_quant", quant=args.set, known=", ".join(q.quant for q in model.quants)))
            return _common.USAGE
        value = quant.quant
    result = settings_store.apply_change({"scope": "shared", "path": "shared.engine.llamacpp_quant", "value": value,
                                          "reason": "chosen on This PC > Models"}, root)
    if result.status not in (settings_store.APPLIED, settings_store.UNCHANGED):
        _common.err(t("llamacpp.quant.not_saved", detail="; ".join(result.problems)))
        return _common.FAILED
    text = t("llamacpp.quant.set", quant=value) if value else t("llamacpp.quant.automatic")
    if args.format == "json":
        _common.print_json({"ok": True, "quant": value, "summary": text})
    else:
        print(text)
    return _common.OK


def run(args) -> int:
    """Dispatch one action."""
    root = _root(args)
    actions = {"status": _status, "install": _install, "download": _download, "folder": _choose_folder,
               "move": _move, "quant": _choose_quant}
    return actions[args.action](args, root)

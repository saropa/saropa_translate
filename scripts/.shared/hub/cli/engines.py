"""``engines``: notice an old engine model and upgrade it (plans/history/2026.12/2026.12.13/engine_upgrade.md; JSON shapes in docs/CLI_REFERENCE.md).

Command (``scripts/translate.py engines ...``)::

    engines status       [--format text|json] [--warn-days N]
    engines online       [--format text|json] [--refresh] [--max-age-hours H]
    engines pull TAG     [--format text|jsonl]
    engines check-model TAG [--format text|jsonl]
    engines trial        [--old TAG] [--new TAG] [--size 20|50|100] [--locale L ...] [--format text|json]
    engines make-default TAG [--format text|json]
    engines go-back      [--expect TAG] [--format text|json]
    engines remove TAG   [--format text|json]
    engines old-strings  [--project NAME ...] [--old-model GLOB ...] [--format text|json]
    engines ollama install|update|start [--format text|jsonl]
    engines nllb-folder PATH [--format text|json]
    engines blobs        (--scan | --delete | --move FOLDER | --ignore PATH | --use PATH | --undo-move SOURCE DEST
                         | --unignore PATH | --undo-use USED PREVIOUS | --clean-copies) [--store PATH] [--permanent] [--dry-run] [--model TAG ...] [--leftovers]
                         [--replace] [--close-pid PID ...] [--force-close-pid PID ...] [--format text|json]
    engines ollama-move  [--to FOLDER] [--dry-run] [--recover] [--format text|json]
    engines ollama-data  [--clean [--current-logs] | --move-logs | --through-saropa] [--dry-run] [--format text|json]
    engines ollama-data-move [--to FOLDER | --undo | --recover | --delete-copy FOLDER] [--dry-run] [--format text|json]
    engines model-folder (--set FOLDER | --default | --undo CURRENT PREVIOUS) [--format text|json]
    engines data-root [--migrate] [--format text|json]
    engines export-settings [--format text|json]

* ``data-root`` reads what the old per-user data folder (the system drive's application data) still holds; with
  ``--migrate`` it moves that to the data root file by file (``hub.settings.root_migration``). Locked files stay and
  are retried by the next run; nothing unmoved is deleted.
* ``status`` (read only, offline): Ollama up or down and its version, the
  card, free disk, the default model and its state (current, old, not
  installed, too big, unknown), each listed model, rollback and removal
  offers, the model list's age. The Engines page runs it on open.
* ``online`` (read only; the one command that uses the internet): newer
  builds of installed tags and watched tags that came out
  (``hub.engines.online``). Sends public tag names only, logs each request,
  reuses a result younger than ``--max-age-hours``.
* ``pull`` downloads one model, with progress (done of total, percent).
  Owner go-ahead for that run (``SAROPA_TRANSLATE_OWNER_GO``).
  After the download the install checks run by themselves (``check-model``).
* ``check-model`` runs the install checks on one installed model (memory fit with resident models counted, load,
  speed, card and CPU split, the offload gate; for the llama.cpp model also memory, speed and the split and
  cache trials) and keeps the result for the Engine screen (``hub.engines.install_checks``). It loads the
  model, so it needs the owner go-ahead for this run (the download's go-ahead covers the chained run).
* ``trial`` runs old and new on the same sample with the hard checks; writes
  nothing to any project. Owner go-ahead for that run.
* ``make-default`` stores the model table choice (the old pipeline and the
  hub runner both read it) and remembers the one it replaced.
* ``go-back`` restores the remembered choice.
* ``remove`` deletes one model from this PC; never the default. Owner go-ahead.
* ``old-strings`` (read only) counts shipped strings made by an older model
  family, per registered project, with the ``redo preview`` commands to open.
* ``ollama`` installs, updates or starts Ollama with the exact command the
  status shows for this platform (``hub.engines.commands``: one source for the
  line shown and the command run). Owner go-ahead for that run.
* ``nllb-folder`` stores the old NLLB engine's model folder (the path only, in the engine's own
  config file). Reads no model, runs nothing, downloads nothing; no owner go-ahead needed.

* ``blobs`` finds Ollama files no model uses (blobs no manifest names) and the models installed but not in
  use. ``--scan`` changes nothing. ``--delete`` and ``--move FOLDER`` change files only with their own flag
  (one is required), re-scan first, never touch a used blob, and refuse while a download may be running
  (``hub.engines.blobs``). ``--dry-run`` reports and changes nothing. Unused models are removed with ``remove``.
  ``--scan`` also lists every Ollama store on the fixed drives (shallow, read only). ``--store PATH`` points
  ``--delete``/``--move`` at a stray (non-active) store's model folders instead of the active store's unused blobs;
  the active store itself is never touched whole, and a ``--store`` the scan does not list is refused.
  ``--undo-move SOURCE DEST`` sends the one remembered last move back (copy, check sizes, remove the copy); it
  refuses when the original place is taken, the files left the destination, or Ollama is running and uses a folder.
  ``--model TAG`` (with ``--store`` and ``--delete`` or ``--move FOLDER``) acts on those models only: delete keeps every
  blob another model there names; move copies and checks each blob (size and sha256) into FOLDER (usually the folder
  Ollama uses), refuses a different manifest there unless ``--replace``, then removes the source. ``--leftovers``
  removes only the files the last failed run on that folder recorded. ``--close-pid PID`` asks the named program
  holding the folder's files to close, after the run's own refusals were checked; ``--force-close-pid PID`` ends it
  (unsaved work is lost). ``--clean-copies`` removes the half-written copies of a canceled move.
  ``--delete`` sends files to the Recycle Bin (Windows) when the bin has room and refuses otherwise; ``--permanent``
  (with ``--delete`` only) deletes for good. ``--ignore PATH`` hides a store for good. ``--use PATH`` records
  the folder as the hub's configured Ollama model folder and prints the steps; Ollama is never started or restarted.
  Both run on one click on the page, with Undo: ``--unignore PATH`` shows the store again; ``--undo-use USED PREVIOUS``
  puts back the folder recorded before Use (``""``: none), and refuses when a later choice replaced USED.

* ``ollama-move`` (Windows) moves the Ollama PROGRAM folder by reinstalling it (``hub.engines.program_move``). With no
  flag it only says where Ollama is and whether a move stopped part way (read only). ``--to FOLDER --dry-run`` runs
  every check (new folder empty or new, room, writable, not protected, not in a project or model folder; no model folder
  or other file inside the old program folder; no translation running) and changes nothing. ``--to FOLDER`` downloads
  the official installer, checks its signature, quits Ollama, installs into FOLDER, starts and checks it, then moves the
  user PATH and the Startup shortcut over (owner go-ahead). ``--recover`` starts a working Ollama after a move that
  stopped part way. Model folders are never moved or deleted; the old program files stay where they were.

* ``ollama-data`` (Windows) says how big Ollama's logs and update downloads are (read only). ``--clean`` deletes old
  rotated logs, downloaded installers and any current log no program holds, for good; the database, settings, models
  and unrecognized files are never touched. ``--current-logs`` closes Ollama first so the current log goes too, then
  starts it again (owner go-ahead). ``--move-logs`` moves Ollama's ``server*.log`` files off the system drive into the
  tool's logs folder (a file the running Ollama holds is skipped and reported); ``--through-saropa`` closes Ollama,
  moves them all, and starts Ollama again through the tool so its output goes to the tool's logs (owner go-ahead).
* ``ollama-data-move`` (Windows) moves Ollama's whole data folder (logs, downloads, app settings) to ``--to FOLDER``
  and leaves a junction at the old path (``hub.engines.data_move``). With no flag it only says where the files are.
  ``--undo`` moves them back, ``--recover`` repairs a run that stopped part way (all three: owner go-ahead).
  ``--delete-copy FOLDER`` deletes an old copy a move or undo left behind. ``--dry-run`` checks and changes nothing.

* ``model-folder`` (Windows) sets or clears the user's OLLAMA_MODELS variable (Folders and disk row: Change, Use Default,
  Undo; ``hub.engines.model_env``). It never starts, stops or moves anything: Ollama reads the variable at its next
  start and model files stay where they are. ``--undo CURRENT PREVIOUS`` puts PREVIOUS back (``""``: unset) and refuses
  when the saved value is no longer CURRENT. ``status`` lists every hub folder with its size and free space under
  ``folders`` (``hub.engines.folders``).

Every check, download, trial and default change is logged
(``hub.engines.eventlog``). Exit codes: 0 done; 1 the action ran and failed
(Ollama error, a damaged file); 2 usage, a refusal or a missing go-ahead.
"""
from __future__ import annotations

import fnmatch
import json
import os
import shutil
import sys
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

from hub import causes
from hub import settings as hub_settings
from hub.engines import actions, blob_origin, blobs, commands, eventlog, online, program_move, signin, startguard, trash, upgrade
from hub.engines import folders as _folders
from hub.engines import data_move, log_clean, settings_export
from hub.engines import model_env
from hub.engines import nllb as nllb_disk
from hub.engines import settings as engine_settings
from hub.engines.gate import GoAhead, NoGoAhead, agent_variables
from hub.l10n import t
from hub.settings import paths as hub_paths, root_migration
from hub.models import model_local, model_pick, model_registry, model_settings

from . import _common, _engines_checks, _engines_data

NAME = "engines"
# Download progress goes to the run bar in megabytes (whole numbers); the GB text rides along as the item.
MB = 1_000_000
HELP = "engines.help"
ACTIONS = ("status", "online", "pull", "check-model", "trial", "make-default", "go-back", "remove", "old-strings", "ollama", "nllb-folder", "blobs",
           "ollama-move", "ollama-signin", "ollama-data", "ollama-data-move", "model-folder", "data-root", "clean-logs", "export-settings")

# ---- seams: tests replace these; the real ones touch this PC --------------------------------


def _now() -> datetime:
    """Local time with its zone (log lines and the page's "Checked 2:14 PM")."""
    return datetime.now().astimezone()


def _resources():
    """The live readers for the card and free disk (WS18); real machine."""
    from hub.pc_profile import collect  # noqa: PLC0415 - real machine only
    from hub.pc_profile.live import SystemResources  # noqa: PLC0415

    return SystemResources(collect.default_context())


def _user_env():
    """The user-scope OLLAMA_MODELS store (tests replace this seam: they never touch the real variable)."""
    from hub.engines import model_env  # noqa: PLC0415

    return model_env.RegistryEnv()


def _store_found() -> tuple[Path, str]:
    """The model folder Ollama really uses and where that came from (server log, app setting, variable, default)."""
    from hub.pc_profile import active_store  # noqa: PLC0415 - reads Ollama's own files only

    return active_store.resolve()


def _store() -> Path:
    """The Ollama model store on disk: the folder Ollama uses, not only this process's variable."""
    return _store_found()[0]


def _read_client():
    """The status check's reader: no go-ahead, because it can only ask for the version and the models.

    Owner ruling: checks run by themselves in the background. Starting Ollama,
    pulling, loading, running and going online keep their gates.
    """
    from hub.engines.ollama import OllamaReader  # noqa: PLC0415

    return OllamaReader()


def _action_client():
    """An Ollama client for a clicked action (download, trial, remove): the owner's go-ahead for this run."""
    from hub.engines.ollama import OllamaClient  # noqa: PLC0415

    return OllamaClient(GoAhead.owner_run())


def _backend_for(settings, root: Path) -> Callable[[str], object]:
    """Backend maker for a trial: the Ollama backend with the live VRAM check (tests pass a fake)."""
    from hub.engines.loaded_sizes import LoadedSizes  # noqa: PLC0415
    from hub.engines.ollama import OllamaBackend  # noqa: PLC0415

    from hub.engines import route  # noqa: PLC0415 - @llama.cpp models go to the hub's own llama-server

    def make(_model: str):
        """One backend per model, so each is loaded and unloaded on its own."""
        client = _action_client()
        resources = _resources()
        backend = OllamaBackend(client, resources=resources, think_off=settings.think_off,
                                offload_ok=tuple(settings.offload_models), stream=settings.stream,
                                stall_seconds=float(settings.stall_seconds), sizes=LoadedSizes(root))
        # A llama.cpp model (Try a Model on Compare Models) starts and stops its own server.
        return route.wrap(backend, settings, GoAhead.owner_run(), resources, root)
    return make


# Seams for tests: the program lookup, the online fetcher, the platform and the step runners.
_which = shutil.which
_fetch = online.urllib_fetch
_platform = commands.platform_name
_run_command = commands.subprocess_runner
_start_detached = commands.detached_starter
_signin_entries = signin.live
# How long Start waits for the server to answer, and how often it asks.
START_WAIT_S = startguard.WAIT_S
START_POLL_S = startguard.POLL_S


# ---- arguments ---------------------------------------------------------------------------


def configure(parser) -> None:
    """The actions and their options."""
    sub = parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    for name in ACTIONS:
        p = sub.add_parser(name, help=t(f"engines.{name.replace('-', '_')}.help"))
        p.add_argument("--registry", default=None, metavar="FILE", help=t("engines.opt.registry"))
        # pull and ollama stream one JSON line per event; the others print one document.
        choices = ("text", "jsonl") if name in ("pull", "ollama", "check-model") else ("text", "json")
        p.add_argument("--format", choices=choices, default="text", help=t("engines.opt.format"))
        if name in ("pull", "make-default", "remove", "check-model"):
            p.add_argument("tag", help=t("engines.opt.tag"))
        if name == "go-back":
            # Setup's Undo names the tag its Make Default stored; a different stored default refuses the swap.
            p.add_argument("--expect", default=None, metavar="TAG", help=t("engines.opt.expect"))
        if name == "nllb-folder":
            p.add_argument("path", help=t("engines.opt.path"))
        if name == "ollama-signin":
            p.add_argument("mode", choices=("status", signin.TURN_ON, signin.TURN_OFF), help=t("engines.opt.signin_mode"))
        if name == "ollama":
            p.add_argument("step", choices=commands.STEPS, help=t("engines.opt.step"))
        if name == "status":
            p.add_argument("--warn-days", type=int, default=upgrade.DEFAULT_WARN_DAYS, choices=(30, 60, 90),
                           help=t("engines.opt.warn_days"))
        if name == "online":
            p.add_argument("--refresh", action="store_true", help=t("engines.opt.refresh"))
            p.add_argument("--max-age-hours", type=float, default=online.DEFAULT_MAX_AGE_HOURS,
                           help=t("engines.opt.max_age"))
        if name == "trial":
            p.add_argument("--old", default=None, metavar="TAG", help=t("engines.opt.old"))
            p.add_argument("--new", default=None, metavar="TAG", help=t("engines.opt.new"))
            p.add_argument("--size", type=int, choices=actions.SAMPLE_SIZES, default=actions.DEFAULT_SAMPLE_SIZE,
                           help=t("engines.opt.size"))
            p.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("engines.opt.locale"))
        if name == "blobs":
            # One mode is required: a bare ``engines blobs`` must not guess between looking and changing files.
            mode = p.add_mutually_exclusive_group(required=True)
            mode.add_argument("--scan", action="store_true", help=t("engines.opt.blobs_scan"))
            mode.add_argument("--delete", action="store_true", help=t("engines.opt.blobs_delete"))
            mode.add_argument("--move", default=None, metavar="FOLDER", help=t("engines.opt.blobs_move"))
            mode.add_argument("--ignore", default=None, metavar="PATH", help=t("engines.opt.blobs_ignore"))
            mode.add_argument("--use", default=None, metavar="PATH", help=t("engines.opt.blobs_use"))
            # The Undo of the one-click Ignore and Use (plan 9.8): show the folder again, or put back the model folder
            # recorded before Use ("" when none was chosen). Undo Use names both folders, so it refuses when a later
            # change replaced the folder Use recorded.
            mode.add_argument("--unignore", default=None, metavar="PATH", help=t("engines.opt.blobs_unignore"))
            mode.add_argument("--undo-use", dest="undo_use", nargs=2, default=None, metavar=("USED", "PREVIOUS"),
                              help=t("engines.opt.blobs_undo_use"))
            # Undo Move names the move it sends back (both folders), so a stale click can never undo a different one.
            # Removes the half-written temp files of a move that was canceled (recorded by the hub as it copies).
            mode.add_argument("--clean-copies", dest="clean_copies", action="store_true",
                              help=t("engines.opt.blobs_clean_copies"))
            mode.add_argument("--undo-move", dest="undo_move", nargs=2, default=None, metavar=("SOURCE", "DEST"),
                              help=t("engines.opt.blobs_undo"))
            p.add_argument("--store", default=None, metavar="PATH", help=t("engines.opt.blobs_store"))
            # Only some models of a --store folder (repeat per model): delete or move those, keep shared blobs.
            p.add_argument("--model", action="append", default=[], metavar="TAG", help=t("engines.opt.blobs_model"))
            # A different manifest of the same model at the move destination is replaced only with this flag.
            p.add_argument("--replace", action="store_true", help=t("engines.opt.blobs_replace"))
            # Retry after a partial failure: remove only the files no model in the --store folder names.
            p.add_argument("--leftovers", action="store_true", help=t("engines.opt.blobs_leftovers"))
            # Programs (by process id, as the last failure named them) to close before the delete or move runs again.
            p.add_argument("--close-pid", dest="close_pid", action="append", type=int, default=[], metavar="PID",
                           help=t("engines.opt.blobs_close_pid"))
            # Ending a program loses its unsaved work, so it is its own flag, sent only by the Force Close button.
            p.add_argument("--force-close-pid", dest="force_close_pid", action="append", type=int, default=[],
                           metavar="PID", help=t("engines.opt.blobs_force_close_pid"))
            p.add_argument("--permanent", action="store_true", help=t("engines.opt.blobs_permanent"))
            p.add_argument("--dry-run", dest="dry_run", action="store_true", help=t("engines.opt.blobs_dry"))
        if name == "ollama-move":
            # The new program folder; without it (and without --recover) the action only reports where Ollama is.
            p.add_argument("--to", default=None, metavar="FOLDER", help=t("engines.opt.move_to"))
            # Every check, nothing changed (the page runs this as soon as a folder is picked).
            p.add_argument("--dry-run", dest="dry_run", action="store_true", help=t("engines.opt.move_dry"))
            # After a move stopped part way: start a working Ollama again (the new copy when whole, else the old one).
            p.add_argument("--recover", action="store_true", help=t("engines.opt.move_recover"))
        if name == "ollama-data":
            # Without --clean the action only measures.
            p.add_argument("--clean", action="store_true", help=t("engines.opt.data_clean"))
            p.add_argument("--current-logs", dest="current_logs", action="store_true",
                           help=t("engines.opt.data_current_logs"))
            # Ollama's server logs out of the system drive: move what is there; or also restart Ollama through the tool.
            p.add_argument("--move-logs", dest="move_logs", action="store_true", help=t("engines.opt.data_move_logs"))
            p.add_argument("--through-saropa", dest="through_saropa", action="store_true",
                           help=t("engines.opt.data_through_saropa"))
            p.add_argument("--dry-run", dest="dry_run", action="store_true", help=t("engines.opt.data_dry"))
        if name == "ollama-data-move":
            # One act per run; with none the action only reports where the files are.
            act = p.add_mutually_exclusive_group()
            act.add_argument("--to", default=None, metavar="FOLDER", help=t("engines.opt.data_to"))
            act.add_argument("--undo", action="store_true", help=t("engines.opt.data_undo"))
            act.add_argument("--recover", action="store_true", help=t("engines.opt.data_recover"))
            act.add_argument("--delete-copy", dest="delete_copy", default=None, metavar="FOLDER",
                             help=t("engines.opt.data_delete_copy"))
            p.add_argument("--dry-run", dest="dry_run", action="store_true", help=t("engines.opt.data_dry"))
        if name == "model-folder":
            # One act per run; Undo takes the value it undoes and the one to put back.
            act = p.add_mutually_exclusive_group(required=True)
            act.add_argument("--set", dest="set_folder", default=None, metavar="FOLDER", help=t("engines.opt.model_folder_set"))
            act.add_argument("--default", dest="use_default", action="store_true", help=t("engines.opt.model_folder_default"))
            act.add_argument("--undo", nargs=2, default=None, metavar=("CURRENT", "PREVIOUS"), help=t("engines.opt.model_folder_undo"))
        if name == "data-root":
            # Without --migrate the action only reads what is still in the old folder.
            p.add_argument("--migrate", action="store_true", help=t("engines.opt.data_root_migrate"))
        if name == "clean-logs":
            # Without --dry-run the action deletes; the page runs --dry-run first to name what would go.
            p.add_argument("--dry-run", dest="dry_run", action="store_true", help=t("engines.opt.clean_logs_dry"))
        if name == "old-strings":
            p.add_argument("--project", action="append", default=[], metavar="NAME", help=t("engines.opt.project"))
            p.add_argument("--old-model", dest="old_model", action="append", default=[], metavar="GLOB",
                           help=t("engines.opt.old_model"))


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def _stopped(args, message: str, **extra: str) -> None:
    """Say why an action stopped: on stderr (the log) and, for the page, as the JSON ``summary``.

    The run bar shows only a JSON ``summary`` from stdout; with stderr alone it said just
    "The run did not finish", so the person never learned why or what to do.
    """
    _common.err(message)
    # Text output already has the line above; only the page's formats need the second copy.
    if getattr(args, "format", "text") in ("json", "jsonl"):
        # One line, so it parses both as a whole document and as the last line of a JSON-lines stream.
        # ``extra`` carries a stable id (``code``) beside the sentence when the page must act on the kind of refusal.
        _say(json.dumps({"summary": message, **extra}, ensure_ascii=False))


def _no_go(args, exc: Exception) -> None:
    """A refused go-ahead; agent settings get their own wording because the fix is different."""
    names = agent_variables(os.environ)
    # Agent variables are inherited from whatever started the window, so restarting it is the fix.
    _stopped(args, t("engines.no_go.agent", names=", ".join(names)) if names else t("engines.no_go", error=str(exc)))


def _failure(args, exc: Exception, otherwise: str) -> None:
    """A failed action; a stopped Ollama or a refused model load also sends its cause, so the page offers the fix."""
    from hub.engines.ollama import LoadRefused, OllamaUnavailable  # noqa: PLC0415

    # A timeout means the server answered slowly, not that it is stopped: keep the detail then.
    down = isinstance(exc, OllamaUnavailable) and not exc.timeout
    # Fix (owner bug report): only the summary sentence reached the page, so its card had no button and
    # sent the person to Setup > Engine. The cause code lets the page offer Start Ollama in place.
    # A refused load (too little memory for a llama.cpp model, llama.cpp missing) had the same gap in
    # Try a Model: a sentence and no button.
    if down or isinstance(exc, LoadRefused):
        causes.report_handled(exc)
    _stopped(args, t("engines.ollama_down") if down else otherwise)


def _registry(args) -> tuple[list[dict], dict]:
    """Registry models and meta (``--registry`` overrides the tracked file)."""
    return model_pick.load(Path(args.registry) if args.registry else None)


# ---- status ------------------------------------------------------------------------------


def load_memory(reader, resources, sizes=None, num_ctx: int = 0, offload_ok: tuple[str, ...] = ()) -> list[dict]:
    """Installed models a load would be refused for right now, with the refusal's code and numbers.

    Read only (two GETs and the graphics card query; nothing is loaded or run), so a screen can warn
    before the confirm click. The check at model load stays the gate. A model already fully on the
    card is left out, as the gate skips it too. With *sizes* (``LoadedSizes``) a model found loaded
    is measured at its own context size, and the need at *num_ctx* uses the measured figure. Memory held by
    other resident models counts as free (a load unloads them), and a model in *offload_ok* whose speed
    partly on the CPU was measured as usable is left out, as the gate skips its check too.
    """
    from hub.engines.ollama import (  # noqa: PLC0415
        NotEnoughVram,
        OllamaError,
        OllamaUnavailable,
        fully_resident,
        read_gpu_apps,
        reclaimable_vram,
        vram_refusal,
    )

    try:
        installed, loaded = reader.models(), reader.loaded()
    except (OllamaError, OllamaUnavailable):
        # No answer means nothing is known: no warning is invented, and the gate still decides.
        return []
    digests = {m.get("name") or m.get("model"): m.get("digest") for m in installed}
    if sizes is not None:
        # Read only: what is already loaded says what it holds. Ollama names the context size it used.
        for entry in loaded:
            tag = entry.get("name") or entry.get("model")
            sizes.record(tag, digests.get(tag), entry.get("context_length"), entry)
    readings = resources.free_vram()
    rows = []
    # Read at most once, and only when some model is short: it lists every process.
    apps: list = []
    for model in installed:
        tag, size = model.get("name") or model.get("model"), model.get("size")
        if not tag or not isinstance(size, int) or fully_resident(loaded, tag):
            continue
        measured = sizes.get(tag, model.get("digest"), num_ctx) if sizes is not None else None
        # The owner's gate: a listed model with a usable measured speed partly on the CPU is not warned about.
        if tag in offload_ok and sizes is not None and sizes.offload_usable(tag, model.get("digest")):
            continue
        refused = vram_refusal(tag, size, readings, measured, reclaimable_vram(loaded, tag))
        if isinstance(refused, NotEnoughVram):
            if not apps:
                apps.append(read_gpu_apps(resources))
            refused.name_apps(apps[0])
        if refused is not None:
            rows.append({"tag": tag, "code": refused.code, **refused.facts()})
    return rows


def _folder_entries(root: Path, store: Path) -> list[tuple[str, Path]]:
    """The hub's own folders for the Folders and disk rows: the model folder, the logs and the translation cache."""
    import data_paths  # noqa: PLC0415 - the tool's folder rules (one source)

    # The data root itself is the first hub row: the folder the person can move (Change Folder, Use Default Folder).
    return [("ollama_models", store), ("hub_data", Path(root)), ("hub_logs", Path(root) / "logs"),
            ("hub_cache", data_paths.cache_dir())]


def _log_specs(root: Path) -> list[dict]:
    """The log folders the Folders rows and ``clean-logs`` use: one place, so a moved Ollama log folder changes one line."""
    ollama = _engines_data.data_source() if _platform() == commands.WINDOWS else None
    return log_clean.log_folders(root, ollama)


def gather_status(args, root: Path) -> dict:
    """Everything ``status`` reads, then ``upgrade.build_status``; also logs the check."""
    from hub.engines.loaded_sizes import LoadedSizes  # noqa: PLC0415

    models, meta = _registry(args)
    now = _now()
    resources = _resources()
    card = upgrade.read_card(resources)
    store, store_source = _store_found()
    disk_reading = resources.free_disk(store)
    local = upgrade.read_ollama(_read_client, installed=upgrade.ollama_installed(_which))
    # The disk store is read only when the server could not list its models.
    disk = None
    if local.state != upgrade.RUNNING:
        try:
            disk = model_local.list_installed(store)
        except OSError:
            disk = None
    folder = Path(root) / "models"
    selection = model_settings.load_selection(folder)
    previous = model_settings.load_previous_selection(folder)
    pick = model_pick.default_pick(models, meta, vram_gb=card.total_gb, selection=selection)
    status = upgrade.build_status(
        models=models, meta=meta, local=local, disk=disk, card=card,
        free_disk=disk_reading.free if disk_reading.ok else None, store=str(store), store_source=store_source, default=pick,
        previous=previous, engine_model=engine_settings.load(root).model, selection=selection,
        trials=upgrade.read_trials(root), now=now, warn_days=getattr(args, "warn_days", upgrade.DEFAULT_WARN_DAYS),
        quality=_quality)
    # The page's commands, licenses, measured numbers and engine rows (owner rulings; hub.engines.commands).
    commands.enrich(status, models, quality=_quality, plat=_platform(), which=_which)
    # Free graphics memory against each installed model, only while the server can say what it holds.
    status["memory"] = (load_memory(_read_client(), resources, LoadedSizes(root), engine_settings.load(root).num_ctx,
                                    tuple(engine_settings.load(root).offload_models))
                        if local.state == upgrade.RUNNING else [])
    # The program-folder card (Setup > Engine): whether a move can be offered here and whether one stopped part way.
    # Reads one small file of the tool's own; nothing of Ollama's is read or changed.
    status["program_move"] = {"windows": _platform() == commands.WINDOWS,
                              "unfinished": program_move.load_journal(_program_state_dir(root))}
    # The Ollama logs and downloads card: sizes, a moved folder, old copies and an unfinished move (read only).
    status["ollama_data"] = _engines_data.overview(root, _platform() == commands.WINDOWS)
    # Every folder the hub uses with its size and the free space of its drive (Folders and disk rows; read only).
    status["folders"] = _folders.read(_folder_entries(root, store), resources)
    # What the old per-user data folder still holds (read only), so the Folders rows can offer the one-time move.
    status["data_root"] = _data_root_state(root)
    # The log folders' sizes (log files only) and free space, for the Folders rows' Clean Logs button (read only).
    status["log_folders"] = log_clean.read(_log_specs(root), resources)
    # The Start at sign-in card: what this user's sign-in entries hold now (read only).
    status["signin"] = signin.read_state(_signin_entries(_platform()), _signin_launch(root))
    # The install checks' kept results (Setup > Engine > Model checks); read only, one small file.
    _engines_checks.attach_to_status(status, root)
    # Each language's own model (Setup > Languages shows it beside the pick; a language missing here uses the default).
    status["locale_models"] = locale_models(folder)
    # The languages a trial translates when none are picked, so a screen can show them ticked.
    status["trial_locales"] = list(meta.get("trial_locales") or [])
    # How many sample texts there are: a trial cannot send one language more, so the screen's count needs it.
    status["trial_rows"] = _trial_rows()
    eventlog.write("engines.status", {"ollama": local.state, "default": pick.tag, "state": status["default"]["state"],
                                      "replacement": (status["default"]["replacement"] or {}).get("tag")})
    return status


def _trial_rows() -> int:
    """The number of sample texts a trial picks from; 0 (unknown) when the set cannot be read."""
    try:
        return len(actions.load_sample())
    except (OSError, ValueError):
        # The status check must not fail on it; a trial itself reports the unreadable set.
        return 0


def locale_models(folder: Path) -> dict[str, str]:
    """Language code -> model tag for every language with its own choice; empty when none is set.

    Why: the Languages page could set and undo a language's model but not show it, because the status carried only
    the global default. A damaged settings file reads as "none set" so the status check never fails on it.
    """
    try:
        chosen = model_settings.load_locale_selections(folder)
    except (OSError, ValueError, AttributeError):
        return {}
    return {str(k): str(v["version"]) for k, v in chosen.items() if isinstance(v, dict) and v.get("version")}


def _quality(model_id: str, tag: str) -> dict | None:
    """The quality store's summary for one model and tag (measured, vendor only or not tested)."""
    from hub.models import model_quality  # noqa: PLC0415 - read on use

    try:
        return model_quality.quality_summary(model_id, tag=tag)
    except (OSError, ValueError):
        # A damaged quality store must not stop the status page.
        return None


def _status(args, root: Path) -> int:
    """``status``: the Engines page's on-open check (read only, offline)."""
    status = gather_status(args, root)
    if args.format == "json":
        _common.print_json(status)
        return _common.OK
    _say(t("engines.title", time=status["checked_at_text"]))
    for line in status["lines"]:
        _say(line)
    # What happens at sign-in, and how the last sign-in start went.
    for line in _signin_lines(status["signin"]):
        _say(line)
    return _common.OK


# ---- online ------------------------------------------------------------------------------


def _online(args, root: Path) -> int:
    """``online``: newer builds and watched tags (the one command that uses the internet)."""
    models, meta = _registry(args)
    now = _now()
    cached = None if args.refresh else online.load_cache(root, max_age_hours=args.max_age_hours, now=now)
    result = cached
    if result is None:
        local = upgrade.read_ollama(_read_client, installed=upgrade.ollama_installed(_which))
        # Only a running server reports digests; without one only the watch list is asked.
        installed = {str(m.get("name")): m.get("digest") for m in local.models if m.get("name")}
        result = online.check(installed, meta.get("watch") or [],
                              proven=bool((meta.get("digest_check") or {}).get("proven")), fetch=_fetch, now=now,
                              release=True, ollama_version=local.version)
        result["ollama"] = local.state
        online.save_cache(root, result)
    if args.format == "json":
        _common.print_json(result)
        return _common.OK
    if result["offline"]:
        _say(t("engines.online.offline"))
        return _common.OK
    newest = result.get("ollama_release") or {}
    if newest.get("update_available"):
        _say(t("engines.online.ollama_update", installed=newest["installed"], latest=newest["latest"]))
    for build in result["builds"]:
        if build["newer_build"]:
            _say(t("engines.online.newer_build", tag=build["tag"]))
    for item in result["watch"]:
        key = {True: "engines.online.released", False: "engines.online.not_out"}.get(item["released"],
                                                                                   "engines.online.unknown")
        _say(t(key, tag=item["tag"]))
    if not result["digest_check_proven"]:
        _say(t("engines.online.unproven"))
    return _common.OK


# ---- pull --------------------------------------------------------------------------------


def _emit(args) -> Callable[[dict], None]:
    """Progress events as JSON lines (``--format jsonl``, for the page) or one text line each."""
    import json  # noqa: PLC0415

    def emit(event: dict) -> None:
        """Print one event and flush, so the page's progress line moves at once."""
        # The run bar's line (contract C-A): done of total in MB, with the GB text as the live item.
        if event["event"] == "progress" and event.get("total_bytes"):
            _common.progress(t("engines.progress.pull", tag=event["tag"]), done=int(event.get("done_bytes") or 0) // MB,
                             total=int(event["total_bytes"]) // MB, item=event.get("text") or None, step="pull")
        if args.format == "jsonl":
            sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")  # l10n-ignore: machine output
        elif event["event"] == "start":
            _say(t("engines.pull.start", tag=event["tag"], time=event["started_text"]))
        elif event["event"] == "progress" and event["text"]:
            _say(t("engines.pull.progress", text=event["text"]))
        elif event["event"] == "done":
            _say(t("engines.pull.done", tag=event["tag"]))
        sys.stdout.flush()
    return emit


def _pull(args, root: Path) -> int:
    """``pull``: download one model with progress (owner go-ahead)."""
    from hub.engines.base import Stalled  # noqa: PLC0415
    from hub.engines.ollama import OllamaError, OllamaUnavailable  # noqa: PLC0415

    models, _meta = _registry(args)
    _model, version = model_registry.find_version(models, args.tag)
    need = upgrade.size_bytes((version or {}).get("size"))
    reading = _resources().free_disk(_store())
    try:
        client = _action_client()
    except NoGoAhead as exc:
        _no_go(args, exc)
        return _common.USAGE
    try:
        actions.pull(client, args.tag, need_bytes=need, free_bytes=reading.free if reading.ok else None,
                     emit=_emit(args), now=_now)
    except actions.DiskTooSmall as exc:
        eventlog.write("engines.pull.refused", {"tag": args.tag, "reason": str(exc)})
        _stopped(args, t("engines.pull.disk", tag=args.tag, detail=str(exc)))
        return _common.USAGE
    except (OllamaError, OllamaUnavailable, Stalled) as exc:
        eventlog.write("engines.pull.failed", {"tag": args.tag, "error": str(exc)})
        # Fix: an older Ollama's refusal of a newer model reached the page as "download failed: <Ollama's words>"
        # with no fix. Either wording Ollama uses for it now gets the update-Ollama sentence instead.
        if actions.is_version_refusal(str(exc)):
            # _stopped's error line also sends the ollama_too_old cause (causes.classify names it), which lets the
            # page put the newer-Ollama lookup and Update Ollama in the error's own card.
            _stopped(args, t("engines.pull.ollama_refused", tag=args.tag, error=str(exc)), code="ollama_too_old")
            # A person at the console gets the lookup here; the page runs its own, with progress in the card.
            if args.format == "text":
                _ollama_update_hint()
            return _common.FAILED
        _failure(args, exc, t("engines.pull.failed", tag=args.tag, error=str(exc)))
        return _common.FAILED
    # The download is done: the install checks run in this same run (the download click is their go-ahead).
    _install_checks(args, root, args.tag, client)
    return _common.OK


def _install_checks(args, root: Path, tag: str, client=None) -> dict | None:
    """Run the install checks for *tag* and keep the result; returns the record, or None when they could not start.

    Never raises and never changes the caller's exit code: a download that succeeded stays a success even when
    a check cannot run (the checks' own rows say what happened and what to do).
    """
    try:
        models, _meta = _registry(args)
        name = _engines_checks.display_name(tag, models)
        return _engines_checks.execute(tag, root, fmt=args.format, name=name, client=client or _action_client(),
                                       resources=_resources(), settings=engine_settings.load(root), now=_now)
    except Exception as exc:  # noqa: BLE001 - see the docstring: the install already succeeded
        eventlog.write("engines.checks.failed", {"tag": tag, "error": str(exc)})
        return None


def _check_model(args, root: Path) -> int:
    """``check-model``: run the install checks on one model now (the Check This Model button)."""
    try:
        client = _action_client()
    except NoGoAhead as exc:
        _no_go(args, exc)
        return _common.USAGE
    record = _install_checks(args, root, args.tag, client)
    return _common.OK if record is not None else _common.FAILED


def _ollama_update_hint() -> None:
    """After Ollama refused a download as too old: look up the newest Ollama and print what to type next.

    Read only: one GET of Ollama's latest-release page and the local server's version. Nothing is
    installed or downloaded here; the line names the update command (or the download page) instead.
    """
    _say(t("engines.pull.looking_for_update"))
    local = upgrade.read_ollama(_read_client, installed=upgrade.ollama_installed(_which))
    newest = online.latest_ollama(local.version, _fetch, online.TIMEOUT_S)
    cmds = commands.ollama_commands(_platform(), _which)
    update_line = (cmds.get(commands.STEP_UPDATE) or {}).get("line")
    installed = newest.get("installed") or "?"
    if newest.get("update_available") is True:
        # A newer release is out: the command when this PC has one, else the download page.
        if update_line:
            _say(t("engines.pull.update_ready", latest=newest["latest"], installed=installed, command=update_line))
        else:
            _say(t("engines.pull.update_manual", latest=newest["latest"], installed=installed, url=cmds["download_url"]))
    elif newest.get("update_available") is False:
        # Already the newest release: only a test release can be newer, which no command here installs.
        _say(t("engines.pull.update_none", latest=newest["latest"], installed=installed, url=cmds["download_url"]))
    else:
        # No answer, or a version that cannot be compared: the download page is the way that always works.
        _say(t("engines.pull.update_unknown", error=newest.get("error") or t("engines.pull.update_unknown_reason"),
               url=cmds["download_url"]))


# ---- trial -------------------------------------------------------------------------------


def _trial(args, root: Path) -> int:
    """``trial``: old against new on the sample (owner go-ahead; writes no project file)."""
    old, new = args.old, args.new
    try:
        # Checked first, so a refused trial contacts nothing and loads nothing. Fix: it came after the status
        # read below, so without --old and --new the server was asked for its models before the refusal.
        GoAhead.owner_run()
    except NoGoAhead as exc:
        _no_go(args, exc)
        return _common.USAGE
    # Without both tags, the status's default and replacement are the pair.
    if not (old and new):
        status = gather_status(args, root)
        old = old or status["default"]["tag"]
        new = new or (status["default"]["replacement"] or {}).get("tag")
    if not new or new.lower() == old.lower():
        _common.err(t("engines.trial.no_new"))
        return _common.USAGE
    settings = engine_settings.load(root)
    _models, meta = _registry(args)
    # The page's language picker passes --locale; without it the registry's trial languages apply.
    pairs = actions.pick_sample(actions.load_sample(), args.size, args.locale or list(meta.get("trial_locales") or []))
    from hub.engines.ollama import LoadRefused, ModelNotPulled, OllamaError, OllamaUnavailable  # noqa: PLC0415

    try:
        record = actions.run_trial(old, new, backend_for=_backend_for(settings, root), settings=settings, pairs=pairs,
                                   now=_now())
    except ModelNotPulled as exc:
        # The trial compares the current default (old) with the model being tried (new). Name which of
        # the two is missing and give its pull command; "not pulled" alone blamed the wrong model.
        role = "old" if exc.model.lower() == old.lower() else "new"
        eventlog.write("engines.trial.failed", {"old": old, "new": new, "error": str(exc), "missing": exc.model, "role": role})
        # A llama.cpp model's files come from the tool's own download, not from Ollama.
        from hub.engines.llamacpp import catalog  # noqa: PLC0415
        command = "translate.py llamacpp download" if catalog.is_llamacpp(exc.model) else f"ollama pull {exc.model}"
        _stopped(args, t(f"engines.trial.missing_{role}", model=exc.model, other=new if role == "old" else old,
                         command=command))
        return _common.FAILED
    except (LoadRefused, NoGoAhead, OllamaError, OllamaUnavailable) as exc:
        eventlog.write("engines.trial.failed", {"old": old, "new": new, "error": str(exc)})
        _failure(args, exc, t("engines.trial.failed", error=str(exc)))
        return _common.FAILED
    upgrade.append_trial(root, {k: v for k, v in record.items() if k != "side_by_side"})
    if args.format == "json":
        _common.print_json(record)
        return _common.OK
    _say(t("engines.trial.result", new=new, new_passed=record["new"]["passed"], old=old,
           old_passed=record["old"]["passed"], total=record["strings"]))
    return _common.OK


# ---- make default, go back, remove -------------------------------------------------------


def _make_default(args, root: Path) -> int:
    """``make-default``: store TAG as the model table choice and remember the one it replaces."""
    from hub.engines.llamacpp import catalog  # noqa: PLC0415

    # Fix: the registry does not list llama.cpp ids, so such a tag was stored as "local:<tag>" and handed to the
    # Ollama-only picker. Refused by its suffix, in any letter case, before anything is read or written.
    if catalog.is_llamacpp(args.tag.strip().lower()):
        _common.err(t("engines.default.llamacpp", tag=args.tag))
        return _common.USAGE
    models, meta = _registry(args)
    model, version = model_registry.find_version(models, args.tag)
    model_id = model["id"] if model else model_registry.LOCAL_PREFIX + args.tag
    # The registry knows only Ollama models for this choice; NLLB cannot be the Ollama default.
    if model is not None and model.get("engine") != model_pick.OLLAMA:
        _common.err(t("engines.default.not_ollama", tag=args.tag))
        return _common.USAGE
    folder = Path(root) / "models"
    tier = _tier(models, folder, model_id)
    # Same rule as "models choose": a license that forbids the use is refused, with no override.
    if tier == "excluded":
        _common.err(t("engines.default.excluded", tag=args.tag))
        return _common.USAGE
    selection = model_settings.load_selection(folder)
    # What the tool used before, when nobody had chosen: so Go back can return to it.
    auto = None if selection else model_pick.default_pick(
        models, meta, vram_gb=upgrade.read_card(_resources()).total_gb, use_pin=False).tag
    new, previous = model_settings.make_default(folder, model_id, args.tag, (version or {}).get("quant"),
                                                date.today().isoformat(), tier, auto_tag=auto)
    eventlog.write("engines.make_default", {"tag": args.tag, "previous": (previous or {}).get("version")})
    if args.format == "json":
        _common.print_json({"schema": "engines-default.v1", "selection": new, "previous": previous})
        return _common.OK
    _say(t("engines.default.made", tag=args.tag, previous=(previous or {}).get("version") or "-"))
    return _common.OK


def _tier(models: list[dict], folder: Path, model_id: str) -> str:
    """The license tier for commercial use (``hub.models.model_rank``), with learned evidence merged.

    Stored with the choice as ``tier_at_choice``, as ``models choose`` does.
    A model the registry does not list has an unknown license: ``unclear``.
    """
    from hub.models import model_rank  # noqa: PLC0415

    view = model_registry.build_view(models, model_settings.load_learned(folder), model_settings.load_installed(folder))
    model = model_registry.find_model(view, model_id)
    # Not in the registry and never learned: nothing says what its license allows.
    if model is None:
        return "unclear"
    return model_rank.assess(model)[0]


def _go_back(args, root: Path) -> int:
    """``go-back``: restore the choice the last make-default replaced."""
    try:
        swapped = model_settings.go_back(Path(root) / "models", expect=getattr(args, "expect", None))
    except model_settings.DefaultChanged as exc:
        # Undo of a Make Default whose result was replaced since: say what, why and what to do; nothing was written.
        _common.err(t("engines.go_back.changed", tag=exc.expected))
        return _common.USAGE
    if swapped is None:
        _common.err(t("engines.go_back.none"))
        return _common.USAGE
    restored, now_previous = swapped
    eventlog.write("engines.go_back", {"restored": restored.get("version"), "auto": bool(restored.get("auto"))})
    if args.format == "json":
        _common.print_json({"schema": "engines-default.v1", "selection": None if restored.get("auto") else restored,
                            "previous": now_previous, "restored_auto": bool(restored.get("auto"))})
        return _common.OK
    _say(t("engines.go_back.done", tag=restored.get("version") or "-"))
    return _common.OK


def _remove(args, root: Path) -> int:
    """``remove``: delete one model from this PC (never the default; owner go-ahead)."""
    from hub.engines.ollama import OllamaError, OllamaUnavailable  # noqa: PLC0415

    models, meta = _registry(args)
    folder = Path(root) / "models"
    selection = model_settings.load_selection(folder)
    default = model_pick.default_pick(models, meta, vram_gb=upgrade.read_card(_resources()).total_gb,
                                      selection=selection)
    hub_model = engine_settings.load(root).model
    try:
        client = _action_client()
    except NoGoAhead as exc:
        _no_go(args, exc)
        return _common.USAGE
    try:
        actions.remove(client, args.tag, refuse=(default.tag, hub_model))
    except PermissionError:
        _common.err(t("engines.remove.is_default", tag=args.tag))
        return _common.USAGE
    except (OllamaError, OllamaUnavailable) as exc:
        _failure(args, exc, t("engines.remove.failed", tag=args.tag, error=str(exc)))
        return _common.FAILED
    if args.format == "json":
        _common.print_json({"schema": "engines-remove.v1", "removed": args.tag})
        return _common.OK
    _say(t("engines.remove.done", tag=args.tag))
    return _common.OK


# ---- old strings (B9) --------------------------------------------------------------------


def old_globs(models: list[dict], default_tag: str) -> list[str]:
    """``family:*`` for every family older than the default's (the strings worth redoing)."""
    model, _version = model_registry.find_version(models, default_tag)
    family = (model or {}).get("family")
    # A default outside the registry has no known older lines.
    if not family:
        return []
    return sorted(f"{fam}:*" for fam in upgrade.family_generations(models).get(family, set()))


def count_old(project, root: Path, globs: list[str]) -> dict:
    """Shipped strings of one project made by an old model: hub records by model, old-cache Qwen apart."""
    from hub.audit import levels as audit_levels  # noqa: PLC0415
    from hub.redo import find as redo_find  # noqa: PLC0415
    from hub.redo import oldcache  # noqa: PLC0415

    caches = oldcache.load_all(oldcache.discover(project.root))
    # *root* is the hub folder, where a read-only project's accepted findings are kept.
    found = redo_find.classify(audit_levels.collect(project.root, project.config, hub=root), project.root, caches)
    by_model: dict[str, int] = {}
    hub_old = 0
    cache_qwen = 0
    for f in found:
        # Hub records name the exact model; count those an old glob matches.
        if f.engine == "hub" and any(fnmatch.fnmatchcase(f.model, g) for g in globs):
            hub_old += 1
            by_model[f.model] = by_model.get(f.model, 0) + 1
        # Old caches cannot tell qwen2.5 from qwen3: counted apart as "version unknown".
        elif f.engine == "qwen" and f.source == redo_find.SOURCE_OLD_CACHE:
            cache_qwen += 1
    return {"project": project.name, "hub_old_model": hub_old, "old_cache_qwen_version_unknown": cache_qwen,
            "total": hub_old + cache_qwen, "by_model": dict(sorted(by_model.items())),
            "redo_preview": [["redo", "preview", project.name, "--engine", "hub", *sum((["--old-model", g]
                                                                                      for g in globs), [])],
                             ["redo", "preview", project.name, "--engine", "qwen", "--source", "old_cache"]],
            "error": None}


def _old_strings(args, root: Path) -> int:
    """``old-strings``: how many shipped strings an older model family made, per project (read only)."""
    from hub.settings import registry  # noqa: PLC0415
    from hub.write.commit import ProjectRef  # noqa: PLC0415

    models, meta = _registry(args)
    folder = Path(root) / "models"
    default = model_pick.default_pick(models, meta, vram_gb=upgrade.read_card(_resources()).total_gb,
                                      selection=model_settings.load_selection(folder), use_pin=False)
    globs = list(args.old_model) or old_globs(models, default.tag)
    names = list(args.project) or [p.name for p in registry.load(root)]
    projects = []
    for name in names:
        try:
            target = _common.resolve_project(name, root)
            projects.append(count_old(ProjectRef.load(target.root, target.name, None, fallback=target.hub_config), root, globs))
        except Exception as exc:  # noqa: BLE001 - one broken project must not hide the others' counts
            projects.append({"project": name, "hub_old_model": 0, "old_cache_qwen_version_unknown": 0, "total": 0,
                             "by_model": {}, "redo_preview": [], "error": str(exc)})
    total = sum(p["total"] for p in projects)
    if args.format == "json":
        _common.print_json({"schema": "engines-old-strings.v1", "default": default.tag, "globs": globs,
                            "total": total, "projects": projects})
        return _common.OK
    _say(t("engines.old.total", count=total, globs=", ".join(globs) or "-"))
    for p in projects:
        if p["error"]:
            _say(t("engines.old.error", project=p["project"], error=p["error"]))
        else:
            _say(t("engines.old.row", project=p["project"], hub=p["hub_old_model"],
                   unknown=p["old_cache_qwen_version_unknown"]))
    return _common.OK


# ---- blobs: unused Ollama files (owner request; logic in hub.engines.blobs) ----------------------


def _size_text(n: int | None) -> str:
    """Bytes as the page words them: GB with one decimal (MB under 1 GB)."""
    n = int(n or 0)
    return f"{n / 1e9:.1f} GB" if n >= 1_000_000_000 else f"{n / 1e6:.0f} MB"


def _active_store() -> tuple[Path, str]:
    """The model folder Ollama really uses and where that came from (server log, app setting, variable, default)."""
    from hub.pc_profile import active_store  # noqa: PLC0415 - reads Ollama's own files only

    return active_store.resolve()


def _origin_logs() -> list[Path]:
    """The Ollama server logs read for "last used" in the unused-files preview (the log ``active_store`` reads, plus rotated ones)."""
    from hub.pc_profile import active_store  # noqa: PLC0415 - reads Ollama's own files only

    return blob_origin.server_logs(active_store._app_files(dict(os.environ), Path(os.path.expanduser("~")))[1])  # noqa: SLF001


def _known_stores(root: Path) -> list:
    """Folders worth listing beside the active one: the variable, the per-user default and the hub's chosen folder."""
    chosen = engine_settings.load(root).ollama_models
    return [os.environ.get("OLLAMA_MODELS"), Path.home() / ".ollama" / "models", chosen]


def _protected_stores(root: Path) -> list:
    """Folders Ollama may read at its next start (any source) plus the hub's chosen one: never deleted or moved whole."""
    from hub.pc_profile import active_store  # noqa: PLC0415

    return [*active_store.all_named(), engine_settings.load(root).ollama_models]


def _use_steps(folder: str) -> dict:
    """What the person does to make Ollama read *folder*; the hub itself changes nothing of Ollama's."""
    line = commands.ollama_models_command(folder, _platform() == commands.WINDOWS)
    return {"command": line, "steps": [t("engines.blobs.use.step_set", folder=folder), t("engines.blobs.use.step_move"),
                                       t("engines.blobs.use.step_restart")]}


def _unused_models(args, root: Path) -> list[dict]:
    """Installed models that are not the default, not the hub model and not in the registry (``remove`` offers them)."""
    models, meta = _registry(args)
    folder = Path(root) / "models"
    default = model_pick.default_pick(models, meta, vram_gb=upgrade.read_card(_resources()).total_gb,
                                      selection=model_settings.load_selection(folder))
    keep = {default.tag.lower(), str(engine_settings.load(root).model or "").lower()}
    try:
        installed = model_local.list_installed(_store())
    except OSError:
        return []
    # A tag the registry lists is a candidate even when it is not the default today.
    return blobs.unused_models(installed, lambda tag: model_registry.find_version(models, tag)[0] is not None, keep)


def _selected_tags(args, root: Path) -> set[str]:
    """Lowercase tags of the models in use: the default the tool picks (choice, pin or automatic) and the hub model.

    Why: a folder's model list is neutral information except for these. Only a model in use that exists nowhere but
    in the folder being changed deserves attention (owner: "if those models are not the current selection then why
    would i care?"). A failure to read the choice answers "none" rather than warning about everything.
    """
    try:
        models, meta = _registry(args)
        folder = Path(root) / "models"
        default = model_pick.default_pick(models, meta, vram_gb=upgrade.read_card(_resources()).total_gb,
                                          selection=model_settings.load_selection(folder))
        return {t.lower() for t in (default.tag, str(engine_settings.load(root).model or "")) if t}
    except Exception:  # noqa: BLE001 - a damaged registry or card reader must not stop the scan
        return set()


def _mark_selected(rows: list[dict], selected: set[str]) -> None:
    """Flag, per model of each folder Ollama does not use, whether it is in use AND found in no other listed folder.

    ``only_here`` is the one fact that turns the neutral model list into a warning on the page; every other model
    (not in use, or also in the folder Ollama uses) stays plain information.
    """
    from hub.pc_profile import model_store  # noqa: PLC0415

    for row in rows:
        others = [r for r in rows if not model_store.same_folder(r["path"], row["path"])]
        elsewhere = {m["tag"].lower() for r in others for m in r.get("models") or [] if not m.get("error")}
        for m in row.get("models") or []:
            m["only_here"] = (not row["active"]) and m["tag"].lower() in selected and m["tag"].lower() not in elsewhere


def _blobs_refused(args, exc: "blobs.Refused", not_closed: list[dict] | None = None) -> int:
    """Say why a blobs action changed nothing (page: JSON ``summary``) and exit with the refusal code."""
    eventlog.write("engines.blobs.refused", {"code": exc.code, "detail": exc.detail})
    said = t(f"engines.blobs.refused.{exc.code}", detail=exc.detail)
    extra = {"code": exc.code}
    if exc.code == "trash_unavailable":
        # The real reason travels as an id too, so the page asks about a permanent delete with the true cause.
        extra["trash_reason"] = exc.detail
        said += " " + t(f"engines.blobs.why.bin_{exc.detail}")
    if not_closed:
        # A program ignored the close request and the run was then refused: the page still needs to offer Force Close.
        extra["not_closed"] = extra["holders"] = not_closed
        said += " " + t("engines.blobs.not_closed", names=_holder_names(not_closed))
    _stopped(args, said, **extra)
    return _common.USAGE


def _blobs_use(args, root: Path, active: Path) -> int:
    """``--use PATH``: record the folder as the hub's chosen Ollama model folder and say how to apply it."""
    from hub.pc_profile import model_store  # noqa: PLC0415
    from hub.settings import store as settings_store  # noqa: PLC0415

    folder = Path(args.use)
    # Only an existing folder can be chosen, and never a source project's folder that holds no store.
    if not folder.is_dir():
        return _blobs_refused(args, blobs.Refused("not_a_store", str(folder)))
    if model_store.inside_git_repo(folder) and not model_store.holds_store(folder):
        return _blobs_refused(args, blobs.Refused("in_project", str(folder)))
    result = settings_store.apply_change({"scope": "shared", "path": "shared.engine.ollama_models", "value": str(folder),
                                         "reason": "chosen on This PC > Engine"}, root)
    if result.status not in (settings_store.APPLIED, settings_store.UNCHANGED):
        _stopped(args, t("engines.error.damaged", detail="; ".join(result.problems)))
        return _common.FAILED
    eventlog.write("engines.blobs.use", {"folder": str(folder)})
    # The folder recorded before this one (None: none was chosen), so the page's Undo can put it back (plan 9.8).
    # An unchanged value has nothing to undo: `changed` false.
    previous = result.old if isinstance(result.old, str) and result.old.strip() else None
    doc = {"schema": blobs.SCHEMA, "action": "use", "folder": str(folder), "active": model_store.same_folder(folder, active),
           "previous": previous, "changed": result.status == settings_store.APPLIED, **_use_steps(str(folder))}
    doc["summary"] = t("engines.blobs.use.saved", folder=str(folder))
    if args.format == "json":
        _common.print_json(doc)
    else:
        _say(doc["summary"])
        for line in doc["steps"]:
            _say("  " + line)
        _say("  " + doc["command"])
    return _common.OK


def _blobs_undo_use(args, root: Path) -> int:
    """``--undo-use USED PREVIOUS``: put back the model folder recorded before Use (``""``: none was chosen).

    Why: Use runs on one click (plan 9.8, undo not confirm), so its Undo restores the earlier value exactly as it was,
    without checking that folder again (it was valid when it was chosen, and Undo is not a new choice). A later change
    of the setting owns it: when the recorded folder is no longer USED, nothing is written (code ``changed``).
    Ollama itself is never touched, as Use never touches it.
    """
    from hub.engines import settings as engine_settings  # noqa: PLC0415
    from hub.pc_profile import model_store  # noqa: PLC0415
    from hub.settings import store as settings_store  # noqa: PLC0415

    used, previous = args.undo_use
    current = engine_settings.load(root).ollama_models
    # Another folder was chosen since this Use (here or on Setup > Settings): that newer choice stays.
    if not (isinstance(current, str) and model_store.same_folder(current, used)):
        said = t("engines.blobs.undo_use.changed", folder=used)
        _stopped(args, said, code="changed")
        return _common.USAGE
    value = previous if previous.strip() else None
    result = settings_store.apply_change({"scope": "shared", "path": "shared.engine.ollama_models", "value": value,
                                         "reason": "Use undone on This PC > Engine"}, root)
    if result.status not in (settings_store.APPLIED, settings_store.UNCHANGED):
        _stopped(args, t("engines.error.damaged", detail="; ".join(result.problems)))
        return _common.FAILED
    eventlog.write("engines.blobs.undo_use", {"folder": used, "previous": value})
    said = (t("engines.blobs.undo_use.done", folder=value) if value is not None
            else t("engines.blobs.undo_use.cleared"))
    if args.format == "json":
        _common.print_json({"schema": blobs.SCHEMA, "action": "undo_use", "folder": value, "summary": said})
    else:
        _say(said)
    return _common.OK


def _ollama_state() -> str:
    """Whether Ollama runs on this PC: ``running``, ``stopped`` (connection clearly refused) or ``unknown``.

    One read-only version request, retried once after a short wait. A timeout or an odd reply is ``unknown``, never
    ``stopped``: a busy Ollama that is slow to answer is still using its folder, so Undo must not move files then.
    """
    return blobs.probe_ollama(lambda: _read_client().version())


def _blobs_undo(args, root: Path, store: Path) -> int:
    """``--undo-move SOURCE DEST``: send the remembered last move back, or refuse with a sentence that names the fix."""
    from hub.pc_profile import model_store  # noqa: PLC0415

    source, dest = args.undo_move
    label = t("engines.progress.blobs_undo")

    def progress(done: int, total: int, name: str) -> None:
        """The run bar's line: done of total in MB, the file being sent back as the item."""
        _common.progress(label, done=done // MB, total=total // MB, item=name[:19] or None, step="blobs_undo")

    try:
        journal = blobs.load_last_move(root)
        # Only the one remembered move, and only when the caller names exactly its two folders.
        if journal is None or not (model_store.same_folder(journal["source"], source) and model_store.same_folder(journal["dest"], dest)):
            raise blobs.Refused("undo_none")
        result = blobs.undo_move(journal, dry_run=args.dry_run, ollama_state=_ollama_state(),
                                 in_use=[store, *_protected_stores(root)], progress=progress)
    except blobs.Refused as exc:
        # A record that can never apply (unknown version, nested folders) is removed now, so the page's button and the
        # file do not keep offering an Undo that can only refuse again. Refusals a retry can clear keep the record.
        if exc.code in blobs.UNDO_NEVER_APPLIES and not args.dry_run:
            try:
                # Only the record that was just refused: a Move that finished in the meantime saved a new one.
                if blobs.load_last_move(root) == journal:
                    blobs.clear_last_move(root)
            except OSError:
                # Best effort: the refusal sentence is still shown, and the next Move replaces the file anyway.
                pass
        return _blobs_refused(args, exc)
    except OSError as exc:
        eventlog.write("engines.blobs.failed", {"error": str(exc)})
        _stopped(args, t("engines.error.damaged", detail=str(exc)))
        return _common.FAILED
    if not args.dry_run:
        # Everything is back: forget the move. Some files left: the record keeps just those, so Undo can be tried again.
        try:
            if result["remaining"]:
                # Files already back are "known" at the original place, so a retry for the rest does not refuse them.
                blobs.save_last_move(root, {**journal, "files": result["remaining"],
                                            "known": [*journal.get("known", []), *result["restored"]]})
            else:
                blobs.clear_last_move(root)
        except OSError:
            # The files are already back. A record that could not be updated would still list them and make the next
            # Undo refuse for files it already restored, so the record is dropped instead (best effort).
            try:
                blobs.clear_last_move(root)
            except OSError:
                pass
    eventlog.write("engines.blobs.undo_move", {"dry_run": args.dry_run, "count": result["count"], "failed": len(result["failed"])})
    if args.dry_run:
        summary = t("engines.blobs.dry", count=result["count"], size=_size_text(result["bytes"]))
    else:
        summary = t("engines.blobs.undone", count=result["count"], source=result["source"])
    if result["failed"]:
        summary += " " + t("engines.blobs.failed_some", count=len(result["failed"]))
    result["summary"] = summary
    # The remaining and restored lists are for the record above; the page does not need them.
    result.pop("remaining", None)
    result.pop("restored", None)
    if args.format == "json":
        _common.print_json(result)
    else:
        _say(summary)
    return _common.FAILED if result["failed"] else _common.OK


def _holder_names(holders: list[dict]) -> str:
    """The programs holding files, by name, once each (for the failure sentence)."""
    names: list[str] = []
    for h in holders:
        name = str(h.get("name") or h.get("image") or h.get("pid"))
        if name not in names:
            names.append(name)
    return ", ".join(names)


def _models_summary(result: dict) -> str:
    """The verdict of a model delete or move: what went, then (when anything failed) what remains and why.

    Never silently partial (owner rule): a partial result names the count left, its size, the reason and, for files
    another program holds, that program. Each sentence is its own string; nothing is built from fragments.
    """
    moved = result["action"] == "move"
    count = len(result.get("models") or [])
    if result.get("dry_run"):
        said = t("engines.blobs.dry", count=result["count"], size=_size_text(result["freed_bytes"]))
    elif result.get("target") == "leftovers":
        # A retry of leftover files names files, not models (the models were already gone).
        said = t("engines.blobs.leftovers_removed", count=result["count"], size=_size_text(result["freed_bytes"]))
    elif moved:
        said = t("engines.blobs.models_moved", count=count, destination=result["destination"],
                 copied=_size_text(result.get("copied_bytes")), present=result.get("already_there", 0))
    elif result.get("trashed"):
        said = t("engines.blobs.models_trashed", count=count, size=_size_text(result["freed_bytes"]))
    else:
        said = t("engines.blobs.models_deleted", count=count, size=_size_text(result["freed_bytes"]))
    failed = result.get("failed") or []
    left = result.get("left_in_source") or []
    if failed:
        remaining = result.get("remaining_models") or []
        said += " " + t("engines.blobs.models_remain", files=len(failed), size=_size_text(result.get("remaining_bytes")),
                        models=", ".join(remaining) or "-")
        reason = result.get("reason") or "other"
        names = _holder_names(result.get("holders") or [])
        # The reason sentence: the holder by name when Windows could say who holds the files.
        key = f"engines.blobs.why.{reason}_by" if names and reason in ("locked", "denied") else f"engines.blobs.why.{reason}"
        said += " " + t(key, names=names, error=str(failed[0].get("error") or ""))
    elif result.get("unverified"):
        said += " " + t("engines.blobs.copy_changed", files=result["unverified"], path=result["path"])
    elif left:
        # The models arrived and are checked; only some source files stayed behind (reported, never hidden).
        said += " " + t("engines.blobs.models_left_in_source", files=len(left), path=result["path"],
                        names=_holder_names(result.get("holders") or []) or "-")
    if result.get("trash_reason"):
        # Why the Recycle Bin would refuse the same run again.
        said += " " + t(f"engines.blobs.why.bin_{result['trash_reason']}")
    if result.get("leftover_count"):
        said += " " + t("engines.blobs.leftovers_removed", count=result["leftover_count"],
                        size=_size_text(result.get("leftover_bytes")))
    if result.get("kept_unlisted"):
        said += " " + t("engines.blobs.kept_unlisted", files=result["kept_unlisted"])
    if result.get("leftover_refused"):
        said += " " + result["leftover_refused"]
    if result.get("not_closed"):
        said += " " + t("engines.blobs.not_closed", names=_holder_names(result["not_closed"]))
    return said


def _merge_leftovers(result: dict, left: dict) -> None:
    """Fold the leftover-files step of a combined retry into the model run's result (failures and record included)."""
    result["leftover_count"] = left["count"]
    result["leftover_bytes"] = left["freed_bytes"]
    result["failed"] = list(result.get("failed") or []) + left["failed"]
    result["leftover_files"] = {**(result.get("leftover_files") or {}), **left["leftover_files"]}
    if left["failed"]:
        result["remaining_bytes"] = int(result.get("remaining_bytes") or 0) + left["remaining_bytes"]
        result["reason"] = result.get("reason") or left["reason"]
        result["holders"] = list(result.get("holders") or []) + left["holders"]
        if left.get("trash_reason"):
            result["trash_reason"] = left["trash_reason"]


def _blobs_clean(args, root: Path) -> int:
    """``--clean-copies``: remove the half-written temp files of a canceled move (originals were never removed)."""
    result = blobs.clean_copies(root, dry_run=args.dry_run)
    eventlog.write("engines.blobs.clean_copies", {"dry_run": args.dry_run, "count": result["count"],
                                                  "failed": len(result["failed"])})
    said = t("engines.blobs.copies_removed", count=result["count"], size=_size_text(result["freed_bytes"]))
    if result["failed"]:
        said += " " + t("engines.blobs.copies_remain", files=len(result["failed"]),
                        error=result["failed"][0]["error"])
    result["summary"] = said
    if args.format == "json":
        _common.print_json(result)
    else:
        _say(said)
    return _common.FAILED if result["failed"] else _common.OK


def _blobs_models(args, root: Path, store: Path) -> int:
    """``--store PATH --model TAG ... (--delete | --move FOLDER)``: delete or move some models of a folder.

    ``--close-pid`` first closes the named programs that hold the folder's files (only those that hold them now),
    then the same delete or move runs again. Refusals and partial failures say why, in the page's own sentence.
    """
    from hub.engines import store_models  # noqa: PLC0415

    moving = args.move is not None
    # The model choice only makes sense for a listed folder, with one of the two changing modes; a leftovers retry
    # without models is a delete.
    if not args.store or not (args.delete or moving) or (args.leftovers and moving and not args.model):
        return _blobs_refused(args, blobs.Refused("model_needs_store", ""))
    if args.permanent and not args.delete:
        return _blobs_refused(args, blobs.Refused("permanent_needs_delete", ""))
    to_trash = bool(args.delete) and not args.permanent
    label = t("engines.progress.blobs_move_models" if moving else "engines.progress.blobs_delete_models")
    step = "blobs_move" if moving else "blobs_delete"

    def progress(done: int, total: int, name: str) -> None:
        """The run bar's line: done of total in MB, the file being worked on as the item."""
        _common.progress(label, done=done // MB, total=total // MB, item=name[:19] or None, step=step)

    def on_check(done: int, total: int, name: str, stage: str) -> None:
        """The same line while copies are hashed: before copying (``present``) and before originals go (``verify``)."""
        said = t("engines.progress.blobs_check_present" if stage == "present" else "engines.progress.blobs_check_verify")
        _common.progress(said, done=done // MB, total=total // MB, item=name[:19] or None, step=f"blobs_{stage}")

    folder = Path(args.store)
    closed_left: list[dict] = []
    try:
        held = store_models.load_leftovers(root, folder)
        # A Move removes only what an earlier Move left (each against its copy). Files a failed Delete left would be
        # deleted for good without a question that says so, so they wait for a confirmed Delete or Remove Leftover Files.
        record = {n: d for n, d in held.items() if d or not moving} if args.leftovers else {}
        only_left = args.leftovers and not args.model
        # A folder left with nothing but a failed run's files is no longer listed; its record shows it was.
        if not (only_left and record):
            blobs.require_listed(folder, store, _known_stores(root))
        protect = _protected_stores(root)
        # No --model (a close retry of a whole-folder delete): every model of the folder, as the page showed it.
        tags = [] if only_left else list(args.model) or [m["tag"] for m in store_models.list_models(folder)]
        pids, forced = list(args.close_pid), list(args.force_close_pid)
        if (pids or forced) and not args.dry_run:
            # Everything that can refuse the run is checked BEFORE any program is touched.
            closing = set(pids) | set(forced)
            if moving:
                store_models.check_move(folder, store, tags, Path(args.move), protect=protect, replace=args.replace,
                                        closing=closing)
            else:
                store_models.check_delete(folder, store, tags, protect=protect, to_trash=to_trash,
                                          leftovers=record if only_left else None, closing=closing)
            # Explicit click only: the page sends the pids it named. The files are asked about again right now.
            parts = blobs._check_store_target(folder, store, protect, need_store=not only_left)  # noqa: SLF001
            files = [p for p, _s in blobs._tree(parts)]  # noqa: SLF001
            # Blobs first: the large model files are the ones a program keeps open (the list is capped).
            files.sort(key=lambda p: 0 if p.parent.name == "blobs" else 1)
            closed_left = store_models.close_holders(files[:store_models.HOLDER_FILES_MAX], pids, forced)
            eventlog.write("engines.blobs.close_holders", {"pids": pids, "forced": forced,
                                                           "still": [h["pid"] for h in closed_left]})

        def remove_left() -> dict:
            """Remove the failed run's recorded files (only those)."""
            return store_models.delete_models(folder, store, [], protect=protect, to_trash=to_trash,
                                              dry_run=args.dry_run, leftovers=record, progress=progress,
                                              on_check=on_check)

        attempted: set[str] = set()
        if only_left:
            result = remove_left()
            attempted = set(record)
        else:
            # The chosen models first: a refusal here must mean nothing at all changed.
            if moving:
                result = store_models.move_models(folder, store, tags, Path(args.move), protect=protect,
                                                  replace=args.replace, dry_run=args.dry_run, progress=progress,
                                                  on_check=on_check)
            else:
                result = store_models.delete_models(folder, store, tags, protect=protect, to_trash=to_trash,
                                                    dry_run=args.dry_run, progress=progress)
            if record:
                try:
                    _merge_leftovers(result, remove_left())
                    attempted = set(record)
                except blobs.Refused as exc:
                    # The models were already changed: their verdict stands, and the record is kept for another try.
                    eventlog.write("engines.blobs.refused", {"code": exc.code, "detail": exc.detail})
                    result["leftover_refused"] = t(f"engines.blobs.refused.{exc.code}", detail=exc.detail)
        if not args.dry_run:
            try:
                # Earlier records stay until their files are gone: a later unrelated run must not forget them.
                kept = {n: d for n, d in store_models.load_leftovers(root, folder).items() if n not in attempted}
                store_models.save_leftovers(root, folder, {**store_models.still_there(folder, kept),
                                                           **(result.get("leftover_files") or {})})
            except OSError as exc:
                # Without the record a retry of those files refuses; the failure itself is still reported.
                eventlog.write("engines.blobs.failed", {"error": f"leftover record: {exc}"})
    except blobs.Refused as exc:
        # Partial files that are this tool's own copies get the sentence that names their real fix.
        return _blobs_refused(args, _busy_cause(root, folder, exc), closed_left)
    except OSError as exc:
        eventlog.write("engines.blobs.failed", {"error": str(exc)})
        _stopped(args, t("engines.error.damaged", detail=str(exc)), reason=store_models.reason_of(exc))
        return _common.FAILED
    if closed_left:
        # A program that would not close: said by the run's verdict below (its files are still among the failures).
        result["not_closed"] = closed_left
    eventlog.write(f"engines.blobs.{result['action']}_models", {
        "dry_run": args.dry_run, "path": str(folder), "models": result.get("models"),
        "remaining": result.get("remaining_models"), "failed": len(result["failed"]), "reason": result.get("reason"),
        "holders": [h.get("image") for h in result.get("holders") or []]})
    result["summary"] = _models_summary(result)
    if args.format == "json":
        _common.print_json(result)
    else:
        _say(result["summary"])
    # Fix: a move whose source files stayed exited as success, so the page showed no Try Again, Close or clean-up
    # button for them. Files left behind are a failure of the run too.
    return _common.FAILED if result["failed"] or result.get("left_in_source") else _common.OK


def _blobs(args, root: Path) -> int:
    """``blobs``: scan, delete or move the Ollama files no model uses (the mode flag is required)."""
    # Scan, Ignore and Use (and their Undo) change no model folder and no record of one, so they never wait for the lock.
    if (args.scan or args.ignore is not None or args.use is not None or getattr(args, "unignore", None) is not None
            or getattr(args, "undo_use", None) is not None):
        return _blobs_run(args, root)
    import contextlib  # noqa: PLC0415

    with contextlib.ExitStack() as stack:
        try:
            # One change at a time across every hub process: two runs in the same folders, or rewriting the leftovers
            # and unfinished-copies records together, would lose files or entries. The lock is the system's, so a
            # crash frees it.
            stack.enter_context(blobs.changing_folders(root))
        except blobs.Refused as exc:
            return _blobs_refused(args, exc)
        except OSError as exc:
            # The hub folder cannot hold the lock file: nothing was changed, and the cause is said as it is.
            eventlog.write("engines.blobs.failed", {"error": f"lock: {exc}"})
            _stopped(args, t("engines.error.damaged", detail=str(exc)))
            return _common.FAILED
        # Every copy of this run is recorded, so a canceled move's half files can be found and removed.
        stack.enter_context(blobs.tracking_copies(root))
        return _blobs_run(args, root)


def _busy_cause(root: Path, folder: Path | None, exc: "blobs.Refused") -> "blobs.Refused":
    """A "download may be running" refusal, renamed when this tool's own copies are the partial files.

    Why: the refusal said to wait for a download that does not exist when a stopped move left the files, so waiting
    could never clear it. ``busy_copies`` names Remove Unfinished Copies; ``busy_moving`` says a move is still running.
    """
    if exc.code != "busy" or exc.detail != "partial" or folder is None:
        return exc
    cause = blobs.copies_cause(root, folder)
    return blobs.Refused(f"busy_{cause}", str(folder)) if cause else exc


def _blobs_run(args, root: Path) -> int:
    """The work of ``blobs``, inside the copy record."""
    if args.clean_copies:
        return _blobs_clean(args, root)
    store, _source = _active_store()
    if args.undo_move is not None:
        return _blobs_undo(args, root, store)
    if args.ignore is not None:
        blobs.ignore(root, args.ignore)
        eventlog.write("engines.blobs.ignore", {"path": args.ignore})
        said = t("engines.blobs.ignored", path=args.ignore)
        if args.format == "json":
            _common.print_json({"schema": blobs.SCHEMA, "action": "ignore", "path": args.ignore, "summary": said})
        else:
            _say(said)
        return _common.OK
    if getattr(args, "unignore", None) is not None:
        # Undo of Ignore: the folder is listed again by the next scan.
        blobs.unignore(root, args.unignore)
        eventlog.write("engines.blobs.unignore", {"path": args.unignore})
        said = t("engines.blobs.unignored", path=args.unignore)
        if args.format == "json":
            _common.print_json({"schema": blobs.SCHEMA, "action": "unignore", "path": args.unignore, "summary": said})
        else:
            _say(said)
        return _common.OK
    if args.use is not None:
        return _blobs_use(args, root, store)
    if getattr(args, "undo_use", None) is not None:
        return _blobs_undo_use(args, root)
    if args.scan:
        found = blobs.scan(store)
        found["unused_models"] = _unused_models(args, root)
        # Every store on the fixed drives, each once, minus the ones the person chose to stop seeing.
        from hub.pc_profile import model_store  # noqa: PLC0415

        hidden = blobs.load_ignored(root)
        from hub.engines import store_models  # noqa: PLC0415

        # Folders a failed run left recorded files in stay listed, even when nothing else marks them as a store.
        rows, cut = blobs.discover(store, _known_stores(root), keep=store_models.leftover_folders(root))
        found["stores"] = [r for r in rows if r["active"] or not any(model_store.same_folder(r["path"], h) for h in hidden)]
        # Each folder's models carry ``only_here`` (in use, and in no other folder, hidden ones included): the one
        # case the page warns about before a delete. Every other model is listed as plain information.
        _mark_selected(rows, _selected_tags(args, root))
        # The "before you delete" preview: where each unused file came from, read from the OTHER stores' manifests (all
        # found stores, hidden ones too: hiding only declutters the list) and from the server log. Fields are added, none replaced.
        found["orphans"] = blob_origin.annotate(found["orphans"], Path(found["blobs_dir"]),
                                                [Path(r["path"]) for r in rows if not r["active"]], _origin_logs())
        found["search_cut"] = cut
        # Half copies of a canceled move: they make a folder look mid-download until they are removed.
        copies = blobs.unfinished_copies(root)
        found["unfinished"] = {"count": len(copies), "bytes": sum(s for _p, s in copies)}
        if found["blocked"] == "partial":
            # Fix: the sentence said a download may be running when the partial files were a stopped move's copies.
            # ``copies`` (Remove Unfinished Copies clears it) or ``moving`` (a move is still running) when that is so.
            found["blocked"] = blobs.copies_cause(root, Path(found["store"])) or "partial"
        # What Delete would do for each target: Recycle Bin when the bin has room, else permanent (and why).
        found["trash"] = trash.plan(Path(found["blobs_dir"]), found["orphan_bytes"])
        for r in found["stores"]:
            r["trash"] = trash.plan(Path(r["path"]), r["bytes"])
            if r["active"]:
                continue
            try:
                # What a failed run left there, so the page keeps offering Remove Leftover Files after a new scan.
                left = store_models.still_there(Path(r["path"]), store_models.load_leftovers(root, Path(r["path"])))
                files = store_models._blob_and_metadata_files(Path(r["path"]), set(left)) if left else []  # noqa: SLF001
            except OSError:
                # A file that vanished while being measured must not fail the whole scan; the next scan counts again.
                files = []
            if files:
                r["leftovers"] = {"count": len(files), "bytes": sum(s for _p, s in files)}
        found["configured_folder"] = engine_settings.load(root).ollama_models
        found["active_store"] = str(store)
        eventlog.write("engines.blobs.scan", {"stores": len(found["stores"]), "orphans": found["orphan_count"], "bytes": found["orphan_bytes"],
                                              "partial": found["partial_count"], "blocked": found["blocked"],
                                              "unused_models": len(found["unused_models"])})
        if args.format == "json":
            _common.print_json(found)
            return _common.OK
        if not found["orphans"]:
            _say(t("engines.blobs.scan.none", store=found["store"]))
        else:
            _say(t("engines.blobs.scan.found", count=found["orphan_count"], size=_size_text(found["orphan_bytes"]),
                   store=found["store"]))
            for o in found["orphans"]:
                _say(t("engines.blobs.scan.row", name=o["name"], size=_size_text(o["bytes"]), age=o["age_days"]))
        if found["partial_count"]:
            _say(t("engines.blobs.scan.partial", count=found["partial_count"]))
        for m in found["unused_models"]:
            _say(t("engines.blobs.scan.unused_model", tag=m["tag"], size=_size_text(m["bytes"])))
        for st in found["stores"]:
            _say(t("engines.blobs.scan.store", path=st["path"], size=_size_text(st["bytes"]), count=st["blob_count"],
                   state=t("engines.blobs.store.active") if st["active"] else t("engines.blobs.store.stray")))
            # The models of each folder, one line each (the text form of the page's model list).
            for m in st.get("models") or []:
                _say("    " + t("engines.blobs.scan.store_model", tag=m["tag"], size=_size_text(m["bytes"])))
        return _common.OK
    # Some models of a folder, a retry of only its leftover files, or a retry after closing a program: one handler.
    if args.model or args.close_pid or args.force_close_pid or args.leftovers:
        return _blobs_models(args, root, store)
    moving = args.move is not None
    # Permanent delete is its own flag, and only for --delete: no other mode may carry it.
    if args.permanent and not args.delete:
        return _blobs_refused(args, blobs.Refused("permanent_needs_delete", ""))
    # Delete goes to the Recycle Bin unless --permanent; a bin that cannot take it refuses instead of deleting for good.
    to_trash = bool(args.delete) and not args.permanent
    label = t("engines.progress.blobs_move" if moving else "engines.progress.blobs_delete")
    step = "blobs_move" if moving else "blobs_delete"

    def progress(done: int, total: int, name: str) -> None:
        """The run bar's line: done of total in MB, the blob being worked on as the item."""
        _common.progress(label, done=done // MB, total=total // MB, item=name[:19] or None, step=step)

    try:
        if args.store:
            # Only a store the scan lists may be acted on whole (no typed path, drive root or look-alike folder).
            blobs.require_listed(Path(args.store), store, _known_stores(root))
        protect = _protected_stores(root)
        if args.store and moving:
            result = blobs.move_store(Path(args.store), store, Path(args.move), dry_run=args.dry_run, protect=protect,
                                      progress=progress)
        elif args.store:
            result = blobs.delete_store(Path(args.store), store, dry_run=args.dry_run, to_trash=to_trash, protect=protect,
                                        progress=progress)
        elif moving:
            result = blobs.move(store, Path(args.move), dry_run=args.dry_run, progress=progress)
        else:
            result = blobs.delete(store, dry_run=args.dry_run, to_trash=to_trash, progress=progress)
    except blobs.Refused as exc:
        # The folder whose partial files refused the run: the named one, or the store in use.
        return _blobs_refused(args, _busy_cause(root, Path(args.store) if args.store else store, exc))
    except OSError as exc:
        # The destination could not even be created or read: nothing was half-moved by this step.
        eventlog.write("engines.blobs.failed", {"error": str(exc)})
        _stopped(args, t("engines.error.damaged", detail=str(exc)))
        return _common.FAILED
    # A move that put files somewhere new is remembered (the hub's one last-move record) so the page can offer Undo Move;
    # the record is not part of the page's result, only the two folders are.
    journal = result.pop("journal", None)
    if journal and not args.dry_run:
        try:
            blobs.save_last_move(root, journal)
            result["undo"] = {"source": journal["source"], "dest": journal["dest"]}
        except OSError:
            # The move itself succeeded; without a record there is simply no Undo button.
            pass
    eventlog.write(f"engines.blobs.{result['action']}", {"dry_run": args.dry_run, "count": result["count"],
                                                          "freed_bytes": result["freed_bytes"],
                                                          "failed": len(result["failed"]),
                                                          "names": result.get("moved") or result.get("removed")})
    size = _size_text(result["freed_bytes"])
    if args.dry_run:
        summary = t("engines.blobs.dry", count=result["count"], size=size)
    elif moving:
        summary = t("engines.blobs.moved", size=size, count=result["count"], destination=result["destination"])
    elif result.get("trashed"):
        # The space comes back only when the bin is emptied: said in the verdict itself.
        summary = t("engines.blobs.trashed", size=size, count=result["count"])
    else:
        summary = t("engines.blobs.deleted", size=size, count=result["count"])
    # A partly failed run says so after the verdict: the files left behind are still listed by the next scan.
    if result["failed"]:
        summary += " " + t("engines.blobs.failed_some", count=len(result["failed"]))
    result["summary"] = summary
    if args.format == "json":
        _common.print_json(result)
    else:
        _say(summary)
    return _common.FAILED if result["failed"] else _common.OK


# ---- ollama: install, update or start it (owner ruling: a button runs the command the page shows) ----


def _line_out(args, event: dict) -> None:
    """One event of ``ollama``: a JSON line for the page, or a plain line."""
    import json  # noqa: PLC0415

    if args.format == "jsonl":
        sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")  # l10n-ignore: machine output
    elif event.get("text"):
        _say(event["text"])
    sys.stdout.flush()


def _wait_for_server(deadline_s: float, sleep: Callable[[float], None],
                     tick: Callable[[int, int | None], None] | None = None) -> str | None:
    """Ask the local server for its version until it answers or the time is up; its version or None.

    *tick* gets the checks made and the most there will be (None when unknown) before each wait, so a
    screen can show the wait moving instead of one still line.
    """
    waited = 0.0
    checks = 0
    # The first check is at once, then one per poll up to the deadline.
    limit = int(deadline_s / START_POLL_S) + 1 if START_POLL_S > 0 else None
    while True:
        local = upgrade.read_ollama(_read_client, installed=True)
        checks += 1
        # Running: the start worked.
        if local.state == upgrade.RUNNING:
            return local.version or ""
        # Out of time: the start did not bring the server up.
        if waited >= deadline_s:
            return None
        if tick:
            tick(checks, limit)
        sleep(START_POLL_S)
        waited += START_POLL_S


def _ollama(args, root: Path) -> int:
    """``ollama STEP``: run the install, update or start command the status shows (owner go-ahead)."""
    plan = commands.ollama_commands(_platform(), _which)
    step = plan[args.step]
    # No command on this PC (no winget or Homebrew): the page offers the download page instead.
    if not step["argv"]:
        _common.err(t("engines.ollama.no_command", url=plan["download_url"]))
        return _common.USAGE
    try:
        # Checked before any process starts, so a refused click changes nothing.
        GoAhead.owner_run()
    except NoGoAhead as exc:
        _no_go(args, exc)
        return _common.USAGE
    # Every start of the server is guarded here, whoever asked: a window, a console or a dashboard.
    if args.step == commands.STEP_START:
        with startguard.starting() as owned:
            # Already answering: reported, never launched a second time.
            if upgrade.read_ollama(_read_client, installed=True).state == upgrade.RUNNING:
                return _start_report(args, "engines.ollama.start.already")
            # Another start is waiting for its server: this one waits for the same server and launches nothing.
            if not owned:
                _common.progress(t("engines.ollama.start.under_way"), step=args.step)
                return _await_start(args, "engines.ollama.start.done")
            return _run_step(args, step)
    return _run_step(args, step)


def _start_report(args, key: str, version: str | None = None) -> int:
    """The done event of a step, with the sentence of *key*.

    ``summary`` too: the page's run bar reads only that, so "already running" showed as a bare "Finished".
    """
    _line_out(args, {"schema": "engines-ollama.v1", "event": "done", "step": args.step, "version": version,
                     "text": t(key), "summary": t(key)})
    return _common.OK


def _await_start(args, done_key: str) -> int:
    """Wait for the started server, showing checks made of the limit; a server that stays silent is a failure.

    The failure names the ``ollama_no_answer`` cause, so the page words it and offers Start Ollama again.
    Stop on the run bar ends the wait; on Windows it also ends the programs this run started.
    """
    import time  # noqa: PLC0415

    def tick(done: int, total: int | None) -> None:
        """One progress line per check: how many were made, of how many."""
        _common.progress(t("engines.ollama.start.waiting"), done=done, total=total, step=args.step)

    version = _wait_for_server(START_WAIT_S, time.sleep, tick)
    if version is None:
        eventlog.write(f"engines.ollama.{args.step}.failed", {"code": "no_answer"})
        causes.report("ollama_no_answer")
        _common.err(t("engines.ollama.start.no_answer"))
        return _common.FAILED
    eventlog.write(f"engines.ollama.{args.step}.done", {"version": version})
    return _start_report(args, done_key, version)


def _run_step(args, step: dict) -> int:
    """Run one step's command; a start then waits for the server."""
    label = t(f"engines.progress.{args.step}")
    eventlog.write(f"engines.ollama.{args.step}", {"command": step["line"]})
    _line_out(args, {"schema": "engines-ollama.v1", "event": "start", "step": args.step, "command": step["line"],
                     "started_at": _now().isoformat(timespec="seconds")})
    _common.progress(label, step=args.step)

    def line(text: str) -> None:
        """Pass one output line on, so the page shows the program is alive."""
        # Blank lines carry nothing.
        if text.strip():
            _common.progress(label, item=text.strip()[:120], step=args.step)
            _line_out(args, {"schema": "engines-ollama.v1", "event": "line", "text": text})

    # Start leaves the server running after this process ends; install and update run to their end.
    runner = _start_detached if args.step == commands.STEP_START else _run_command
    try:
        code = runner(step["argv"], line)
    except OSError as exc:
        eventlog.write(f"engines.ollama.{args.step}.failed", {"error": str(exc)})
        _common.err(t("engines.ollama.failed", command=step["line"], error=str(exc)))
        return _common.FAILED
    # Start: the server must answer before the step counts as done.
    if args.step == commands.STEP_START and code == 0:
        return _await_start(args, "engines.ollama.start.done")
    if code != 0:
        eventlog.write(f"engines.ollama.{args.step}.failed", {"code": code})
        _common.err(t("engines.ollama.failed", command=step["line"], error=f"exit {code}"))
        return _common.FAILED
    eventlog.write(f"engines.ollama.{args.step}.done", {"version": None})
    return _start_report(args, f"engines.ollama.{args.step}.done")


def _nllb_folder(args, root: Path) -> int:
    """``nllb-folder``: remember the folder the old NLLB model lives in (path only; reads and loads no model)."""
    try:
        config = nllb_disk.save_folder(args.path)
    except ValueError:
        # Not an existing folder: nothing is stored, so a typo never hides the real folder.
        _common.err(t("engines.nllb_folder.missing", path=args.path))
        return _common.USAGE
    eventlog.write("engines.nllb_folder", {"folder": args.path})
    # Read back what the page will now show, so the result says what was found there.
    found = nllb_disk.state({}, cache_dir=config.parent)
    if args.format == "json":
        _common.print_json({"schema": "engines-nllb-folder.v1", "folder": args.path, "state": found["state"],
                            "model": found["model"]})
        return _common.OK
    label = (found["model"] or {}).get("label")
    _say(t("engines.nllb_folder.found", path=args.path, model=label) if label
         else t("engines.nllb_folder.none", path=args.path))
    return _common.OK


# ---- ollama-move: reinstall the Ollama program into another folder (owner choice "Automatic move") ----------------


def _program_machine(root: Path):
    """The live machine of a program move (downloads, processes, registry); tests replace this seam with fakes."""
    return program_move.real_machine(root)


def _program_state_dir(root: Path) -> Path:
    """The tool's own folder for the installer download, the move record and backups (never Ollama's folders)."""
    return Path(root) / "models" / "ollama_program"


def _program_stores(root: Path) -> list:
    """Every model folder Ollama may use or the tool knows: none of them may sit in the program folder being left."""
    from hub.pc_profile import active_store  # noqa: PLC0415 - reads Ollama's own files only

    try:
        active = [active_store.resolve()[0]]
    except OSError:
        active = []
    return [*active, *_protected_stores(root), os.environ.get("OLLAMA_MODELS"), Path.home() / ".ollama" / "models"]


def _is_protected(path: Path) -> bool:
    """``target_paths.is_protected``: saropa_lints and the folders the owner protected (the repository's one rule)."""
    from hub.engines.gate import _target_paths  # noqa: PLC0415

    return _target_paths().is_protected(path)


def _move_doc(args, doc: dict, code: int) -> int:
    """Print the move's one JSON document (or its summary line) and return *code*."""
    if args.format == "json":
        _common.print_json({"schema": program_move.SCHEMA, **doc})
    else:
        _say(doc["summary"])
    return code


def _move_refused(args, exc, old_dir: str | None) -> int:
    """A refusal: nothing changed; the page draws the fix for ``code`` in the same card."""
    eventlog.write("engines.ollama_move.refused", {"code": exc.code, "detail": exc.detail})
    detail = exc.detail
    params = {"detail": detail, "folder": old_dir or ""}
    # Space refusals carry "need|free" in bytes; the sentence words them as sizes.
    if exc.code in ("target_low_space", "download_low_space") and "|" in detail:
        need, free = detail.split("|", 1)
        params.update(need=program_move.size_text(int(need)), free=program_move.size_text(int(free)))
    return _move_doc(args, {"state": "refused", "code": exc.code, "detail": detail, "old_dir": old_dir,
                            "summary": t(f"engines.move.refused.{exc.code}", **params)}, _common.USAGE)


def _ollama_move(args, root: Path) -> int:
    """``ollama-move``: check (``--dry-run``), move (``--to`` with the go-ahead) or recover (``--recover``)."""
    state_dir = _program_state_dir(root)
    old_dir = commands.ollama_paths(_which)["install_dir"]
    journal = program_move.load_journal(state_dir)
    windows = _platform() == commands.WINDOWS
    # The card's on-open check: where Ollama is and whether a move stopped part way. Reads files only.
    if not args.to and not args.recover:
        said = (t("engines.move.unfinished", old=journal["old_dir"], new=journal["target"]) if journal
                else t("engines.move.idle", folder=old_dir or "-"))
        return _move_doc(args, {"state": "idle", "old_dir": old_dir, "windows": windows,
                                "unfinished": journal, "summary": said}, _common.OK)
    if args.recover:
        return _ollama_recover(args, root, state_dir, journal, old_dir)
    # A stopped move must be finished first: a second one would lose track of which copy works.
    if journal:
        return _move_refused(args, program_move.Refused("unfinished", journal["target"]), old_dir)
    machine = _program_machine(root)
    from hub.pc_profile import model_store  # noqa: PLC0415

    try:
        the_plan = program_move.plan(Path(old_dir) if old_dir else None, args.to, machine=machine,
                                     stores=_program_stores(root), download_dir=state_dir, is_protected=_is_protected,
                                     in_project=model_store.inside_git_repo, windows=windows)
    except program_move.Refused as exc:
        return _move_refused(args, exc, old_dir)
    facts = {"old_dir": the_plan.old_dir, "target": the_plan.target, "need": program_move.size_text(the_plan.need_bytes),
             "free": program_move.size_text(the_plan.free_bytes) if the_plan.free_bytes is not None else None,
             "download": program_move.size_text(the_plan.download_need), "models": the_plan.models,
             "url": program_move.INSTALLER_URL}
    if args.dry_run:
        eventlog.write("engines.ollama_move.preview", {"old": the_plan.old_dir, "target": the_plan.target})
        return _move_doc(args, {"state": "ready", **facts, "summary": t(
            "engines.move.ready", old=the_plan.old_dir, new=the_plan.target, download=facts["download"])}, _common.OK)
    try:
        # Checked before anything is downloaded: a refused click changes nothing.
        GoAhead.owner_run()
    except NoGoAhead as exc:
        _no_go(args, exc)
        return _common.USAGE
    try:
        with blobs.changing_folders(root):
            result = program_move.run_move(machine, the_plan, state_dir, _move_reporter(machine))
    except (blobs.Refused, program_move.Refused) as exc:
        return _move_refused(args, exc, old_dir)
    except program_move.Failed as exc:
        return _move_failed(args, exc, the_plan.old_dir, the_plan.target, state_dir)
    except OSError as exc:
        # The tool's own data folder could not take the record or the download: nothing outside it changed yet
        # unless the record says so, which --recover reads.
        eventlog.write("engines.ollama_move.failed", {"code": "data", "error": str(exc)})
        return _move_doc(args, {"state": "failed", "code": "data", "detail": str(exc), "old_dir": old_dir,
                                "summary": t("engines.error.damaged", detail=str(exc))}, _common.FAILED)
    eventlog.write("engines.ollama_move.done", {k: v for k, v in result.items() if k != "path_before"})
    said = t("engines.move.done", new=result["target"], version=result["version"] or "-", old=result["old_dir"])
    # What changed outside the folder, each said once (no sentence for a shortcut that never existed).
    if result["path_changed"]:
        said += " " + t("engines.move.path_changed")
    if result["startup"] == "replaced":
        said += " " + t("engines.move.startup_replaced")
    elif result["startup"] == "kept":
        said += " " + t("engines.move.startup_kept")
    return _move_doc(args, {"state": "moved", **result, "path_before": None, "summary": said}, _common.OK)


def _move_reporter(machine):
    """The run bar's lines for each step; the download's line carries bytes of total, percent, elapsed and start time."""
    started = program_move.clock_text(machine.now())

    def report(step: str, done: int | None, total: int | None, elapsed: float) -> None:
        """One progress line (contract C-A): MB for the bar, the facts in words as the item."""
        label = t(f"engines.progress.move_{step}")
        if step == "download" and done is not None:
            percent = int(done * 100 / total) if total else None
            item = (t("engines.move.progress", done=program_move.size_text(done), total=program_move.size_text(total),
                      percent=percent, elapsed=program_move.elapsed_text(elapsed), started=started) if total
                    else t("engines.move.progress_unknown", done=program_move.size_text(done),
                           elapsed=program_move.elapsed_text(elapsed), started=started))
            _common.progress(label, done=done // MB, total=total // MB if total else None, item=item, step="move_download")
            return
        _common.progress(label, item=t("engines.move.started_at", started=started), step=f"move_{step}")
    return report


def _move_failed(args, exc, old_dir: str, target: str, state_dir: Path) -> int:
    """A move that stopped after it began: what failed, and whether the old Ollama runs again (else Finish Recovery)."""
    eventlog.write("engines.ollama_move.failed", {"code": exc.code, "detail": exc.detail, "recovered": exc.recovered})
    said = t(f"engines.move.failed.{exc.code}", detail=exc.detail, old=old_dir, new=target)
    if exc.recovered is True:
        said += " " + t("engines.move.back_on_old", old=old_dir)
    elif exc.recovered is False:
        said += " " + t("engines.move.not_back", old=old_dir)
    else:
        said += " " + t("engines.move.untouched")
    # A partly written new folder stays for the person to remove; the tool deletes nothing outside its own folder.
    if exc.code in ("install", "start", "models") and Path(target).exists():
        said += " " + t("engines.move.new_left", new=target)
    log = state_dir / "installer.log"
    return _move_doc(args, {"state": "failed", "code": exc.code, "detail": exc.detail, "recovered": exc.recovered,
                            "old_dir": old_dir, "target": target, "installer_log": str(log) if log.is_file() else None,
                            "unfinished": program_move.load_journal(state_dir), "summary": said}, _common.FAILED)


def _ollama_recover(args, root: Path, state_dir: Path, journal: dict | None, old_dir: str | None) -> int:
    """``--recover``: bring a working Ollama back after a move stopped part way (starts Ollama: owner go-ahead)."""
    if not journal:
        return _move_doc(args, {"state": "idle", "old_dir": old_dir, "unfinished": None,
                                "summary": t("engines.move.nothing_to_recover")}, _common.OK)
    if args.dry_run:
        return _move_doc(args, {"state": "unfinished", "unfinished": journal, "old_dir": old_dir,
                                "summary": t("engines.move.unfinished", old=journal["old_dir"], new=journal["target"])},
                         _common.OK)
    try:
        GoAhead.owner_run()
    except NoGoAhead as exc:
        _no_go(args, exc)
        return _common.USAGE
    machine = _program_machine(root)
    try:
        with blobs.changing_folders(root):
            result = program_move.recover(machine, journal, state_dir)
    except blobs.Refused as exc:
        return _move_refused(args, exc, old_dir)
    except program_move.Failed as exc:
        eventlog.write("engines.ollama_move.recover_failed", {"code": exc.code, "detail": exc.detail})
        return _move_doc(args, {"state": "failed", "code": "recover", "detail": exc.detail, "unfinished": journal,
                                "old_dir": old_dir, "summary": t("engines.move.failed.recover", old=journal["old_dir"],
                                                                 detail=exc.detail)}, _common.FAILED)
    eventlog.write("engines.ollama_move.recovered", {"started": result["started"]})
    key = {"new": "engines.move.recovered_new", "old": "engines.move.recovered_old"}.get(result["started"],
                                                                                       "engines.move.recovered_none")
    return _move_doc(args, {"state": "recovered", "started": result["started"], "version": result["version"],
                            "summary": t(key, old=journal["old_dir"], new=journal["target"])}, _common.OK)


def _signin_argv() -> list[str] | None:
    """The command a sign-in start runs: the one Start Ollama runs, so it starts the server and loads nothing."""
    return commands.ollama_commands(_platform(), _which)[commands.STEP_START]["argv"]


def _signin_python() -> str | None:
    """The windowless Python the sign-in entry runs, or None (tests replace this)."""
    return signin.windowless(sys.executable)


def _signin_launch(root: Path) -> signin.Launch:
    """What this tool's sign-in entry would run, with its files under the user's settings folder."""
    # The port the tool itself asks, so "answered" means the same here and on the screens.
    return signin.Launch(Path(root).resolve() / signin.FOLDER_NAME, _signin_argv(), engine_settings.load(root).port,
                         _signin_python())


def _signin_lines(state: dict) -> list[str]:
    """The console's words for a sign-in state: the state, what could not be read, the last sign-in start."""
    lines = [t(f"engines.signin.state.{state['state']}")]
    lines += [t(f"engines.signin.unread.{source}") for source in state["unreadable"]]
    # Only this tool's entry records a start.
    if state["state"] in (signin.ON, signin.ON_STALE, signin.ON_DISABLED, signin.ON_AND_OTHER):
        last = state["last"]
        if last is None:
            lines.append(t("engines.signin.last.never"))
        else:
            lines.append(t(f"engines.signin.last.{last['result']}", time=_signin_time(last["time"]),
                           seconds=last["wait_s"], detail=last["detail"]))
    return lines


def _signin_time(stamp: str) -> str:
    """A record's time in this PC's zone on a 12-hour clock; empty for a record that gives none."""
    if not stamp:
        return ""
    local = datetime.fromisoformat(stamp).astimezone()
    return f"{local:%b} {local.day}, {local.year} {local.hour % 12 or 12}:{local:%M %p}"


def _signin(args, root: Path) -> int:
    """``ollama-signin``: read, turn on or turn off the start of Ollama at sign-in (this user only)."""
    entries = _signin_entries(_platform())
    launch = _signin_launch(root)
    try:
        if args.mode == signin.TURN_ON:
            # Turning it on makes a server start later without a click, so it needs the same go-ahead as Start.
            try:
                GoAhead.owner_run()
            except NoGoAhead as exc:
                _no_go(args, exc)
                return _common.USAGE
            state = signin.turn_on(entries, launch)
        elif args.mode == signin.TURN_OFF:
            state = signin.turn_off(entries, launch)
        else:
            state = signin.read_state(entries, launch)
    except signin.Refused as exc:
        # The log keeps the state's own sentence; the page's card already shows it, so the run bar says less.
        reason = t(f"engines.signin.state.{exc.state['state']}")
        if args.format == "json":
            _common.err(reason)
            _stopped(args, t("engines.signin.refused"))
        else:
            _stopped(args, reason)
        return _common.USAGE
    except OSError as exc:
        eventlog.write("engines.signin.failed", {"mode": args.mode, "error": str(exc)})
        _stopped(args, t("engines.signin.failed", error=str(exc)))
        return _common.FAILED
    # A change says what it did; a plain read says the state.
    sentence = t(f"engines.signin.done.{args.mode}") if args.mode != "status" else t(f"engines.signin.state.{state['state']}")
    if args.mode != "status":
        eventlog.write("engines.signin", {"mode": args.mode, "state": state["state"]})
    if args.format == "json":
        _common.print_json({"schema": "engines-signin.v1", "mode": args.mode, **state, "summary": sentence})
        return _common.OK
    _say(sentence)
    # The state's other lines (its own sentence is already said), then the commands and the other entries.
    for line in _signin_lines(state):
        if line != sentence:
            _say(line)
    if state["command"]:
        _say(state["command"])
    if state["runs"]:
        _say(t("engines.signin.runs", command=state["runs"]))
    for entry in state["others"]:
        _say(t(f"engines.signin.entry.{entry['kind']}", name=entry["name"]))
    return _common.OK


def _ollama_data(args, root: Path) -> int:
    """``ollama-data``: sizes of Ollama's logs and downloads, and their cleanup."""
    return _engines_data.data(args, root, windows=_platform() == commands.WINDOWS, which=_which, no_go=_no_go)


def _ollama_data_move(args, root: Path) -> int:
    """``ollama-data-move``: move Ollama's data folder behind a junction, undo it or repair a stopped run."""
    return _engines_data.move(args, root, windows=_platform() == commands.WINDOWS, which=_which, no_go=_no_go)


def _model_folder(args, root: Path) -> int:
    """``model-folder``: set or clear the user's OLLAMA_MODELS variable, or undo that (nothing else is touched)."""
    windows = _platform() == commands.WINDOWS
    env = _user_env()
    if args.undo:
        result = model_env.undo(env, args.undo[0] or None, args.undo[1] or None, windows)
    elif args.use_default:
        result = model_env.clear(env, windows)
    else:
        result = model_env.set_folder(env, args.set_folder, windows)
    eventlog.write("engines.model_folder", {"ok": result["ok"], "code": result["code"], "changed": result["changed"]})
    if args.format == "json":
        _common.print_json({"schema": "engines-model-folder.v1", **result})
    elif result["ok"]:
        _say(t("engines.model_folder.done", folder=result["folder"] or ""))
    else:
        _common.err(t(f"engines.model_folder.{result['code']}", folder=result["folder"] or ""))
    # A refusal exits 2 like the other actions; the JSON document carries the code the screen words.
    return _common.OK if result["ok"] else _common.USAGE


def _data_root_state(root: Path) -> dict:
    """What is left in the old per-user data folder and where it goes (read only; ``old`` is None when there is none)."""
    old = root_migration.legacy_root()
    # What the root would be if nobody chose one: the Folders row offers Use Default Folder only when it differs.
    base = {"new": str(root), "default": str(hub_paths.default_root())}
    # No old folder on this system, or the root still is the old folder (chosen by the user): nothing to move.
    if old is None or not old.is_dir() or root_migration._same(old, Path(root)):  # noqa: SLF001 - one comparison rule
        return {"old": None, "files": 0, "bytes": 0, "bytes_text": None, **base}
    found = root_migration.scan(old, Path(root))
    return {"old": str(old), **found, "bytes_text": _folders.size_text(found["bytes"]), **base}


def _data_root(args, root: Path) -> int:
    """``data-root``: report the old per-user data folder, or with ``--migrate`` move it to the data root."""
    state = _data_root_state(root)
    out = {"schema": "engines-data-root.v1", **state, "moved": 0, "moved_bytes": 0, "left": []}
    # A migration moves files, so it needs the owner's explicit click (the flag) and an old folder with content.
    if args.migrate and state["old"] and state["files"]:
        done = root_migration.migrate(Path(state["old"]), Path(root))
        out.update(moved=done["moved"], moved_bytes=done["bytes"], left=done["left"], **{k: v for k, v in
                   root_migration.scan(Path(state["old"]), Path(root)).items()})
        eventlog.write("engines.data_root", {"moved": done["moved"], "left": len(done["left"])})
    if args.format == "json":
        _common.print_json(out)
    else:
        _say(t("engines.data_root.text", moved=out["moved"], files=out["files"], old=out["old"] or "", new=out["new"]))
    return _common.OK


def _clean_logs(args, root: Path) -> int:
    """``clean-logs``: delete every ``*.log`` of the tool's and Ollama's log folders except the newest of each folder."""
    result = log_clean.clean(_log_specs(root), data_move.file_locked, dry_run=args.dry_run)
    size = _engines_data.size_text
    kept_busy = [r for f in result["folders"] for r in (*f["in_use"], *f["failed"])]
    if args.dry_run:
        said = t("engines.clean_logs.preview", count=result["removable_count"], size=size(result["removable_bytes"]))
    elif result["freed_bytes"] or any(f["deleted"] for f in result["folders"]):
        said = t("engines.clean_logs.cleaned", size=size(result["freed_bytes"]))
    else:
        said = t("engines.clean_logs.nothing")
    lines = [said]
    for row in kept_busy:
        lines.append(t("engines.clean_logs.kept_in_use", path=row["path"], size=size(row["bytes"])))
    for f in result["folders"]:
        if f["too_many"]:
            lines.append(t("engines.clean_logs.too_many", path=f["path"]))
    if not args.dry_run:
        eventlog.write("engines.clean_logs", {"freed_bytes": result["freed_bytes"],
                                              "count": sum(len(f["deleted"]) for f in result["folders"])})
    failed = any(f["failed"] for f in result["folders"])
    doc = {"schema": log_clean.SCHEMA, "state": "preview" if args.dry_run else "failed" if failed else "cleaned",
           "freed": size(result["freed_bytes"]), "removable": size(result["removable_bytes"]),
           "summary": " ".join(lines), **result}
    if args.format == "json":
        _common.print_json(doc)
    else:
        for line in lines:
            _say(line)
    return _common.FAILED if failed else _common.OK


def _export_settings(args, root: Path) -> int:
    """``export-settings``: write every engine setting (secrets redacted) to one JSON file under ``<root>/exports``."""
    from hub.audit import utc_stamp  # noqa: PLC0415 - same stamp form as audit and export file names

    stamp = utc_stamp()
    try:
        doc = settings_export.build(root, generated_at=stamp)
    except hub_settings.SettingsError as exc:
        # SettingsError is a RuntimeError (not the ValueError run() catches): a damaged settings or registry file
        # stops the export, and the sentence names the file so the card can say what to repair.
        _stopped(args, t("engines.export_settings.error_damaged", detail=str(exc)))
        return _common.FAILED
    try:
        target = settings_export.write(root, doc, stamp)
    except OSError as exc:
        # Say where the file was meant to go and why it could not be written, so the card can tell the person what to do.
        folder = str(Path(root) / settings_export.EXPORTS_FOLDER)
        _stopped(args, t("engines.export_settings.error_write", folder=folder, error=str(exc)))
        return _common.FAILED
    # The path is absolute so the screen can link it and copy it.
    out = {"schema": "engines-settings-export-result.v1", "file": str(target.resolve()), "folder": str(target.resolve().parent)}
    if args.format == "json":
        _common.print_json(out)
    else:
        _say(t("engines.export_settings.done", file=out["file"]))
    return _common.OK


HANDLERS = {"status": _status, "online": _online, "pull": _pull, "check-model": _check_model, "trial": _trial, "make-default": _make_default,
            "go-back": _go_back, "remove": _remove, "old-strings": _old_strings, "ollama": _ollama,
            "nllb-folder": _nllb_folder, "blobs": _blobs, "ollama-move": _ollama_move,
            "ollama-signin": _signin, "ollama-data": _ollama_data, "ollama-data-move": _ollama_data_move,
            "model-folder": _model_folder, "data-root": _data_root, "clean-logs": _clean_logs,
            "export-settings": _export_settings}


def run(args) -> int:
    """Run one ``engines`` action; returns its exit code."""
    root = _common.hub_root(args)
    try:
        return HANDLERS[args.action](args, root)
    except ValueError as exc:
        # A damaged registry or settings file: say which, do not guess.
        _common.err(t("engines.error.damaged", detail=str(exc)))
        return _common.FAILED

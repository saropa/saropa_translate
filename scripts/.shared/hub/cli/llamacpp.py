"""``llamacpp``: set up and check the hub's own llama.cpp server for ``@llama.cpp`` models.

Command (``scripts/translate.py llamacpp ...``)::

    llamacpp status   [--model ID] [--format text|json]
    llamacpp install  [--format text|jsonl]
    llamacpp download [--model ID] [--quant Q] [--format text|jsonl]

* ``status`` (read only, offline): the PC's card and memory, the quant that
  fits (or why none does) with its expert split, every quant with its
  memory need and whether it is on disk, the installed llama-server build,
  the drive of the llama.cpp folder (NVMe or not) and the one next step
  (``hub.engines.llamacpp.status``).
* ``install`` installs or upgrades llama.cpp from the latest GitHub release
  (Windows CUDA build for this driver, with its CUDA runtime), keeping the
  old build until the new one is in place. Owner go-ahead for that run.
* ``download`` downloads the chosen quant's files from Hugging Face
  (resumable, size- and sha256-checked), after checking the drive has room.
  Owner go-ahead for that run.

To translate with the model, choose it like any other:
``translate.py settings set shared shared.engine.model '"qwen4-35b-a3b@llama.cpp"'``, or Use
This Model on the Engine page (``in_use`` in the status says whether it is chosen). Exit codes: 0 done; 1 the action ran and
failed; 2 usage, a refusal or a missing go-ahead.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from hub.engines import settings as engine_settings
from hub.engines.gate import GoAhead, NoGoAhead
from hub.engines.llamacpp import build, catalog, download, files, sources, status
from hub.l10n import t

from . import _common

NAME = "llamacpp"
HELP = "llamacpp.help"
ACTIONS = ("status", "install", "download")
DEFAULT_MODEL = "qwen4-35b-a3b@llama.cpp"
# Room kept free on the drive beyond the download itself.
DISK_SPARE_BYTES = 2 * 10 ** 9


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


# ---- shared pieces ---------------------------------------------------------------------------


def _root(args) -> Path:
    """The hub folder (``--settings-dir`` or the default)."""
    from hub.settings import paths  # noqa: PLC0415
    return paths.hub_root(getattr(args, "settings_dir", None))


def _settings(root: Path) -> engine_settings.EngineSettings:
    """The engine settings (a damaged file gives the defaults)."""
    return engine_settings.load(root)


def _folder(settings: engine_settings.EngineSettings, root: Path) -> Path:
    """The hub's llama.cpp folder."""
    return Path(settings.llamacpp_folder) if settings.llamacpp_folder else files.default_folder(root)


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


def _refused(fmt: str, code: str, text: str) -> None:
    """A refusal: a JSON event for jsonl and the sentence on stderr."""
    if fmt == "jsonl":
        print(json.dumps({"event": "refused", "code": code, "detail": text}), flush=True)
    _common.err(text)


# ---- actions ---------------------------------------------------------------------------------


def _status(args, root: Path) -> int:
    """``status``: read only (see the module doc)."""
    model = _model(args)
    if model is None:
        return _common.USAGE
    settings = _settings(root)
    doc = status.report(model, _folder(settings, root), _resources(), quant_setting=settings.llamacpp_quant,
                        version_runner=_runner())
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
        print(mark + " " + t(key, quant=q["quant"], download=q["download_gb"], ram=q["ram_need_gb"],
                             layers=q["n_cpu_moe"]) + (" " + t("llamacpp.status.on_disk") if q["downloaded"] else ""))
    server = doc["server"]
    print(t("llamacpp.status.server", build=server["build"] if server["build"] is not None else "-",
            min=server["min_build"]))
    print(t("llamacpp.status.disk." + doc["disk"]["kind"], folder=doc["folder"]))
    print(t("llamacpp.status.next." + doc["next"]))
    return _common.OK


def _install(args, root: Path) -> int:
    """``install``: install or upgrade llama.cpp (owner go-ahead)."""
    try:
        _go()
    except NoGoAhead as exc:
        _refused(args.format, "no_go_ahead", t("llamacpp.no_go", detail=str(exc)))
        return _common.USAGE
    folder = _folder(_settings(root), root)
    try:
        release = sources.latest(folder, sources.driver_cuda(_runner()), _opener())
        before = build.installed_build(files.server_exe(folder), _runner())
        if before is not None and before >= release.build:
            _done(args.format, {"event": "done", "build": before, "changed": False},
                  t("llamacpp.install.current", build=before))
            return _common.OK
        exe = sources.install(folder, release, _opener(), _emit_progress(args.format))
    except sources.NoBuild as exc:
        _refused(args.format, "no_build", t("llamacpp.install.no_build", detail=str(exc)))
        return _common.FAILED
    except (download.DownloadError, OSError) as exc:
        _refused(args.format, "failed", t("llamacpp.install.failed", detail=str(exc)))
        return _common.FAILED
    after = build.installed_build(exe, _runner())
    _done(args.format, {"event": "done", "build": after, "changed": True, "cuda": "%d.%d" % release.cuda},
          t("llamacpp.install.done", build=after if after is not None else release.build, path=str(exe)))
    return _common.OK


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
    folder = _folder(settings, root)
    resources = _resources()
    quant_name = args.quant or settings.llamacpp_quant
    if not quant_name:
        doc = status.report(model, folder, resources, version_runner=_runner())
        quant_name = doc["quant"]
        if quant_name is None:
            _refused(args.format, "no_fit", t("llamacpp.download.no_fit", reason=doc["fit_reason"]))
            return _common.USAGE
    if model.quant(quant_name) is None:
        _refused(args.format, "unknown_quant", t("llamacpp.download.unknown_quant", quant=quant_name,
                                                 known=", ".join(q.quant for q in model.quants)))
        return _common.USAGE
    try:
        items = sources.model_files(model.hf_repo, quant_name, folder, _opener())
        if not items:
            _refused(args.format, "not_listed", t("llamacpp.download.not_listed", quant=quant_name, repo=model.hf_repo))
            return _common.FAILED
        left = sources.remaining_bytes(items)
        disk = resources.free_disk(folder if folder.exists() else folder.parent)
        # Unknown free space refuses, like every other download in the hub.
        if not disk.ok or disk.free < left + DISK_SPARE_BYTES:
            free = round(disk.free / 1e9, 1) if disk.ok else "?"
            _refused(args.format, "disk", t("llamacpp.download.disk", need=round((left + DISK_SPARE_BYTES) / 1e9, 1),
                                            free=free, folder=str(folder)))
            return _common.USAGE
        sources.download_models(items, _opener(), _emit_progress(args.format))
    except (download.DownloadError, OSError) as exc:
        _refused(args.format, "failed", t("llamacpp.download.failed", detail=str(exc)))
        return _common.FAILED
    got = files.find(folder, model.hf_repo, quant_name)
    _done(args.format, {"event": "done", "quant": quant_name, "complete": got.complete},
          t("llamacpp.download.done", quant=quant_name, folder=str(files.repo_folder(folder, model.hf_repo))))
    return _common.OK if got.complete else _common.FAILED


def run(args) -> int:
    """Dispatch one action."""
    root = _root(args)
    return {"status": _status, "install": _install, "download": _download}[args.action](args, root)

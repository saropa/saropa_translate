"""Read-only status of a llama.cpp model on this PC, and the one next step to run it.

Reads total and free card and system memory (WS18 live readers), the
installed ``llama-server`` build, the quant files on disk and the drive that
holds the hub's llama.cpp folder. It starts nothing, downloads nothing and
needs no go-ahead (owner ruling: checks run by themselves).

``next`` is the first step still missing, in the order a person does them:
``no_fit`` (this PC cannot run any quant), ``install`` (no llama-server),
``upgrade`` (llama-server older than the model needs), ``download`` (the
chosen quant's files are not all there), ``ready``.

The drive: the n-gram table (11.5 GB) is read from disk a few rows per
token, so the folder belongs on an NVMe drive. ``disk`` is ``nvme``,
``ssd`` (SATA or unknown bus), ``hdd``, or ``unknown``; ``disk_warning`` is set
for ``ssd`` and ``hdd`` (published runs used NVMe; a SATA SSD is unmeasured,
a hard disk stalls on every token).

Folders (``hub.engines.llamacpp.places``): ``folder`` is where the chosen
quant is, or where its download would go; ``folder_source`` says why.
``disk.need_gb`` is what its download still needs there (spare room included,
0 when complete) and ``disk.enough`` is false when the drive has less, or its
free space cannot be read (the download refuses both). ``target`` is where new
model files go; ``files_elsewhere`` is true when the chosen quant's files
(complete, or a started download) are used from another folder than that.

Read-only: the report writes nothing, the relocate record included (model
folders are noted by download, folder change and move).

``program`` says where llama-server is (``folder``) and belongs (``target``);
``elsewhere`` when the two differ and a program is installed, ``error`` is the
last failed move to that target, ``leftovers`` every folder still holding old
program files and ``leftover`` the first of them (``hub.engines.llamacpp.relocate``).
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from hub.engines import folders as _folder_rows
from hub.pc_profile import model_store

from . import build, catalog, files, fit, relocate
from . import places as folders

NEXT_STEPS = ("no_fit", "install", "upgrade", "download", "ready")
GB = fit.GB


def _drive(folder: Path, drive_info: Callable) -> tuple[str, str]:
    """(disk kind, drive root) of the drive holding *folder* or its nearest existing parent."""
    probe = folder
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    try:
        info = drive_info(probe)
    except OSError:
        return "unknown", ""
    if getattr(info, "bus", "") == "nvme":
        return "nvme", info.root
    media = getattr(info, "media", "unknown")
    return (media if media in ("ssd", "hdd") else "unknown"), info.root


def disk_warning(kind: str) -> str | None:
    """A warning code for a drive slower than NVMe, None for NVMe or unknown."""
    return {"hdd": "hdd", "ssd": "not_nvme"}.get(kind)


def program_state(where: folders.Places, record: relocate.Record) -> dict:
    """Where the program is and belongs, and what an earlier move still needs (see the module doc)."""
    error = record.error
    # A failure about another destination, or about a move no longer needed, is not shown.
    if not (where.elsewhere and error and error.get("to") == str(where.target)):
        error = None
    stale = [e["folder"] for e in relocate.leftover_entries(record, where.program)]
    # "leftover" (the first folder) stays for screens that read one; "leftovers" names every folder still holding
    # old files (fix: a later move overwrote the earlier note).
    return {"folder": str(where.program), "target": str(where.target),
            "found": files.server_exe(where.program).is_file(), "elsewhere": where.elsewhere, "error": error,
            "leftover": stale[0] if stale else None, "leftovers": stale}


def report(model: catalog.Model, where: folders.Places, resources, *, quant_setting: str | None = None,
           version_runner: build.Runner = build.subprocess_runner, drive_info: Callable | None = None,
           record: relocate.Record | None = None) -> dict:
    """The status document (see the module doc); every size in decimal GB, rounded to 0.1."""
    if drive_info is None:
        from hub import storage  # noqa: PLC0415 - Windows device queries, loaded only for a status
        drive_info = storage.drive_info
    ram = resources.free_ram()
    cards = [r for r in resources.free_vram() if r.ok]
    card = max(cards, key=lambda r: r.total or 0, default=None)
    choice = fit.choose(model, ram.total, card.total if card else None)
    exe = files.server_exe(where.program)
    found = build.installed_build(exe, version_runner)

    def folder_of(quant: catalog.Quant) -> Path:
        """Where this quant is, or would be downloaded."""
        return where.holding(model.hf_repo, quant.quant, quant.download_bytes, resources)

    # Every quant's files, read once: the default rule and the rows both need them.
    found_files = {q.quant: files.find(folder_of(q), model.hf_repo, q.quant) for q in model.quants}
    opts = fit.options(model, ram.total, card.total if card else None, ram.free if ram.ok else None,
                       card.free if card is not None else None,
                       {name for name, got in found_files.items() if got.complete})
    # Fix: the default was the best quant for TOTAL memory, which the load then refused for FREE memory.
    # fit.default (the backend's own rule) offers one that loads now, on disk first.
    picked = fit.default(opts)
    chosen = model.quant(quant_setting) if quant_setting else (picked.quant if picked else None)
    folder = folder_of(chosen) if chosen else where.target
    kind, root = _drive(folder, drive_info)
    disk = folders.free_disk(resources, folder)
    quants = []
    for o in opts:
        got = found_files[o.quant.quant]
        # The split shown is the live one when free card memory was read, so the numbers match the load.
        s = o.live or o.plan
        quants.append({"quant": o.quant.quant, "download_gb": o.quant.download_gb, "fits": o.fits,
                       "fits_now": o.fits_now, "need_now_gb": round(o.need_now_bytes / GB, 1),
                       "n_cpu_moe": s.n_cpu_moe, "card_gb": round(s.vram_gb, 1), "ram_need_gb": round(o.plan.ram_need_gb, 1),
                       "small": o.quant.small, "quality": o.quant.quality, "download_verified": o.quant.download_verified,
                       "downloaded": got.complete, "missing": list(got.missing),
                       "chosen": chosen is not None and o.quant.quant == chosen.quant})
    have = files.find(folder, model.hf_repo, chosen.quant) if chosen else None
    # What the download still needs where it would go: nothing once every part is there.
    need = 0
    if chosen is not None and not have.complete:
        need = max(0, chosen.download_bytes - folders.bytes_on_disk(folder, model.hf_repo, chosen.quant)) \
            + folders.DISK_SPARE_BYTES
    if chosen is None:
        step = "no_fit"
    elif found is None:
        step = "install"
    elif not build.new_enough(found, model.min_build):
        step = "upgrade"
    elif not have.complete:
        step = "download"
    else:
        step = "ready"
    # Fix: after Choose Folder… a copy in an older folder was used without a word. The screen says which folder the
    # files are used from when it is not the one new files go to.
    elsewhere = chosen is not None and not model_store.same_folder(folder, where.target)
    return {
        # registry_id lets a screen join this model with the same one listed as an Ollama tag.
        "model": model.id, "registry_id": model.registry_id, "name": model.name, "folder": str(folder), "folder_source": where.source, "next": step,
        # Where new model files go, and whether the chosen quant's files (complete or started) are used from another
        # folder than that one.
        "target": str(where.target), "files_elsewhere": elsewhere,
        "fit_reason": choice.reason,
        "quant": chosen.quant if chosen else None,
        "quant_source": "setting" if quant_setting else "memory",
        "card": {"name": card.target if card else None,
                 "total_gb": round(card.total / GB, 1) if card and card.total else None,
                 "free_gb": round(card.free / GB, 1) if card and card.free is not None else None},
        "ram": {"total_gb": round(ram.total / GB, 1) if ram.total else None,
                "free_gb": round(ram.free / GB, 1) if ram.free is not None else None},
        # "found" tells a missing program from one whose build cannot be read; the screen words them differently.
        "server": {"exe": str(exe), "found": exe.is_file(), "build": found, "min_build": model.min_build,
                   "new_enough": build.new_enough(found, model.min_build)},
        "disk": {"kind": kind, "root": root, "warning": disk_warning(kind),
                 "free_gb": round(disk.free / GB, 1) if disk.free is not None else None,
                 "need_gb": round(need / GB, 1),
                 "enough": need == 0 or bool(disk.ok and disk.free >= need)},
        "quants": quants,
        "program": program_state(where, record or relocate.Record()),
        # Size and free space of the two folders, so Setup > Engine > Folders and disk shows them on each folder's row.
        "folders": _folder_rows.read([("llamacpp_models", folder), ("llamacpp_program", where.program)], resources),
    }

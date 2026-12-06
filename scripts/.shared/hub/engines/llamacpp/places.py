"""Where the llama.cpp server program and the model files go, and where files already on disk are found.

Why: the old default put 30 GB of model files in the hub folder on the
system drive, although the person had already chosen a drive with room for
Ollama's models. Without a folder of its own chosen
(engine setting ``llamacpp_folder``), model files now go into
``SUBFOLDER`` inside the model folder Ollama uses.

* **Chosen folder wins.** With the setting, new model files go there. A chosen
  folder that is an Ollama model folder gets the files in ``SUBFOLDER``, so
  Ollama's own ``blobs``/``manifests`` and a ``models`` store inside it are
  never mixed with them. Any other chosen folder gets the program in its
  ``bin``, so a folder whose ``bin`` (or ``bin.old``) is not llama.cpp, or
  whose ``bin.new`` / ``bin.moving`` was not made by the tool, is refused
  (``refusal``): the install or a move would replace or delete it.
* **Folders that held model files are remembered** (``relocate`` record,
  ``model_folders``: noted at a download, a folder change and a move, never
  at a status read) and searched whatever the setting, so a changed folder
  never hides files already downloaded. A noted folder that is gone or on a
  drive not plugged in is skipped.
* **Without it** the target is ``<Ollama's folder>/SUBFOLDER``; the hub
  folder (the old default) when Ollama's folder is missing, holds a program
  (a file of ours there would block Move Ollama) or sits in a source project.
* **Files already on disk are used where they are:** the old default and the
  subfolder of any other folder Ollama names are searched, so nothing is
  downloaded twice. Model files are never moved.
* **The program belongs in the same folder as new model files.** An install
  goes there. A program installed elsewhere is found (the folder noted by
  ``relocate``, then the earlier places) and used until ``relocate.move``
  brings it over.

Ollama's unused-file tools read only ``blobs`` and the manifest folders, and
whole-folder Delete and Move act only on ``model_store.STORE_PARTS``, so
``SUBFOLDER`` is never listed as unused, deleted or moved by them.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from hub.pc_profile import model_store

from . import files, relocate

# The hub's own folder inside an Ollama model folder; never one of Ollama's store folder names.
SUBFOLDER = "saropa-llamacpp"
# Room kept free on the drive beyond the download itself (one place for the status and the download).
DISK_SPARE_BYTES = 2 * 10 ** 9
# Where the target folder came from; the screens word them.
SOURCE_SETTING = "setting"
SOURCE_OLLAMA = "ollama"
SOURCE_TOOL = "tool"


def ollama_folders() -> list[Path]:
    """The model folder Ollama uses first, then every other folder it names (read only; tests replace this)."""
    from hub.pc_profile import active_store  # noqa: PLC0415 - reads Ollama's own files only
    return [active_store.resolve()[0], *(Path(p) for p in active_store.all_named())]


def free_disk(resources, folder: Path):
    """The free-space reading of the drive of *folder*, read at its nearest existing parent."""
    probe = folder
    # The folder is made by the download, so it may not exist yet.
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    return resources.free_disk(probe)


def bytes_on_disk(folder: Path, hf_repo: str, quant: str) -> int:
    """Bytes of *quant* already under *folder*, finished files and ``.part`` downloads alike."""
    root = files.repo_folder(folder, hf_repo)
    if not root.is_dir():
        return 0
    total = 0
    for path in list(root.glob("*")) + list(root.glob("*/*")):
        # A stopped download keeps its name plus .part; both count as already fetched.
        name = path.name.removesuffix(".part")
        if path.is_file() and files.matches_quant(name, quant):
            total += path.stat().st_size
    return total


@dataclass(frozen=True)
class Places:
    """The resolved folders (see the module doc).

    Fields:
        target: where a new download goes.
        source: why: ``SOURCE_SETTING``, ``SOURCE_OLLAMA`` or ``SOURCE_TOOL``.
        program: the folder whose ``bin`` holds the server now; the target when none is installed.
        others: further folders searched for model files already on disk.
    """

    target: Path
    source: str
    program: Path
    others: tuple[Path, ...] = ()

    @property
    def elsewhere(self) -> bool:
        """True when a program is installed outside the folder it belongs in."""
        return not model_store.same_folder(self.program, self.target) and files.server_exe(self.program).is_file()

    def holding(self, hf_repo: str, quant: str, size_bytes: int, resources) -> Path:
        """The folder *quant* is loaded from or downloaded into.

        A complete copy wins wherever it is. Else a started download is
        continued where it is, if that drive still has room for the rest (the
        largest first). Else the target.
        """
        every = (self.target, *self.others)
        for folder in every:
            if files.find(folder, hf_repo, quant).complete:
                return folder
        started = [(bytes_on_disk(folder, hf_repo, quant), folder) for folder in every]
        for have, folder in sorted((s for s in started if s[0] > 0), key=lambda s: -s[0]):
            if folder == self.target:
                return folder
            disk = free_disk(resources, folder)
            # An old drive without room for the rest would only refuse again: the target is offered instead.
            if disk.ok and disk.free >= max(0, size_bytes - have) + DISK_SPARE_BYTES:
                return folder
        return self.target


def holds_ollama_models(folder: Path) -> bool:
    """True when *folder* (or its ``models`` subfolder) is an Ollama model folder."""
    return model_store.holds_store(folder) or model_store.holds_store(folder / "models")


def _can_share(folder: Path) -> bool:
    """True when the hub may keep its subfolder in Ollama's *folder* by default."""
    # A missing folder (unplugged drive) is never created; program and project folders are left alone.
    return folder.is_dir() and not model_store.holds_program(folder) and not model_store.inside_git_repo(folder)


def _distinct(folders: Iterable[Path], skip: Path) -> tuple[Path, ...]:
    """*folders* without repeats and without *skip*."""
    out: list[Path] = []
    for folder in folders:
        if not model_store.same_folder(folder, skip) and not any(model_store.same_folder(folder, f) for f in out):
            out.append(folder)
    return tuple(out)


def _program_folder(target: Path, record: relocate.Record, earlier: Iterable[Path],
                    last: Callable[[], Iterable[Path]]) -> Path:
    """The folder whose program is used: the target, the noted folder, an earlier place; the target when none has one.

    *last* is asked only when nothing else has a program (it reads Ollama's files).
    """
    lefts = [e["folder"] for e in record.leftovers]
    noted = Path(record.folder) if record.folder else None

    def usable(folder: Path) -> bool:
        """True when *folder* holds a program that is not the remains of a move."""
        # Files a move could not delete are not an install, unless the note says the program is back there.
        left = any(model_store.same_folder(folder, f) for f in lefts)
        if left and not (noted and model_store.same_folder(folder, noted)):
            return False
        return files.server_exe(folder).is_file()

    for folder in (target, *([noted] if noted else []), *earlier):
        if usable(folder):
            return folder
    return next((folder for folder in last() if usable(folder)), target)


def resolve(chosen: str | None, hub_root: Path, ollama: Callable[[], list[Path]] | None = None) -> Places:
    """The folders for the engine setting *chosen* (None: not set) under the hub folder *hub_root*."""
    default = files.default_folder(hub_root)
    record = relocate.load(hub_root)

    def named_folders() -> list[Path]:
        """The folders Ollama names, the one it uses first."""
        return [Path(p) for p in (ollama or ollama_folders)() if p]

    # Fix: after a folder change (the chosen one, or Ollama's), files already downloaded were not found and the
    # whole download was offered again. Every folder that held them is noted and searched.
    # Fix: a noted folder that was removed, or is on a drive not plugged in, is skipped (nothing is written here).
    remembered = [Path(p) for p in relocate.present_model_folders(record)]
    if chosen:
        picked = Path(chosen)
        nested = holds_ollama_models(picked)
        target = picked / SUBFOLDER if nested else picked
        program = _program_folder(target, record, (picked, default),
                                  lambda: [p / SUBFOLDER for p in named_folders()])
        # Files an earlier version put straight into a chosen Ollama folder are still found.
        return Places(target, SOURCE_SETTING, program, _distinct([*([picked] if nested else []), *remembered], target))
    named = named_folders()
    shared = named[0] / SUBFOLDER if named and _can_share(named[0]) else None
    target = shared or default
    others = [default, *(p / SUBFOLDER for p in named)]
    program = _program_folder(target, record, others, lambda: ())
    return Places(target, SOURCE_OLLAMA if shared else SOURCE_TOOL, program, _distinct([*others, *remembered], target))


def holding_folders(where: Places, catalog_models, resources) -> list[Path]:
    """The folders that hold model files (complete or started) of any quant of *catalog_models*, to be noted."""
    out: list[Path] = []
    for model in catalog_models:
        for quant in model.quants:
            folder = where.holding(model.hf_repo, quant.quant, quant.download_bytes, resources)
            # Only a folder with bytes on disk is worth remembering; the target alone says nothing yet.
            if bytes_on_disk(folder, model.hf_repo, quant.quant) > 0 and folder not in out:
                out.append(folder)
    return out


def refusal(folder: Path) -> str | None:
    """Why *folder* cannot be chosen for model files (a reason id), or None."""
    # A relative path would resolve against whatever folder the hub was started in.
    if not folder.is_absolute():
        return "relative"
    if not folder.is_dir():
        return "missing"
    # Tens of gigabytes of model files do not belong in a source project.
    if model_store.inside_git_repo(folder):
        return "project"
    # Inside Ollama's blobs or manifests, Ollama and the unused-file check would read our files as theirs.
    for part in (folder, *folder.parents):
        if part.name.lower() in model_store.STORE_PARTS and model_store.holds_store(part.parent):
            return "inside_store"
    # Fix (data loss): llama.cpp installs into the chosen folder's bin (an Ollama folder gets SUBFOLDER instead);
    # a bin of the person's own, or a bin.new / bin.moving the tool did not make, would be replaced or deleted, so
    # such a folder is refused. The folder checked is the one the program would go to.
    target = folder / SUBFOLDER if holds_ollama_models(folder) else folder
    if files.foreign_bin(target) is not None:
        return "foreign_bin"
    return None

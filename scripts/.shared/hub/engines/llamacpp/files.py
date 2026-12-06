"""The hub's llama.cpp folder: the server program and the model files of each quant.

Layout under a llama.cpp folder (which folder holds which part:
``places``)::

    bin/llama-server.exe          the release archive's files, unpacked
    models/<owner>__<repo>/...    the GGUF files as the repository names them
    bin.new/, bin.moving/         staging of an install or a move, marked with ``STAGING_MARKER``

A quant is present when every part of its split file is there: a name such
as ``Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf`` says how many parts exist,
and llama-server opens the rest from the first. A missing part is reported,
because a load would fail on it after minutes of reading.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import build

_PART = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.IGNORECASE)
# The staging folders beside ``bin``: the install unpacks into the first, a move copies into the second.
STAGING_NEW = "bin.new"
STAGING_MOVING = "bin.moving"
STAGING_NAMES = (STAGING_NEW, STAGING_MOVING)
# The file the tool writes into each staging folder it makes, so a person's folder of the same name is never deleted.
STAGING_MARKER = ".saropa-llamacpp-staging"


@dataclass(frozen=True)
class QuantFiles:
    """The files of one quant: the first part (what ``-m`` names), every part, and missing part names."""

    first: Path | None
    parts: tuple[Path, ...]
    missing: tuple[str, ...]

    @property
    def complete(self) -> bool:
        """True when the first part and every other part are on disk."""
        return self.first is not None and not self.missing

    @property
    def size_bytes(self) -> int:
        """The size of the parts on disk."""
        return sum(p.stat().st_size for p in self.parts if p.is_file())


def default_folder(hub_root: Path) -> Path:
    """The tool's own llama.cpp folder: the server program, and model files when Ollama's folder cannot be shared."""
    return hub_root / "llamacpp"


def server_exe(folder: Path) -> Path:
    """Where the server program sits in *folder*."""
    return folder / "bin" / build.exe_name()


def _llamacpp_or_empty(path: Path) -> bool:
    """True when *path* is a folder the hub may replace: empty, or holding the llama-server program at its top."""
    try:
        return path.is_dir() and ((path / build.exe_name()).is_file() or not any(path.iterdir()))
    except OSError:
        # An unreadable folder cannot be vouched for, so it is never replaced.
        return False


def mark_staging(path: Path) -> None:
    """Make *path* (a new, empty staging folder) and write the marker that says the tool made it.

    Why: ``bin.new`` and ``bin.moving`` are cleared before each install or move. Only a folder carrying the marker
    is the tool's own; a person's folder of the same name is refused, never deleted (``staging_is_ours``).
    """
    path.mkdir(parents=True)
    (path / STAGING_MARKER).write_text("Made by Saropa Translate while installing or moving llama.cpp.\n",
                                       encoding="utf-8")


def unmark(path: Path) -> None:
    """Remove the staging marker from *path* (the folder has become ``bin``); a marker that stays is harmless."""
    try:
        (path / STAGING_MARKER).unlink(missing_ok=True)
    except OSError:
        # Held open or protected: one small text file in bin changes nothing about the program.
        pass


def staging_is_ours(path: Path) -> bool:
    """True when the staging folder *path* may be deleted: missing, empty, or carrying the tool's marker.

    Fix (data loss): a ``bin.new`` or ``bin.moving`` in a chosen folder was deleted whoever made it. An empty folder
    holds nothing to lose (a stop between making the folder and writing the marker leaves one), so it counts as free.
    """
    if not (path.exists() or path.is_symlink()):
        return True
    # A link or a file of that name is never the tool's staging folder.
    if path.is_symlink() or not path.is_dir():
        return False
    try:
        return (path / STAGING_MARKER).is_file() or not any(path.iterdir())
    except OSError:
        # An unreadable folder cannot be vouched for, so it is never deleted.
        return False


def foreign_bin(folder: Path) -> Path | None:
    """The ``bin``, ``bin.old``, ``bin.new`` or ``bin.moving`` in *folder* that is not the tool's, or None.

    Fix (data loss): an install renamed ``bin`` to ``bin.old`` and deleted it, so a person's own ``bin`` folder in a
    folder chosen with Choose Folder was removed. An install and a folder choice now refuse while one is there.
    ``bin.old`` is checked too: the install deletes it before the swap.
    Fix (data loss): ``bin.new`` (install) and ``bin.moving`` (move) are cleared before use; one the tool did not
    make (no marker, not empty) is refused too.
    """
    for name in ("bin", "bin.old"):
        path = folder / name
        # A missing entry is free to use; anything else must be an empty folder or a llama.cpp install.
        if (path.exists() or path.is_symlink()) and not _llamacpp_or_empty(path):
            return path
    for name in STAGING_NAMES:
        path = folder / name
        # Staging folders must carry the tool's marker (or be empty) to be cleared.
        if not staging_is_ours(path):
            return path
    return None


def repo_folder(folder: Path, hf_repo: str) -> Path:
    """The model folder of one repository (``owner/name`` becomes ``owner__name``)."""
    return folder / "models" / hf_repo.replace("/", "__")


def matches_quant(name: str, quant: str) -> bool:
    """True when the file *name* is a part of *quant* (``...-UD-IQ4_XS-00001-of-00002.gguf`` or ``...-UD-IQ4_XS.gguf``)."""
    if not name.lower().endswith(".gguf"):
        return False
    stem = _PART.sub("", name)
    stem = stem[:-5] if stem.lower().endswith(".gguf") else stem
    # The quant is the end of the name, after a dash, so UD-IQ2_XS never matches UD-IQ2_XXS.
    return stem.lower().endswith("-" + quant.lower())


def find(folder: Path, hf_repo: str, quant: str) -> QuantFiles:
    """The files of *quant* under the repository's model folder (searched one level of subfolders deep)."""
    root = repo_folder(folder, hf_repo)
    if not root.is_dir():
        return QuantFiles(None, (), ())
    # Repositories put big quants in a subfolder named after the quant; both places are read.
    found = sorted(p for p in list(root.glob("*.gguf")) + list(root.glob("*/*.gguf")) if matches_quant(p.name, quant))
    if not found:
        return QuantFiles(None, (), ())
    whole = [p for p in found if not _PART.search(p.name)]
    # An unsplit file is the whole model.
    if whole:
        return QuantFiles(whole[0], (whole[0],), ())
    first = next((p for p in found if _PART.search(p.name).group(1) == "00001"), None)
    total = int(_PART.search(found[0].name).group(2))
    names = {p.name for p in found}
    template = first or found[0]
    missing = []
    for i in range(1, total + 1):
        want = _PART.sub(f"-{i:05d}-of-{total:05d}.gguf", template.name)
        if want not in names:
            missing.append(want)
    return QuantFiles(first, tuple(found), tuple(missing))

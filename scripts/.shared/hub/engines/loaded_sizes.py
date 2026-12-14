"""Each model's measured size on the graphics card, per model and context size.

The graphics memory check estimated a model's need from its file size, which can be far more than
the loaded model takes. Ollama's loaded-model status (``/api/ps``) says what a loaded model really
holds, so that figure is kept and used. Nothing here loads or runs a model: a size is only ever
read from a model that is already loaded.

Rules:

* only a model **fully** on the card counts (``size_vram == size``); a partly offloaded reading is
  smaller than the real need and is never stored;
* a record belongs to one build of a model (its digest); a model pulled again starts unmeasured;
* when a load admitted by a measured size does not end fully on the card, the size is dropped and
  the estimate applies again. After ``MAX_FAILURES`` such loads of one build and context size, it
  is not measured again, so the check cannot keep swapping between the two figures.

The file is ``<hub root>/engines/loaded_sizes.json``. A damaged or unwritable file means
"unmeasured": it never fails a run or a check.
"""
from __future__ import annotations

import json
from pathlib import Path

from hub.write.atomic import AtomicWriteError, atomic_write_bytes

ENGINES_DIR = "engines"
FILE = "loaded_sizes.json"
SCHEMA = "loaded-sizes.v1"
# One miss can be another program taking memory between the check and the load; two is the figure.
MAX_FAILURES = 2


def _positive(value: object) -> bool:
    """A whole number above zero (bool is not one)."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def full_size(entry: dict) -> int | None:
    """The bytes a ``/api/ps`` entry holds on the card, only when all of the model is there."""
    size, vram = entry.get("size"), entry.get("size_vram")
    return size if _positive(size) and size == vram else None


class LoadedSizes:
    """The measured sizes kept under one hub folder; read from disk on every call."""

    def __init__(self, root: Path | str) -> None:
        """Nothing is read or created until asked."""
        self.path = Path(root) / ENGINES_DIR / FILE

    def _read(self) -> dict:
        """The ``models`` table; empty when there is no usable file."""
        try:
            doc = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        models = doc.get("models") if isinstance(doc, dict) and doc.get("schema") == SCHEMA else None
        return models if isinstance(models, dict) else {}

    def _row(self, models: dict, model: str, digest: str, num_ctx: int) -> dict:
        """The record of one context size, made anew when the model's build changed."""
        held = models.get(model)
        # Another digest is another model under the same name: nothing measured carries over.
        if not isinstance(held, dict) or held.get("digest") != digest or not isinstance(held.get("ctx"), dict):
            held = models[model] = {"digest": digest, "ctx": {}}
        row = held["ctx"].get(str(num_ctx))
        if not isinstance(row, dict):
            row = held["ctx"][str(num_ctx)] = {"bytes": None, "failed": 0}
        return row

    def _write(self, models: dict) -> None:
        """Save the table; a folder that cannot be written leaves the estimate in force."""
        data = json.dumps({"schema": SCHEMA, "models": models}, indent=2, sort_keys=True) + "\n"
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(self.path, data.encode("utf-8"))
        except (OSError, AtomicWriteError):
            pass

    def get(self, model: str, digest: str | None, num_ctx: int) -> int | None:
        """The measured bytes for this build at *num_ctx*, or None when unmeasured."""
        if not digest:
            return None
        row = self._row(self._read(), model, digest, num_ctx)
        value = row.get("bytes")
        return value if _positive(value) else None

    def record(self, model: str, digest: str | None, num_ctx: int, entry: dict) -> None:
        """Keep what the ``/api/ps`` *entry* shows, if it is this build, fully on the card."""
        held = full_size(entry)
        # Without a matching digest the reading cannot be tied to the installed build.
        if held is None or not digest or entry.get("digest") != digest or not _positive(num_ctx):
            return
        models = self._read()
        row = self._row(models, model, digest, num_ctx)
        # The status check repeats every few minutes: an unchanged figure is not rewritten.
        if row.get("bytes") == held or int(row.get("failed") or 0) >= MAX_FAILURES:
            return
        row["bytes"] = held
        self._write(models)

    def offload_usable(self, model: str, digest: str | None) -> bool:
        """True when this build's speed partly on the CPU was measured by the install checks and is usable.

        The owner's gate for ``offload_models``: a listed model skips the pre-load memory check only after
        this holds. The measurement lives beside this file (``install_checks.CheckStore``).
        """
        from hub.engines.install_checks import CheckStore  # noqa: PLC0415 - install_checks imports this module

        return CheckStore(self.path.parents[1]).offload_usable(model, digest)

    def failed(self, model: str, digest: str | None, num_ctx: int) -> None:
        """Drop the figure after a load it admitted did not end fully on the card."""
        if not digest:
            return
        models = self._read()
        row = self._row(models, model, digest, num_ctx)
        row["bytes"], row["failed"] = None, int(row.get("failed") or 0) + 1
        self._write(models)

"""The llama.cpp model list and its model ids (``hub/models/llamacpp_models.json``).

A model id ends with ``@llama.cpp`` (``qwen4-35b-a3b@llama.cpp``). Ollama
names never hold ``@``, so the suffix can never collide with an Ollama tag;
a run, the model table and the step-down list can name either kind, and
``hub.engines.route`` sends each to its own server.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

SUFFIX = "@llama.cpp"
CATALOG_FILE = Path(__file__).resolve().parents[2] / "models" / "llamacpp_models.json"


@dataclass(frozen=True)
class Quant:
    """One quant of a model: sizes in decimal GB and where each number came from."""

    quant: str
    download_gb: float
    backbone_gb: float
    ngram_gb: float
    non_expert_gb: float
    small: bool
    source: str
    # The list's quality note ("unverified" or a guide's figure), shown beside the option as written.
    quality: str = ""
    # True when the download size was checked against the repository's own file list (``download_checked``).
    download_verified: bool = False

    @property
    def download_bytes(self) -> int:
        """The download size in bytes (``download_gb`` is decimal GB)."""
        return int(self.download_gb * 1e9)

    @property
    def experts_gb(self) -> float:
        """The routed experts of every layer: what can sit on the card or in system memory."""
        return max(0.0, self.backbone_gb - self.non_expert_gb)


@dataclass(frozen=True)
class Model:
    """One model the hub runs with llama-server."""

    id: str
    family: str
    registry_id: str
    name: str
    hf_repo: str
    min_build: int
    expert_layers: int
    ngram_tensor: str
    sampling: dict
    quants: tuple[Quant, ...]

    def quant(self, name: str) -> Quant | None:
        """The quant called *name* (case-blind), None when the list has no such quant."""
        wanted = (name or "").lower()
        return next((q for q in self.quants if q.quant.lower() == wanted), None)


def is_llamacpp(model: str | None) -> bool:
    """True when *model* names a llama.cpp model (``...@llama.cpp``), whether or not it is listed."""
    return isinstance(model, str) and model.endswith(SUFFIX)


def _quant(raw: dict) -> Quant:
    """One quant entry; a missing ``small`` means a full-quality quant."""
    return Quant(raw["quant"], float(raw["download_gb"]), float(raw["backbone_gb"]), float(raw["ngram_gb"]),
                 float(raw["non_expert_gb"]), bool(raw.get("small", False)), str(raw.get("source") or ""),
                 str(raw.get("quality") or ""), bool(raw.get("download_checked")))


def parse(data: dict) -> tuple[Model, ...]:
    """The models of a catalog document (tests pass their own)."""
    out = []
    for raw in data.get("models") or []:
        out.append(Model(raw["id"], raw["family"], raw.get("registry_id") or raw["family"], raw["name"],
                         raw["hf_repo"], int(raw["min_build"]), int(raw["expert_layers"]), raw["ngram_tensor"],
                         dict(raw.get("sampling") or {}), tuple(_quant(q) for q in raw.get("quants") or [])))
    return tuple(out)


@lru_cache(maxsize=1)
def models() -> tuple[Model, ...]:
    """The shipped catalog, read once."""
    return parse(safe_read.read_json(CATALOG_FILE, "catalog.models", encoding="utf-8"))


def find(model_id: str, listed: tuple[Model, ...] | None = None) -> Model | None:
    """The catalog entry of *model_id*, None when it is not listed."""
    return next((m for m in (listed if listed is not None else models()) if m.id == model_id), None)

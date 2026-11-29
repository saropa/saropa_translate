"""Per-model prompt adapters (plan 5.9) and the round-1 candidate table (plan 5.7).

E1a builds two adapters: ``qwen_chat`` (candidates A, A0, R) and
``index_translate`` (candidate B). The plan's ``hy_mt2.py`` and
``translategemma.py`` (candidates C, C5, D) are later work; asking for those
candidates fails loudly instead of silently running them with the wrong
prompt format, which is exactly what made the earlier comparison script
unfair to Index-Translate-9B (plan, EARLY TEST E1, prerequisite 3).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from bench.adapters.base import Adapter
from bench.adapters.index_translate import IndexTranslateAdapter
from bench.adapters.qwen_chat import QwenChatAdapter

# Exact Ollama tag for Index-Translate-9B Q4_K_M. Verified 2026-11-29 against
# the GGUF model card, which gives "ollama run hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M"
# and lists the file Index-Translate-9B.Q4_K_M.gguf (5.78 GB). Not yet pulled.
INDEX_TAG = "hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M"


@dataclass(frozen=True)
class Candidate:
    """One round-1 candidate: an Ollama tag, its adapter and its sampling options."""
    id: str
    model: str
    adapter: Adapter
    options: dict = field(default_factory=dict)
    note: str = ""


_QWEN = QwenChatAdapter()
_INDEX = IndexTranslateAdapter()

# Plan 5.7 round 1. Qwen temperature 0.1 matches the 2026-11-29 run so A is
# comparable with it; presence_penalty is sent explicitly so the dry run
# shows it instead of relying on the library default.
CANDIDATES: dict[str, Candidate] = {
    "A": Candidate("A", "qwen3.5:9b", _QWEN, {"temperature": 0.1, "presence_penalty": 1.5},
                   "qwen3.5:9b, presence_penalty 1.5 (library default, sent explicitly)"),
    "A0": Candidate("A0", "qwen3.5:9b", _QWEN, {"temperature": 0.1, "presence_penalty": 0.0},
                    "qwen3.5:9b, presence_penalty 0"),
    "B": Candidate("B", INDEX_TAG, _INDEX, {"temperature": 0.0},
                   "Index-Translate-9B Q4_K_M, card settings: greedy, temperature 0, thinking off"),
    "R": Candidate("R", "qwen3:8b", _QWEN, {"temperature": 0.1},
                   "qwen3:8b, production reference; presence_penalty left at the server default"),
}

# Plan 5.7 names these, but their adapters are not part of E1a.
NOT_BUILT = {
    "C": "Hy-MT2-7B Q4_K_M needs adapters/hy_mt2.py (its structured template)",
    "C5": "Hy-MT2-7B Q5_K_M needs adapters/hy_mt2.py",
    "D": "translategemma:4b needs adapters/translategemma.py (its required message format)",
}


def resolve(ids: list[str]) -> list[Candidate]:
    """Candidates for *ids*; raises ValueError naming unbuilt or unknown IDs."""
    unbuilt = [i for i in ids if i in NOT_BUILT]
    unknown = [i for i in ids if i not in CANDIDATES and i not in NOT_BUILT]
    if unbuilt or unknown:
        parts = [f"{i}: {NOT_BUILT[i]}" for i in unbuilt] + [f"{i}: unknown candidate" for i in unknown]
        raise ValueError("cannot run " + "; ".join(parts) + f". Built in E1a: {', '.join(CANDIDATES)}.")
    return [CANDIDATES[i] for i in ids]

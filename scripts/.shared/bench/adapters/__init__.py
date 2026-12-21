"""Per-model prompt adapters (plan 5.9) and the round-1 candidate table (plan 5.7).

Five adapters: ``qwen_chat`` (candidates A, A0, R, Q4), ``index_translate`` (B),
``hy_mt2`` (C, C0, C5), ``translategemma`` (D) and ``hy_mt3`` (H). Each sends its family's own
documented prompt format; running a model with another family's format is
what made the earlier comparison script unfair to Index-Translate-9B (plan,
EARLY TEST E1, prerequisite 3). Round 1 is A, B and H (D11): C, C0, C5 and
D are built and tested against fakes, and a real run refuses them as "not
pulled" until the owner pulls them.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from bench.adapters.base import Adapter
from bench.adapters.hy_mt2 import HyMt2Adapter
from bench.adapters.hy_mt3 import HyMt3Adapter
from bench.adapters.index_translate import IndexTranslateAdapter
from bench.adapters.qwen_chat import QwenChatAdapter
from bench.adapters.translategemma import TranslateGemmaAdapter
# The sampling each family is rated with lives in the model profiles, shared with the hub run path.
from hub.prompts import profiles

# Exact Ollama tag for Index-Translate-9B Q4_K_M. Verified 2026-11-29 against
# the GGUF model card, which gives "ollama run hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M"
# and lists the file Index-Translate-9B.Q4_K_M.gguf (5.78 GB). Not yet pulled.
INDEX_TAG = "hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M"
# Hy-MT2-7B GGUF tags. Read 2026-11-29 from https://huggingface.co/unsloth/Hy-MT2-7B-GGUF
# (source): quants Q4_K_M 4.62 GB and Q5_K_M 5.37 GB. The tag follows Ollama's
# hf.co syntax; the card says the GGUF needs a llama.cpp kernel from PR 22836,
# so whether the owner's Ollama build loads it is unverified. Not pulled.
HY_MT2_Q4_TAG = "hf.co/unsloth/Hy-MT2-7B-GGUF:Q4_K_M"
HY_MT2_Q5_TAG = "hf.co/unsloth/Hy-MT2-7B-GGUF:Q5_K_M"
# Hy-MT3-7B Q4_K_M from the vendor's own GGUF repository (file Hy-MT3-7B-Q4_K_M.gguf, 5.15 GB, read
# 2026-12-20). Not pulled; loading in Ollama is unverified.
HY_MT3_TAG = "hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M"
# Ollama library tag (plan 5.3: 3.3 GB). Not pulled.
GEMMA_TAG = "translategemma:4b"
# Qwen4-35B-A3B through the hub's own llama.cpp server (plans/history/2026.12/2026.12.13/qwen4_llamacpp_8gb.md).
QWEN4_LLAMACPP_ID = "qwen4-35b-a3b@llama.cpp"
# Hy-MT2 card sampling for the 7B (temperature 0.7, top_p 0.6, top_k 20,
# repetition_penalty 1.05; Ollama's name is repeat_penalty).
HY_MT2_CARD = dict(profiles.HY_MT2.options)
# The Hy-MT3 card gives the 7B the same four values; its own name so a change to one card stays with that model.
HY_MT3_CARD = dict(profiles.HY_MT3.options)


@dataclass(frozen=True)
class Candidate:
    """One round-1 candidate: an Ollama tag, its adapter and its sampling options."""
    id: str
    model: str
    adapter: Adapter
    options: dict = field(default_factory=dict)
    note: str = ""
    # Model registry ID (hub.models, contract C9) the quality records name (C11).
    model_id: str = ""
    # True for a model that runs split across the card and system memory by design (the hub's
    # llama.cpp server): the runner does not skip it for not being fully on the card.
    split: bool = False


_QWEN = QwenChatAdapter()
_INDEX = IndexTranslateAdapter()
_HY = HyMt2Adapter()
_GEMMA = TranslateGemmaAdapter()
_HY3 = HyMt3Adapter()

# Plan 5.7 round 1. Qwen temperature 0.1 matches the 2026-11-29 run so A is
# comparable with it; presence_penalty is sent explicitly so the dry run
# shows it instead of relying on the library default.
CANDIDATES: dict[str, Candidate] = {
    "A": Candidate("A", "qwen3.5:9b", _QWEN, {"temperature": 0.1, "presence_penalty": 1.5},
                   "qwen3.5:9b, presence_penalty 1.5 (library default, sent explicitly)", "qwen3.5"),
    "A0": Candidate("A0", "qwen3.5:9b", _QWEN, {"temperature": 0.1, "presence_penalty": 0.0},
                    "qwen3.5:9b, presence_penalty 0", "qwen3.5"),
    "B": Candidate("B", INDEX_TAG, _INDEX, dict(profiles.INDEX_TRANSLATE.options),
                   "Index-Translate-9B Q4_K_M, card settings: greedy, temperature 0, thinking off",
                   "index-translate-9b"),
    "R": Candidate("R", "qwen3:8b", _QWEN, {"temperature": 0.1},
                   "qwen3:8b, production reference; presence_penalty left at the server default", "qwen3"),
    # Plan 5.7: "card sampling and a temperature-0 variant" for C.
    "C": Candidate("C", HY_MT2_Q4_TAG, _HY, dict(HY_MT2_CARD),
                   "Hy-MT2-7B Q4_K_M, card sampling; no sw", "hy-mt2-7b"),
    "C0": Candidate("C0", HY_MT2_Q4_TAG, _HY, {**HY_MT2_CARD, "temperature": 0.0},
                    "Hy-MT2-7B Q4_K_M, card sampling at temperature 0; no sw", "hy-mt2-7b"),
    "C5": Candidate("C5", HY_MT2_Q5_TAG, _HY, dict(HY_MT2_CARD),
                    "Hy-MT2-7B Q5_K_M, card sampling; no sw", "hy-mt2-7b"),
    "D": Candidate("D", GEMMA_TAG, _GEMMA, {"temperature": 0.0},
                   "translategemma:4b, its required message format, greedy", "translategemma"),
    # The Qwen chat prompt, the model list's own sampling (top_k 20, top_p 0.8, thinking off) and A's
    # temperature, so the two compare. It runs split across card, memory and disk (bench.llamacpp_client).
    "Q4": Candidate("Q4", QWEN4_LLAMACPP_ID, _QWEN, {"temperature": 0.1},
                    "Qwen4-35B-A3B through llama.cpp, split across card and memory, thinking off", "qwen4", split=True),
    # Last in the table: the extension's copy of these IDs keeps the same order.
    "H": Candidate("H", HY_MT3_TAG, _HY3, dict(HY_MT3_CARD),
                   "Hy-MT3-7B Q4_K_M, card sampling, context 8192", "hy-mt3-7b"),
}

# Plan 5.7 names no other round-1 candidate; the table stays for later rounds.
NOT_BUILT: dict[str, str] = {}


def resolve(ids: list[str]) -> list[Candidate]:
    """Candidates for *ids*; raises ValueError naming unbuilt or unknown IDs."""
    unbuilt = [i for i in ids if i in NOT_BUILT]
    unknown = [i for i in ids if i not in CANDIDATES and i not in NOT_BUILT]
    if unbuilt or unknown:
        parts = [f"{i}: {NOT_BUILT[i]}" for i in unbuilt] + [f"{i}: unknown candidate" for i in unknown]
        raise ValueError("cannot run " + "; ".join(parts) + f". Built: {', '.join(CANDIDATES)}.")
    return [CANDIDATES[i] for i in ids]

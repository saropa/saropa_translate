"""The ``llama-server`` command line for one model, quant and split.

Flags and why (every one is in llama.cpp's own help; sources in
``hub/models/llamacpp_models.json``):

* ``-m <first part>``: the other parts of a split file are opened from it.
* ``-ngl 999``: every layer on the card first; the two rules below then take
  parts back off it.
* ``-ot <ngram tensor>=CPU``: the n-gram table stays in the memory-mapped file
  (system memory and disk), never on the card.
* ``--n-cpu-moe N``: the routed experts of the first N layers stay in system
  memory (``hub.engines.llamacpp.fit``).
* ``-fa on -ctk q8_0 -ctv q8_0``: flash attention and an 8-bit context cache
  (half the cache memory).
* ``-c``: the context the run asked for (``num_ctx``); ``-np 1``: one slot,
  because a run sends one request at a time.
* ``--cache-ram 0``: no prompt cache in system memory, so the experts and the
  n-gram table keep that memory on a 32 GB PC. The flag is in the minimum
  build (b12973 ``common/arg.cpp``: "0 - disable").
* ``--jinja``: the model's own chat template, which reads
  ``chat_template_kwargs.enable_thinking`` (thinking off per request).
* ``--host 127.0.0.1 --port``: this PC only (ruling D9), on the hub's port.
* ``--alias``: the name answers carry, the hub's model id.
* ``--moe-cache-mib``: only when the owner set it (``llamacpp_moe_cache_mib``).
  The expert cache is off by default in llama.cpp and published runs disagree
  on whether it helps an 8 GB card, so it is a setting to try, not a default.

Not passed: ``--spec-type`` (the MTP draft head is off unless asked for, so
it takes no card memory), ``--load-mode``/``--lazy-mode`` (memory mapping
is the default; a published test found ``--lazy-mode on`` saved nothing and
doubled the load time), and ``--mmproj`` (no images in translation).
"""
from __future__ import annotations

from pathlib import Path

from . import fit
from .catalog import Model

HOST = "127.0.0.1"


def argv(exe: Path, model: Model, first_part: Path, split: fit.Split, *, port: int, num_ctx: int,
         moe_cache_mib: int | None = None) -> list[str]:
    """The full command line, program first."""
    args = [str(exe), "-m", str(first_part), "--alias", model.id,
            "-ngl", "999", "-ot", f"{model.ngram_tensor}=CPU", "--n-cpu-moe", str(split.n_cpu_moe),
            "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
            "-c", str(int(num_ctx)), "-np", "1", "--cache-ram", "0", "--jinja",
            "--host", HOST, "--port", str(int(port))]
    if moe_cache_mib:
        args += ["--moe-cache-mib", str(int(moe_cache_mib))]
    return args

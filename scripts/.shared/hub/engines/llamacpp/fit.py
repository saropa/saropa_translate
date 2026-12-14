"""Which quant this PC's memory holds, and how many expert layers go to system memory.

The rule (every constant is an estimate, checked against one published measurement):

* The card holds the non-expert part of the model (attention, Gated DeltaNet
  layers, router, shared expert), the context cache and compute buffers
  (``COMPUTE_RESERVE_GB``), and as many layers' routed experts as fit in what
  is left. The other layers' experts stay in system memory: that count is
  ``--n-cpu-moe``.
* System memory holds those experts plus ``RAM_RESERVE_GB`` for Windows, the
  editor and the n-gram table's pages read from disk.
* The n-gram table itself stays on disk (memory-mapped) and is not counted.

Check of the rule against qwen4-local-fit's measured run (UD-IQ2_XXS, 8 GiB
card, 14 GiB usable memory, 13 expert layers on the card, 6.38 GB card peak):
for 13 layers the rule predicts 6.77 GB on the card (0.39 GB over, the safe
side). For that PC it puts 16 layers on the card, needs 12.0 GB of the 15.0 GB
of memory, and refuses the next larger quant (UD-Q2_K_XL needs 16.7 GB).

``choose`` judges total memory (what the PC can ever hold). ``options``
adds the verdict for free memory now, and ``default`` picks the quant used
when the person chose none: one on disk first, else one that loads now
(fix: the choice by total memory offered a UD-IQ4_XS download on a PC with
6 GB free). Free memory under ``need_now`` no longer refuses a load (the
file is memory-mapped; ``backend._check_ram``), so ``fits_now`` says only
whether it runs at full speed now. The split at load time uses free card memory
measured just before the load, so other programs on the card push more
experts to system memory instead of failing the load.
"""
from __future__ import annotations

from dataclasses import dataclass

from .catalog import Model, Quant

# Estimate: the desktop and other programs keep about this much of the card; the guide aims for 7.2-7.5 GB
# used of 8 GB so the compositor does not fail.
DESKTOP_RESERVE_GB = 1.0
# Measured (qwen4-local-fit): all experts in memory at 32K context peaked at 3.73 GB on the card over a
# 2.10 GB non-expert part, so cache plus compute buffers took 1.63 GB; translation contexts are smaller.
COMPUTE_RESERVE_GB = 1.5
# Estimate: Windows, the editor and the n-gram table's cached pages. With 4 GB the measured 14 GiB laptop
# run above fits, and the next larger quant (UD-Q2_K_XL) does not (see the module doc).
RAM_RESERVE_GB = 4.0
# Free card memory is read moments before the load; keep a little back for what changes in between.
LIVE_MARGIN_GB = 0.3
GB = 10 ** 9


@dataclass(frozen=True)
class Split:
    """Where one quant's parts go: expert layers on the card and in memory, and the memory need."""

    quant: Quant
    gpu_layers: int
    n_cpu_moe: int
    vram_gb: float
    ram_need_gb: float


@dataclass(frozen=True)
class Choice:
    """The quant for this PC, or why none fits (``quant`` None, ``reason`` set)."""

    split: Split | None
    reason: str | None = None
    # Every quant with its split, best first, for the setup screen and the plan command.
    all: tuple[tuple[Split, bool], ...] = ()

    @property
    def quant(self) -> Quant | None:
        """The chosen quant, None when none fits."""
        return self.split.quant if self.split is not None else None


def split(model: Model, quant: Quant, card_gb: float, ram_total_gb: float | None = None) -> Split:
    """The split of *quant* when *card_gb* of the card is free for the model.

    ``card_gb`` is either total memory minus ``DESKTOP_RESERVE_GB`` (planning)
    or free memory minus ``LIVE_MARGIN_GB`` (a load).
    """
    layers = max(1, model.expert_layers)
    per_layer = quant.experts_gb / layers
    room = card_gb - quant.non_expert_gb - COMPUTE_RESERVE_GB
    # No room for experts: every layer's experts stay in memory (all-in-memory still runs).
    on_card = 0 if room <= 0 or per_layer <= 0 else min(layers, int(room // per_layer))
    vram = quant.non_expert_gb + COMPUTE_RESERVE_GB + on_card * per_layer
    ram_need = quant.backbone_gb - on_card * per_layer + RAM_RESERVE_GB
    return Split(quant, on_card, layers - on_card, round(vram, 2), round(ram_need, 2))


def fixed_split(model: Model, quant: Quant, n_cpu_moe: int) -> Split:
    """The split with *n_cpu_moe* layers' experts in system memory (the owner's setting, or an out-of-memory retry)."""
    layers = max(1, model.expert_layers)
    in_ram = max(0, min(layers, int(n_cpu_moe)))
    per_layer = quant.experts_gb / layers
    on_card = layers - in_ram
    return Split(quant, on_card, in_ram, round(quant.non_expert_gb + COMPUTE_RESERVE_GB + on_card * per_layer, 2),
                 round(quant.backbone_gb - on_card * per_layer + RAM_RESERVE_GB, 2))


def card_fits(quant: Quant, card_gb: float) -> bool:
    """True when the card holds at least the non-expert part and the compute buffers."""
    return card_gb >= quant.non_expert_gb + COMPUTE_RESERVE_GB


def choose(model: Model, ram_total_bytes: int | None, vram_total_bytes: int | None) -> Choice:
    """The best quant whose split fits this PC's card and memory; a reason when none does.

    Unknown memory refuses (fails closed like the Ollama load check): a
    30 GB download chosen on a guess is what this rule exists to prevent.
    """
    if not vram_total_bytes:
        return Choice(None, "no_card")
    if not ram_total_bytes:
        return Choice(None, "ram_unknown")
    card = vram_total_bytes / GB - DESKTOP_RESERVE_GB
    ram = ram_total_bytes / GB
    rows: list[tuple[Split, bool]] = []
    for quant in model.quants:
        s = split(model, quant, card)
        rows.append((s, card_fits(quant, card) and s.ram_need_gb <= ram))
    best = next((s for s, ok in rows if ok), None)
    if best is not None:
        return Choice(best, None, tuple(rows))
    # Name the side that is short for the smallest quant, the one most likely to fit.
    smallest = rows[-1][0] if rows else None
    reason = "card_too_small" if smallest is not None and not card_fits(smallest.quant, card) else "ram_too_small"
    return Choice(None, reason, tuple(rows))


def live_split(model: Model, quant: Quant, free_vram_bytes: int) -> Split:
    """The split for a load now, from free card memory read just before it."""
    return split(model, quant, free_vram_bytes / GB - LIVE_MARGIN_GB)


def free_ram_need_bytes(s: Split) -> int:
    """Free system memory a load of *s* needs now: its memory need without the reserve.

    The reserve (Windows, the editor) is memory other programs already hold, so a live check compares
    the rest with what is free. One formula for the backend's refusal and the screen's "fits now".
    """
    return int((s.ram_need_gb - RAM_RESERVE_GB) * GB)


@dataclass(frozen=True)
class Option:
    """One quant as the person sees it: does it fit this PC at all, and does it fit right now.

    ``plan`` is the split for the card's total size (what the PC can ever hold); ``live`` is the split
    for the card's free memory now (None when free card memory is unknown). ``fits`` is the total-memory
    verdict; ``fits_now`` compares ``need_now_bytes`` with free system memory now (None when unknown).
    """

    quant: Quant
    plan: Split
    fits: bool
    live: Split | None
    need_now_bytes: int
    fits_now: bool | None
    downloaded: bool = False


def options(model: Model, ram_total_bytes: int | None, vram_total_bytes: int | None,
            ram_free_bytes: int | None = None, vram_free_bytes: int | None = None,
            downloaded: frozenset[str] | set[str] = frozenset()) -> list[Option]:
    """Every quant, best first, with both verdicts; empty when the card or memory total is unknown.

    Why: the quant used to be picked from TOTAL memory and then refused against FREE memory, so the
    default (UD-IQ4_XS, 18.3 GB free needed) could never load on a 27 GB PC with 6 GB free. Both verdicts
    are now made in one place, so the screen, the download offer and the load agree.
    """
    if not vram_total_bytes or not ram_total_bytes:
        return []
    card = vram_total_bytes / GB - DESKTOP_RESERVE_GB
    out: list[Option] = []
    for quant in model.quants:
        plan = split(model, quant, card)
        fits = card_fits(quant, card) and plan.ram_need_gb <= ram_total_bytes / GB
        # The live split follows free card memory; without a reading the planning split stands in.
        live = live_split(model, quant, vram_free_bytes) if vram_free_bytes else None
        need = free_ram_need_bytes(live or plan)
        # Unknown free memory claims nothing: the load still checks it and refuses when short.
        now = None if ram_free_bytes is None else bool(fits and ram_free_bytes >= need)
        out.append(Option(quant, plan, fits, live, need, now, quant.quant in downloaded))
    return out


def default(opts: list[Option]) -> Option | None:
    """The quant used when the person chose none: one on this PC first, then one that can load now.

    Order: on disk and fits now; on disk and fits this PC (it runs, slower while other programs hold
    memory); fits now (download offered); fits this PC. None when nothing fits.

    Fix (owner: Compare Models refused Qwen4): a size on disk that did not fit the free memory of the
    moment lost to a smaller size that was not downloaded, so the screens offered a 20 GB download
    and a comparison refused the model as not downloaded, though its files were on this PC.
    """
    for wanted in (lambda o: o.downloaded and o.fits_now, lambda o: o.downloaded and o.fits,
                   lambda o: o.fits_now, lambda o: o.fits):
        found = next((o for o in opts if wanted(o)), None)
        # The first rule with any match wins; the list is best first, so that is the best such quant.
        if found is not None:
            return found
    return None


def smaller_that_fits_now(opts: list[Option], than: str) -> Option | None:
    """The best quant after *than* in the list that fits free memory now, on disk first; None when none does."""
    names = [o.quant.quant for o in opts]
    # A quant not in the list has no "smaller": every listed one is a candidate then.
    start = names.index(than) + 1 if than in names else 0
    rest = [o for o in opts[start:] if o.fits_now]
    return next((o for o in rest if o.downloaded), None) or (rest[0] if rest else None)

"""Resume an interrupted run from its folder without sending or writing anything twice.

Running again with the same ``--out`` used to resend every request and append
a second row for each. Now the folder is read first:

* a matrix or full request is done when its first answer is stored and either
  passed the hard checks or has its retry stored;
* a failing first answer without a retry still owes the retry only;
* an error row (attempt 0) is removed and its request is sent again;
* a timing group (candidate, slots, repeat) is one measurement: kept when
  recorded without errors, otherwise removed and measured again;
* ``loads.jsonl`` keeps one record per candidate.

A folder that holds another run (different settings or prompts) is refused,
never mixed.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

RESULTS, LOADS, TIMING, META = "results.jsonl", "loads.jsonl", "timing.jsonl", "run_meta.json"
# run_meta.json settings that decide which requests a run holds and what they mean.
SAME_RUN_KEYS = ("round", "set_sha256", "size", "phases", "candidates", "locales", "num_ctx", "modes",
                 "outputs", "slots", "full_combo", "quant")


class ResumeError(ValueError):
    """The output folder holds something this run must not append to."""


def ident(p) -> tuple:
    """Identity of a matrix or full request, as its results.jsonl rows spell it."""
    return (p.candidate.id, p.phase, p.locale, p.row["id"], p.mode, p.output)


def _record_ident(rec: dict) -> tuple:
    """The same identity from a stored row."""
    return tuple(rec.get(k) for k in ("candidate", "phase", "locale", "row_id", "mode", "output"))


@dataclass
class State:
    """What a folder already holds."""
    done: set = field(default_factory=set)
    retry_owed: dict = field(default_factory=dict)
    timing_done: set = field(default_factory=set)
    digests: dict = field(default_factory=dict)

    def is_done(self, p) -> bool:
        """Whether this planned request needs nothing more."""
        if p.phase == "timing":
            return (p.candidate.id, p.slots, p.repeat) in self.timing_done
        return ident(p) in self.done

    def done_per_candidate(self, plan) -> dict[str, int]:
        """Candidate ID to the number of its planned requests already done."""
        return {c.id: sum(self.is_done(p) for p in plan.for_candidate(c)) for c in plan.candidates}


def read_jsonl(path: Path) -> list[dict]:
    """Rows of *path*; a line cut off by a crash is dropped, so its request is redone."""
    if not path.is_file():
        return []
    rows = []
    # Split on newline only: translations may hold other Unicode line breaks.
    for line in path.read_text(encoding="utf-8", errors="replace").split("\n"):
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    """Replace *path* in one step, so an interrupt here cannot lose stored answers."""
    temp = path.with_name(path.name + ".tmp")
    temp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    os.replace(temp, path)


def _kept_results(rows: list[dict]) -> list[dict]:
    """Answers only, one per (request, attempt): error rows go, a repeated row keeps its last copy."""
    kept = {(_record_ident(r), r.get("attempt")): r for r in rows if r.get("attempt", 0) >= 1}
    return list(kept.values())


def _kept_timing(rows: list[dict]) -> list[dict]:
    """Error-free timing groups, one per (candidate, slots, repeat)."""
    kept = {(r.get("candidate"), r.get("slots"), r.get("repeat")): r for r in rows if not r.get("errors")}
    return list(kept.values())


def scan(out_dir: Path, plan) -> State:
    """Read-only look at *out_dir*; raises ResumeError when a stored prompt is not this plan's."""
    out_dir = Path(out_dir)
    state = State()
    answers: dict[tuple, dict[int, dict]] = {}
    for rec in _kept_results(read_jsonl(out_dir / RESULTS)):
        answers.setdefault(_record_ident(rec), {})[rec["attempt"]] = rec
    planned = {ident(p): p for p in plan.requests if p.phase != "timing"}
    for key, attempts in answers.items():
        p, first = planned.get(key), attempts.get(1)
        # A row this plan does not contain, or built from another prompt, means a different run.
        if p is None or first is None or first.get("prompt_hash") != p.built.hash:
            raise ResumeError(f"{out_dir / RESULTS} holds answers from a different run or prompt version; "
                              "use a new --out")
        if first.get("hard") and 2 not in attempts:
            state.retry_owed[key] = first
        else:
            state.done.add(key)
    state.timing_done = {(r.get("candidate"), r.get("slots"), r.get("repeat"))
                         for r in _kept_timing(read_jsonl(out_dir / TIMING))}
    state.digests = {r.get("candidate"): r.get("digest") for r in read_jsonl(out_dir / LOADS)}
    return state


def clean(out_dir: Path) -> None:
    """Drop the rows a resume replaces; does nothing in a new folder."""
    out_dir = Path(out_dir)
    for name, keep in ((RESULTS, _kept_results), (TIMING, _kept_timing)):
        if (out_dir / name).is_file():
            _write_jsonl(out_dir / name, keep(read_jsonl(out_dir / name)))


def put_load(out_dir: Path, record: dict) -> None:
    """Store *record* as its candidate's only load record."""
    path = Path(out_dir) / LOADS
    others = [r for r in read_jsonl(path) if r.get("candidate") != record["candidate"]]
    _write_jsonl(path, others + [record])


def previous_meta(out_dir: Path, meta: dict) -> dict | None:
    """The folder's run_meta.json when this run may continue it, None for a new folder."""
    out_dir = Path(out_dir)
    path = out_dir / META
    if not path.is_file():
        # Answers without their settings cannot be matched to this run.
        if (out_dir / RESULTS).is_file():
            raise ResumeError(f"{out_dir} has {RESULTS} but no {META}; use a new --out")
        return None
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ResumeError(f"{path} is unreadable ({exc}); use a new --out") from exc
    if "rescored" in old:
        raise ResumeError(f"{out_dir} is a re-scored copy, not a run folder; use a new --out")
    # Compared after a JSON round trip, so tuples and lists read the same.
    new = json.loads(json.dumps(meta))
    differs = [k for k in SAME_RUN_KEYS if old.get(k) != new.get(k)]
    if differs:
        raise ResumeError(f"{out_dir} holds a run with different {', '.join(differs)}; "
                          "repeat that run's flags to resume it, or use a new --out")
    return old

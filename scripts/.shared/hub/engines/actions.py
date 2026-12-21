"""The Engines page's clicked actions: download, sample trial and remove (plans/history/2026.12/2026.12.13/engine_upgrade.md B5, B6, B7).

Each one needs the owner's go-ahead for that one run (``hub.engines.gate``):
a download fetches gigabytes, a trial runs a model, a removal deletes a
model from this PC. The Ollama client refuses without a go-ahead and checks
it again before every request, so an agent session never reaches Ollama
here. Make default and Go back only write the model table choice
(``model_settings``) and live in the CLI module.

* **Download** (``pull``): checks free disk space against the registry size
  first, then streams Ollama's progress as events: done of total in GB and
  percent, with the start time. No time estimates. Stopping the process
  stops the download; Ollama keeps the parts, so a later Download resumes.
* **Trial** (``run_trial``): a fixed sample of the benchmark set
  (``bench/sets/round1.jsonl``, five strings each in de, ar, ja and zh by
  default) through the hub's own ladder and hard checks (placeholders, ICU,
  markup, brand names, prompt echo), once with the old model and once with
  the new one. It writes nothing to any project; only its summary is kept in
  the hub folder so the page can offer Make default afterwards.
* **Remove** (``remove``): ``DELETE /api/delete`` for one tag.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from hub import causes
from hub.engines import base as eb
from hub.engines import eventlog
from hub.spans import DEFAULT_DNT, SpanParseError, parse
from hub.validate import HARD, ValidateContext
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

GB = 1_000_000_000
# The benchmark set the trial samples (plan 5.7); scripts/.shared/hub/engines -> repo root.
SAMPLE_SET = Path(__file__).resolve().parents[4] / "bench" / "sets" / "round1.jsonl"
# Page pickers (plan section 11): sample size and languages, with their defaults.
SAMPLE_SIZES = (20, 50, 100)
DEFAULT_SAMPLE_SIZE = 20
# The default sample languages are data, not code: the registry's `trial_locales`.
TRIAL_SCHEMA = "engines-trial.v1"
PULL_SCHEMA = "engines-pull.v1"


class DiskTooSmall(RuntimeError):
    """Free disk space is below the download size; nothing was downloaded."""


def is_version_refusal(text: str | None) -> bool:
    """True when an Ollama error says the server is too old for the model.

    The matcher lives in ``hub.causes`` (one place, standard library only), so the engine pull, the
    Setup download, the old pipeline's automatic pull and the cause classifier all agree on the wording.
    """
    return causes.is_version_refusal(text)


# ---- download ----------------------------------------------------------------------------


@dataclass
class PullProgress:
    """Done of total across the layers Ollama reports, for the progress line.

    Ollama streams one ``total``/``completed`` pair per layer (digest); the
    sum over the layers seen so far is the download's done and total.
    """

    totals: dict[str, int] = field(default_factory=dict)
    done: dict[str, int] = field(default_factory=dict)

    def add(self, event: Mapping) -> None:
        """Take one streamed line into the totals."""
        digest = event.get("digest")
        # Only layer lines carry sizes; "pulling manifest" and "success" do not.
        if digest and isinstance(event.get("total"), int):
            self.totals[digest] = event["total"]
            self.done[digest] = int(event.get("completed") or 0)

    @property
    def total(self) -> int:
        """Bytes of every layer seen so far."""
        return sum(self.totals.values())

    @property
    def completed(self) -> int:
        """Bytes downloaded so far."""
        return sum(self.done.values())

    def percent(self) -> int | None:
        """Whole percent done, None before the first layer line."""
        return int(self.completed * 100 / self.total) if self.total else None

    def text(self) -> str:
        """``2.1 of 6.6 GB, 32%`` (plan section 6); empty before the first layer line."""
        pct = self.percent()
        if pct is None:
            return ""
        return f"{self.completed / GB:.1f} of {self.total / GB:.1f} GB, {pct}%"


def check_disk(need_bytes: int | None, free_bytes: int | None) -> None:
    """Refuse a download that cannot fit; unknown sizes are allowed and reported by the caller."""
    # Both known and too little room: stop before any byte is fetched.
    if need_bytes is not None and free_bytes is not None and free_bytes < need_bytes:
        raise DiskTooSmall(f"needs {need_bytes / GB:.1f} GB, {free_bytes / GB:.1f} GB free")


def pull(client, tag: str, *, need_bytes: int | None, free_bytes: int | None,
         emit: Callable[[dict], None], now: Callable[[], datetime] | None = None) -> dict:
    """Download *tag* through *client* (an ``OllamaClient``), emitting start, progress and done events.

    Progress events are sent when the whole percent or the status text
    changes, so the page's line moves without a flood of identical lines.
    Raises ``DiskTooSmall``, ``OllamaError``, ``OllamaUnavailable`` or
    ``Stalled``; the caller reports them.
    """
    clock = now or (lambda: datetime.now().astimezone())
    check_disk(need_bytes, free_bytes)
    started = clock()
    eventlog.write("engines.pull.start", {"tag": tag, "need_bytes": need_bytes, "free_bytes": free_bytes})
    emit({"schema": PULL_SCHEMA, "event": "start", "tag": tag, "started_at": started.isoformat(timespec="seconds"),
          "started_text": started.strftime("%I:%M %p").lstrip("0"), "need_bytes": need_bytes,
          "free_bytes": free_bytes, "disk_checked": need_bytes is not None and free_bytes is not None})
    progress = PullProgress()
    last: tuple | None = None
    for event in client.pull_stream(tag):
        progress.add(event)
        key = (event.get("status"), progress.percent())
        # Same status and same whole percent as the last line: nothing new to show.
        if key == last:
            continue
        last = key
        emit({"schema": PULL_SCHEMA, "event": "progress", "tag": tag, "status": event.get("status"),
              "done_bytes": progress.completed, "total_bytes": progress.total, "percent": progress.percent(),
              "text": progress.text()})
    finished = clock()
    summary = {"schema": PULL_SCHEMA, "event": "done", "tag": tag, "total_bytes": progress.total,
               "started_at": started.isoformat(timespec="seconds"), "finished_at": finished.isoformat(timespec="seconds")}
    eventlog.write("engines.pull.done", {"tag": tag, "total_bytes": progress.total})
    emit(summary)
    return summary


# ---- sample trial ------------------------------------------------------------------------


def load_sample(path: Path = SAMPLE_SET) -> list[dict]:
    """The benchmark rows the trial may use (the plan 5.7 60-row subset, in file order)."""
    rows = []
    for line in safe_read.read_text(Path(path), "actions.load_sample", encoding="utf-8").splitlines():
        # Blank lines separate nothing; skip them.
        if not line.strip():
            continue
        row = safe_read.loads(line, "actions.load_sample")
        if row.get("subset") and row.get("english"):
            rows.append(row)
    return rows


def pick_sample(rows: Sequence[dict], size: int, locales: Sequence[str]) -> list[tuple[dict, str]]:
    """``(row, locale)`` pairs: *size* split evenly over *locales*, the same strings in each.

    Evenly spaced and deterministic, like the benchmark's small comparison,
    so every category is represented and old and new see the same strings.
    """
    if not locales:
        raise ValueError("a trial needs at least one language")
    per = max(1, size // len(locales))
    chosen = list(rows) if len(rows) <= per else [rows[i * len(rows) // per] for i in range(per)]
    return [(row, locale) for locale in locales for row in chosen]


def _request(row: dict, locale: str, model: str, settings) -> eb.TranslateRequest:
    """The C7 request for one sample string, built the way a project run builds one."""
    from hub.translate import ladder  # noqa: PLC0415 - the run machinery, loaded on use

    # ICU strings need the ARB profile to be read as ICU; the rest use the generic one.
    profile = "arb" if row.get("icu") else "generic"
    parsed = parse(row["english"], profile, DEFAULT_DNT)
    vctx = ValidateContext(locale=locale, profile=profile, dnt_terms=DEFAULT_DNT)
    options = {"num_ctx": settings.num_ctx, "temperature": settings.temperature, "seed": settings.seed}
    context = {"where": row.get("context") or ""}
    return ladder.request_for(row["english"], parsed, locale, model=model, plan=settings.plan_for(model),
                              options=options, context={k: v for k, v in context.items() if v},
                              validate_ctx=vctx)


def _one_model(model: str, pairs: Sequence[tuple[dict, str]], backend, settings) -> dict:
    """Run every sample string through *model*; returns the per-string results and counts."""
    from hub.translate.ladder import LadderEngine  # noqa: PLC0415

    prepare = getattr(backend, "prepare", None)
    # The real backend loads the model and checks it is fully on the card; the fake has nothing to load.
    if prepare is not None:
        prepare(model, settings.num_ctx_for(model), settings.keep_alive)
    engine = LadderEngine(backend, retry_temperature=settings.retry_temperature, split_chars=settings.split_chars,
                          keep_alive=settings.keep_alive)
    results = []
    counts = {"passed": 0, "failed": 0, "not_run": 0}
    stopped = None
    try:
        for row, locale in pairs:
            # After a transient stop (server gone, timeout) the rest is not run, not failed.
            if stopped:
                results.append({"id": row["id"], "locale": locale, "english": row["english"], "status": "not_run",
                                "value": None, "reason": stopped, "hard": []})
                counts["not_run"] += 1
                continue
            try:
                req = _request(row, locale, model, settings)
            except SpanParseError as exc:
                # An English string the hub cannot parse is a sample defect, not the model's.
                results.append({"id": row["id"], "locale": locale, "english": row["english"], "status": "not_run",
                                "value": None, "reason": f"parse: {exc}", "hard": []})
                counts["not_run"] += 1
                continue
            res = engine.translate(req)
            if res.status == eb.TRANSIENT:
                stopped = res.reason or "transient"
                results.append({"id": row["id"], "locale": locale, "english": row["english"], "status": "not_run",
                                "value": None, "reason": stopped, "hard": []})
                counts["not_run"] += 1
                continue
            passed = res.status == eb.OK
            counts["passed" if passed else "failed"] += 1
            results.append({"id": row["id"], "locale": locale, "english": row["english"],
                            "status": "passed" if passed else "failed", "value": res.value, "reason": res.reason,
                            "hard": sorted({f.check_id for f in res.findings if f.severity == HARD})})
    finally:
        finish = getattr(backend, "finish", None)
        # Unload at the end (plan 5.6), even when a string raised.
        if finish is not None:
            finish()
    return {"tag": model, **counts, "total": len(pairs), "stopped": stopped, "results": results}


def run_trial(old: str, new: str, *, backend_for: Callable[[str], object], settings,
              pairs: Sequence[tuple[dict, str]], now: datetime | None = None) -> dict:
    """Old against new on the same sample; returns the trial record (also logged). Writes no project file."""
    now = now or datetime.now().astimezone()
    eventlog.write("engines.trial.start", {"old": old, "new": new, "strings": len(pairs)})
    old_run = _one_model(old, pairs, backend_for(old), settings)
    new_run = _one_model(new, pairs, backend_for(new), settings)
    record = {"schema": TRIAL_SCHEMA, "ran_at": now.isoformat(timespec="seconds"),
              "locales": sorted({loc for _row, loc in pairs}), "strings": len(pairs),
              "old": {k: v for k, v in old_run.items() if k != "results"},
              "new": {k: v for k, v in new_run.items() if k != "results"},
              "side_by_side": [{"id": o["id"], "locale": o["locale"], "english": o["english"],
                                "old": {"status": o["status"], "value": o["value"], "hard": o["hard"]},
                                "new": {"status": n["status"], "value": n["value"], "hard": n["hard"]}}
                               for o, n in zip(old_run["results"], new_run["results"])]}
    eventlog.write("engines.trial.done", {"old": old, "new": new, "old_passed": old_run["passed"],
                                          "new_passed": new_run["passed"], "strings": len(pairs)})
    return record


# ---- remove ------------------------------------------------------------------------------


def remove(client, tag: str, *, refuse: Iterable[str]) -> None:
    """Delete *tag* from this PC; refuses a tag in *refuse* (the current default)."""
    # The model in use is never removed: the next run would have nothing to load.
    if tag.lower() in {r.lower() for r in refuse if r}:
        raise PermissionError(f"{tag} is the default model; make another model the default first")
    client.delete(tag)
    eventlog.write("engines.remove", {"tag": tag})

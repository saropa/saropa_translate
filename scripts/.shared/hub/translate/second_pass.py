"""The bookkeeping of a run's second tries (``second_tries``), for ``hub.cli.run``.

A run visits its models one after another. In each model's turn the texts its main pass just refused, and the
held texts the plan marked for a second try, are asked again while that model is still loaded. What that does not
close waits for the other model its language's settings name, and is asked in that model's turn. A model that had
its turn is never loaded again: its waiting texts keep the open try for the next run.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace

from . import runner, second_tries
from .parking import newest_parks

Key = tuple[str, str, str]
CLOSED = (runner.WRITTEN, runner.UNCHANGED)


def key_of(item: runner.WorkItem) -> Key:
    """The text an item is about, as the park store keys it."""
    return (item.ref.path, item.key, item.locale)


@dataclass
class SecondPass:
    """What one run still has to try again, and what the tries closed."""

    plan: runner.RunPlan
    run_id: str
    digest_of: Callable[[str], str | None]
    # How many more held texts may join under --limit; None: no limit. Asked each time, since the run changes it.
    room: Callable[[], int | None]
    # The models still to visit, the one under way not included.
    queue: list[str] = field(default_factory=list)
    # Models a load was asked for in this run: each at most once.
    loaded: set[str] = field(default_factory=set)
    waiting: dict[str, list[runner.WorkItem]] = field(default_factory=dict)
    # Texts whose outcome the progress count already has; a later try of one never counts it twice.
    seen: set[Key] = field(default_factory=set)
    tried: set[Key] = field(default_factory=set)
    closed: set[Key] = field(default_factory=set)
    # Texts already counted as held back whose try a pause or stop left unsent; the paused line counts them as left.
    unsent: set[Key] = field(default_factory=set)
    # Held texts this run took on for the other-model try; they count against the limit like released ones.
    joined: int = 0
    _offered: set[Key] = field(default_factory=set)

    @classmethod
    def start(cls, plan: runner.RunPlan, run_id: str, digest_of, room) -> SecondPass:
        """The pass of one run, its models in order: one that may be asked to help another comes last."""
        models = {i.request.model for i in plan.items} | {work.request.model for work, _digest in plan.held_work}
        helpers: set[str] = set()
        if plan.other_models is not None:
            pairs = {(i.locale, i.request.model) for i in [*plan.items, *(work for work, _digest in plan.held_work)]}
            helpers = {tag for locale, model in pairs for tag in plan.other_models(locale, model)}
        return cls(plan, run_id, digest_of, room, queue=sorted(models, key=lambda m: (m in helpers, m)))

    def refused(self, report: runner.RunReport, model: str) -> list[runner.WorkItem]:
        """The texts of the main pass just finished that *model* answered and the checks refused, as first tries."""
        parked = [item for item, outcome, _detail in report.outcomes if outcome == runner.PARKED]
        if not parked:
            return []
        parks = newest_parks(self.plan.project.root)
        out = []
        for item in parked:
            park = parks.get(key_of(item))
            # Only this run's own park of this model: a remembered answer of another model is not its request.
            if park and park.get("run_id") == self.run_id and park.get("model") == model \
                    and not second_tries.context_used(park):
                out.append(replace(item, second_try=second_tries.SecondTry(second_tries.CONTEXT, park)))
        return out

    def merge(self, report: runner.RunReport, second: runner.RunReport,
              before: set[Key]) -> list[tuple[runner.WorkItem, str]]:
        """Add the tries' outcomes to *report*, one outcome per text.

        *before* holds the texts counted before these tries. A try that closes a text replaces its refusal; one
        that fails leaves it. Returns the texts closed here that an earlier model's turn already counted as
        refused, so the caller can correct those counts.
        """
        at = {key_of(item): n for n, (item, _outcome, _detail) in enumerate(report.outcomes)}
        corrected = []
        for item, outcome, detail in second.outcomes:
            key = key_of(item)
            if outcome != runner.NOT_SENT:
                self.tried.add(key)
            elif key in at or key in before:
                self.unsent.add(key)
            if outcome in CLOSED:
                self.closed.add(key)
            if key in at:
                if outcome in CLOSED:
                    report.outcomes[at[key]] = (item, outcome, detail)
            elif key in before:
                if outcome in CLOSED:
                    corrected.append((item, outcome))
            else:
                report.outcomes.append((item, outcome, detail))
        report.stopped = report.stopped or second.stopped
        report.restored = (*report.restored, *second.restored)
        self._drop_closed()
        return corrected

    def _drop_closed(self) -> None:
        """Take closed texts off the plan's held list, so the run reports as held only what stayed held."""
        plan = self.plan
        kept = [(row, work) for row, work in zip(plan.held, plan.held_work) if key_of(work[0]) not in self.closed]
        if len(kept) == len(plan.held):
            return
        plan.held, plan.held_work = [row for row, _work in kept], [work for _row, work in kept]
        plan.skipped[runner.HELD_SHARED] = len(kept)
        if not kept:
            plan.skipped.pop(runner.HELD_SHARED)

    def pass_on(self, model: str, items: list[runner.WorkItem]) -> None:
        """Queue for another installed model what *model* could not close: *items*, and its held texts.

        Nothing happens when the settings name no other model, or none of them is installed.
        """
        if self.plan.other_models is None:
            return
        held = [work for work, _digest in self.plan.held_work if work.request.model == model]
        todo = [(item, False) for item in items] + [(work, True) for work in held]
        todo = [(item, is_held, others) for item, is_held in todo
                if key_of(item) not in self._offered and (others := self.plan.other_models(item.locale, model))]
        if not todo:
            return
        # Read again: the first try's record is part of the park now.
        parks = newest_parks(self.plan.project.root)
        for item, is_held, others in todo:
            park = parks.get(key_of(item))
            # A text whose first try was not recorded (it changed meanwhile) starts over in the next run.
            if not park or not second_tries.context_used(park):
                continue
            tag = second_tries.other_model(park, others, self.digest_of)
            if tag is None or tag in self.loaded:
                continue
            if is_held and not self._join(item):
                continue
            self._offered.add(key_of(item))
            self.waiting.setdefault(tag, []).append(
                replace(item, second_try=second_tries.SecondTry(second_tries.OTHER_MODEL, park)))
            if tag not in self.queue:
                self.queue.append(tag)

    def _join(self, item: runner.WorkItem) -> bool:
        """True when a held text may join this run under --limit and --per-language (counted here)."""
        plan, room = self.plan, self.room()
        if room is not None and room <= 0:
            return False
        if plan.per_language is not None and plan.taken.get(item.locale, 0) >= plan.per_language:
            return False
        plan.taken[item.locale] = plan.taken.get(item.locale, 0) + 1
        self.joined += 1
        return True

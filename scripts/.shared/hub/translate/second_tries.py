"""Second tries: a text the run could not finish is asked again in another way before it is left for a person.

Owner decision (2027-01-02): a text whose request gives the same refused answer every time went straight to
``next.by_hand``, so a person had to export it, ask an AI and import the answer. A run now tries such a text
again by itself, each try once:

1. ``CONTEXT``: the same model, asked differently. The request carries more nearby trusted translations, names
   what was wrong with the last answer, and uses another fixed seed and the retry temperature.
2. ``OTHER_MODEL``: that same richer request to another model the settings already name for the language
   (``engine.settings.other_models``), only when it is installed.

Every answer goes through the normal checks and write path. A failed try is recorded with the text: the newest
park is appended again unchanged, with the try added to its ``tries`` list (``ParkingLot.record_try``). The park is
about one English, one model and one prompt version (``runner.held_reason``), so a change of any of them makes a new
park with no tries, and both tries are allowed again. A park from before the field reads as not tried yet.

This module decides and builds; it contacts nothing. ``hub.cli.run`` sends the tries after each model's main pass.
"""
from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from hub.engines import base as eb
from hub.memory._common import utc_now
from hub.prompts import builder
from hub.validate import Finding

from .parking import tries_of

# The try ids. Stable: stored in park records and compared as they are; never reworded.
CONTEXT, OTHER_MODEL = "context", "other_model"
# What a run does with one text (``runner.next_action``): the normal request, the first second try, or nothing.
MAIN, HELD = "main", "held"
# Key of a try in a holding row's ``commit_extra``, so an answer judged later still knows which try made it.
EXTRA_KEY = "second_try"
# Added to the configured seed. Fixed, so a try is repeatable; another number, so the sampling differs.
SEED_STEP = 1


@dataclass(frozen=True)
class SecondTry:
    """Which try a work item is, and the park it tries to close."""

    id: str
    park: Mapping = field(default_factory=dict)

    def as_extra(self) -> dict:
        """The JSON form kept in a holding row."""
        return {"id": self.id, "park": dict(self.park)}


def context_used(park: Mapping) -> bool:
    """True when the same-model try was already made for this park."""
    return any(one.get("id") == CONTEXT for one in tries_of(park))


def other_used(park: Mapping, model: str, digest: str | None) -> bool:
    """True when *model* already had its try for this park.

    Another build under the same tag (both digests known and different) is another model, as in ``held_reason``.
    """
    return any(one.get("id") == OTHER_MODEL and one.get("model") == model
               and not (digest and one.get("model_digest") and one["model_digest"] != digest)
               for one in tries_of(park))


def entry(try_id: str, *, model: str | None, model_digest: str | None, prompt_version: str, run_id: str,
          reason: str | None) -> dict:
    """One item of a park's ``tries`` list."""
    return {"id": try_id, "time": utc_now(), "model": model, "model_digest": model_digest or None,
            "prompt_version": prompt_version, "run_id": run_id, "reason": reason}


def still_same(item, loaded: str, digest: str | None):
    """*item* as a second try only while the model that loaded is the one that gave the refused answer.

    Another model (a step-down) or another build of it has not seen the normal request, so the text is sent
    normally instead, as ``runner.release_held`` does for a held text.
    """
    chance = item.second_try
    if chance is None:
        return item
    parked = chance.park.get("model_digest")
    if loaded != item.request.model or (digest and parked and digest != parked):
        return dataclasses.replace(item, second_try=None)
    return item


def _findings(park: Mapping) -> tuple[Finding, ...]:
    """The park's findings as objects; one from an older check list that no longer exists is left out."""
    out = []
    for row in park.get("findings") or []:
        try:
            out.append(Finding(row["check_id"], row["severity"], row.get("detail") or "", row.get("span_kind"),
                               row.get("expected"), row.get("actual"), tuple(row.get("branch") or ())))
        except (KeyError, TypeError, ValueError, AttributeError):
            # A renamed or damaged finding cannot be named to the model; the try still differs without it.
            continue
    return tuple(out)


def _problems(park: Mapping) -> tuple[str, ...]:
    """The format problem codes of the refused answer, an English copy included."""
    codes = [c for c in str(park.get("problems") or "").split(",") if c]
    # The whole-string English copy is a park reason of its own, with no problem code beside it.
    if park.get("reason") == builder.ENGLISH_COPY and builder.ENGLISH_COPY not in codes:
        codes.append(builder.ENGLISH_COPY)
    return tuple(codes)


def prepared(item, settings, pool=None):
    """*item* with the different request of its try; an item that is no second try is returned unchanged.

    Called last, after the item was moved onto the loaded model (``loading.retarget``). *pool* is the plan's
    nearby texts, None when the project turned them off: the request then goes without them, as the owner chose.
    """
    chance = item.second_try
    if chance is None:
        return item
    req = item.request
    options = dict(req.options)
    options["seed"] = int(options.get("seed", settings.seed)) + SEED_STEP
    options["temperature"] = max(float(options.get("temperature", 0.0)), float(settings.retry_temperature))
    references = (pool.references(item.resource_name, item.key, item.locale, wide=True) if pool is not None
                  else req.references)
    prior = eb.PriorAnswer(_findings(chance.park), _problems(chance.park))
    return dataclasses.replace(item, request=dataclasses.replace(req, options=options, references=references,
                                                                 prior=prior))


def other_model(park: Mapping, candidates, digest_of: Callable[[str], str | None]) -> str | None:
    """The one other model to ask for this park: the first installed of *candidates*, or None.

    Installed means the backend reports a digest for it (the local model list a load reads anyway). Only the
    first installed one counts: when it had its try, the text's tries are used up.
    """
    for tag in candidates:
        digest = digest_of(tag)
        if digest:
            return None if other_used(park, tag, digest) else tag
    return None

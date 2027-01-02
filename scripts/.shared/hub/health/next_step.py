"""What closes each text that is left, so "left" splits into parts that add up to it exactly.

Owner report (2027-01-02): "The app says 1800 open issues but only 45 problems and 450 to translate." All three
were right, but each counted something else and nothing said where the rest was. Every text left (missing, or
translated and failing a must-pass check) is now in exactly one of these:

* ``translate``: the next translation run takes it, a held text with a second try left included;
* ``rules``: the spelling and word rules write it, no model (regional English, region versions of a language);
* ``by_hand``: no run and no rule takes it (an answer held back whose second tries are used up, a blocked or approved text, a part of a sentence
  that cannot be translated alone), so it is for an AI or for Edit.

``translate`` is decided by the run's own rule (``runner.skip_reason``, ``runner.next_action``), never by a copy,
so the Translate button and this count cannot disagree about the same files.
"""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from types import SimpleNamespace

from hub.audit.levels import work_level
from hub.memory import levels as lv
from hub.memory._common import StringId

TRANSLATE, RULES, BY_HAND = "translate", "rules", "by_hand"
STEPS = (TRANSLATE, RULES, BY_HAND)


def empty() -> dict[str, int]:
    """No text in any step."""
    return dict.fromkeys(STEPS, 0)


class Router:
    """Answers which step closes a text of one project; reads the level history and the held answers once."""

    def __init__(self, root: Path, config, hub: Path | None) -> None:
        """Raises StoreReadError when the level history is damaged: the run's own plan stops there too."""
        # Loaded on use: the translation layer reads the audit package, which the check is part of.
        from hub.engines import settings as engine_settings  # noqa: PLC0415
        from hub.translate import runner, second_tries  # noqa: PLC0415
        from hub.translate.parking import newest_parks  # noqa: PLC0415
        from hub.variants import varieties  # noqa: PLC0415
        from hub.variants.generate import rule_made_locales  # noqa: PLC0415

        self._runner, self._config, self._held = runner, config, second_tries.HELD
        self._skip = {*rule_made_locales(config), *varieties.engine_skip_pairs(config)}
        history: dict[StringId, list[dict]] = {}
        for record in lv.LevelStore.for_project(Path(root)).records():
            history.setdefault(StringId.of(record), []).append(record)
        # An undone history is back where nothing was recorded (lv.net_history).
        self._levels = {sid: records[-1]["level_to"] for sid, records in history.items() if lv.net_history(records)}
        self._parks = newest_parks(Path(root))
        self._model_of = lambda locale: engine_settings.model_for(
            engine_settings.load(hub), locale, Path(hub) / "models") if hub is not None else None
        self._models: dict[str, str | None] = {}

    def _model(self, locale: str) -> str | None:
        """The model a run uses for *locale*, asked once; None when none is chosen (then nothing is held)."""
        if locale not in self._models:
            try:
                self._models[locale] = self._model_of(locale)
            except (OSError, ValueError):
                # Damaged engine settings are their own warning on Setup; the texts still count as to translate.
                self._models[locale] = None
        return self._models[locale]

    def step(self, resource_name: str, path: str, locale: str, key: str, english: str, *, missing: bool) -> str:
        """The step that closes one text left; *missing* is False for a broken one."""
        recorded = self._levels.get(StringId(path, key, locale))
        # The levels ``audit.levels`` gives the same text, then the one a run reads (work_level).
        if missing:
            level = recorded if recorded == "blocked" else "missing"
        else:
            level = work_level(recorded or "failed", ("broken",))
        row = SimpleNamespace(level=level, locale=locale, resource_name=resource_name, key=key, english=english)
        if self._runner.skip_reason(row, set(self._runner.DEFAULT_LEVELS), self._skip, self._config):
            return BY_HAND
        park = self._parks.get((path, key, locale))
        # Only a text with a held answer needs the model: the hold is for one model's answer.
        if park is not None and (model := self._model(locale)) and self._runner.next_action(
                park, english, model, has_brand=self._runner.brand_probe(self._config, english)) == self._held:
            return BY_HAND
        return TRANSLATE


def split(router: Router, pairs: Iterable) -> tuple[dict[str, dict[str, int]], dict[tuple[str, str, str], str]]:
    """``(per language {step: texts}, step of each text left)`` of the judged files *pairs*.

    The second part is keyed by (language file, language, text ID), as a problem row names its text, so a row and
    its count come from one answer.
    """
    from .document import left_of  # noqa: PLC0415 - document reads this module's names

    counts: dict[str, dict[str, int]] = {}
    steps: dict[tuple[str, str, str], str] = {}
    for pair in pairs:
        slot = counts.setdefault(pair.locale, empty())
        slot[RULES] += pair.result.get("rules_pending", 0)
        for key, english, missing in left_of(pair):
            step = router.step(pair.resource, pair.path, pair.locale, key, english, missing=missing)
            slot[step] += 1
            steps[pair.path, pair.locale, key] = step
    return counts, steps

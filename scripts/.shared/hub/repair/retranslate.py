"""The texts the Repairs card's Retranslate sends to the model, listed in the repair preview (repair.v1 ``retranslate``).

Why (hardening 2c): the card counted "N need retranslation" as the preview's
broken texts with no repair, while its Retranslate button writes the safe
repairs and then runs ``run <project> --level failed``. The two did not
agree: a text with a suggested fix was counted as "needs your check" but
retranslated by the run; a held text (its model answer refused before) was
counted but left out by the run; a text accepted with "It's Fine", or whose
recorded level is not "failed", was counted but never sent.

The list is now made by the run's own planning (``runner.plan_run`` with
level ``failed``, the run's skip rules, holds and model choice), minus the
texts a safe repair fixes first (written before the run, which records them
as translated). The card counts this list, so the count is what the run
sends. Nothing here runs a model or writes a file.
"""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from hub.engines import settings as engine_settings
from hub.translate import runner
from hub.write.commit import ProjectRef

# The level the Retranslate route asks for (`run --level failed`), in one place.
LEVEL = "failed"


def run_rows(project: ProjectRef, hub: Path, locales: Iterable[str] | None = None) -> list[dict]:
    """``{resource, key, locale}`` of every text ``run --level failed`` would send now (no model, nothing written).

    Planned exactly as the run plans: the run's settings and model choice (a held text is judged by the model that
    would get it), the run's skipped languages, and no limit. A language with no model chosen is listed as the dry
    run lists it (``count_unassigned``): the real run then refuses, so no count can be more exact than that.
    """
    from hub.cli.run import _rule_locales  # noqa: PLC0415 - the run's own skip list; loaded on use (CLI module)

    settings = engine_settings.load(hub)
    models_dir = Path(hub) / "models"
    wanted = list(locales) if locales else list(project.config.locales)
    plan = runner.plan_run(project, locales=wanted, settings=settings,
                           model_for=lambda loc: engine_settings.model_for(settings, loc, models_dir),
                           levels=(LEVEL,), hub=Path(hub), skip_locales=_rule_locales(project), count_unassigned=True)
    rows = [{"resource": w.ref.path, "key": w.key, "locale": w.locale} for w in plan.items]
    rows += [{"resource": u["resource"], "key": u["key"], "locale": u["locale"]} for u in plan.unassigned]
    return rows


def after_safe_repairs(rows: list[dict], repairs: Iterable[dict]) -> list[dict]:
    """*rows* without the texts a safe repair fixes first (the card writes those before the run starts).

    A suggestion (``needs_review``) is not written by Retranslate, so its text stays in the list: the run sends it.
    """
    fixed = {(r["resource"], r["key"], r["locale"]) for r in repairs if not r.get("needs_review")}
    return [r for r in rows if (r["resource"], r["key"], r["locale"]) not in fixed]

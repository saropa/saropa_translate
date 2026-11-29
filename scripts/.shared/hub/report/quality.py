"""Model choice page: expected quality per model from measured results (WS08 task 4b, contract C11).

Owner rules (WS17 plan, R24): only measured numbers, each with its source
test, date, sample size and domain; vendor scores labeled "vendor"; a
choice with no result shows "not tested"; the owner's example figures are
illustrative and never data. So this module shows only records it receives
from the C11 API and drops every record without a sample size.

The C11 API (``hub.models.quality_for`` and ``quality_summary``, WS17 task
1) is not merged on 2026-11-29. ``default_source`` binds it when it exists
and otherwise returns None, and the page then says the quality data is not
available instead of claiming "not tested" for every model.
"""
from __future__ import annotations

import importlib
from collections.abc import Callable, Iterable, Mapping

from . import numbers

MEASURED = "measured"
VENDOR = "vendor"
VENDOR_ONLY = "vendor-only"
NOT_TESTED = "not tested"
ALL_LOCALES = "*"
# Metrics that are a share of the sample (numerator over denominator).
RATE_METRICS = ("good_rate", "awkward_rate", "wrong_rate", "hard_fail_after_retry_rate")
# Metrics that are counts out of the sample, shown as "n of m".
COUNT_METRICS = ("icu_break_count", "prompt_leak_count")
# Fields a record needs before the page may show it (C11 and the owner's rule).
REQUIRED = ("test_id", "test_date", "domain", "metric", "source")

QualityFor = Callable[..., list]


def default_source() -> QualityFor | None:
    """``hub.models.quality_for`` when WS17 provides it, else None."""
    try:
        module = importlib.import_module("hub.models")
    except ImportError:
        # hub/models has no package file yet (WS17 owns it): no C11 API.
        return None
    found = getattr(module, "quality_for", None)
    # Only a callable counts; a stray attribute is not the API.
    return found if callable(found) else None


def _sample(record: Mapping) -> int | None:
    """The sample size (denominator) when it is a whole number above 0."""
    value = record.get("denominator")
    # bool is an int in Python; JSON true is not a sample size.
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


def usable(record: Mapping) -> bool:
    """True when the page may show *record*: sample size, source test, date, domain and a known source."""
    if _sample(record) is None:
        return False
    numerator = record.get("numerator")
    # A record without a numerator has no measured number behind it.
    if not isinstance(numerator, int) or isinstance(numerator, bool) or numerator < 0:
        return False
    if any(not isinstance(record.get(k), str) or not record[k] for k in REQUIRED):
        return False
    return record["source"] in (MEASURED, VENDOR)


def _shown(record: Mapping) -> dict:
    """The fields the page shows for one record, with its number formatted by the shared rules."""
    metric = record["metric"]
    sample = _sample(record)
    out = {"metric": metric, "locale": record.get("locale") or ALL_LOCALES, "numerator": record["numerator"],
           "sample_size": sample, "test_id": record["test_id"], "test_date": record["test_date"],
           "domain": record["domain"], "judge": record.get("judge") or "", "source": record["source"],
           "vendor": record["source"] == VENDOR, "share": None, "value": None}
    # Rates are floored shares of the sample (plan 4.4: never rounded up).
    if metric in RATE_METRICS:
        out["share"] = numbers.floor_share(record["numerator"], sample)
    elif metric not in COUNT_METRICS:
        # Other metrics (median seconds) keep the measured value as given.
        out["value"] = record.get("value")
    return out


def model_view(model: Mapping, records: Iterable[Mapping]) -> dict:
    """One model choice: status, versions and its usable records grouped by locale."""
    raw = list(records)
    shown = [_shown(r) for r in raw if usable(r)]
    shown.sort(key=lambda r: (r["locale"] != ALL_LOCALES, r["locale"], r["metric"], r["test_id"]))
    # Status from what is shown, so the label always matches the table.
    if any(not r["vendor"] for r in shown):
        status = MEASURED
    elif shown:
        status = VENDOR_ONLY
    else:
        status = NOT_TESTED
    locales = sorted({r["locale"] for r in shown}, key=lambda loc: (loc != ALL_LOCALES, loc))
    return {"model_id": model["id"], "name": model.get("name") or model["id"],
            "engine": model.get("engine") or "",
            "versions": [{"tag": v.get("tag") or "", "quant": v.get("quant") or ""}
                         for v in model.get("versions") or [] if v.get("tag")],
            "status": status, "status_id": status.replace(" ", "_").replace("-", "_"), "locales": locales, "records": shown, "hidden": len(raw) - len(shown)}


def models_view(models: Iterable[Mapping], quality_for: QualityFor | None,
                selection: Mapping | None = None) -> dict:
    """The model choice page: every model with its quality, plus the current selection."""
    # Without the C11 API there is nothing measured to show; say so instead of "not tested".
    if quality_for is None:
        return {"available": False, "models": [], "selection": dict(selection or {})}
    return {"available": True, "models": [model_view(m, quality_for(m["id"])) for m in models],
            "selection": dict(selection or {})}

"""Model choice page: expected quality per model from measured results (WS08 task 4b, contract C11).

Owner rules (WS17 plan, R24): only measured numbers, each with its source
test, date, sample size and domain; vendor scores labeled "vendor"; a
choice with no result shows "not tested"; the owner's example figures are
illustrative and never data. So this module shows only records it receives
from the C11 API and drops every measured record without a sample size and
every vendor record without its published value and reference.

The C11 API is ``hub.models.model_quality.quality_for`` (WS17 task 1,
merged). ``hub.models`` has no package file, so ``default_source`` binds the
module function directly; if the module cannot be loaded the page says the
quality data is not available instead of claiming "not tested" for every
model.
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
    """``hub.models.model_quality.quality_for`` (C11), or None when it cannot be loaded."""
    try:
        module = importlib.import_module("hub.models.model_quality")
    except ImportError:
        # No WS17 module in this install: no C11 API.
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


def _number(value: object) -> bool:
    """True for a real number (bool is an int in Python, and JSON true is not a score)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def usable(record: Mapping) -> bool:
    """True when the page may show *record* (the C11 rules of ``hub.models.model_quality``).

    Every record needs its source test, date, domain and metric. A measured
    record also needs its sample: a whole numerator of 0 or more over a
    denominator above 0. A vendor record carries no counts (WS17: counts would
    make a vendor claim look like our own measurement) but needs its published
    value and where it is published (``source_ref``).
    """
    if any(not isinstance(record.get(k), str) or not record[k] for k in REQUIRED):
        return False
    if record["source"] == VENDOR:
        ref = record.get("source_ref")
        return _number(record.get("value")) and isinstance(ref, str) and bool(ref)
    if record["source"] != MEASURED or _sample(record) is None:
        return False
    numerator = record.get("numerator")
    # A record without a numerator has no measured number behind it.
    return isinstance(numerator, int) and not isinstance(numerator, bool) and numerator >= 0


def _shown(record: Mapping) -> dict:
    """The fields the page shows for one record, with its number formatted by the shared rules."""
    metric = record["metric"]
    sample = _sample(record)
    vendor = record["source"] == VENDOR
    out = {"metric": metric, "locale": record.get("locale") or ALL_LOCALES, "numerator": record.get("numerator"),
           "sample_size": sample, "test_id": record["test_id"], "test_date": record["test_date"],
           "domain": record["domain"], "judge": record.get("judge") or "", "source": record["source"],
           "source_ref": record.get("source_ref") or "",
           # Two versions of one model are two results; without the tag their rows look alike.
           "model_tag": record.get("model_tag") or "", "vendor": vendor, "share": None, "value": None,
           # C11: a count the source gives as approximate stays visibly approximate on every screen.
           "approximate": record.get("approximate") is True}
    # A vendor score is shown as published; it has no sample to take a share of.
    if vendor:
        out["value"] = record.get("value")
    # Rates are floored shares of the sample (plan 4.4: never rounded up).
    elif metric in RATE_METRICS:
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

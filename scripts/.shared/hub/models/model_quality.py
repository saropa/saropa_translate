"""Expected quality per model: import of ``quality.v1`` records and the read API (contract C11).

Why a tracked store: the configuration screen (WS08), the extension (WS13)
and the ``models table`` command must all show the same measured numbers,
and the owner approves each import commit. So the benchmark report writes
``quality.v1.json`` (WS15), ``translate.py models quality-import`` validates
it and merges it into ``model_quality.json`` next to this module, and every
reader goes through ``quality_for`` and ``quality_summary`` only.

Owner ruling on expected quality (WS17 plan), enforced here:

1. Only measured numbers count as measured, and each carries its test id,
   date, sample size (numerator and denominator) and domain. A measured
   record without a sample size is refused.
2. Vendor-published scores are kept with ``source: "vendor"`` and are never
   counted as measured: a model with vendor scores only is "vendor-only".
3. A model (or locale) with no record is "not tested"; ``quality_for``
   returns ``[]`` for it.
4. Different tests are never merged: the summary lists each test id on its
   own, because two tests can use different rubrics (Q0 against Q1).
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import tempfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

SCHEMA = "quality.v1"
STORE_SCHEMA = "model_quality.v1"
STORE_PATH = Path(__file__).resolve().parent / "model_quality.json"

MEASURED = "measured"
VENDOR = "vendor"
SOURCES = (MEASURED, VENDOR)
# Status values of quality_summary (C11); the screen shows these words.
STATUS_MEASURED = "measured"
STATUS_VENDOR_ONLY = "vendor-only"
STATUS_NOT_TESTED = "not tested"
# "*" is the record for every locale of the test together (WS15 schema).
ALL_LOCALES = "*"

# Measured metrics of the WS15 schema. Rates are numerator / denominator;
# counts are the numerator itself over a denominator of rows; the median
# speed carries the rows it was taken over as its sample size.
RATE_METRICS = ("good_rate", "awkward_rate", "wrong_rate", "hard_fail_after_retry_rate")
COUNT_METRICS = ("icu_break_count", "prompt_leak_count")
# The check rating (n/10): 10 x strings that passed every check after the automatic fixes / strings tested.
# It measures that placeholders, plural forms and structure survive, not how natural the wording is.
RATING_METRIC = "rating_out_of_10"
# Owner ruling: fewer tested strings than this in one language is "not tested" (value null), never a number.
RATING_MIN_STRINGS = 40

def rating_value(numerator: int, denominator: int) -> float | None:
    """The rating out of 10 for *numerator* passed of *denominator* tested, one decimal; None below the minimum.

    The one place the formula lives (benchmark, importer and tests all call it). Rounded half up with exact
    decimals: binary floats round 9.25 down to 9.2, and a rating must not depend on that.
    """
    # Too few strings, or none: the figure is unknown, never 0 (R24).
    if denominator < RATING_MIN_STRINGS or denominator <= 0:
        return None
    exact = Decimal(10 * numerator) / Decimal(denominator)
    return float(exact.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


MEASURED_METRICS = RATE_METRICS + COUNT_METRICS + ("median_s_per_string", RATING_METRIC)
# Rates shown first in one-line summaries, in this order: the good rate is
# the owner's example ("percent good"); a wrong-only test (Q0) shows its wrong rate.
HEADLINE_METRICS = ("good_rate", "wrong_rate")
# A stored value may be rounded; it must match numerator / denominator this closely.
VALUE_TOLERANCE = 0.0005

REQUIRED = ("schema", "test_id", "test_date", "domain", "model_id", "locale", "metric", "judge", "source")
# WS15 fields plus the optional ones this store adds: a short label for
# tables, the rubric, a flag for counts the source gives as approximate, the
# reference a vendor figure comes from, and free notes.
OPTIONAL = ("model_tag", "model_digest", "mode", "numerator", "denominator", "value",
            "test_label", "rubric", "approximate", "source_ref", "notes", "note_lines")
ALLOWED = frozenset(REQUIRED + OPTIONAL)
# Two records with the same identity describe the same figure.
IDENTITY = ("test_id", "model_id", "model_tag", "mode", "locale", "metric")

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_LOCALE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
_NAME = re.compile(r"^[a-z0-9][a-z0-9_.:-]{0,79}$")


class QualityError(ValueError):
    """An import was refused; ``problems`` lists every reason, one per record and field."""

    def __init__(self, problems: list[str]):
        """Keep the full list so the CLI can print each problem."""
        super().__init__("; ".join(problems))
        self.problems = problems


def _text(value: object) -> bool:
    """True for a non-empty string (required text fields must say something)."""
    return isinstance(value, str) and value.strip() != ""


def _count(value: object) -> bool:
    """True for a non-negative integer (bool excluded: True is not a sample size)."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _number(value: object) -> bool:
    """True for a finite int or float (bool excluded)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_record(record: object, known: dict[str, set] | None = None) -> list[str]:
    """Return the problems of one record ([] when valid).

    ``known`` maps registry model ids to their version tags; when given, an
    unknown model id or a tag the model does not list is refused, so a typo
    never creates a model the table cannot show.
    """
    # Anything but an object cannot be a record.
    if not isinstance(record, dict):
        return ["not a JSON object"]
    problems = []
    for field in REQUIRED:
        # Every required field must be present and say something (C11 item 2).
        if not _text(record.get(field)):
            problems.append(f"{field} missing or empty")
    unknown = sorted(set(record) - ALLOWED)
    # A misspelled field would silently drop data; refuse it instead.
    if unknown:
        problems.append(f"unknown fields {', '.join(unknown)}")
    # A different schema means the fields may mean something else.
    if record.get("schema") not in (None, SCHEMA) and _text(record.get("schema")):
        problems.append(f"schema must be {SCHEMA}")
    # Dates sort as text only in ISO form; placeholders like 2026-12-xx are refused.
    if _text(record.get("test_date")) and not _DATE.fullmatch(record["test_date"]):
        problems.append("test_date must be YYYY-MM-DD")
    locale = record.get("locale")
    # "*" (all locales of the test) or a plain BCP 47 style code.
    if _text(locale) and locale != ALL_LOCALES and not _LOCALE.fullmatch(locale):
        problems.append("locale must be * or a locale code such as de or zh-TW")
    metric = record.get("metric")
    # Metric names become JSON keys and table text; keep them plain.
    if _text(metric) and not _NAME.fullmatch(metric):
        problems.append("metric must be a plain lowercase name")
    source = record.get("source")
    # Only the two sources of the owner ruling exist.
    if _text(source) and source not in SOURCES:
        problems.append("source must be measured or vendor")
    # The approximate flag is a yes/no marker, nothing else.
    if "approximate" in record and not isinstance(record["approximate"], bool):
        problems.append("approximate must be true or false")
    # Measured records: sample size is mandatory and must add up.
    if source == MEASURED:
        problems += _measured_problems(record)
    # Vendor records: a published score with its reference; no sample size claimed.
    if source == VENDOR:
        problems += _vendor_problems(record)
    # Registry check last, so field problems are reported even without a registry.
    if known is not None and _text(record.get("model_id")):
        problems += _registry_problems(record, known)
    return problems


def _measured_problems(record: dict) -> list[str]:
    """Sample size and value checks for one measured record (owner ruling item 1)."""
    problems = []
    metric = record.get("metric")
    # The WS15 metric list is closed: an unknown measured metric has no defined meaning.
    if metric not in MEASURED_METRICS:
        problems.append(f"measured metric must be one of {', '.join(MEASURED_METRICS)}")
    numerator, denominator = record.get("numerator"), record.get("denominator")
    # No sample size, no measured figure (task 1 acceptance).
    if not _count(numerator) or not _count(denominator) or denominator == 0:
        problems.append("measured records need integer numerator and denominator (sample size above 0)")
        return problems
    # A rate cannot exceed its sample.
    if metric in RATE_METRICS and numerator > denominator:
        problems.append("numerator larger than denominator")
    value = record.get("value")
    # The rating has its own rule (below the minimum the value is null), so it is checked apart and ends here.
    if metric == RATING_METRIC:
        return problems + _rating_problems(numerator, denominator, value, record.get("note_lines"))
    # value is optional; when present it must agree with the counts it summarizes.
    if value is not None:
        if not _number(value):
            problems.append("value must be a number")
        elif metric in RATE_METRICS and abs(value - numerator / denominator) > VALUE_TOLERANCE:
            problems.append("value does not equal numerator / denominator")
        elif metric in COUNT_METRICS and value != numerator:
            problems.append("value of a count metric must equal its numerator")
    # The median speed is a value, not a ratio of the counts, so it must be given.
    if metric == "median_s_per_string" and not _number(value):
        problems.append("median_s_per_string needs a value")
    return problems


def _rating_problems(numerator: int, denominator: int, value: object, note_lines: object) -> list[str]:
    """Checks for one rating record: its value must follow the owner's formula and the minimum sample rule."""
    problems = []
    # Passed strings cannot exceed tested strings.
    if numerator > denominator:
        problems.append("numerator larger than denominator")
    # Under the minimum the figure stays unknown: null, never a number and never 0.
    if denominator < RATING_MIN_STRINGS:
        if value is not None:
            problems.append(f"rating value must be null below {RATING_MIN_STRINGS} tested strings")
    elif not _number(value):
        problems.append("rating needs a value (10 x numerator / denominator, one decimal)")
    # The stored value must equal the formula, so no screen shows a rating the counts do not give.
    elif numerator <= denominator and value != rating_value(numerator, denominator):
        problems.append("rating value does not equal 10 x numerator / denominator rounded to one decimal")
    # Note lines are optional plain-words data for the (i) note: a list of {key, params, text}.
    if note_lines is not None:
        valid = isinstance(note_lines, list) and all(
            isinstance(line, dict) and _text(line.get("key")) and isinstance(line.get("params"), dict)
            and _text(line.get("text")) for line in note_lines)
        if not valid:
            problems.append("note_lines must be a list of objects with key, params and text")
    return problems


def _vendor_problems(record: dict) -> list[str]:
    """Checks for one vendor record (owner ruling item 2)."""
    problems = []
    # A vendor score is only as good as its citation.
    if not _text(record.get("source_ref")):
        problems.append("vendor records need source_ref (where the figure is published)")
    # The figure itself.
    if not _number(record.get("value")):
        problems.append("vendor records need a numeric value")
    # Counts would make a vendor claim look like our own measurement.
    if record.get("numerator") is not None or record.get("denominator") is not None:
        problems.append("vendor records carry no numerator or denominator")
    return problems


def _registry_problems(record: dict, known: dict[str, set]) -> list[str]:
    """Refuse model ids and tags the registry does not list."""
    model_id = record["model_id"]
    # Unknown id: the table and the screen would have no row to show it on.
    if model_id not in known:
        return [f"model_id {model_id!r} is not in the model registry"]
    tag = record.get("model_tag")
    # A tag the model does not list would attach the figure to a version nobody can pick.
    if tag is not None and tag not in known[model_id]:
        return [f"model_tag {tag!r} is not a version of {model_id}"]
    return []


def known_models(registry: list[dict]) -> dict[str, set]:
    """Map registry model ids to the set of their version tags.

    A model the hub runs through its own llama.cpp server (``hub/models/llamacpp_models.json``)
    counts as a version of its registry model, so Compare Models records for it can be imported.
    """
    known = {m["id"]: {v["tag"] for v in m["versions"] if v.get("tag")} for m in registry}
    from hub.engines.llamacpp import catalog  # noqa: PLC0415 - read only when a registry is checked
    for entry in catalog.models():
        # Only under a registry model that exists; a fixture registry without it gains nothing.
        if entry.registry_id in known:
            known[entry.registry_id].add(entry.id)
    return known


def _identity(record: dict) -> tuple:
    """The fields that name one figure (missing optional ones count as None)."""
    return tuple(record.get(field) for field in IDENTITY)


def _normalized(record: dict) -> dict:
    """Fill the schema field so stored records always carry it."""
    return {"schema": SCHEMA, **record}


def read_records(path: Path) -> list:
    """Read a ``quality.v1.json`` file: a JSON list, or an object with ``records``.

    Raises ``QualityError`` when the file is not JSON or has neither shape,
    so the CLI can report it like any other refused import.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise QualityError([f"{path}: cannot read JSON ({exc.__class__.__name__})"]) from exc
    # WS15 writes a list; a store-shaped object is accepted too, so an export re-imports.
    if isinstance(data, dict) and isinstance(data.get("records"), list):
        return data["records"]
    if isinstance(data, list):
        return data
    raise QualityError([f"{path}: expected a JSON list of quality.v1 records"])


def load_store(path: Path | None = None) -> list[dict]:
    """Return the stored records (deep copies); a missing store means nothing is tested."""
    path = Path(path) if path else STORE_PATH
    # No store yet is the first-run state: every model is "not tested".
    if not path.is_file():
        return []
    data = safe_read.read_json(path, "model_quality.load_store", encoding="utf-8")
    # A different store schema would be misread; refuse rather than show wrong numbers.
    if not isinstance(data, dict) or data.get("schema") != STORE_SCHEMA:
        raise ValueError(f"{path}: unsupported quality store schema")
    return copy.deepcopy(data.get("records", []))


def _write_store(path: Path, records: list[dict]) -> None:
    """Write the store atomically, sorted so each import commit shows a clean diff."""
    ordered = sorted(records, key=lambda r: tuple("" if v is None else str(v) for v in _identity(r)))
    payload = {"schema": STORE_SCHEMA,
               "about": "Quality results imported with 'translate.py models quality-import' (contract C11). "
                        "source 'measured' = the owner's runs, with sample size; 'vendor' = published by the "
                        "vendor, never counted as measured. Different test_id values are never merged.",
               "records": ordered}
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(tmp, path)
    except BaseException:
        # Leave no stray temp file when the write fails.
        Path(tmp).unlink(missing_ok=True)
        raise


def import_records(records: list, store_path: Path | None = None, registry: list[dict] | None = None,
                   dry_run: bool = False, added_path: Path | None = None) -> dict:
    """Validate ``records`` and merge them into the store; all or nothing.

    Returns counts ``{"added", "unchanged", "total"}``. Raises
    ``QualityError`` listing every problem when any record is invalid, when
    one input repeats a figure, or when a figure already stored with the same
    identity has different numbers (a changed result needs a new test id).

    *added_path* receives the records this import added, written before the
    store: ``remove_records`` of that file undoes this import and nothing
    that was stored before it.
    """
    store_path = Path(store_path) if store_path else STORE_PATH
    known = known_models(registry) if registry is not None else None
    problems = []
    # An empty import is almost always a wrong path; say so instead of doing nothing.
    if not records:
        raise QualityError(["no records to import"])
    for index, record in enumerate(records):
        for problem in validate_record(record, known):
            problems.append(f"record {index + 1}: {problem}")
    # Stop before comparing identities: invalid records have no reliable identity.
    if problems:
        raise QualityError(problems)

    stored = {_identity(r): r for r in load_store(store_path)}
    seen: dict[tuple, int] = {}
    added, unchanged = [], 0
    for index, record in enumerate(records):
        record = _normalized(record)
        key = _identity(record)
        # The same figure twice in one input is a writer bug; neither copy is trusted.
        if key in seen:
            problems.append(f"record {index + 1}: repeats record {seen[key] + 1}")
            continue
        seen[key] = index
        # Re-importing the same file is harmless and adds nothing.
        if key in stored and stored[key] == record:
            unchanged += 1
            continue
        # Same identity, other numbers: history is not rewritten silently.
        if key in stored:
            problems.append(f"record {index + 1}: differs from the stored record for the same test, model, "
                            "locale and metric; use a new test_id")
            continue
        added.append(record)
    # All or nothing: a partly imported test would show half its numbers.
    if problems:
        raise QualityError(problems)
    # A dry run reports what would change and writes nothing.
    if not dry_run and added:
        # First, so a file that cannot be written stops the import while the store is still untouched.
        if added_path:
            Path(added_path).write_text(json.dumps(added, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        _write_store(store_path, list(stored.values()) + added)
    return {"added": len(added), "unchanged": unchanged, "total": len(stored) + len(added)}


def remove_records(records: list, store_path: Path | None = None, dry_run: bool = False) -> dict:
    """Take back an import: remove from the store the records of *records* that are still stored unchanged.

    The importer only ever adds (a changed figure is refused), so the Undo of an import is removing exactly the
    records it added. A record that is not stored is ``missing`` (already undone or never imported); one stored
    with other numbers than the file's is ``changed`` and is left alone, so Undo never deletes a figure someone
    else replaced. Returns ``{"removed", "missing", "changed", "total"}``; with ``dry_run`` nothing is written.
    Records from the file are normalized the way the importer stores them, so a re-read file matches its own import.
    """
    store_path = Path(store_path) if store_path else STORE_PATH
    stored = load_store(store_path)
    by_identity = {_identity(r): r for r in stored}
    removed_keys: set[tuple] = set()
    missing = changed = 0
    for record in records:
        # An invalid record cannot have been imported; the file is the one the import validated, so this is a hand edit.
        problems = validate_record(record)
        if problems:
            raise QualityError([f"record: {problem}" for problem in problems])
        record = _normalized(record)
        key = _identity(record)
        have = by_identity.get(key)
        if have is None:
            missing += 1
        elif have != record:
            # Same identity with other numbers: someone replaced it; history is not rewritten by an Undo.
            changed += 1
        else:
            removed_keys.add(key)
    kept = [r for r in stored if _identity(r) not in removed_keys]
    # A dry run reports what would change and writes nothing.
    if not dry_run and removed_keys:
        _write_store(store_path, kept)
    return {"removed": len(removed_keys), "missing": missing, "changed": changed, "total": len(kept)}


def _matches(record: dict, model_id: str, tag: str | None) -> bool:
    """True when ``record`` describes ``model_id`` (and ``tag``, when one is asked for).

    A record without a tag describes the model as a whole (for example a vendor
    score, or a test that did not record the exact build), so it matches every
    version of that model.
    """
    # Ids are typed by users; case should not matter.
    if record.get("model_id", "").lower() != model_id.lower():
        return False
    return tag is None or record.get("model_tag") in (None, tag)


def quality_for(model_id: str, locale: str | None = None, *, tag: str | None = None,
                store: list[dict] | None = None) -> list[dict]:
    """Every record for ``model_id`` (and ``locale``, ``tag``); ``[]`` means "not tested".

    ``locale`` matches exactly: ``"de"`` returns only per-locale ``de``
    records, never the all-locales ``"*"`` record, so a locale the test did
    not break out shows "not tested" instead of borrowing the overall figure.
    """
    records = load_store() if store is None else store
    found = [copy.deepcopy(r) for r in records if _matches(r, model_id, tag)
             and (locale is None or r.get("locale", "").lower() == locale.lower())]
    return sorted(found, key=lambda r: (r["test_date"], r["test_id"], r.get("model_tag") or "",
                                        r["locale"], r["metric"]), reverse=False)


def _test_entry(records: list[dict]) -> dict:
    """Describe one test for one model: its facts and metrics per locale, never merged with another test."""
    first = records[0]
    metrics: dict[str, dict] = {}
    for record in records:
        figure = {"numerator": record.get("numerator"), "denominator": record.get("denominator"),
                  "value": record.get("value")}
        # A rate without a stored value is still exact from its counts.
        if figure["value"] is None and record["metric"] in RATE_METRICS:
            figure["value"] = record["numerator"] / record["denominator"]
        # Approximate source counts stay visibly approximate on every screen.
        if record.get("approximate"):
            figure["approximate"] = True
        # A rating record's plain-words note lines (key, params, text) reach the screens that show its (i) note and
        # per-language detail; only records that carry them add the field, so older figures keep their shape.
        if record.get("note_lines"):
            figure["note_lines"] = copy.deepcopy(record["note_lines"])
        metrics.setdefault(record["locale"], {})[record["metric"]] = figure
    tags = sorted({r.get("model_tag") for r in records if r.get("model_tag")})
    return {"test_id": first["test_id"], "test_label": first.get("test_label") or first["test_id"],
            "test_date": first["test_date"], "domain": first["domain"], "judge": first["judge"],
            "rubric": first.get("rubric"), "source": first["source"], "source_ref": first.get("source_ref"),
            "model_tags": tags, "metrics": metrics}


def quality_summary(model_id: str, *, tag: str | None = None, store: list[dict] | None = None) -> dict:
    """``{"status": "measured"|"vendor-only"|"not tested", "measured": [...], "vendor": [...]}``.

    Each list holds one entry per test id (newest first), so two tests with
    different rubrics are never combined. ``headline`` is the figure a
    one-line view shows: the newest measured test's all-locales good rate, or
    its wrong rate for a wrong-only test; ``None`` when nothing is measured.
    """
    records = quality_for(model_id, tag=tag, store=store)
    by_test: dict[tuple, list[dict]] = {}
    for record in records:
        by_test.setdefault((record["source"], record["test_id"]), []).append(record)
    measured = [_test_entry(v) for (s, _), v in by_test.items() if s == MEASURED]
    vendor = [_test_entry(v) for (s, _), v in by_test.items() if s == VENDOR]
    measured.sort(key=lambda e: (e["test_date"], e["test_id"]), reverse=True)
    vendor.sort(key=lambda e: (e["test_date"], e["test_id"]), reverse=True)
    # Vendor scores alone never make a model "measured" (owner ruling item 2).
    if measured:
        status = STATUS_MEASURED
    elif vendor:
        status = STATUS_VENDOR_ONLY
    else:
        status = STATUS_NOT_TESTED
    return {"model_id": model_id, "model_tag": tag, "status": status, "headline": _headline(measured),
            "measured": measured, "vendor": vendor}


def _headline(measured: list[dict]) -> dict | None:
    """The newest measured test's all-locales headline figure, with its sample size."""
    for entry in measured:
        overall = entry["metrics"].get(ALL_LOCALES, {})
        for metric in HEADLINE_METRICS:
            figure = overall.get(metric)
            # Only a figure with a sample size can be a headline.
            if figure and figure.get("denominator"):
                return {"test_id": entry["test_id"], "test_label": entry["test_label"],
                        "test_date": entry["test_date"], "metric": metric,
                        "numerator": figure["numerator"], "denominator": figure["denominator"],
                        "value": figure["numerator"] / figure["denominator"],
                        "approximate": bool(figure.get("approximate")), "other_tests": len(measured) - 1}
    return None

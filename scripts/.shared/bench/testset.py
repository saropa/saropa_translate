"""Load and validate the fixed benchmark test set (``bench\\sets\\round1.jsonl``, plan 5.7).

Each row holds the key, English, context, category, source record, the span
list frozen when the set was built, the expected checks, and the flags that
pick the 60-row subset and the 30-row timing subset.

Loading recomputes every row's spans and refuses the file when they differ
from the stored list. That catches two failures before any request is
built: a hand edit that changed an English string without its spans, and a
tokenizer change that would silently alter what "the same test" means.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from bench import locales
from bench import spans as sp

REQUIRED = ("id", "key", "english", "context", "category", "source", "spans", "expected_checks", "subset", "timing")
SUBSET_SIZE = 60
TIMING_SIZE = 30
# Categories the mode-by-output matrix runs on (plan 5.7: "placeholder mode ...
# x output ... on the placeholder and markup subsets").
MATRIX_CATEGORIES = frozenset({"placeholder_dense", "markup"})


class TestSetError(ValueError):
    """The test-set file is malformed or out of date with the tokenizer."""


def load(path: Path | str) -> list[dict]:
    """All rows of *path*, validated; raises TestSetError with every problem found."""
    rows: list[dict] = []
    problems: list[str] = []
    with open(path, encoding="utf-8") as handle:
        for n, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except ValueError as exc:
                problems.append(f"line {n}: not JSON ({exc})")
    seen: set[str] = set()
    for row in rows:
        missing = [f for f in REQUIRED if f not in row]
        if missing:
            problems.append(f"{row.get('id', '?')}: missing {missing}")
            continue
        if row["id"] in seen:
            problems.append(f"{row['id']}: duplicate id")
        seen.add(row["id"])
        if sp.describe(sp.tokenize(row["english"])) != row["spans"]:
            problems.append(f"{row['id']}: stored spans differ from the tokenizer's (rebuild the set)")
    subset = sum(1 for r in rows if r.get("subset"))
    timing = sum(1 for r in rows if r.get("timing"))
    # The subset size is part of the protocol; a different count changes results.
    if subset != SUBSET_SIZE:
        problems.append(f"{subset} rows flagged subset; plan 5.7 needs {SUBSET_SIZE}")
    if timing != TIMING_SIZE:
        problems.append(f"{timing} rows flagged timing; plan 5.7 needs {TIMING_SIZE}")
    if problems:
        raise TestSetError("; ".join(problems[:20]) + (f" (+{len(problems) - 20} more)" if len(problems) > 20 else ""))
    return rows


def file_hash(path: Path | str) -> str:
    """SHA-256 of the set file, recorded in run metadata so reports name the exact set."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rows_for(rows: list[dict], locale: str) -> list[dict]:
    """Rows a locale runs: all for the 12 full locales, the 60-row subset for the rest."""
    if locales.is_full(locale):
        return list(rows)
    return [r for r in rows if r.get("subset")]


def sample_rows(rows: list[dict], limit: int | None) -> list[dict]:
    """At most *limit* rows, evenly spaced and deterministic; None means all.

    The small comparison draws from the 60-row subset when that is big enough,
    so every locale gets the same strings whether or not it runs the full set.
    Even spacing keeps all categories; the first N rows would not.
    """
    if limit is None or len(rows) <= limit:
        return list(rows)
    subset = [r for r in rows if r.get("subset")]
    pool = subset if len(subset) >= limit else rows
    return [pool[i * len(pool) // limit] for i in range(limit)]


def matrix_rows(rows: list[dict], locale: str) -> list[dict]:
    """Placeholder and markup rows this locale runs, for the mode-by-output matrix."""
    return [r for r in rows_for(rows, locale) if r["category"] in MATRIX_CATEGORIES]


def timing_rows(rows: list[dict]) -> list[dict]:
    """The fixed 30-row timing subset."""
    return [r for r in rows if r.get("timing")]

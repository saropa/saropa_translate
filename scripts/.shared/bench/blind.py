"""Blind export: random labels, shuffled rows, CSVs for the judge and native reviewers (plan 4.1, 5.7).

The judge must not know which model produced a row (plan 4.1: "without
knowing which engine produced it; row order shuffled"). So:

* each system (candidate, mode, output) gets a random label;
* each item gets a random ID; rows are shuffled within each locale;
* ``judgments.csv`` holds only locale, English, context, label and
  translation, plus blank ``verdict`` (W, A or G) and ``reason`` columns;
* the map from item ID back to the system is in ``blind_key.json``, which is
  never shown to the judge; the ``bench_report`` command reads it next to the CSV.

The translation exported is the final one per row: the retry answer when a
retry happened, else the first answer. That is the value a write path would
have seen.
"""
from __future__ import annotations

import csv
import json
import random
import secrets
from pathlib import Path

JUDGE_COLUMNS = ("item_id", "locale", "english", "context", "label", "translation", "verdict", "reason")
# Plan 4.1 native review scheme: each category marked minor or major.
NATIVE_COLUMNS = ("item_id", "locale", "english", "context", "translation", "meaning", "grammar",
                  "terminology", "register", "punctuation_numbers", "length_truncation", "comment")
NATIVE_PER_LOCALE = 20


class NothingToJudge(ValueError):
    """The run holds no answer a judge could rate; ``key`` is the message id, ``params`` its values."""

    def __init__(self, key: str, **params):
        super().__init__(key)
        self.key = key
        self.params = params


def load_results(run_dir: Path) -> list[dict]:
    """Every results.jsonl line of a run folder."""
    path = Path(run_dir) / "results.jsonl"
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def final_answers(results: list[dict], phases: tuple[str, ...] = ("matrix", "full")) -> dict[tuple, dict]:
    """(candidate, mode, output, locale, row_id) to the last attempt's record."""
    final: dict[tuple, dict] = {}
    for rec in results:
        # attempt 0 is a transient error, never an answer.
        if rec.get("phase") not in phases or rec.get("attempt", 0) < 1:
            continue
        ident = (rec["candidate"], rec["mode"], rec["output"], rec["locale"], rec["row_id"])
        if ident not in final or rec["attempt"] > final[ident]["attempt"]:
            final[ident] = rec
    return final


def check_judgeable(run_dir: Path, rows_by_id: dict[str, dict]) -> dict[tuple, dict]:
    """The final answers a judge can rate; raises NothingToJudge (with the fix in its message) when there are none."""
    final = final_answers(load_results(run_dir))
    # Bug fix: an answer with no text (a failed request) used to become a blank row the judge cannot rate, and a run
    # with no final answers at all (stopped early, or only speed timings) wrote a header-only sheet and reported
    # success. Blank answers are dropped here; an empty result is refused below with a plain message.
    blank = [k for k, rec in final.items() if not (rec.get("translation") or "").strip()]
    for ident in blank:
        del final[ident]
    if not final:
        # Nothing to judge: say whether the run had no answers or only blank ones, so the fix is the right one.
        raise NothingToJudge("bench.blind.none" if not blank else "bench.blind.blank", blank=len(blank))
    # Bug fix: a test set that does not match the run left the English column blank, so the judge saw translations
    # with no source. When no answer finds its row, the wrong set was passed; refuse instead of writing that sheet.
    if not any(k[4] in rows_by_id for k in final):
        raise NothingToJudge("bench.blind.set_mismatch")
    return final


def export(run_dir: Path, out_dir: Path, rows_by_id: dict[str, dict], seed: int | None = None) -> dict:
    """Write judgments.csv, native_<locale>.csv and blind_key.json; returns counts."""
    final = check_judgeable(run_dir, rows_by_id)
    # A fresh random seed per export unless the owner fixes one; recorded in the key.
    seed = secrets.randbits(32) if seed is None else seed
    rng = random.Random(seed)
    systems = sorted({k[:3] for k in final})
    labels: dict[tuple, str] = {}
    used: set[str] = set()
    for system in systems:
        label = f"S{rng.randrange(16 ** 4):04x}"
        while label in used:
            label = f"S{rng.randrange(16 ** 4):04x}"
        used.add(label)
        labels[system] = label
    items: list[dict] = []
    key_items: dict[str, dict] = {}
    for ident, rec in final.items():
        item_id = f"{rng.randrange(16 ** 8):08x}"
        while item_id in key_items:
            item_id = f"{rng.randrange(16 ** 8):08x}"
        row = rows_by_id.get(rec["row_id"], {})
        items.append({"item_id": item_id, "locale": rec["locale"], "english": row.get("english", ""),
                      "context": row.get("context", ""), "label": labels[ident[:3]],
                      "translation": rec.get("translation") or "", "verdict": "", "reason": ""})
        key_items[item_id] = {"candidate": ident[0], "mode": ident[1], "output": ident[2],
                              "locale": ident[3], "row_id": ident[4], "hard": rec.get("hard", 0)}
    # Shuffle within each locale, locales in a stable order for the judge.
    by_locale: dict[str, list[dict]] = {}
    for item in items:
        by_locale.setdefault(item["locale"], []).append(item)
    ordered: list[dict] = []
    for locale in sorted(by_locale):
        group = by_locale[locale]
        rng.shuffle(group)
        ordered += group
    out_dir = Path(out_dir)
    # utf-8-sig so spreadsheet tools show non-Latin scripts correctly.
    with open(out_dir / "judgments.csv", "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=JUDGE_COLUMNS)
        writer.writeheader()
        writer.writerows(ordered)
    for locale, group in by_locale.items():
        sample = group[:NATIVE_PER_LOCALE]
        with open(out_dir / f"native_{locale}.csv", "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=NATIVE_COLUMNS)
            writer.writeheader()
            for item in sample:
                writer.writerow({c: item.get(c, "") for c in NATIVE_COLUMNS})
    key = {"seed": seed, "run_dir": str(Path(run_dir).resolve()),
           "labels": {labels[s]: {"candidate": s[0], "mode": s[1], "output": s[2]} for s in systems},
           "items": key_items}
    with open(out_dir / "blind_key.json", "w", encoding="utf-8") as handle:
        json.dump(key, handle, ensure_ascii=False, indent=1)
    return {"items": len(ordered), "systems": len(systems), "locales": len(by_locale)}

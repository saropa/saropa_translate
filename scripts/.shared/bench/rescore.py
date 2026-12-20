"""Re-score stored benchmark outputs with the hub validators, without rerunning a model (WS15 task 7, plan 5.9).

E1a scored each answer with the benchmark's own minimal checks
(``bench.checks``). Plan 5.9 says those are replaced by the hub validators
(``hub.validate``, contract C2, WS03) once they land, and that stored
outputs are then re-scored without rerunning models. This module does that:

* it reads a run folder's ``results.jsonl`` and the test set the run used;
* for every answer (attempt 1 or 2) it runs ``hub.validate.validate`` on the
  stored restored ``translation``, with the span profile of the catalog the
  row came from;
* it writes a new run folder: ``results.jsonl`` with the hub findings in the
  same ``{id, severity, detail}`` form, ``hard`` recounted, and the original
  findings kept under ``bench_findings``; ``run_meta.json`` gains a
  ``rescored`` block naming the validator version and the source folder;
  ``loads.jsonl`` and ``timing.jsonl`` are copied unchanged. ``bench_report``
  and ``bench_blind_export`` read the new folder like any run folder;
* ``rescore_changes.jsonl`` lists every answer whose hard verdict changed.

Two findings come from the run, not from the text, and are kept as stored:
``structured_parse`` (the JSON answer did not parse) and ``truncated``
(``done_reason=length``). Nothing is repaired and nothing is contacted.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from bench import checks
from hub import validate as hv
from hub.validate.edge_repair import REPAIRED_FINDING

# Findings the runner adds from the response itself (or from its repair step); the text validators
# cannot see them, so a re-score keeps them.
RUN_FINDINGS = frozenset({"structured_parse", "truncated", REPAIRED_FINDING})
# Files of a run folder that a re-score copies unchanged.
COPIED = ("loads.jsonl", "timing.jsonl")
CHANGES_FILE = "rescore_changes.jsonl"


def profile_for(source: dict) -> str:
    """The hub span profile of the catalog format a test-set row came from.

    The same mapping the WS02 round-trip test uses for ``round1.jsonl``:
    ARB files, saropa.com HTML translation memory, synthetic rows, and the
    VS Code / web JSON bundles of the other projects (both of those profiles
    turn on the same span kinds).
    """
    # ARB is the only ICU catalog format in the set; the live checks use the same test.
    if checks.is_arb_row({"source": source}):
        return "arb"
    if source.get("project") == "saropa.com":
        return "html_tm"
    if source.get("project") == "synthetic":
        return "generic"
    return "vscode_l10n"


def _hub_findings(row: dict, translation: str | None, locale: str) -> list[dict]:
    """Hub validator findings for one stored answer, in the stored form."""
    # A missing translation (unparseable structured answer) is scored as empty text,
    # which the validators report as the hard "empty" finding.
    ctx = hv.ValidateContext(locale=locale, profile=profile_for(row.get("source") or {}))
    return [{"id": f.check_id, "severity": f.severity, "detail": f.detail}
            for f in hv.validate(row["english"], translation or "", ctx)]


def rescore_record(record: dict, row: dict) -> dict:
    """A copy of one results.jsonl record with hub findings and a recounted ``hard``."""
    found = _hub_findings(row, record.get("translation"), record["locale"])
    kept = [f for f in record.get("findings", []) if f.get("id") in RUN_FINDINGS]
    findings = found + kept
    return {**record, "findings": findings, "bench_findings": record.get("findings", []),
            "hard": sum(1 for f in findings if f["severity"] == hv.HARD),
            "validator_version": hv.VALIDATOR_VERSION}


def rescore(run_dir: Path, out_dir: Path, rows_by_id: dict[str, dict]) -> dict:
    """Re-score every answer of *run_dir* into *out_dir*; returns counts for the command to print."""
    run_dir, out_dir = Path(run_dir), Path(out_dir)
    # Re-scoring in place would overwrite the measured record of the run.
    if run_dir.resolve() == out_dir.resolve():
        raise ValueError("the output folder must differ from the run folder; the original stays as recorded")
    counts = {"answers": 0, "skipped": 0, "now_hard": 0, "now_clean": 0, "unknown_rows": 0}
    changes: list[dict] = []
    with open(run_dir / "results.jsonl", encoding="utf-8") as src, \
            open(out_dir / "results.jsonl", "w", encoding="utf-8") as dst:
        for line in src:
            if not line.strip():
                continue
            record = json.loads(line)
            row = rows_by_id.get(record.get("row_id", ""))
            # Attempt 0 is a transient error, never an answer; a row missing
            # from the set cannot be scored. Both are copied as they were.
            if record.get("attempt", 0) < 1 or row is None:
                counts["skipped"] += 1
                counts["unknown_rows"] += row is None and record.get("attempt", 0) >= 1
                dst.write(line if line.endswith("\n") else line + "\n")
                continue
            new = rescore_record(record, row)
            counts["answers"] += 1
            was_hard, is_hard = bool(record.get("hard")), bool(new["hard"])
            # A verdict that flips is what the comparison is for (plan 5.9).
            if was_hard != is_hard:
                counts["now_hard" if is_hard else "now_clean"] += 1
                changes.append({key: record.get(key) for key in
                                ("candidate", "mode", "output", "locale", "row_id", "attempt", "phase")}
                               | {"bench_hard_ids": sorted({f["id"] for f in record.get("findings", [])
                                                            if f["severity"] == "hard"}),
                                  "hub_hard_ids": sorted({f["id"] for f in new["findings"]
                                                          if f["severity"] == "hard"})})
            dst.write(json.dumps(new, ensure_ascii=False) + "\n")
    with open(out_dir / CHANGES_FILE, "w", encoding="utf-8") as handle:
        for change in changes:
            handle.write(json.dumps(change, ensure_ascii=False) + "\n")
    meta_path = run_dir / "run_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    meta["rescored"] = {"validator": "hub.validate", "validator_version": hv.VALIDATOR_VERSION,
                        "from": str(run_dir.resolve()), **counts}
    (out_dir / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    for name in COPIED:
        # A run that stopped early may lack these; the report handles missing files.
        if (run_dir / name).is_file():
            shutil.copyfile(run_dir / name, out_dir / name)
    return counts

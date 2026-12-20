"""Benchmark report: hard-check rates, W/A/G, speed, memory, pass or fail (plan 5.7, E1).

Reads a run folder (run_meta.json, results.jsonl, loads.jsonl, timing.jsonl)
and, optionally, a filled judgments.csv with its blind_key.json. Writes one
Markdown file. Every threshold is in ``THRESHOLDS`` so the owner's D17
answers change one place.

A criterion with no data says "not measured" and the candidate's overall
verdict is then "incomplete", never "pass": reports never round up
(plan 4.4).
"""
from __future__ import annotations

import csv
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from bench import blind, rating, server_settings
from bench.adapters import CANDIDATES
# Aliased: render() already uses ``t`` as a loop variable over timing rows.
from hub.l10n import t as _text

# Plan E1 and 5.7 pass criteria (starting values; owner confirms in D17).
THRESHOLDS = {
    "min_spare_gib": 0.5,
    "max_hard_fail_after_retry": 0.005,
    "max_icu_breaks": 0,
    "max_prompt_leaks": 0,
    "max_w_rate": 0.03,
    "max_median_s": 3.0,
    # Decision rule: a challenger needs at least 30% fewer W rows than A.
    "min_w_reduction_vs_a": 0.30,
}
# ICU structure finding IDs: the benchmark's own, then the hub validator's
# (WS15 task 7), so a re-scored run folder is counted the same way.
# The ARB exact-form finding is in both forms so a live run and its re-score count it alike.
ICU_IDS = frozenset({"icu_parse", "icu_skeleton", "icu_branch_spans", "icu_category_invalid", "icu_pound",
                     "icu_category_missing", "icu_exact_form_shared", "icu.parse", "icu.skeleton", "icu.categories",
                     "icu.hash_count", "icu.keyword_translated", "icu.exact_form_shared"})
# Prompt-leak finding IDs, benchmark and hub forms.
LEAK_IDS = frozenset({"prompt_leak", "leak.prompt"})
BASELINE = "A"
MIB_PER_GIB = 1024


def _jsonl(path: Path) -> list[dict]:
    """Lines of a JSONL file, or [] when it does not exist yet."""
    if not path.is_file():
        return []
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def load_judgments(csv_path: Path, key_path: Path | None = None) -> dict[tuple, str]:
    """(candidate, mode, output, locale, row_id) to verdict W/A/G from a filled judgments.csv."""
    key_path = key_path or csv_path.parent / "blind_key.json"
    key = json.loads(key_path.read_text(encoding="utf-8"))
    verdicts: dict[tuple, str] = {}
    with open(csv_path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            verdict = (row.get("verdict") or "").strip().upper()
            item = key["items"].get(row.get("item_id", ""))
            # Unjudged rows and unknown IDs are left out, not counted as G.
            if verdict in ("W", "A", "G") and item:
                verdicts[(item["candidate"], item["mode"], item["output"], item["locale"], item["row_id"])] = verdict
    return verdicts


def _pct(n: int, d: int) -> str:
    """'3/120 (2.5%)', or 'n/a' with no denominator."""
    return f"{n}/{d} ({100 * n / d:.1f}%)" if d else "n/a"


def summarize(run_dir: Path, verdicts: dict[tuple, str] | None = None) -> dict:
    """All numbers the Markdown shows, per system (candidate, mode, output)."""
    run_dir = Path(run_dir)
    meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8")) if (run_dir / "run_meta.json").is_file() else {}
    results = _jsonl(run_dir / "results.jsonl")
    loads = {r["candidate"]: r for r in _jsonl(run_dir / "loads.jsonl")}
    timing = _jsonl(run_dir / "timing.jsonl")
    final = blind.final_answers(results)
    first = {(r["candidate"], r["mode"], r["output"], r["locale"], r["row_id"]): r
             for r in results if r.get("attempt") == 1 and r.get("phase") in ("matrix", "full")}
    errors = Counter(r["candidate"] for r in results if r.get("attempt") == 0)
    systems: dict[tuple, dict] = defaultdict(_new_stats)
    # The same numbers per (system, locale), for the per-locale quality
    # records of contract C11; the Markdown shows only the system totals.
    per_locale: dict[tuple, dict] = defaultdict(_new_stats)
    for ident, rec in final.items():
        verdict = verdicts.get(ident) if verdicts else None
        f1 = first.get(ident)
        for s in (systems[ident[:3]], per_locale[(ident[:3], ident[3])]):
            _accumulate(s, rec, f1, verdict, ident[3])
    # ``final`` is kept so the ratings and the paired comparison can align the same rows across models.
    return {"meta": meta, "systems": systems, "per_locale": per_locale, "loads": loads, "timing": timing, "final": final,
            "errors": errors, "models": {r["candidate"]: r.get("model") for r in results if r.get("model")}}


def _new_stats() -> dict:
    """Empty counters for one system (or one system in one locale)."""
    return {"rows": 0, "first_fail": 0, "final_fail": 0, "icu_breaks": 0, "leaks": 0, "repaired": 0,
            "finding_ids": Counter(), "walls": [], "tps": [], "verdicts": Counter(),
            "locale_verdicts": defaultdict(Counter)}


def _accumulate(s: dict, rec: dict, f1: dict | None, verdict: str | None, locale: str) -> None:
    """Add one row's final record *rec* and first attempt *f1* to the counters *s*."""
    s["rows"] += 1
    if f1 and f1.get("hard"):
        s["first_fail"] += 1
    ids = {f["id"] for f in rec.get("findings", []) if f["severity"] == "hard"}
    if ids:
        s["final_fail"] += 1
        s["finding_ids"].update(ids)
    if ids & ICU_IDS:
        s["icu_breaks"] += 1
    # Rows whose final answer had whitespace or line breaks repaired: shown apart, never folded into a pass count.
    if any(f["id"] == "output_repaired" for f in rec.get("findings", [])):
        s["repaired"] += 1
    # Leaks count on any attempt: a leaked prompt is a defect even if the retry fixed it.
    if any(f["id"] in LEAK_IDS for r in (f1, rec) if r for f in r.get("findings", [])):
        s["leaks"] += 1
    if f1:
        s["walls"].append(f1["wall_s"])
        t = f1.get("timings") or {}
        if t.get("eval_count") and t.get("eval_duration"):
            s["tps"].append(t["eval_count"] / (t["eval_duration"] / 1e9))
    if verdict:
        s["verdicts"][verdict] += 1
        s["locale_verdicts"][locale][verdict] += 1


def _parallel_text(recorded: dict | None) -> str:
    """'4 (process environment)', or 'not recorded' for runs made before WS15 task 4."""
    if not recorded:
        return "not recorded"
    return f"{recorded.get('value')} ({recorded.get('source')})"


def _slot_label(slots: int, recorded: dict | None) -> str:
    """What a timing row measures; more than one slot is never called throughput without a caveat."""
    if server_settings.queueing_only(slots, recorded):
        return "queueing only"
    return "throughput" if slots <= 1 else "unverified (queueing only if -np 1)"


def _p90(values: list[float]) -> float | None:
    """90th percentile (inclusive method), None for fewer than two values."""
    return statistics.quantiles(values, n=10, method="inclusive")[-1] if len(values) >= 2 else None


def _verdict(system: tuple, s: dict, load: dict | None, baseline: dict | None) -> tuple[str, list[str]]:
    """(pass | fail | incomplete, reasons) for one system against THRESHOLDS."""
    t = THRESHOLDS
    reasons: list[str] = []
    incomplete = False
    if not load or load.get("fits_gpu") is None:
        reasons.append("GPU fit: not measured")
        incomplete = True
    elif not load.get("fits_gpu"):
        reasons.append("GPU fit: FAIL (size_vram != size)")
    else:
        spare = (load.get("gpu") or {}).get("spare_at_peak_mib")
        if spare is None:
            reasons.append("spare VRAM: not measured")
            incomplete = True
        elif spare / MIB_PER_GIB < t["min_spare_gib"]:
            reasons.append(f"spare VRAM: FAIL ({spare / MIB_PER_GIB:.2f} GiB)")
    if s["rows"] and s["final_fail"] / s["rows"] > t["max_hard_fail_after_retry"]:
        reasons.append(f"hard failures after retry: FAIL ({_pct(s['final_fail'], s['rows'])})")
    if s["icu_breaks"] > t["max_icu_breaks"]:
        reasons.append(f"ICU breaks: FAIL ({s['icu_breaks']})")
    if s["leaks"] > t["max_prompt_leaks"]:
        reasons.append(f"prompt leaks: FAIL ({s['leaks']})")
    if s["walls"]:
        med = statistics.median(s["walls"])
        if med > t["max_median_s"]:
            reasons.append(f"median latency: FAIL ({med:.2f} s)")
    else:
        reasons.append("latency: not measured")
        incomplete = True
    judged = sum(s["verdicts"].values())
    if not judged:
        reasons.append("blind W rate: not judged")
        incomplete = True
    else:
        w_rate = s["verdicts"]["W"] / judged
        if w_rate > t["max_w_rate"]:
            reasons.append(f"W rate: FAIL ({w_rate:.1%})")
        if baseline and system[0] != BASELINE:
            for locale, counts in s["locale_verdicts"].items():
                base = baseline["locale_verdicts"].get(locale)
                if base and sum(base.values()) and sum(counts.values()):
                    if counts["W"] / sum(counts.values()) > base["W"] / sum(base.values()):
                        reasons.append(f"locale {locale}: FAIL (W rate worse than {BASELINE})")
    failed = any("FAIL" in r for r in reasons)
    return ("fail" if failed else "incomplete" if incomplete else "pass"), reasons


def ratings(summary: dict, default_id: str | None = None) -> dict | None:
    """The ``bench-rating.v1`` document of a run (see ``bench.rating``); None without a full-set system.

    The comparison default is the argument, else the one the command set on the summary, else ``BASELINE``.
    """
    default_id = default_id or summary.get("default_id") or BASELINE
    info = {cid: {"model_id": (CANDIDATES[cid].model_id if cid in CANDIDATES else cid),
                  "tag": (summary["loads"].get(cid) or {}).get("model") or summary["models"].get(cid)
                  or (CANDIDATES[cid].model if cid in CANDIDATES else "")} for cid in full_set_systems(summary)}
    return rating.compute(summary.get("final", {}), full_set_systems(summary), summary["meta"], default_id, info)


def _rating_section(doc: dict) -> list[str]:
    """Markdown lines for the ratings, the paired comparison with the default and the notes."""
    row_set = doc["row_set"]
    lines = ["", f"## {_text('bench.rating.report_heading')}", "",
             _text("bench.rating.report_rule", rows=row_set["rows"], minimum=doc["minimum"],
                   per_language=", ".join(f"{loc} {n}" for loc, n in row_set["per_language"].items()))]
    if not row_set["same_rows_for_every_model"]:
        lines.append("The models were not answered on identical rows; the paired comparison uses only the rows both answered.")
    langs = doc["languages"]
    lines += ["", "| Model | " + " | ".join(langs) + " | Overall |", "|---|" + "---|" * (len(langs) + 1)]

    def cell(c: dict) -> str:
        """'9.4 (155 of 167)', or 'not tested'."""
        return f"{c['rating']:.1f} ({c['passed']} of {c['tested']})" if c["rating"] is not None else "not tested"

    for m in doc["models"]:
        lines.append(f"| {m['id']} {m['tag']}{' (default)' if m['is_default'] else ''} | "
                     + " | ".join(cell(m["languages"][loc]) for loc in langs) + f" | {cell(m['overall'])} |")
    lines += ["", "Passed before the automatic fixes (for comparison): "
              + "; ".join(f"{m['id']} " + ", ".join(f"{loc} {m['languages'][loc]['passed_unrepaired']}" for loc in langs)
                          for m in doc["models"]), ""]
    lines += ["| Candidate | Where | Wins | Ties | Losses | Rows paired | Rows only one answered | Result |",
              "|---|---|---|---|---|---|---|---|"]
    for m in doc["models"]:
        if not m["paired"]:
            continue
        for where, p in [("all", m["paired"]["overall"])] + list(m["paired"]["languages"].items()):
            lines.append(f"| {m['id']} | {where} | {p['wins']} | {p['ties_pass'] + p['ties_fail']} | {p['losses']} | "
                         f"{p['paired']} | {p['unpaired_candidate'] + p['unpaired_default']} | {p['verdict']} |")
    lines.append("")
    for m in doc["models"]:
        lines.append(f"- **{m['id']}**: {m['verdict_text']['text']}"
                     + (f" {m['worse_in']['text']}" if m.get("worse_in") else "")
                     + (f" {m['next_action']['text']}" if m.get("next_action") else ""))
    for m in doc["models"]:
        lines += ["", f"### Notes for {m['id']} {m['tag']}", ""]
        lines += [f"- {line['text']}" for line in m["overall"]["note"]]
    lines += ["", "Hebrew plural forms: " + "; ".join(
        _text("bench.rating.report_cldr", categories=", ".join(r["categories"]),
              checked=(r["local_cldr"] or {}).get("checked_with", "not checked") + ", CLDR " + str((r["local_cldr"] or {}).get("cldr", "?")))
        + f" Status: {r['status']}." for m in doc["models"][:1] for loc, r in m["plural_rules"].items() if loc == "he")]
    return lines


def full_set_systems(summary: dict) -> dict[str, tuple]:
    """Candidate ID to its full-set system (candidate, mode, output), from run_meta's full_combo."""
    combos = summary["meta"].get("full_combo", {})
    found = {}
    for system in summary["systems"]:
        combo = combos.get(system[0])
        if combo and (system[1], system[2]) == tuple(combo):
            found[system[0]] = system
    return found


def render(summary: dict) -> str:
    """The Markdown report."""
    meta, systems, loads = summary["meta"], summary["systems"], summary["loads"]
    lines = ["# Benchmark report", ""]
    if meta:
        lines += [f"- Round {meta.get('round')}, set `{meta.get('set')}` (sha256 `{str(meta.get('set_sha256'))[:16]}`)",
                  # A small comparison must not be read as the full protocol's result.
                  f"- size {meta.get('size', 'not recorded')}",
                  f"- num_ctx {meta.get('num_ctx')}, locales {', '.join(meta.get('locales', []))}",
                  f"- started {meta.get('started')}, Ollama {meta.get('ollama_version')}",
                  # WS15 task 4: the server slot setting decides what the slot rows measure.
                  f"- server {server_settings.NAME}: {_parallel_text(meta.get('ollama_num_parallel'))}"]
        # A run that fixed a model size says which, so two sizes of one model are never confused in the report.
        quants = meta.get("quant") or {}
        if quants:
            lines.append(f"- {_text('bench.quant.report_heading')}:")
            # The size is formatted in its own statement: the same quote inside a nested f-string is a syntax
            # error before Python 3.12, and this file must load on every supported interpreter.
            for cid, q in sorted(quants.items()):
                gb_text = "{:.1f}".format(float(q.get("download_gb") or 0))
                lines.append("  - " + _text("bench.quant.run_line", cid=cid, model=q.get("model"), quant=q.get("quant"), gb=gb_text))
        lines.append("")
    lines += ["## Hard checks per system", "",
              "| System | Rows | Fail 1st attempt | Fail after retry | ICU breaks | Prompt leaks | Median s | p90 s | Tokens/s | Top findings |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for system in sorted(systems):
        s = systems[system]
        med = f"{statistics.median(s['walls']):.2f}" if s["walls"] else "n/a"
        p90 = _p90(s["walls"])
        tps = f"{statistics.median(s['tps']):.1f}" if s["tps"] else "n/a"
        top = ", ".join(f"{k} {v}" for k, v in s["finding_ids"].most_common(4)) or "none"
        # Formatted first: an f-string inside an f-string is a syntax error before Python 3.12.
        p90_text = "{:.2f}".format(p90) if p90 is not None else "n/a"
        lines.append(f"| {'/'.join(system)} | {s['rows']} | {_pct(s['first_fail'], s['rows'])} | "
                     f"{_pct(s['final_fail'], s['rows'])} | {s['icu_breaks']} | {s['leaks']} | {med} | "
                     f"{p90_text} | {tps} | {top} |")
    repaired_rows = [(system, systems[system]["repaired"]) for system in sorted(systems) if systems[system]["repaired"]]
    if repaired_rows:
        # The repair is part of every pass above; this shows how many rows owed their edge whitespace or line breaks to it.
        lines += ["", "## Repaired whitespace", "",
                  "Final answers whose leading or trailing whitespace or line-break form was restored from the English "
                  "text before checking (the other checks are unchanged):", ""]
        lines += [f"- {'/'.join(system)}: {count} of {systems[system]['rows']} rows" for system, count in repaired_rows]
    lines += ["", "## Memory per candidate", "",
              "| Candidate | Model | size | size_vram | Fits GPU | Load s | Peak used MiB | Spare MiB | Unloaded | Note |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for cid, load in sorted(loads.items()):
        gpu = load.get("gpu") or {}
        lines.append(f"| {cid} | {load.get('model')} | {load.get('size')} | {load.get('size_vram')} | "
                     f"{load.get('fits_gpu')} | {load.get('load_wall_s', 0) or 0:.1f} | {gpu.get('peak_used_mib')} | "
                     f"{gpu.get('spare_at_peak_mib')} | {load.get('unloaded')} | {load.get('skipped', '')} |")
    if summary["timing"]:
        lines += ["", "## Throughput (timing subset)", "",
                  "| Candidate | Slots | Repeat | Requests | Errors | Elapsed s | Strings/s | Median s | Measures |",
                  "|---|---|---|---|---|---|---|---|---|"]
        recorded = meta.get("ollama_num_parallel")
        for t in summary["timing"]:
            sps = f"{t['strings_per_s']:.2f}" if t.get("strings_per_s") else "n/a"
            med = f"{t['median_s']:.2f}" if t.get("median_s") else "n/a"
            lines.append(f"| {t['candidate']} | {t['slots']} | {t['repeat']} | {t['requests']} | {t['errors']} | "
                         f"{t['elapsed_s']:.1f} | {sps} | {med} | "
                         f"{_slot_label(t['slots'], recorded)} |")
        if any(t["slots"] > 1 for t in summary["timing"]):
            # The server's real slot count (llama-server -np) is not readable here.
            lines += ["", "Rows with 2 or more slots measure only queueing when the server runs one parallel "
                      "slot (-np 1). The configured setting is not proof of the running server's -np."]
    if summary["errors"]:
        lines += ["", "Transient errors (not counted as attempts): "
                  + ", ".join(f"{k} {v}" for k, v in sorted(summary["errors"].items()))]
    lines += ["", "## Blind judgments (W/A/G)", ""]
    any_judged = any(sum(s["verdicts"].values()) for s in systems.values())
    if not any_judged:
        lines.append("Not judged: no filled judgments.csv was given.")
    else:
        lines += ["| System | Judged | W | A | G | W rate |", "|---|---|---|---|---|---|"]
        for system in sorted(systems):
            v = systems[system]["verdicts"]
            n = sum(v.values())
            lines.append(f"| {'/'.join(system)} | {n} | {v['W']} | {v['A']} | {v['G']} | "
                         f"{(v['W'] / n):.1%} |" if n else f"| {'/'.join(system)} | 0 | | | | n/a |")
    # Owner ruling: the absolute limits no longer decide anything; the paired comparison below does.
    lines += ["", "## Pass or fail against plan 5.7 (reference only; full-set system per candidate)", "",
              _text("bench.rating.legacy_gate_note"), ""]
    full_systems = full_set_systems(summary)
    base_sys = full_systems.get(BASELINE)
    baseline = systems.get(base_sys) if base_sys else None
    verdict_of: dict[str, str] = {}
    for cid, system in sorted(full_systems.items()):
        verdict, reasons = _verdict(system, systems[system], loads.get(cid), baseline)
        verdict_of[cid] = verdict
        lines.append(f"- **{cid}** ({'/'.join(system)}): **{verdict}**" + (f"; {'; '.join(reasons)}" if reasons else ""))
    doc = ratings(summary)
    if doc:
        lines += _rating_section(doc)
    lines += ["", "## Decision rule (EARLY TEST E1)", ""]
    if "B" in full_systems and baseline:
        b = systems[full_systems["B"]]
        wa, wb = baseline["verdicts"]["W"], b["verdicts"]["W"]
        if not sum(baseline["verdicts"].values()) or not sum(b["verdicts"].values()):
            lines.append("Not decided: A and B both need blind judgments.")
        else:
            reduction = (wa - wb) / wa if wa else 0.0
            ok = verdict_of.get("B") == "pass" and reduction >= THRESHOLDS["min_w_reduction_vs_a"]
            lines.append(f"W rows: A {wa}, B {wb}; reduction {reduction:.0%} (needs at least "
                         f"{THRESHOLDS['min_w_reduction_vs_a']:.0%}) and B must pass every criterion. "
                         f"Result: {'B replaces A' if ok else 'A stays'}.")
    else:
        lines.append("Not decided: the run lacks a full-set system for A or B.")
    return "\n".join(lines) + "\n"


# docs/contracts/bench-report.v1.md: what the Benchmark screen reads.
REPORT_SCHEMA = "bench-report.v1"
DEFAULT_SET_NAME = "round1.jsonl"


def json_view(summary: dict) -> dict:
    """The ``bench-report.v1`` document; ``report`` and ``quality`` are for the caller to fill.

    Same full-set systems and same pass rules as the Markdown, so the screen
    and the file cannot disagree. A figure with no data is null, never 0.
    """
    meta, systems, loads = summary["meta"], summary["systems"], summary["loads"]
    date = str(meta.get("started") or "")[:10] or None
    full = full_set_systems(summary)
    baseline = systems.get(full[BASELINE]) if BASELINE in full else None
    models = []
    for cid, system in sorted(full.items()):
        s = systems[system]
        cand = CANDIDATES.get(cid)
        load = loads.get(cid) or {}
        verdict, reasons = _verdict(system, s, loads.get(cid), baseline)
        judged = sum(s["verdicts"].values())
        models.append({
            "id": cid, "model_id": cand.model_id if cand else cid,
            "tag": load.get("model") or summary["models"].get(cid) or (cand.model if cand else ""),
            # The same mode string as the quality records, so the two can be matched.
            "mode": f"{system[1]}/{system[2]}/{cid}",
            "broken_rate": s["final_fail"] / s["rows"] if s["rows"] else None,
            "good_rate": s["verdicts"]["G"] / judged if judged else None,
            "wrong_rate": s["verdicts"]["W"] / judged if judged else None,
            "sample": s["rows"], "judged": judged, "date": date,
            # The window each candidate ran at, from its load record (the run's one `num_ctx` is only the request;
            # a model with a larger floor, such as Hy-MT3, ran at its own). Null when the run did not record it.
            "num_ctx": load.get("num_ctx"), "context_length": load.get("context_length"),
            # Final answers whose edge spaces or line breaks the automatic fix restored before checking.
            "repaired": s["repaired"],
            # "incomplete" is neither pass nor fail.
            "gate_pass": {"pass": True, "fail": False}.get(verdict),
            "verdict": verdict, "reasons": reasons})
        # The fixed size of a llama.cpp contestant. Added only when the run fixed one (`bench_run --quant`): the
        # documented shape has no quant key otherwise, and an always-present null broke the contract test.
        fixed = (meta.get("quant") or {}).get(cid)
        if fixed:
            models[-1]["quant"] = fixed
    # The ratings and the paired comparison with the default (docs/contracts/bench-rating.v1.md); null without a full set.
    return {"schema": REPORT_SCHEMA, "report": None, "quality": None, "date": date, "size": meta.get("size"),
            # The window the run asked every model for; a model's own `num_ctx` above can be larger.
            "num_ctx": meta.get("num_ctx"),
            "ratings": ratings(summary),
            "set": Path(str(meta.get("set") or DEFAULT_SET_NAME)).name,
            "languages": list(meta.get("locales") or []), "models": models}


# Contract C11 (WS15 task 1): quality.v1.json, read by the model registry (WS17).
QUALITY_SCHEMA = "quality.v1"
QUALITY_FILE = "quality.v1.json"
CHECK_JUDGE = "automatic hard checks (bench.checks)"
TIMING_JUDGE = "wall time per request, first attempt"
DEFAULT_JUDGE = "blind judge (name not given)"
ALL_LOCALES = "*"


def _record(base: dict, locale: str, metric: str, numerator, denominator: int, value, judge: str) -> dict:
    """One C11 record; the common fields come from *base*."""
    return {**base, "locale": locale, "metric": metric, "numerator": numerator, "denominator": denominator,
            "value": value, "judge": judge, "source": "measured"}


def _metric_records(base: dict, locale: str, s: dict, judge: str) -> list[dict]:
    """Every C11 metric for one counter set; a metric with no denominator is left out (invalid record)."""
    out: list[dict] = []
    judged = sum(s["verdicts"].values())
    if judged:
        for metric, letter in (("good_rate", "G"), ("awkward_rate", "A"), ("wrong_rate", "W")):
            n = s["verdicts"][letter]
            out.append(_record(base, locale, metric, n, judged, n / judged, judge))
    if s["rows"]:
        out.append(_record(base, locale, "hard_fail_after_retry_rate", s["final_fail"], s["rows"],
                           s["final_fail"] / s["rows"], CHECK_JUDGE))
        # Counts: the value is the count itself; the denominator gives the rows it came from.
        out.append(_record(base, locale, "icu_break_count", s["icu_breaks"], s["rows"], s["icu_breaks"], CHECK_JUDGE))
        out.append(_record(base, locale, "prompt_leak_count", s["leaks"], s["rows"], s["leaks"], CHECK_JUDGE))
    if s["walls"]:
        # A median has no natural numerator: numerator and denominator both give
        # the sample size, so the record still says how many requests it rests on.
        n = len(s["walls"])
        out.append(_record(base, locale, "median_s_per_string", n, n, statistics.median(s["walls"]), TIMING_JUDGE))
    return out


def quality_records(summary: dict, judge: str = "") -> list[dict]:
    """C11 records for each candidate's full-set system: all locales ("*") first, then each locale.

    Matrix-only systems are left out: they cover the placeholder and markup
    rows only, and a registry record for them would read as whole-set quality.
    """
    meta = summary["meta"]
    started = str(meta.get("started") or "")
    test_date = started[:10] or "unknown"
    set_name = Path(str(meta.get("set") or "round1.jsonl")).name
    judge = judge.strip() or DEFAULT_JUDGE
    out: list[dict] = []
    for cid, system in sorted(full_set_systems(summary).items()):
        cand = CANDIDATES.get(cid)
        load = summary["loads"].get(cid) or {}
        base = {"schema": QUALITY_SCHEMA, "test_id": f"bench-round{meta.get('round', '?')}-{test_date}",
                "test_date": test_date, "domain": f"Saropa UI strings, bench/sets/{set_name}",
                "model_id": cand.model_id if cand else cid,
                "model_tag": load.get("model") or summary["models"].get(cid) or (cand.model if cand else ""),
                # The digest comes from /api/tags at run time; a run without it says so.
                "model_digest": load.get("digest") or "not recorded",
                # The C11 importer (hub.models.model_quality) refuses fields it
                # does not know and identifies a figure by test, model, tag,
                # mode, locale and metric. A and A0 (and C and C0) share model
                # and tag, so the mode names the output and the candidate too.
                "mode": f"{system[1]}/{system[2]}/{cid}",
                "notes": f"benchmark candidate {cid}: {cand.note if cand else cid}"}
        out += _metric_records(base, ALL_LOCALES, summary["systems"][system], judge)
        for (sys_key, locale), stats in sorted(summary["per_locale"].items()):
            if sys_key == system:
                out += _metric_records(base, locale, stats, judge)
    return out


RATING_FILE = "rating.v1.json"
RATING_JUDGE = "automatic checks after automatic whitespace and line-break repair (no model judge, no native speakers)"


def rating_records(summary: dict) -> list[dict]:
    """Quality-store records for the check ratings: separate test id from the quality records, so both can be imported."""
    doc = ratings(summary)
    if not doc:
        return []
    meta = summary["meta"]
    test_date = str(meta.get("started") or "")[:10] or "unknown"
    set_name = Path(str(meta.get("set") or DEFAULT_SET_NAME)).name
    rows = doc["row_set"]
    base = {"schema": QUALITY_SCHEMA, "test_id": f"bench-round{meta.get('round', '?')}-{test_date}-rating",
            "test_date": test_date, "test_label": f"Check rating, round {meta.get('round', '?')}",
            "domain": f"Saropa UI strings, bench/sets/{set_name}, full set ({rows['rows']} strings, same rows for every model)",
            "rubric": "10 x strings passing every check after automatic fixes / strings tested; "
                      f"minimum {doc['minimum']} strings per language; not a measure of natural wording",
            "model_digest": "not recorded", "judge": RATING_JUDGE}
    return rating.quality_records(doc, base)


def write_rating(summary: dict, folder: Path) -> Path:
    """Write rating.v1.json (importable quality records) into *folder*; nothing is imported."""
    target = Path(folder) / RATING_FILE
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(rating_records(summary), handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    return target


def write_quality(summary: dict, folder: Path, judge: str = "") -> Path:
    """Write quality.v1.json (a JSON list of records) into *folder*; returns its path."""
    target = Path(folder) / QUALITY_FILE
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(quality_records(summary, judge), handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    return target

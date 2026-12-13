"""Quality-gate rules: gates that check nothing, baselines that grew, gates that only report.

Source: contacts bugs ``BUG_l10n_baselines_and_report_only_gates`` (an empty required-keys
guard file, baselines that hide a backlog) and ``BUG_l10n_new_garbled_translations_do_not_block``
(a garble gate that returns 0 unless a flag or ``SAROPA_L10N_FAIL_ON_GARBLE=1`` is set).

All three are read-only. None has a hub fix button: which keys may never ship in English, what a
baseline may hold and whether a gate blocks are the project owner's decisions, so each rule's
fix is a plain sentence in ``health.json`` saying what to do and where (``health.fix.<rule id>``).
A file a rule must judge but cannot parse is a finding, because the QA engine closes a report
when its rule ran and found nothing.
"""
from __future__ import annotations

import re
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.rules_qa_files import line_of, load_json, sources, suffixed
from hub.configcheck.runner import ConfigFinding, Rule, finding

# Names of the guard file that lists keys no locale may ship in English.
_REQUIRED_NAME = re.compile(r"required[_-]?keys", re.IGNORECASE)
# Property names a required-keys file keeps its list under.
_REQUIRED_PROPS = ("required_keys", "requiredKeys", "keys")

# A total a baseline records about itself -> how its entries are counted.
# "pairs" maps a locale to a list of keys; "counts" maps a file to a number.
_TOTALS = {
    "total_keys": "pairs_keys",
    "total_hardcoded": "counts_sum",
    "files_with_hardcoded": "counts_len",
    "locales": "pairs_len",
}

# A gate opt-in: an environment variable or a command-line flag that turns blocking ON for garble
# (or a similar quality check). A gate that blocks by default has no such opt-in.
_OPT_IN = re.compile(
    r"""\w*FAIL_ON_\w*GARBLE\w*|--fail-on-(?:new-)?garble|fail_on_(?:new_)?garble""",
    re.IGNORECASE)
# Words that show the file is about garbled / corrupt translation text.
_GARBLE_WORD = re.compile(r"garble", re.IGNORECASE)
# Blocking is the default when the variable only DISABLES the gate (!= "0", or the flag defaults to True).
_DEFAULT_ON = re.compile(r"""FAIL_ON_\w*GARBLE\w*["']?\s*(?:,\s*["']1["'])?\)?\s*!=\s*["']0["']"""
                         r"""|fail_on_\w*garble\w*\s*(?::\s*bool)?\s*=\s*True""",
                         re.IGNORECASE)
# Suffixes of gate scripts worth reading (the same set the other rules call code).
_SCRIPT_SUFFIXES = frozenset({".py", ".js", ".mjs", ".ts", ".sh", ".ps1", ".dart"})


def _required_files(root: Path) -> list[Path]:
    """Non-test JSON files whose name says they hold the required-keys list."""
    return [p for p in suffixed(root, ".json") if _REQUIRED_NAME.search(p.stem)]


def _check_required_keys(root: Path) -> list[ConfigFinding]:
    """A required-keys guard file whose list is empty, so the guard checks nothing."""
    out = []
    for path in _required_files(root):
        data, problem = load_json(path)
        rel = files.rel(root, path)
        # A file that cannot be read is not a file that was shown to hold keys.
        if problem:
            out.append(finding(REQUIRED_EMPTY, rel, f"required-keys file {problem}; not checked"))
            continue
        listed = _required_list(data)
        # A shape with no list at all cannot be judged either.
        if listed is None:
            out.append(finding(REQUIRED_EMPTY, rel, "required-keys file has no list of keys; not checked"))
        elif not listed:
            out.append(finding(REQUIRED_EMPTY, rel,
                               "the list of required keys is empty: the guard passes for every locale"))
    return out


def _required_list(data: object) -> list | dict | None:
    """The list (or map) of keys inside a required-keys document; None when the shape is unknown."""
    # A bare list is the whole list.
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for prop in _REQUIRED_PROPS:
            value = data.get(prop)
            if isinstance(value, (list, dict)):
                return value
    return None


def required_key_names(root: Path) -> list[tuple[str, list[str]]]:
    """``(relative file, key names)`` of every readable required-keys guard file.

    The one reader of the guard file's shape for callers outside this module (the project check judges
    each language against these names). A file that cannot be read or has no list gives no names here:
    ``gate.required_keys_empty`` already reports that, so it is never said twice.
    """
    out = []
    for path in _required_files(root):
        data, problem = load_json(path)
        listed = None if problem else _required_list(data)
        # A map lists its keys as the member names; a list holds them directly.
        names = list(listed) if isinstance(listed, dict) else [n for n in (listed or []) if isinstance(n, str)]
        if names:
            out.append((files.rel(root, path), names))
    return out


def _baselines(root: Path) -> list[Path]:
    """Baseline JSON files (``*baseline*.json``), tests excluded."""
    return [p for p in suffixed(root, ".json") if "baseline" in p.name.lower()]


def _entry_count(data: dict, how: str) -> int | None:
    """How many entries the baseline really holds, by the counting rule *how*; None when the shape differs."""
    pairs, counts = data.get("pairs"), data.get("counts")
    if how == "pairs_len" and isinstance(pairs, dict):
        return len(pairs)
    if how == "pairs_keys" and isinstance(pairs, dict):
        return sum(len(v) for v in pairs.values() if isinstance(v, (list, dict)))
    if how == "counts_len" and isinstance(counts, dict):
        return len(counts)
    if how == "counts_sum" and isinstance(counts, dict):
        return sum(v for v in counts.values() if isinstance(v, int) and not isinstance(v, bool))
    return None


def _check_baseline_grew(root: Path) -> list[ConfigFinding]:
    """A baseline holding more entries than the total it records, so entries were added after the snapshot.

    Git is never called, so "grew" is judged inside the file: a baseline written by its tool states
    its own total, and an entry added by hand (or a merge) pushes the real count above it. A
    baseline accepts known backlog; one that keeps growing hides new defects.
    """
    out = []
    for path in _baselines(root):
        data, problem = load_json(path)
        # An unparseable baseline is another rule's finding; only a readable one is counted here.
        if problem or not isinstance(data, dict):
            continue
        rel = files.rel(root, path)
        for total_key, how in _TOTALS.items():
            recorded = data.get(total_key)
            if not isinstance(recorded, int) or isinstance(recorded, bool):
                continue
            actual = _entry_count(data, how)
            # More entries than recorded: the baseline grew after its tool wrote it.
            if actual is not None and actual > recorded:
                out.append(finding(BASELINE_GREW, rel,
                                   f"records {total_key} = {recorded} but holds {actual} entries "
                                   f"({actual - recorded} added since the snapshot)"))
    return out


def _gate_scripts(root: Path) -> list[tuple[str, str]]:
    """(relative path, text) of non-test scripts that name garbled translations."""
    out = []
    for suffix in sorted(_SCRIPT_SUFFIXES):
        for rel, text in sources(root, suffix):
            if _GARBLE_WORD.search(text) and _OPT_IN.search(text):
                out.append((rel, text))
    return out


def _check_report_only(root: Path) -> list[ConfigFinding]:
    """A garble gate that blocks only when a flag or environment variable opts in."""
    out = []
    for rel, text in _gate_scripts(root):
        # A gate whose variable only disables it blocks by default: nothing to report.
        if _DEFAULT_ON.search(text):
            continue
        match = _OPT_IN.search(text)
        out.append(finding(REPORT_ONLY, f"{rel}:{line_of(text, match.start())}",
                           f"the garble gate returns success unless {match.group(0)} is set, so garbled "
                           "translations never stop a run by default"))
    return out


REQUIRED_EMPTY = Rule(
    rule_id="gate.required_keys_empty", severity="low",
    summary="Required-keys guard file lists no keys",
    applies=lambda root: bool(_required_files(root)), check=_check_required_keys,
    audit_refs={"contacts": "contacts #13"})

BASELINE_GREW = Rule(
    rule_id="validator.baseline_grew", severity="medium",
    summary="Baseline holds more entries than the total it records",
    applies=lambda root: bool(_baselines(root)), check=_check_baseline_grew,
    audit_refs={"contacts": "contacts #13"})

REPORT_ONLY = Rule(
    rule_id="gate.garble_report_only", severity="medium",
    summary="Garble gate reports but does not block by default",
    applies=lambda root: bool(_gate_scripts(root)), check=_check_report_only,
    audit_refs={"contacts": "contacts #16"})

RULES = [REQUIRED_EMPTY, BASELINE_GREW, REPORT_ONLY]

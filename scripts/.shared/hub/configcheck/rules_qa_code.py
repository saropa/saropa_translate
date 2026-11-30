"""Pipeline and runtime code rules for QA queue reports (``bugs/qa_queue/``).

Each rule detects a condition one report states about committed source, so the
rule can say both "still there" and "gone". ``applies`` is true while the
subject file exists in either its broken or its fixed form: a rule that stops
applying after a fix could never close its report.

* Model name tested as a substring of ``l10n.yaml`` (contacts #1).
* Model readiness decided by the model family name (saropa_drift_advisor #14).
* Owner-run gate that only blocks agent environments (jupiter-tablet J8).
* Translation packages imported but not declared (saropa.com #14).
* Coverage rounded up to 100 while strings are missing (saropa_lints #7).
* Coverage notice stating unmeasured facts (saropa_drift_advisor #7).
* Parallel prefetch test without a redirected provenance path (saropa_workspace S0-W2).
* Extension runtime that loads the English catalog only (saropa_workspace #1).
* A .NET resource set that skips the fill, check and process steps (web.app.dotnet N1).
"""
from __future__ import annotations

import re
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.rules_qa_files import line_of, load_json, named, sources, suffixed
from hub.configcheck.runner import ConfigFinding, Rule, finding

# f"arb-translate-model: {model}" not in content
_MODEL_SUBSTRING = re.compile(r"""f(["'])arb-translate-model:\s*\{[^}]+\}\1\s+(?:not\s+)?in\s+\w+""")
# model_family = _MODEL.split(":")[0]
_FAMILY = re.compile(r"""^[ \t]*(\w+)\s*=\s*[\w.]+\.split\(\s*["']:["']\s*\)\[0\]""", re.M)
# The gate that returns early when no agent variable is set.
_AGENT_ONLY = re.compile(r"^[ \t]*if not (?:signals|agent_signals\([^)]*\))[ \t]*(?:or\b|:)", re.M)
# Import name -> distribution name of the translation packages the report lists.
_PACKAGES = {"deep_translator": "deep-translator", "ctranslate2": "ctranslate2",
             "sentencepiece": "sentencepiece"}
_IMPORT = re.compile(r"^[ \t]*(?:from|import)[ \t]+(" + "|".join(_PACKAGES) + r")\b", re.M)
# round(100 * s.translated / needs): 99.5 and above becomes 100.
_ROUND_UP = re.compile(r"\bround\(\s*100(?:\.0)?\s*\*\s*[\w.]*translated\b")
_EMPTY_COVERAGE = re.compile(r"\bNLS_COVERAGE\b[^=\n]*=\s*\{\s*\}")
_VIEWER_CLAIM = "database viewer itself is fully localized"
# The test redirects the file by naming it to a patch, or by assigning it.
_PATH_REDIRECT = re.compile(r"""["']_PROVENANCE_PATH["']|\.\s*_PROVENANCE_PATH\s*=[^=]""")
# A catalog other than English, the editor's display language, or a setter another module calls.
_PICKS_LOCALE = re.compile(r"env\.language|VSCODE_NLS_CONFIG|\bset(?:Locale|Catalog|Language)\b"
                           r"|locales/(?!en\.json)")
# The three steps web.app.dotnet runs on each regional resource set.
_SET_STEPS = ("FillDictionary", "CheckDictionary", "ProcessDictionary")
_SUBJECT_SET, _MODEL_SET = "ResourcesEnGB", "ResourcesEnAU"


def _matches(root: Path, suffix: str, pattern: re.Pattern) -> list[tuple[str, int, re.Match]]:
    """(file, line, match) for every non-comment match of *pattern* in sources with *suffix*."""
    out = []
    for rel, text in sources(root, suffix):
        for match in pattern.finditer(text):
            line = line_of(text, match.start())
            # A comment quoting the old code is not the old code.
            if not files.is_comment(text.splitlines()[line - 1]):
                out.append((rel, line, match))
    return out


def _mentions(word: str, suffix: str = ".py"):
    """An ``applies`` predicate: some non-test source with *suffix* mentions *word* (any case)."""
    return lambda root: any(word in text.lower() for _rel, text in sources(root, suffix))


def _has(name: str, *, tests: bool = False):
    """An ``applies`` predicate: the project holds a file called *name*."""
    return lambda root: bool(named(root, name, tests=tests))


def _check_model_substring(root: Path) -> list[ConfigFinding]:
    """The model setting is searched for as a substring, so a longer model name satisfies it."""
    return [finding(MODEL_SUBSTRING, f"{rel}:{line}",
                    "model name is tested as a substring of l10n.yaml: flash also matches flash-lite, so the "
                    "setting is never rewritten")
            for rel, line, _match in _matches(root, ".py", _MODEL_SUBSTRING)]


def _check_model_family(root: Path) -> list[ConfigFinding]:
    """Any installed model of the same family counts as the requested model being installed."""
    out = []
    for rel, text in sources(root, ".py"):
        for match in _FAMILY.finditer(text):
            name = re.escape(match.group(1))
            # Only a substring test over a list of models is the reported defect.
            if re.search(rf"any\(\s*{name}\s+in\s+\w+\s+for\b", text):
                out.append(finding(MODEL_FAMILY, f"{rel}:{line_of(text, match.start())}",
                                   "model readiness is a substring test on the family name: another size or "
                                   "variant reports ready"))
    return out


def _check_agent_only_gate(root: Path) -> list[ConfigFinding]:
    """An owner-run gate that lets every process without agent variables start a run."""
    out = []
    for path in named(root, "owner_run_gate.py"):
        rel = files.rel(root, path)
        text = files.read_text(path)
        # A gate this rule cannot read is not a passing gate.
        if text is None:
            out.append(finding(AGENT_ONLY_GATE, rel, "owner-run gate could not be read; not checked"))
            continue
        match = _AGENT_ONLY.search(text)
        if match:
            out.append(finding(AGENT_ONLY_GATE, f"{rel}:{line_of(text, match.start())}",
                               "the go-ahead is required only inside an agent environment: a scheduler or CI "
                               "job starts a translation run without it"))
    return out


def _declared(root: Path) -> str:
    """Lower-case text of every requirements and pyproject file, with ``_`` spelled as ``-``."""
    paths = [p for p in suffixed(root, ".txt") if "requirements" in p.name.lower()]
    paths += named(root, "pyproject.toml")
    return "\n".join(files.read_text(p) or "" for p in paths).lower().replace("_", "-")


def _check_undeclared(root: Path) -> list[ConfigFinding]:
    """A translation package a script imports and no requirements file lists."""
    declared = _declared(root)
    seen: dict[str, str] = {}
    for rel, line, match in _matches(root, ".py", _IMPORT):
        dist = _PACKAGES[match.group(1)]
        # A line that starts with the name (after spaces) declares it; a comment does not.
        if not re.search(rf"""(?m)^[ \t"']*{re.escape(dist)}\b""", declared):
            seen.setdefault(dist, f"{rel}:{line}")
    return [finding(UNDECLARED, where, f"{dist} is imported but no requirements file or pyproject.toml lists it")
            for dist, where in sorted(seen.items())]


def _check_round_up(root: Path) -> list[ConfigFinding]:
    """A generator that rounds coverage, or a coverage file that already says 100 with strings missing."""
    out = []
    for path in named(root, "generate_locales.py"):
        text = files.read_text(path)
        rel = files.rel(root, path)
        # An unreadable generator is not a fixed one.
        if text is None:
            out.append(finding(ROUND_UP, rel, "generator could not be read; rounding not checked"))
            continue
        match = _ROUND_UP.search(text)
        if match:
            out.append(finding(ROUND_UP, f"{rel}:{line_of(text, match.start())}",
                               "coverage is rounded: a locale with missing strings reports 100%"))
    for path in named(root, "locale_coverage.json"):
        data, problem = load_json(path)
        rel = files.rel(root, path)
        locales = data.get("locales") if isinstance(data, dict) else None
        # A coverage file of another shape cannot be judged, so it does not pass.
        if problem or not isinstance(locales, dict):
            out.append(finding(ROUND_UP, rel, f"coverage file {problem or 'has no locales object'}; not checked"))
            continue
        full = sorted(code for code, row in locales.items()
                      if isinstance(row, dict) and row.get("coveragePct") == 100 and row.get("missing", 0) > 0)
        if full:
            out.append(finding(ROUND_UP, rel, f"100% with strings missing: {', '.join(full)}"))
    return out


def _check_coverage_notice(root: Path) -> list[ConfigFinding]:
    """An empty measured-coverage table, or a fixed claim that the viewer is fully localized."""
    out = []
    for data in named(root, "nls-coverage-data.ts"):
        text = files.read_text(data)
        rel = files.rel(root, data)
        # An unreadable table is not a filled one.
        if text is None:
            out.append(finding(COVERAGE_NOTICE, rel, "coverage table could not be read; not checked"))
            continue
        match = _EMPTY_COVERAGE.search(text)
        if match:
            out.append(finding(COVERAGE_NOTICE, f"{rel}:{line_of(text, match.start())}",
                               "NLS_COVERAGE is empty: every translated display language reads 0%"))
    for rel, text in sources(root, ".ts"):
        at = text.find(_VIEWER_CLAIM)
        if at >= 0:
            out.append(finding(COVERAGE_NOTICE, f"{rel}:{line_of(text, at)}",
                               "user-facing text claims the database viewer is fully localized; nothing "
                               "measures it"))
    return out


def _check_prefetch_test(root: Path) -> list[ConfigFinding]:
    """A parallel prefetch test whose checkpoint writes the real provenance file."""
    out = []
    for path in named(root, "test_parallel_prefetch.py", tests=True):
        text = files.read_text(path)
        rel = files.rel(root, path)
        # An unreadable test is not an isolated one.
        if text is None:
            out.append(finding(PREFETCH_TEST, rel, "test could not be read; isolation not checked"))
            continue
        at = text.find("prefetch_machine_translations")
        if at >= 0 and not _PATH_REDIRECT.search(text):
            out.append(finding(PREFETCH_TEST, f"{rel}:{line_of(text, at)}",
                               "runs the prefetch without redirecting _PROVENANCE_PATH: the checkpoint writes "
                               "the real provenance file"))
    return out


def _runtime_loaders(root: Path) -> list[Path]:
    """``l10n.ts`` runtime loaders that sit beside a ``locales/en.json`` catalog."""
    return [p for p in named(root, "l10n.ts") if (p.parent / "locales" / "en.json").is_file()]


def _check_english_only(root: Path) -> list[ConfigFinding]:
    """A runtime loader that imports the English catalog and never chooses another."""
    out = []
    for path in _runtime_loaders(root):
        rel = files.rel(root, path)
        text = files.read_text(path)
        # An unreadable loader cannot be shown to pick a locale.
        if text is None:
            out.append(finding(ENGLISH_ONLY, rel, "runtime loader could not be read; not checked"))
            continue
        code = "\n".join(line for line in text.splitlines() if not files.is_comment(line))
        at = text.find("locales/en.json")
        if at >= 0 and not _PICKS_LOCALE.search(code):
            out.append(finding(ENGLISH_ONLY, f"{rel}:{line_of(text, at)}",
                               "loads only the English catalog and never reads the display language: no "
                               "translation can be shown"))
    return out


def _dotnet_text(root: Path) -> str:
    """All C# and VB source, lower case (VB names are case-insensitive)."""
    return "\n".join(t for suffix in (".cs", ".vb") for _rel, t in sources(root, suffix)).lower()


def _check_set_steps(root: Path) -> list[ConfigFinding]:
    """Fill, check or process steps that run for the enAU set and not for the loaded enGB set."""
    code = _dotnet_text(root)
    missing = [step for step in _SET_STEPS
               if f"{_MODEL_SET}.{step}(".lower() in code and f"{_SUBJECT_SET}.{step}(".lower() not in code]
    # Nothing skipped: either both sets run each step or neither is named per set.
    if not missing:
        return []
    rel, text = next((r, t) for suffix in (".cs", ".vb") for r, t in sources(root, suffix)
                     if _SUBJECT_SET.lower() in t.lower())
    return [finding(SET_STEPS, f"{rel}:{line_of(text, text.lower().find(_SUBJECT_SET.lower()))}",
                    f"{_SUBJECT_SET} is loaded but never runs {', '.join(missing)} as {_MODEL_SET} does")]


MODEL_SUBSTRING = Rule(
    rule_id="engine.model_line_substring_check", severity="high",
    summary="Model setting tested as a substring of l10n.yaml",
    applies=_mentions("arb-translate-model"), check=_check_model_substring,
    audit_refs={"contacts": "contacts #1"})

MODEL_FAMILY = Rule(
    rule_id="engine.model_check_by_family", severity="medium",
    summary="Model readiness decided by the model family name",
    applies=_mentions("ollama"), check=_check_model_family,
    audit_refs={"saropa_drift_advisor": "saropa_drift_advisor #14"})

AGENT_ONLY_GATE = Rule(
    rule_id="gate.owner_run_agent_only", severity="medium",
    summary="Owner-run gate blocks agent environments only",
    applies=_has("owner_run_gate.py"), check=_check_agent_only_gate,
    audit_refs={"jupiter-tablet": "jupiter-tablet J8"})

UNDECLARED = Rule(
    rule_id="requirements.translation_package_undeclared", severity="medium",
    summary="Imported translation packages missing from the requirements",
    applies=lambda root: bool(_declared(root) or _matches(root, ".py", _IMPORT)), check=_check_undeclared,
    audit_refs={"saropa.com": "saropa.com #14"})

ROUND_UP = Rule(
    rule_id="coverage.percent_rounds_to_100", severity="medium",
    summary="Locale coverage rounds up to 100 while strings are missing",
    applies=_has("generate_locales.py"), check=_check_round_up,
    audit_refs={"saropa_lints": "saropa_lints #7"})

COVERAGE_NOTICE = Rule(
    rule_id="coverage.notice_unmeasured_claim", severity="high",
    summary="Coverage notice states unmeasured facts",
    applies=_has("nls-coverage-data.ts"), check=_check_coverage_notice,
    audit_refs={"saropa_drift_advisor": "saropa_drift_advisor #7"})

PREFETCH_TEST = Rule(
    rule_id="test.prefetch_writes_real_cache", severity="critical",
    summary="Parallel prefetch test does not redirect the provenance file",
    applies=_has("test_parallel_prefetch.py", tests=True), check=_check_prefetch_test,
    audit_refs={"saropa_workspace": "saropa_workspace S0-W2"})

ENGLISH_ONLY = Rule(
    rule_id="vscode.runtime_loads_english_only", severity="high",
    summary="Extension runtime loads the English catalog only",
    applies=lambda root: bool(_runtime_loaders(root)), check=_check_english_only,
    audit_refs={"saropa_workspace": "saropa_workspace #1"})

SET_STEPS = Rule(
    rule_id="dotnet.resource_set_not_processed", severity="high",
    summary="A .NET resource set is loaded but not filled, checked or processed",
    applies=lambda root: _SUBJECT_SET.lower() in _dotnet_text(root), check=_check_set_steps,
    audit_refs={"web.app.dotnet": "web.app.dotnet N1"})

RULES = [MODEL_SUBSTRING, MODEL_FAMILY, AGENT_ONLY_GATE, UNDECLARED, ROUND_UP, COVERAGE_NOTICE, PREFETCH_TEST,
         ENGLISH_ONLY, SET_STEPS]

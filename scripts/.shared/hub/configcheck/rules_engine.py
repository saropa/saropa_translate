"""Engine-setting rules: Ollama URL, ``OLLAMA_HOST``, ``num_ctx``, ungated serve or pull (WS06 task 2).

Source: the audit's cross-project patterns ("Every pipeline with an
``OLLAMA_HOST`` or URL setting differs ..." and "Three pipelines start or
restart ``ollama serve`` or run ``ollama pull`` without confirmation"). Each
rule works per source file: a file that talks to Ollama is judged on what
that file does, since the audited pipelines keep engine setup in one module.
"""
from __future__ import annotations

import re
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.runner import ConfigFinding, Rule, finding

# The default Ollama address written as a literal (any host spelling).
_HARDCODED_URL = re.compile(r"(?:localhost|127\.0\.0\.1|0\.0\.0\.0):11434")

# Reads of the OLLAMA_HOST variable in Python, TS/JS, Dart and PowerShell.
_READS_HOST = re.compile(
    r"""(?:environ(?:\.get)?\s*[\(\[]\s*|getenv\s*\(\s*|process\.env\.|process\.env\[\s*|"""
    r"""Platform\.environment\[\s*|\$env:)["']?OLLAMA_HOST""")

# Signs that a file adds or checks a URL scheme before using OLLAMA_HOST.
_SCHEME_HANDLING = re.compile(
    r"""startswith\(\s*\(?\s*["']https?|startsWith\(\s*["']https?|["']://["']\s*(?:not\s+)?in\b|"""
    r"""includes\(\s*["']://|urlparse|urlsplit|Uri\.parse|new URL\(|-match\s+['"]\^https?""")

# Ollama HTTP endpoints that run a model; a file calling one sends requests.
_CALLS_MODEL = re.compile(r"/api/(?:chat|generate)\b|/v1/chat/completions")

# Starting the daemon or pulling a model: shell text or an argument list.
_SERVE_OR_PULL = re.compile(r"""ollama["',\s]+(?:serve|pull)\b""", re.IGNORECASE)

# Confirmation or owner gates that make a serve or pull deliberate.
_GATE = re.compile(r"""\binput\s*\(|confirm|OWNER_GO|OWNER_RUN|Read-Host|--yes\b|\bprompt\s*\(""",
                   re.IGNORECASE)


def _always(_root: Path) -> bool:
    """Code-pattern rules apply to every project; a project without code yields nothing."""
    return True


def _check_hardcoded_url(root: Path) -> list[ConfigFinding]:
    """A literal ``localhost:11434`` in a file that never reads ``OLLAMA_HOST``."""
    out = []
    for name, path, text in files.code_files(root):
        # A literal used only as the fallback after OLLAMA_HOST is the fix, not the bug.
        if _READS_HOST.search(text):
            continue
        for number, line in files.code_lines(path):
            if _HARDCODED_URL.search(line):
                out.append(finding(HARDCODED_URL, f"{name}:{number}",
                                   "Ollama address is a literal and OLLAMA_HOST is not read in this file"))
    return out


def _check_host_no_scheme(root: Path) -> list[ConfigFinding]:
    """``OLLAMA_HOST`` read and used with no scheme check (its value is often ``host:port``)."""
    out = []
    for name, path, text in files.code_files(root):
        # Files that never read the variable, or that handle the scheme, pass.
        if not _READS_HOST.search(text) or _SCHEME_HANDLING.search(text):
            continue
        for number, line in files.code_lines(path):
            if _READS_HOST.search(line):
                out.append(finding(HOST_NO_SCHEME, f"{name}:{number}",
                                   "OLLAMA_HOST is used as a URL without adding or checking http://"))
                break
    return out


def _check_num_ctx(root: Path) -> list[ConfigFinding]:
    """A file that calls an Ollama model endpoint without setting ``num_ctx``."""
    out = []
    for name, path, text in files.code_files(root):
        # Only files that send model requests need a context size.
        if not _CALLS_MODEL.search(text) or "num_ctx" in text:
            continue
        for number, line in files.code_lines(path):
            if _CALLS_MODEL.search(line):
                out.append(finding(NUM_CTX, f"{name}:{number}",
                                   "Model request without num_ctx: the server default decides how much "
                                   "of a long string and prompt fits"))
                break
    return out


def _check_serve_pull(root: Path) -> list[ConfigFinding]:
    """``ollama serve`` or ``ollama pull`` in a file that has no confirmation or owner gate."""
    out = []
    for name, path, text in files.code_files(root):
        # A file with a gate is judged deliberate; the gate's correctness is WS14's area.
        if _GATE.search(text):
            continue
        for number, line in files.code_lines(path):
            match = _SERVE_OR_PULL.search(line)
            if match:
                verb = "serve" if "serve" in match.group(0).lower() else "pull"
                out.append(finding(SERVE_PULL, f"{name}:{number}",
                                   f"Runs 'ollama {verb}' with no confirmation or owner gate"))
    return out


HARDCODED_URL = Rule(
    rule_id="engine.ollama_url_hardcoded", severity="low",
    summary="Ollama URL hard-coded and OLLAMA_HOST not read",
    applies=_always, check=_check_hardcoded_url,
    audit_refs={"saropa_lints": "saropa_lints #14", "contacts": "contacts #20",
                "saropa.com": "saropa.com (cache and model)", "jupiter-tablet": "jupiter-tablet J17"})

HOST_NO_SCHEME = Rule(
    rule_id="engine.ollama_host_no_scheme", severity="medium",
    summary="OLLAMA_HOST used as a URL without a scheme",
    applies=_always, check=_check_host_no_scheme,
    audit_refs={"saropa-log-capture": "saropa-log-capture #18",
                "saropa_drift_advisor": "saropa_drift_advisor #15"})

NUM_CTX = Rule(
    rule_id="engine.num_ctx_missing", severity="medium",
    summary="Ollama model request without num_ctx",
    applies=_always, check=_check_num_ctx,
    audit_refs={"saropa_drift_advisor": "saropa_drift_advisor (cache and model)"})

SERVE_PULL = Rule(
    rule_id="engine.ollama_serve_pull_ungated", severity="high",
    summary="ollama serve or ollama pull started without confirmation",
    applies=_always, check=_check_serve_pull,
    audit_refs={"saropa-log-capture": "saropa-log-capture #11",
                "saropa_drift_advisor": "saropa_drift_advisor #16", "saropa.com": "saropa.com #6"})

RULES = [HARDCODED_URL, HOST_NO_SCHEME, NUM_CTX, SERVE_PULL]

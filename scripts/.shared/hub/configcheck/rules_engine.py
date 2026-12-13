"""Engine-setting rules: Ollama URL, ``OLLAMA_HOST``, ``num_ctx``, ungated serve or pull (WS06 task 2).

Source: the audit's cross-project patterns ("Every pipeline with an
``OLLAMA_HOST`` or URL setting differs ..." and "Three pipelines start or
restart ``ollama serve`` or run ``ollama pull`` without confirmation"). Each
rule works per source file: a file that talks to Ollama is judged on what
that file does, since the audited pipelines keep engine setup in one module.

Error type D11 (2026-11-30 report), prompt context wrong or cut short: the
English text, context or glossary sliced on its way into a translation
prompt (``engine.prompt_cut_short``), and a prompt that names the target
only by its code, ``{locale}``, with no language name (``engine.prompt_code_only``):
small models mistake rare codes (``nb``, ``fil``, ``zh-Hant``) for others.
"""
from __future__ import annotations

import re
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.runner import ConfigFinding, Rule, finding

# The default Ollama address written as a literal (any host spelling).
_HARDCODED_URL = re.compile(r"(?:localhost|127\.0\.0\.1|0\.0\.0\.0):11434")

# The port every spelling of _HARDCODED_URL holds. A file without these characters cannot hold the
# literal, so nothing else is asked of it (fix for a slow settings check: the _CONNECTS search over
# every file was its largest single cost).
_DEFAULT_PORT = ":11434"

# Signs that a file connects to a server itself: a URL, an HTTP client or a
# command that sends a request. Fix: an address a file only shows to a person
# (the hub's setup steps: "Afterwards Ollama listens on 127.0.0.1:11434") was
# reported as a hard-coded connection; reading OLLAMA_HOST there would make the
# expected value wrong.
_CONNECTS = re.compile(
    r"""https?://|\burlopen\b|\brequests\.|\bHTTPConnection\b|\bHttpClient\b|\bfetch\s*\(|"""
    r"""\bInvoke-(?:RestMethod|WebRequest)\b|\bcurl\b|\bsocket\.|"""
    # Clients that take "host:port" with no scheme: Dart Uri.http, httpx, axios.
    r"""\bUri\.https?\s*\(|\bhttpx\.|\baxios\b|"""
    # The Ollama client library, and any client built with the address or a host argument. Fix: a bare
    # "Client(" also matched unrelated clients (a language client, an MCP client), so a file that only
    # shows the address to a person was flagged again.
    r"""\bollama\.(?:Async)?Client\s*\(|\bfrom\s+ollama\s+import\b[^\n]*Client|\bnew\s+Ollama\s*\(|"""
    # The argument need not be first: "Client(timeout=30, host=...)".
    r"""Client\s*\(\s*(?:[^()]*?[,{]\s*|\{\s*)?(?:(?:host|base_?[uU][rR][lL]|uri|url|endpoint)\s*[:=]|"""
    r"""["'](?:localhost|127\.0\.0\.1|0\.0\.0\.0):11434)""")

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

# Signs that a file talks to Ollama: its name, its default port or its host variable.
# Fix: ``/v1/chat/completions`` is the OpenAI API path that every OpenAI-style
# service shares (drift's NL-to-SQL setting defaults to api.openai.com), and
# ``/api/chat`` is a common web route; num_ctx is an Ollama option, so the
# endpoint alone did not show an Ollama request.
_OLLAMA_SIGN = re.compile(r"ollama|:11434\b", re.IGNORECASE)

# Starting the daemon or pulling a model as an argument list. The program may be
# a literal ("ollama", "ollama.exe") or any variable named after it
# (``[ollama_bin, "serve"]``, ``[OLLAMA_EXE, "pull", tag]``). Fix: the old
# pattern needed "ollama" right before the comma, so ``ollama_bin`` was missed.
_SERVE_OR_PULL_ARGS = re.compile(r"""(?<![a-z0-9])ollama[\w.]*["']?\s*,\s*["'](serve|pull)["']""",
                                 re.IGNORECASE)

# The same as shell text: ``ollama serve``, ``& ollama.exe pull x``,
# ``Start-Process ollama -ArgumentList serve``.
_SERVE_OR_PULL_TEXT = re.compile(
    r"""(?<![a-z0-9_])ollama(?:\.exe)?["']?\s+(?:-ArgumentList\s+)?["']?(serve|pull)\b""", re.IGNORECASE)

# The word both patterns above need. A file whose code does not hold it is not read line by line
# (fix for a slow settings check: every code line was tested for a command).
_NAMES_OLLAMA = re.compile("ollama", re.IGNORECASE)

# Confirmation or owner gates that make a serve or pull deliberate: a prompt,
# a confirm*() call, the owner go-ahead variable, an interactive-terminal check.
# Fix: "confirm" used to match anywhere in the file (a helper named
# _parent_confirmed_gone, a docstring), which skipped every call in it.
_GATE = re.compile(
    r"""\binput\s*\(|OWNER_GO|OWNER_RUN|Read-Host|--yes\b|\bprompt\s*\(|\breadline\s*\(|\bisatty\s*\(""",
    re.IGNORECASE)

# A confirm call: confirm(), _confirm_pull(), askConfirm(), confirmation().
# Case-sensitive so a word such as "confirmed" (_parent_confirmed_gone) is not one.
_CONFIRM_CALL = re.compile(r"""\b\w*[cC]onfirm(?:ation)?(?:[_A-Z]\w*)?\s*\(""")

# Lines before a call searched for its gate outside Python (no function scan there).
_GATE_WINDOW = 40

# A Python function header and its indentation.
_PY_DEF = re.compile(r"^(\s*)(?:async\s+)?def\s")


def _always(_root: Path) -> bool:
    """Code-pattern rules apply to every project; a project without code yields nothing."""
    return True


def _check_hardcoded_url(root: Path) -> list[ConfigFinding]:
    """A literal ``localhost:11434`` in a file that connects and never reads ``OLLAMA_HOST``."""
    out = []
    for name, path, text in files.code_files(root):
        # No default port anywhere in the file: it cannot hold the literal.
        if _DEFAULT_PORT not in text:
            continue
        # A literal used only as the fallback after OLLAMA_HOST is the fix, not the bug.
        if _READS_HOST.search(text):
            continue
        # An address in a file that never connects is text for a person (see _CONNECTS).
        if not _CONNECTS.search(files.code_text(path)):
            continue
        hits = [number for number, line in files.code_lines(path) if _HARDCODED_URL.search(line)]
        # A git-ignored file (local scratch, research one-offs) is not part of the
        # project's pipeline. Asked only for files with a hit: it reads ignore files.
        if hits and files.git_ignored(root, name):
            continue
        for number in hits:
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
        # The endpoint path is shared with OpenAI-style services; only an Ollama
        # request has a num_ctx to set (see _OLLAMA_SIGN).
        if not _OLLAMA_SIGN.search(text):
            continue
        for number, line in files.code_lines(path):
            if _CALLS_MODEL.search(line):
                out.append(finding(NUM_CTX, f"{name}:{number}",
                                   "Model request without num_ctx: the server default decides how much "
                                   "of a long string and prompt fits"))
                break
    return out


def _gate_region(code: list[str], index: int, python: bool) -> list[str]:
    """Code lines that can gate the call on line *index*: its enclosing Python function, or a window.

    Fix: the gate used to be searched in the whole file, so one prompt (or
    the word "confirm") anywhere excused every serve and pull in it. A gate
    has to run before the call, in the same function.
    """
    if python:
        line = code[index]
        indent = len(line) - len(line.lstrip())
        for start in range(index - 1, -1, -1):
            header = _PY_DEF.match(code[start])
            # The nearest def to the left of the call's indentation encloses it.
            if header and len(header.group(1)) < indent:
                return code[start:index + 1]
        # Module-level code: everything above the call.
        return code[:index + 1]
    return code[max(0, index - _GATE_WINDOW):index + 1]


def _is_gated(region: list[str]) -> bool:
    """True when *region* (comment-free code) holds a prompt, confirm call or owner gate."""
    text = "\n".join(region)
    return bool(_GATE.search(text) or _CONFIRM_CALL.search(text))


def _check_serve_pull(root: Path) -> list[ConfigFinding]:
    """``ollama serve`` or ``ollama pull`` run with no confirmation or owner gate before it.

    Comments and docstrings are blanked first (``files.code_text``), so an
    instruction such as "run ollama pull bge-m3" in a docstring is not a run.
    """
    out = []
    for name, path, _text in files.code_files(root):
        # Neither a code line nor its bare form can name the program when the code does not.
        if not _NAMES_OLLAMA.search(files.code_text(path)):
            continue
        code = files.code_text(path).splitlines()
        python = path.suffix.lower() == ".py"
        for number, line, bare in files.command_lines(path):
            # An argument list always runs the program; shell text counts only
            # where it is executed (files.runs_text), not in a printed hint.
            match = _SERVE_OR_PULL_ARGS.search(line) or files.runs_text(path, line, bare, _SERVE_OR_PULL_TEXT)
            if match is None:
                continue
            # A gate in the same function (or nearby lines) makes the call deliberate;
            # the gate's correctness is WS14's area.
            if _is_gated(_gate_region(code, number - 1, python)):
                continue
            verb = match.group(1).lower()
            out.append(finding(SERVE_PULL, f"{name}:{number}",
                               f"Runs 'ollama {verb}' with no confirmation or owner gate"))
    return out


# A locale placeholder in a prompt string: {locale}, {target_lang}, ${this.locale}, {lang!r}.
_LOCALE_SLOT = re.compile(r"\$?\{\s*(?:self\.|this\.)?(\w*(?:locale|lang|tag)\w*)\s*(?:[!:][^}]*)?\}", re.IGNORECASE)
# Slot names that carry a language name rather than a code: {language}, {lang_name}, {target_language_name}.
_NAME_SLOT = re.compile(r"name|^(?:target_?|tgt_?|source_?)?language$", re.IGNORECASE)
# A prompt asks for a translation: the instruction word near the locale placeholder.
_PROMPT_WORD = re.compile(r"translat", re.IGNORECASE)
# Lines around a locale placeholder searched for the instruction word (a multi-line prompt string).
_PROMPT_WINDOW = 15
# A language-name lookup somewhere in the file: a names table, a display-name API, a name helper.
_NAME_LOOKUP = re.compile(
    r"lang(?:uage)?_?names?\b|LANGUAGE_NAMES|LOCALE_NAMES|display_?name|getDisplayName|DisplayNames|"
    r"english_?name|languageName|language_name|langName|name_for|nameOf|locale_name|localeName", re.IGNORECASE)
# Text-like names whose value is the English text, its context or the glossary.
_TEXT_NAME = r"(?:\w*(?:text|source|src|english|context|ctx|glossary|terms|segment|content|message|string)\w*)"
# Slicing inside a placeholder: {text[:200]}, ${ctx.slice(0, 500)}, ${text.substring(0, n)}, truncate(text, n).
_SLICED_SLOT = re.compile(
    rf"\{{\s*{_TEXT_NAME}\s*\[\s*\d*\s*:\s*-?\w+\s*\]|\$\{{\s*[\w.]*{_TEXT_NAME}\.(?:substring|slice|substr)\(\s*0\s*,|"
    rf"\{{[^}}\n]*\btruncate\w*\(", re.IGNORECASE)
# Slicing a text-like variable before it is used: text = text[:500]; ctx = ctx.slice(0, 500); truncate().
_SLICED_ASSIGN = re.compile(
    rf"^\s*(?:(?:const|let|var|final|String)\s+)?({_TEXT_NAME})\s*=\s*(?:[^=\n]*\[\s*\d*\s*:\s*-?\w+\s*\]|"
    rf"[^=\n]*\.(?:substring|slice|substr)\(\s*0\s*,|[^=\n]*\btruncate\w*\()", re.IGNORECASE)


def _prompt_regions(lines: list[str]) -> list[tuple[int, int, list[str]]]:
    """(first line index, last line index, locale slot names) of each translation prompt in a file.

    A prompt is the lines around a locale placeholder when the instruction word is among them; the
    window stands in for the extent of a multi-line string, which a line scan cannot see.
    """
    regions: list[tuple[int, int, list[str]]] = []
    for index, line in enumerate(lines):
        slots = [m.group(1) for m in _LOCALE_SLOT.finditer(line)]
        if not slots:
            continue
        start, end = max(0, index - _PROMPT_WINDOW), min(len(lines), index + _PROMPT_WINDOW + 1)
        if _PROMPT_WORD.search("\n".join(lines[start:end])):
            regions.append((start, end, slots))
    return regions


def _prompt_files(root: Path):
    """(relative path, comment-free lines, prompt regions) of each code file that builds a translation prompt."""
    for name, path, text in files.code_files(root):
        # Cheap first test on the raw text: no instruction word, no prompt.
        if not _PROMPT_WORD.search(text) or not _LOCALE_SLOT.search(text):
            continue
        lines = files.code_text(path).splitlines()
        regions = _prompt_regions(lines)
        if regions:
            yield name, text, lines, regions


def _check_prompt_cut_short(root: Path) -> list[ConfigFinding]:
    """The English text, context or glossary sliced on its way into a translation prompt."""
    out = []
    for name, _text, lines, regions in _prompt_files(root):
        flagged: set[int] = set()
        prompt_text = "\n".join("\n".join(lines[start:end]) for start, end, _slots in regions)
        for start, end, _slots in regions:
            for index in range(start, end):
                if index not in flagged and _SLICED_SLOT.search(lines[index]):
                    flagged.add(index)
        for index, line in enumerate(lines):
            match = _SLICED_ASSIGN.match(line)
            # A sliced variable counts when the prompt puts it in: {text} or ${text}.
            if match and index not in flagged and re.search(rf"\{{\s*{re.escape(match.group(1))}\b", prompt_text):
                flagged.add(index)
        out += [finding(PROMPT_CUT_SHORT, f"{name}:{index + 1}",
                        "the English text, context or glossary is cut to a fixed length on its way into the "
                        "translation prompt, so the model translates part of it or misses context")
                for index in sorted(flagged)]
    return out


def _check_prompt_code_only(root: Path) -> list[ConfigFinding]:
    """A translation prompt that names the target only by its locale code, in a file with no name lookup."""
    out = []
    for name, text, lines, regions in _prompt_files(root):
        # A file that looks up language names can put the name in another slot of the same prompt.
        if _NAME_LOOKUP.search(text):
            continue
        for start, _end, slots in regions:
            # A slot that already carries a name ({language}, {lang_name}) is not a bare code.
            if all(_NAME_SLOT.search(slot) for slot in slots):
                continue
            line = start + next(i for i, ln in enumerate(lines[start:]) if _LOCALE_SLOT.search(ln))
            out.append(finding(PROMPT_CODE_ONLY, f"{name}:{line + 1}",
                               "the prompt names the target language only by its code; put the language name "
                               "in it too, so the model does not mistake a rare code for another language"))
    # One prompt can produce several overlapping regions; each line is said once.
    return list({f.evidence: f for f in out}.values())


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

PROMPT_CUT_SHORT = Rule(
    rule_id="engine.prompt_cut_short", severity="medium",
    summary="English text, context or glossary sliced into a translation prompt",
    applies=_always, check=_check_prompt_cut_short)

PROMPT_CODE_ONLY = Rule(
    rule_id="engine.prompt_code_only", severity="medium",
    summary="Translation prompt names the target language only by its code",
    applies=_always, check=_check_prompt_code_only)

RULES = [HARDCODED_URL, HOST_NO_SCHEME, NUM_CTX, SERVE_PULL, PROMPT_CUT_SHORT, PROMPT_CODE_ONLY]

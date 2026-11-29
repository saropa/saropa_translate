"""Interactive-default rule: a menu whose Enter or EOF default starts machine translation (WS06 task 5).

Source: the audit's only critical finding (saropa_drift_advisor #1): the
l10n menu default is "3" (translate gaps, all locales) or "5" (upgrade)
when work is outstanding; Enter, EOF and Ctrl+C return that default, and
choices 3-6 call ``run_translate_action(..., confirmed=True)``. A model run
then starts without anyone choosing it, against the owner-go rule.

The rule reads Python menus (the audited one is Python): it collects the
values a menu may use as its default, the choices whose branch calls a
translate function, and reports a default that is one of those choices.
"""
from __future__ import annotations

import re
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.runner import ConfigFinding, Rule, finding

# A default assignment or keyword: ``default="3"``, ``default = "3" if gaps else "0"``,
# ``default_choice="5"``. Group 1 is the right-hand side to the end of the line.
_DEFAULT = re.compile(r"\bdefault(?:_choice|_option)?\s*=(?!=)\s*(.+)")

# Command-line option defaults are not menu defaults (``--workers`` default "3").
_ARGPARSE = re.compile(r"add_argument|add_option|click\.option")

# A branch on the menu choice: ``if choice == "3":``, ``elif choice in ("3", "4"):``.
_BRANCH = re.compile(r"""^\s*(?:if|elif)\b.*?(?:==|\bin\b)\s*[(\[{]?\s*((?:["'][\w-]{1,12}["']\s*,?\s*)+)[)\]}]?\s*:""")

# A dispatch table entry: ``"3": run_translate_action`` or ``"3": ("Translate", translate_gaps)``.
_TABLE = re.compile(r"""["']([\w-]{1,12})["']\s*:\s*(?:\(?[^,\n]*,\s*)?(?:lambda[^:]*:\s*)?([\w.]*translate\w*)""")

# A call to a translate function.
_TRANSLATE_CALL = re.compile(r"\b([\w.]*translate\w*)\s*\(")

# Translate-named functions that only look (audit, report, preview, dry run, counts).
_READ_ONLY_NAME = re.compile(r"audit|report|preview|dry|count|status|check|diagnos", re.IGNORECASE)

# Lines of a branch body searched for the translate call.
_BODY_LINES = 15


def _indent(line: str) -> int:
    """Leading whitespace width of *line* (tabs count as one, as Python compares them)."""
    return len(line) - len(line.lstrip())


def _starts_mt(name: str) -> bool:
    """True when a translate-named function *name* runs translation (not a read-only helper)."""
    return not _READ_ONLY_NAME.search(name.rsplit(".", 1)[-1])


def _mt_choices(text_lines: list[str]) -> dict[str, str]:
    """Menu choices whose branch or table entry starts machine translation: {choice: function}."""
    choices: dict[str, str] = {}
    for index, line in enumerate(text_lines):
        # Comments are not code.
        if files.is_comment(line):
            continue
        table = _TABLE.search(line)
        if table and _starts_mt(table.group(2)):
            choices.setdefault(table.group(1), table.group(2))
        branch = _BRANCH.search(line)
        if branch is None:
            continue
        values = files.QUOTED.findall(branch.group(1))
        base = _indent(line)
        for body in text_lines[index + 1:index + 1 + _BODY_LINES]:
            # The branch body ends at the first non-blank line at or left of the if.
            if body.strip() and _indent(body) <= base:
                break
            call = _TRANSLATE_CALL.search(body)
            if call and not files.is_comment(body) and _starts_mt(call.group(1)):
                for value in values:
                    choices.setdefault(value, call.group(1))
                break
    return choices


def _check_default(root: Path) -> list[ConfigFinding]:
    """A menu default that is a choice starting machine translation."""
    out = []
    for name, path, text in files.code_files(root):
        # The audited menus are Python; other languages are not parsed here.
        if path.suffix.lower() != ".py" or "translate" not in text:
            continue
        text_lines = text.splitlines()
        choices = _mt_choices(text_lines)
        if not choices:
            continue
        for number, line in enumerate(text_lines, start=1):
            match = _DEFAULT.search(line)
            # Option defaults and comments are not menu defaults.
            if match is None or files.is_comment(line) or _ARGPARSE.search(line):
                continue
            hits = [value for value in files.QUOTED.findall(match.group(1)) if value in choices]
            if hits:
                value = hits[0]
                out.append(finding(DEFAULT_STARTS_MT, f"{name}:{number}",
                                   f"Menu default '{value}' runs {choices[value]}(); Enter or EOF picks it, "
                                   "so machine translation starts without a choice"))
    return out


DEFAULT_STARTS_MT = Rule(
    rule_id="interactive.default_starts_translation", severity="critical",
    summary="Menu default on Enter or EOF starts machine translation",
    applies=lambda _root: True, check=_check_default,
    audit_refs={"saropa_drift_advisor": "saropa_drift_advisor #1"})

RULES = [DEFAULT_STARTS_MT]

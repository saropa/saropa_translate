"""Interactive-default rule: a menu whose Enter or EOF default starts machine translation (WS06 task 5).

Source: the audit's only critical finding (saropa_drift_advisor #1): the
l10n menu default is "3" (translate gaps, all locales) or "5" (upgrade)
when work is outstanding; Enter, EOF and Ctrl+C return that default, and
choices 3-6 call ``run_translate_action(..., confirmed=True)``. A model run
then starts without anyone choosing it, against the owner-go rule.

The rule reads Python menus (the audited one is Python): it collects the
values a menu may use as its default, the choices whose branch calls a
translate function, and reports a default that is one of those choices.

Fix (missed real cases): the audited menu picks its default in a helper
(``default, hint = _resolve_menu_default(report)``) and reaches the
translate call by falling past early-returning branches (``if choice ==
"0": return 0`` ... then ``return run_translate_action(...)``), and a second
menu calls a local wrapper (``_sync_translate_reaudit``) whose name reads as
read-only. The rule now reads defaults returned by a local function, the
choices that fall through to a translate call, and local functions by what
their body calls rather than by their name.

Fix (false notes): an ``argparse`` default written on its own line below
``add_argument(`` was read as a menu default, and ``print_untranslated_detail``
was read as a translate call (it reports untranslated strings).
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.runner import ConfigFinding, Rule, finding

# A default assignment or keyword: ``default="3"``, ``default = "3" if gaps else "0"``,
# ``default_choice="5"``. Group 1 is the right-hand side to the end of the line.
_DEFAULT = re.compile(r"\bdefault(?:_choice|_option)?\s*=(?!=)\s*(.+)")

# A default unpacked from a tuple: ``default, hint = _resolve_menu_default(report)``.
# Group 1 is the target list, group 2 the right-hand side.
_DEFAULT_UNPACK = re.compile(
    r"^\s*((?:\w+\s*,\s*)*default(?:_choice|_option)?(?:\s*,\s*\w+)+|(?:\w+\s*,\s*)+default(?:_choice|_option)?)"
    r"\s*=(?!=)\s*(.+)")

# A right-hand side that is a call: group 1 is the called name without its module prefix.
_RHS_CALL = re.compile(r"^\s*(?:[\w]+\.)*(\w+)\s*\(")

# Command-line option defaults are not menu defaults (``--workers`` default "3").
_ARGPARSE = re.compile(r"add_argument|add_option|click\.option")

# Call names whose ``default=`` keyword is a command-line option default (argparse, optparse, click, typer).
_OPTION_CALLS = frozenset({"add_argument", "add_option", "option", "argument", "Option", "Argument"})

# A branch on the menu choice: ``if choice == "3":``, ``elif choice in ("3", "4"):``.
_BRANCH = re.compile(r"""^\s*(?:if|elif)\b.*?(?:==|\bin\b)\s*[(\[{]?\s*((?:["'][\w-]{1,12}["']\s*,?\s*)+)[)\]}]?\s*:""")

# The same branch with its variable named: group 1 the variable, group 2 the compared literals.
_VAR_BRANCH = re.compile(r"""^\s*(?:if|elif)\s+(\w+)\s*(?:==|\bin\b)\s*(.+?):\s*$""")

# A dispatch table entry: ``"3": run_translate_action`` or ``"3": ("Translate", translate_gaps)``.
_TABLE = re.compile(r"""["']([\w-]{1,12})["']\s*:\s*(?:\(?[^,\n]*,\s*)?(?:lambda[^:]*:\s*)?([\w.]*translate\w*)""")

# Any call: group 1 the called name with its module prefix, ``(`` included in the match.
_CALL = re.compile(r"\b([A-Za-z_][\w.]*)\s*\(")

# A call whose first argument is ``None``: a wrapper's "skip the translate step" signal
# (``_sync_translate_reaudit(None)`` is the sync-only menu choice).
_NONE_FIRST_ARG = re.compile(r"\(\s*None\s*[,)]")

# Translate-named functions that only look (audit, report, preview, dry run, counts). Fix:
# "untranslat" added, since a name about untranslated strings (print_untranslated_detail)
# reports them and never runs a model.
_READ_ONLY_NAME = re.compile(r"audit|report|preview|dry|count|status|check|diagnos|untranslat", re.IGNORECASE)

# A menu value: short word such as "3", "gaps" or "upgrade-all" (not prose or a prompt).
_MENU_VALUE = re.compile(r"^[\w-]{1,12}$")

# A Python function header: group 1 the indentation, group 2 the name.
_DEF = re.compile(r"^(\s*)(?:async\s+)?def\s+(\w+)\s*\(")

# A statement that leaves the menu function or loop iteration, ending an early-return branch.
_EXITS = re.compile(r"^(?:return\b|raise\b|continue\b|break\b|sys\.exit\s*\(|exit\s*\()")

# Lines of a branch body searched for the translate call.
_BODY_LINES = 15

# Lines a multi-line assignment of the choice variable may span (``choice = ask_choice(\n ...)``).
_ASSIGN_LINES = 10


def _indent(line: str) -> int:
    """Leading whitespace width of *line* (tabs count as one, as Python compares them)."""
    return len(line) - len(line.lstrip())


def _defs(text_lines: list[str]) -> dict[str, tuple[int, int]]:
    """Each function defined in the file: {name: (header index, end index exclusive)}.

    The body runs to the first non-blank line at or left of the ``def``. A
    name defined twice keeps its first definition (the menu helpers are unique).
    """
    out: dict[str, tuple[int, int]] = {}
    for index, line in enumerate(text_lines):
        header = _DEF.match(line)
        # Only function headers open a body.
        if header is None:
            continue
        base = len(header.group(1))
        end = index + 1
        # A signature split over lines (``def menu(\n emit,\n) -> int:``) ends at its
        # balanced closing line; that line sits at the def's indent and is not the body's end.
        depth = line.count("(") - line.count(")")
        while depth > 0 and end < len(text_lines):
            depth += text_lines[end].count("(") - text_lines[end].count(")")
            end += 1
        while end < len(text_lines):
            body = text_lines[end]
            # The body ends at the first non-blank line at or left of the def.
            if body.strip() and _indent(body) <= base:
                break
            end += 1
        out.setdefault(header.group(2), (index, end))
    return out


def _name_starts_mt(name: str) -> bool:
    """True when *name* is translate-named and not a read-only helper (audit, report, preview ...)."""
    base = name.rsplit(".", 1)[-1]
    return "translate" in base.lower() and not _READ_ONLY_NAME.search(base)


def _local_mt(text_lines: list[str], defs: dict[str, tuple[int, int]]) -> dict[str, bool]:
    """Each local function: True when its name says it translates or its body calls a translate function.

    Fix: names alone misjudged local wrappers. ``_sync_translate_reaudit``
    reads as read-only ("audit") but runs ``run_translate``; a wrapper with a
    neutral name would not have counted at all. A function whose body is in
    the file also counts when that body calls a translate function (one
    level: its direct calls, judged by name). The name test is kept so a
    local ``translate_gaps`` that talks to the engine itself still counts.
    """
    out: dict[str, bool] = {}
    for name, (start, end) in defs.items():
        calls = [call for line in text_lines[start + 1:end] for call in _CALL.findall(line)]
        out[name] = _name_starts_mt(name) or any(_name_starts_mt(call) for call in calls)
    return out


def _mt_call(line: str, local: dict[str, bool]) -> str | None:
    """The first call on *line* that starts machine translation, or None.

    A function defined in the file is judged by its body (_local_mt); others
    by name. A local wrapper called with ``None`` first skips its translate
    step (the sync-only choice of the audited menu), so that call does not count.
    """
    for match in _CALL.finditer(line):
        name = match.group(1)
        base = name.rsplit(".", 1)[-1]
        # Local functions: what the body does decides.
        if base in local:
            if local[base] and not _NONE_FIRST_ARG.match(line, match.end() - 1):
                return name
            continue
        if _name_starts_mt(name):
            return name
    return None


def _mt_choices(text_lines: list[str], local: dict[str, bool] | None = None) -> dict[str, str]:
    """Menu choices whose branch or table entry starts machine translation: {choice: function}."""
    local = local if local is not None else _local_mt(text_lines, _defs(text_lines))
    choices: dict[str, str] = {}
    for index, line in enumerate(text_lines):
        # Comments are not code.
        if files.is_comment(line):
            continue
        table = _TABLE.search(line)
        if table and _mt_call(table.group(2) + "(", local):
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
            call = None if files.is_comment(body) else _mt_call(body, local)
            if call:
                for value in values:
                    choices.setdefault(value, call)
                break
    return choices


def _statement(text_lines: list[str], index: int) -> str:
    """The statement starting on line *index*, joined across lines until its brackets close."""
    parts = []
    depth = 0
    for line in text_lines[index:index + _ASSIGN_LINES]:
        parts.append(line)
        # Quoted text is dropped before counting, so a bracket in a prompt does not count.
        bare = files.QUOTED.sub("", line)
        depth += sum(bare.count(c) for c in "([{") - sum(bare.count(c) for c in ")]}")
        # The statement ends where its brackets are balanced.
        if depth <= 0:
            break
    return "\n".join(parts)


def _menu_values(text: str) -> list[str]:
    """Quoted short words in *text* that can be menu values (prompts and hints left out)."""
    return [value for value in files.QUOTED.findall(text) if _MENU_VALUE.match(value)]


def _branch_exits(text_lines: list[str], index: int, base: int) -> bool:
    """True when the branch opened on line *index* (indent *base*) ends by leaving the function."""
    last = ""
    for body in text_lines[index + 1:]:
        # The branch body ends at the first non-blank line at or left of the if.
        if body.strip() and _indent(body) <= base:
            break
        if body.strip():
            last = body.strip()
    return bool(_EXITS.match(last))


def _fallthrough_choices(text_lines: list[str], defs: dict[str, tuple[int, int]],
                         local: dict[str, bool]) -> dict[str, str]:
    """Choices that reach a translate call by falling past early-returning branches.

    Fix for the audited menu (drift advisor #1): ``if choice == "0": return``,
    ``"1"`` and ``"2"`` return early, and every other choice runs the
    ``run_translate_action`` call below them. The reaching choices are the
    values the choice variable can hold (its assignment's literals and every
    literal it is compared with) minus those whose branch returns first.
    Nothing is reported for a function with no early-returning branch on a
    variable: then the call is not behind a menu dispatch.
    """
    choices: dict[str, str] = {}
    for start, end in defs.values():
        for index in range(start + 1, end):
            line = text_lines[index]
            call = None if files.is_comment(line) else _mt_call(line, local)
            # Only lines that run a translation can be reached by a fall-through.
            if call is None:
                continue
            level = _indent(line)
            excluded: dict[str, set[str]] = {}
            for earlier in range(start + 1, index):
                branch_line = text_lines[earlier]
                # Only branches at the call's own level decide whether it is reached.
                if _indent(branch_line) != level:
                    continue
                branch = _VAR_BRANCH.match(branch_line)
                if branch and _branch_exits(text_lines, earlier, level):
                    excluded.setdefault(branch.group(1), set()).update(_menu_values(branch.group(2)))
            for var, gone in excluded.items():
                # A branch with no literal values tells nothing about the menu.
                if not gone:
                    continue
                compare = re.compile(rf"\b{re.escape(var)}\s*(?:==|\bin\b)\s*([(\[{{][^)\]}}\n]*[)\]}}]|[\"'][^\"'\n]*[\"'])")
                assign = re.compile(rf"^\s*{re.escape(var)}\s*=(?!=)")
                candidates: set[str] = set()
                for j in range(start + 1, end):
                    candidates.update(value for match in compare.finditer(text_lines[j])
                                      for value in _menu_values(match.group(1)))
                    # The assignment's literals are the menu's offered choices (``ask_choice(q, ("1", "2"), d)``).
                    if assign.match(text_lines[j]):
                        candidates.update(_menu_values(_statement(text_lines, j)))
                for value in sorted(candidates - gone):
                    choices.setdefault(value, call)
    return choices


def _returned_values(text_lines: list[str], span: tuple[int, int], position: int) -> list[str]:
    """Literal values a local function returns at tuple *position*, in source order.

    ``return "3", "translate gaps"`` gives "3" at position 0. Only quoted
    literals count; a computed return adds nothing.
    """
    start, end = span
    out = []
    for line in text_lines[start + 1:end]:
        stripped = line.strip()
        # Only return statements give the default's possible values.
        if not stripped.startswith("return "):
            continue
        values = files.QUOTED.findall(stripped[len("return "):])
        if len(values) > position:
            out.append(values[position])
    return out


def _default_values(line: str, text_lines: list[str], defs: dict[str, tuple[int, int]]) -> list[str] | None:
    """Values a default assignment or keyword on *line* may take, or None when the line sets none.

    Literals on the line count (``default = "3" if gaps else "0"``); a call to
    a function defined in the file adds the literals it returns at the
    default's tuple position (``default, hint = _resolve_menu_default(r)``).
    """
    unpack = _DEFAULT_UNPACK.match(line)
    if unpack:
        targets = [name.strip() for name in unpack.group(1).split(",")]
        position = next(i for i, name in enumerate(targets) if name.startswith("default"))
        rhs = unpack.group(2)
    else:
        match = _DEFAULT.search(line)
        # No default set on this line.
        if match is None:
            return None
        position, rhs = 0, match.group(1)
    values = files.QUOTED.findall(rhs)
    call = _RHS_CALL.match(rhs)
    # A helper in the same file decides the default: its returns are the possible values.
    if call and call.group(1) in defs:
        values += _returned_values(text_lines, defs[call.group(1)], position)
    return values


def _option_default_lines(text: str) -> set[int]:
    """1-based lines of ``default=`` keywords inside command-line option calls (argparse, click).

    Fix: the old check looked for ``add_argument`` on the default's own line,
    so ``parser.add_argument(\\n "--backend", ...\\n default="qwen")`` (contacts)
    was read as a menu default. The syntax tree finds the keyword's call
    wherever its lines break. An unparsable file gives no lines, and the
    same-line check still applies.
    """
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return set()
    lines = set()
    for node in ast.walk(tree):
        # Only calls can carry a default= keyword.
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name in _OPTION_CALLS:
            lines.update(keyword.lineno for keyword in node.keywords if keyword.arg == "default")
    return lines


def _check_default(root: Path) -> list[ConfigFinding]:
    """A menu default that is a choice starting machine translation."""
    out = []
    for name, path, text in files.code_files(root):
        # The audited menus are Python; other languages are not parsed here.
        if path.suffix.lower() != ".py" or "translate" not in text:
            continue
        # Comments and docstrings blanked (line numbers kept), so prose is not a menu.
        text_lines = files.code_text(path).splitlines()
        defs = _defs(text_lines)
        local = _local_mt(text_lines, defs)
        choices = _mt_choices(text_lines, local)
        for value, call in _fallthrough_choices(text_lines, defs, local).items():
            choices.setdefault(value, call)
        if not choices:
            continue
        option_lines = _option_default_lines(text)
        for number, line in enumerate(text_lines, start=1):
            # Option defaults and comments are not menu defaults.
            if files.is_comment(line) or _ARGPARSE.search(line) or number in option_lines:
                continue
            values = _default_values(line, text_lines, defs)
            # The line sets no default.
            if not values:
                continue
            hits = [value for value in values if value in choices]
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

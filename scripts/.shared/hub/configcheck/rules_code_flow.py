"""Control-flow rules for translation scripts: failures that exit 0, dry runs that write (D07, D06).

Source: the 2026-11-30 error-type report (``plans/history/2026.12/2026.12.13/detect_missed_error_types.md``,
Part 1 checks 5 and 8). Two error types no earlier rule found:

* D07, failure reported as success: a translation loop catches an error per
  language or key, logs it and goes on, and nothing counts the failure, so the
  script ends with exit code 0; or it counts failures and still ends with an
  unconditional ``sys.exit(0)`` / ``return 0`` / ``process.exit(0)``. A
  publish step that trusts the exit code then ships a half-translated build.
* D06, dry run writes files: a script with a dry-run flag that writes a file
  on a path no dry-run test guards, so a "preview" changes the project.

Python is read by its syntax tree (``ast``): the shapes are about which
statement sits under which branch, which a line pattern cannot see. JS/TS is
read for D07 only, by pattern over comment-free text. Read only: a file is
parsed, never imported or run.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.runner import ConfigFinding, Rule, finding

# A script about translation: its text names locales, l10n, i18n or translating. Both rules are
# about translation scripts only; a general tool's error handling is not this report's subject.
_TRANSLATION_WORD = re.compile(r"l10n|i18n|locale|translat|\.arb\b", re.IGNORECASE)
# Loop variables and iterables that walk languages or text keys (the per-item loops of a pipeline).
_ITEM_NAME = re.compile(r"locale|lang|tag|key|code|culture|catalog|arb|bundle", re.IGNORECASE)
# Names of a failure record: failures += 1, errors.append(...), failed.add(...).
_FAILURE_NAME = re.compile(r"fail|error|err\b|errs\b|problem|broken|bad", re.IGNORECASE)
# Calls that only tell a person: print, logging, a logger, console, warnings.
_LOG_CALL = re.compile(r"^(?:print|log|logger|logging|warn|warning|warnings|console|echo|_log|_warn|"
                       r"\w*log\w*|\w*print\w*|\w*warn\w*)$", re.IGNORECASE)
# A dry-run flag in a Python script: --dry-run, dry_run, dryrun, DRY_RUN.
_DRY_NAME = re.compile(r"dry[_-]?run", re.IGNORECASE)
# Write calls named by the plan: open(..., "w"/"a"/"x"), Path.write_text/write_bytes, json.dump to a
# file, shutil copies and moves, os.replace/remove/rename/unlink, Path.unlink/rename/replace/mkdir.
_WRITE_METHODS = frozenset({"write_text", "write_bytes", "unlink", "rename", "replace", "rmdir", "mkdir",
                            "touch"})
_WRITE_FUNCS = frozenset({"os.replace", "os.remove", "os.rename", "os.unlink", "os.makedirs", "os.rmdir",
                          "shutil.copy", "shutil.copy2", "shutil.copyfile", "shutil.copytree", "shutil.move",
                          "shutil.rmtree", "json.dump"})
_WRITE_MODES = re.compile(r"[wax+]")
_PY = frozenset({".py"})
_JS = frozenset({".js", ".mjs", ".cjs", ".ts"})
# JS/TS: a catch block whose body is only console/log calls and an optional continue.
_JS_CATCH_ONLY_LOGS = re.compile(
    r"catch\s*(?:\(\s*\w*\s*(?::\s*\w+\s*)?\))?\s*\{\s*"
    r"(?:(?:console\.\w+|\w*[lL]og\w*|\w*[wW]arn\w*)\s*\([^;{}]*\)\s*;?\s*)*(?:continue\s*;?\s*)?\}")
# JS/TS: a loop header over languages or keys (for ... of/in, forEach).
_JS_LOOP = re.compile(r"\bfor\s*\(\s*(?:const|let|var)?\s*\[?\s*(\w+)[^)]*\b(?:of|in)\b([^)]*)\)|"
                      r"([\w.]+)\.forEach\s*\(")
# Lines a JS catch may sit below its loop header and still be in that loop's body (bounded look-back).
_JS_LOOP_WINDOW = 30
_JS_EXIT_ZERO = re.compile(r"\bprocess\.exit\s*\(\s*0\s*\)")
_JS_EXIT_OTHER = re.compile(r"\bprocess\.exit\s*\(\s*(?!0\s*\))[^)]|process\.exitCode\s*=")
_JS_FAILURE_COUNT = re.compile(r"\b(\w*(?:fail|error|err)\w*)\s*(?:\+\+|\+=|\.push\s*\()", re.IGNORECASE)


def _always(_root: Path) -> bool:
    """These rules apply to every project; a project without translation scripts yields nothing."""
    return True


def _source(node: ast.AST) -> str:
    """The node's source text, or "" when it cannot be unparsed (it is only matched against names)."""
    try:
        return ast.unparse(node)
    except Exception:  # noqa: BLE001 - an odd node is simply not a name match
        return ""


def _translation_python(root: Path):
    """(relative path, parsed module) of each Python translation script that parses.

    A file with a syntax error is skipped: it cannot run, so it cannot report a false success, and the
    parser's own error is reported by other tools.
    """
    for name, _path, text in files.code_files(root, _PY):
        # Only scripts about translation are in this rule's scope (module docstring).
        if not _TRANSLATION_WORD.search(text):
            continue
        try:
            yield name, ast.parse(text)
        except (SyntaxError, ValueError):
            continue


def _is_item_loop(node: ast.For | ast.AsyncFor) -> bool:
    """True when a for loop walks languages or keys (its variable or iterable names one)."""
    return bool(_ITEM_NAME.search(_source(node.target)) or _ITEM_NAME.search(_source(node.iter)))


def _only_reports(body: list[ast.stmt]) -> bool:
    """True when a handler body only logs, passes or continues: the failure leaves no trace.

    Any other statement (a counter, an append, a raise, a return, an exit, an assignment) is taken as
    recording the failure, so the rule stays silent: a false hit costs more than a missed one here.
    """
    for stmt in body:
        if isinstance(stmt, (ast.Pass, ast.Continue)):
            continue
        # A bare string or a call: allowed only when it is a print or log call.
        if isinstance(stmt, ast.Expr):
            value = stmt.value
            if isinstance(value, ast.Constant):
                continue
            if isinstance(value, ast.Call):
                func = value.func
                name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
                root_name = _source(func).split(".", 1)[0]
                if _LOG_CALL.match(name) or _LOG_CALL.match(root_name):
                    continue
        return False
    return True


def _swallowed_in_loops(tree: ast.Module) -> list[int]:
    """Lines of ``except`` handlers inside a language or key loop that only log, pass or continue."""
    lines: list[int] = []
    for loop in ast.walk(tree):
        if not isinstance(loop, (ast.For, ast.AsyncFor)) or not _is_item_loop(loop):
            continue
        for node in ast.walk(loop):
            # Only try blocks inside this loop's body; nested loops are visited on their own too.
            if not isinstance(node, ast.Try):
                continue
            for handler in node.handlers:
                if _only_reports(handler.body) and handler.lineno not in lines:
                    lines.append(handler.lineno)
    return sorted(lines)


def _counts_failures(tree: ast.Module) -> bool:
    """True when the script records failures: ``fails += 1`` or ``errors.append(...)``-style statements."""
    for node in ast.walk(tree):
        if isinstance(node, ast.AugAssign) and _FAILURE_NAME.search(_source(node.target)):
            return True
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in ("append", "add", "extend")
                and _FAILURE_NAME.search(_source(node.func.value))):
            return True
    return False


def _is_zero(node: ast.expr | None) -> bool:
    """True for the literal 0 (an exit code of success)."""
    return isinstance(node, ast.Constant) and node.value == 0 and not isinstance(node.value, bool)


def _exit_call(node: ast.AST) -> ast.Call | None:
    """The ``sys.exit(...)`` / ``exit(...)`` / ``SystemExit(...)`` call of a statement, or None."""
    value = node.value if isinstance(node, ast.Expr) else node.exc if isinstance(node, ast.Raise) else None
    if isinstance(value, ast.Call) and _source(value.func) in ("sys.exit", "exit", "quit", "SystemExit", "os._exit"):
        return value
    return None


def _exit_codes(tree: ast.Module) -> tuple[list[int], bool]:
    """(lines of unconditional zero exits in a ``main``-level body, whether any other exit code exists).

    An exit is unconditional when it is a direct statement of a function body or of the module (not
    inside an if, loop or try). ``return 0`` counts in a function named ``main``. Any exit or return
    of something else (a variable, 1, an expression) means the code can reach the exit status.
    """
    zero_lines: list[int] = []
    other = False
    bodies: list[tuple[str, list[ast.stmt]]] = [("", tree.body)]
    bodies += [(n.name, n.body) for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    direct: set[int] = set()
    for name, body in bodies:
        for stmt in body:
            call = _exit_call(stmt)
            if call is not None and (not call.args or _is_zero(call.args[0])):
                direct.add(id(stmt))
                zero_lines.append(stmt.lineno)
            elif isinstance(stmt, ast.Return) and name == "main" and _is_zero(stmt.value):
                direct.add(id(stmt))
                zero_lines.append(stmt.lineno)
    for node in ast.walk(tree):
        if id(node) in direct:
            continue
        call = _exit_call(node) if isinstance(node, (ast.Expr, ast.Raise)) else None
        # sys.exit(main()) passes main's return value through; main's own returns decide then.
        if call is not None and call.args and _source(call.args[0]) == "main()":
            continue
        # Any other exit (inside a branch, or with a non-zero or computed code) reaches the status.
        if call is not None and call.args and not _is_zero(call.args[0]):
            other = True
        # A return in main of anything but 0 (or bare return / None) is a computed status.
        if isinstance(node, ast.Return) and node.value is not None and not _is_zero(node.value) \
                and not (isinstance(node.value, ast.Constant) and node.value.value is None):
            other = other or _returns_in_main(tree, node)
    return sorted(set(zero_lines)), other


def _returns_in_main(tree: ast.Module, ret: ast.Return) -> bool:
    """True when *ret* is a statement of a function named ``main`` (its value is the exit code)."""
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name == "main":
            if any(node is ret for node in ast.walk(fn)):
                return True
    return False


def _check_failure_exit_zero_py(root: Path) -> list[ConfigFinding]:
    """Python: a swallowed per-item error, or failures counted but an unconditional zero exit."""
    out = []
    for name, tree in _translation_python(root):
        for line in _swallowed_in_loops(tree):
            out.append(finding(FAILURE_EXIT_ZERO, f"{name}:{line}",
                               "an error inside a loop over languages or keys is only logged or skipped; no "
                               "failure is counted, so the script still ends as a success"))
        # The second shape needs a counter: without one the first shape already says it.
        if not _counts_failures(tree):
            continue
        zero_lines, other = _exit_codes(tree)
        if zero_lines and not other:
            out.append(finding(FAILURE_EXIT_ZERO, f"{name}:{zero_lines[-1]}",
                               "failures are counted, but the script always ends as a success, so the "
                               "step that runs it never sees them"))
    return out


def _check_failure_exit_zero_js(root: Path) -> list[ConfigFinding]:
    """JS/TS: a catch that only logs inside a loop over languages or keys; counted failures with exit(0)."""
    out = []
    for name, path, text in files.code_files(root, _JS):
        # Only translation scripts (module docstring), and only those that use a catch or exit at all.
        if not _TRANSLATION_WORD.search(text) or ("catch" not in text and "process.exit" not in text):
            continue
        code = files.code_text(path)
        for match in _JS_CATCH_ONLY_LOGS.finditer(code):
            number = code.count("\n", 0, match.start()) + 1
            # The catch counts only inside a loop over languages or keys a few lines above it.
            start = max(0, number - _JS_LOOP_WINDOW)
            window = "\n".join(code.splitlines()[start:number])
            if any(_ITEM_NAME.search("".join(g for g in loop.groups() if g)) for loop in _JS_LOOP.finditer(window)):
                out.append(finding(FAILURE_EXIT_ZERO, f"{name}:{number}",
                                   "an error inside a loop over languages or keys is only logged; no failure is "
                                   "counted, so the script still ends as a success"))
        zero = _JS_EXIT_ZERO.search(code)
        # Counted failures with only process.exit(0) and no exitCode or other exit: the count is lost.
        if zero and _JS_FAILURE_COUNT.search(code) and not _JS_EXIT_OTHER.search(code):
            out.append(finding(FAILURE_EXIT_ZERO, f"{name}:{code.count(chr(10), 0, zero.start()) + 1}",
                               "failures are counted, but the script always ends as a success, so the step that "
                               "runs it never sees them"))
    return out


def _check_failure_exit_zero(root: Path) -> list[ConfigFinding]:
    """Both languages of D07."""
    return _check_failure_exit_zero_py(root) + _check_failure_exit_zero_js(root)


def _tests_dry(node: ast.expr) -> bool:
    """True when a condition reads the dry-run flag (``dry_run``, ``args.dry_run``, ``DRY_RUN``)."""
    return bool(_DRY_NAME.search(_source(node)))


def _write_call(node: ast.Call) -> bool:
    """True when a call writes, moves or deletes a file (see _WRITE_FUNCS and _WRITE_METHODS)."""
    func = node.func
    name = _source(func)
    if name in _WRITE_FUNCS or name.split(".")[-1] in ("copyfile", "copytree", "rmtree") and "shutil" in name:
        return True
    if isinstance(func, ast.Attribute) and func.attr in _WRITE_METHODS:
        # str.replace / dict methods share the names; a write method is called on a path-like name.
        return func.attr != "replace" or "path" in _source(func.value).lower() or name.startswith("os.")
    # open(path, "w") or Path.open("w"): the mode argument (second positional or mode=).
    if name == "open" or (isinstance(func, ast.Attribute) and func.attr == "open"):
        args = list(node.args[1:] if name == "open" else node.args[:1])
        args += [k.value for k in node.keywords if k.arg == "mode"]
        return any(isinstance(a, ast.Constant) and isinstance(a.value, str) and _WRITE_MODES.search(a.value)
                   for a in args)
    return False


def _unguarded_writes(tree: ast.Module) -> list[int]:
    """Lines of write calls with no dry-run test above them and no early dry-run return before them."""
    lines: list[int] = []

    def visit(body: list[ast.stmt], guarded: bool) -> None:
        """Walk one statement list; *guarded* is true under a dry-run branch or after an early exit on it."""
        for stmt in body:
            # "if dry_run: return/continue/exit" ends the dry run before anything below it writes.
            if isinstance(stmt, ast.If) and _tests_dry(stmt.test):
                if any(isinstance(s, (ast.Return, ast.Continue, ast.Break, ast.Raise)) or _exit_call(s) is not None
                       for s in stmt.body):
                    visit(stmt.orelse, True)
                    guarded = True
                    continue
                # Either branch of a dry-run test is the script deciding on purpose.
                visit(stmt.body, True)
                visit(stmt.orelse, True)
                continue
            for node in ast.walk(stmt) if not isinstance(stmt, (ast.If, ast.For, ast.While, ast.With, ast.Try,
                                                                ast.FunctionDef, ast.AsyncFunctionDef,
                                                                ast.AsyncFor, ast.AsyncWith)) else []:
                if isinstance(node, ast.Call) and _write_call(node) and not guarded:
                    lines.append(node.lineno)
                # A conditional expression on the flag ("x if dry_run else write()") is a guard too.
                if isinstance(node, ast.IfExp) and _tests_dry(node.test):
                    break
            if isinstance(stmt, ast.If):
                visit(stmt.body, guarded)
                visit(stmt.orelse, guarded)
            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                visit(stmt.body, guarded)
                visit(stmt.orelse, guarded)
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                # with open(path, "w") as f: the open call itself is the write.
                for item in stmt.items:
                    if isinstance(item.context_expr, ast.Call) and _write_call(item.context_expr) and not guarded:
                        lines.append(item.context_expr.lineno)
                visit(stmt.body, guarded)
            elif isinstance(stmt, ast.Try):
                for part in (stmt.body, stmt.orelse, stmt.finalbody, *[h.body for h in stmt.handlers]):
                    visit(part, guarded)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # A function that is passed the flag can guard inside; one that never sees it is judged
                # by its callers' guards, which a file-level rule cannot follow, so only flag-aware
                # functions and the module body are judged.
                if _tests_dry_anywhere(stmt):
                    visit(stmt.body, False)

    visit(tree.body, False)
    return sorted(set(lines))


def _tests_dry_anywhere(fn: ast.AST) -> bool:
    """True when a function's code mentions the dry-run flag at all (it is expected to honor it)."""
    return any(isinstance(n, (ast.Name, ast.Attribute, ast.arg)) and _DRY_NAME.search(_source(n))
               for n in ast.walk(fn))


def _check_dry_run_writes(root: Path) -> list[ConfigFinding]:
    """Python scripts with a dry-run flag that write a file on a path no dry-run test guards."""
    out = []
    for name, _path, text in files.code_files(root, _PY):
        # Only scripts that offer a dry run can break its promise.
        if not _DRY_NAME.search(text):
            continue
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            continue
        for line in _unguarded_writes(tree):
            out.append(finding(DRY_RUN_WRITES, f"{name}:{line}",
                               "the script has a dry-run flag, but this write is not under a dry-run test, so "
                               "a dry run changes files"))
    return out


FAILURE_EXIT_ZERO = Rule(
    rule_id="code.failure_exit_zero", severity="high",
    summary="Translation failure swallowed or counted but the script exits 0",
    applies=_always, check=_check_failure_exit_zero)

DRY_RUN_WRITES = Rule(
    rule_id="code.dry_run_writes", severity="high",
    summary="Script with a dry-run flag writes files outside a dry-run guard",
    applies=_always, check=_check_dry_run_writes)

RULES = [FAILURE_EXIT_ZERO, DRY_RUN_WRITES]

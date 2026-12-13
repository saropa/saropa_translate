"""Hook and CI rules: tracked hooks that never run, l10n checks with no automatic caller (WS06 task 4).

Source: contacts #2 and #3 (``core.hooksPath`` unset, so the tracked
``.githooks/pre-commit`` l10n guards never run; the guard runner has no
caller), saropa_workspace #9 and saropa_lints #3 (locale checks in no
workflow, hook or publish module).

Also error type E03 (2026-11-30 report): localization tests that never run,
because nothing automatic runs any test command, or because the test
runner's own settings leave them out (``ci.l10n_tests_unwired``).

``.git/config`` is read as text; git is never called. Real clones,
worktrees (a ``.git`` file) and global hook settings are LOCAL-VERIFY.
"""
from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath

from hub.configcheck import files
from hub.configcheck.runner import ConfigFinding, Rule, finding

# Tracked hook folders and the hooksPath values that activate each one.
# Husky 9 installs to ".husky/_"; older husky and plain setups use the folder.
_HOOK_DIRS = {".githooks": (".githooks",), ".husky": (".husky", ".husky/_")}

# Script names of a localization check: verify_locales.py, check_l10n_keys.py,
# verify-nls.mjs, validate_tm_integrity.py, l10n_audit.py, ...
_CHECK_NAME = re.compile(
    r"(?:verify|check|audit|validate|guard|lint)[\w-]*(?:l10n|locale|nls|i18n|translat|arb|tm_)"
    r"|(?:l10n|locale|nls|i18n|translat|arb)[\w-]*(?:verify|check|audit|validate|guard|parity)",
    re.IGNORECASE)

# Folders whose files are automatic callers: CI workflows and hooks.
_CALLER_DIRS = (".github/workflows", ".githooks", ".husky", "scripts/git-hooks", "scripts/hooks")

# Script names on the publish path that also count as automatic callers.
_PUBLISH_NAME = re.compile(r"publish|release|deploy|build", re.IGNORECASE)

def _hooks_present(root: Path) -> list[str]:
    """Tracked hook folders under *root* that hold at least one file."""
    present = []
    for name in _HOOK_DIRS:
        folder = root / name
        # An empty folder installs nothing, so it cannot be a missed hook.
        if folder.is_dir() and any(p.is_file() for p in folder.iterdir()):
            present.append(name)
    return present


def _check_hookspath(root: Path) -> list[ConfigFinding]:
    """A tracked hook folder while ``.git/config`` does not point ``core.hooksPath`` at it."""
    text = files.read_git_config(root)
    # No readable .git/config (a worktree, a bare export): nothing to compare.
    if text is None:
        return []
    value = files.git_config_value(text, "core", "hooksPath")
    normalized = None if value is None else PurePosixPath(value.replace("\\", "/")).as_posix().rstrip("/")
    out = []
    for name in _hooks_present(root):
        # Set to this hook folder (or husky's install folder), relative or as an
        # absolute path that ends in it: the hooks run.
        if normalized is not None and any(normalized == allowed or normalized.endswith("/" + allowed)
                                          for allowed in _HOOK_DIRS[name]):
            continue
        state = "unset" if value is None else f"set to '{value}'"
        out.append(finding(HOOKSPATH, ".git/config",
                           f"{name}/ is tracked but core.hooksPath is {state}, so its hooks never run"))
    return out


def _has_hook_folder(root: Path) -> bool:
    """The hooksPath rule applies when a tracked hook folder exists."""
    return bool(_hooks_present(root))


# Rounds of following callers into the scripts they name (a workflow runs
# catalog_gate.py, which runs verify_locales.py). Three covers the audited
# chains; the bound keeps a run linear on large trees.
_CALLER_DEPTH = 3

# Script languages followed from a caller. App code (Dart, TS, C#, VB) is not:
# its imports reach the whole app, not a chain of check scripts.
_FOLLOWED_SUFFIXES = frozenset({".py", ".js", ".mjs", ".cjs", ".sh", ".ps1", ".bat", ".cmd"})


def _inactive_hook_dirs(root: Path) -> tuple[str, ...]:
    """Tracked hook folders whose hooks never run (``core.hooksPath`` not pointing at them).

    Fix: a check named only in such a hook counted as wired (contacts), while
    the hooksPath rule reports the same folder as never running.
    """
    return tuple(_finding_folder(item.detail) for item in _check_hookspath(root))


def _finding_folder(detail: str) -> str:
    """The hook folder a hooksPath finding names (its detail starts with "<folder>/ ")."""
    return detail.split("/", 1)[0]


def _caller_text(root: Path) -> str:
    """Text of every automatic caller and of the scripts they call, a few levels deep.

    Callers: workflows, active hooks, publish scripts, package.json. Fix: a
    check run through an intermediate script (saropa_lints: ci.yml runs
    catalog_gate.py, which runs verify_locales.py) was reported as unwired.
    """
    inactive = _inactive_hook_dirs(root)
    parts = []
    entry = []
    code: dict[str, Path] = {}
    for path in files.walk(root):
        name = files.rel(root, path)
        # Hooks in a folder git never runs are not automatic callers.
        if any(name.startswith(folder + "/") for folder in inactive):
            continue
        in_caller_dir = any(name.startswith(prefix + "/") for prefix in _CALLER_DIRS)
        is_code = path.suffix.lower() in files.CODE_SUFFIXES
        is_publish = is_code and _PUBLISH_NAME.search(path.name)
        # package.json scripts (compile, pretest, vscode:prepublish) run checks too.
        if in_caller_dir or is_publish or path.name == "package.json":
            text = files.read_text(path) or ""
            parts.append(text)
            # Only workflows, hooks and package.json are followed: publish/build
            # names are broad (contact_building.dart) and following their
            # imports would pull in the whole app.
            if not is_publish:
                entry.append(text)
        # Followed candidates: hand-written scripts only (a web bundle that
        # mentions a file name is tool output, not a caller).
        elif (path.suffix.lower() in _FOLLOWED_SUFFIXES and not files.is_test_path(name)
              and not files.is_generated(path.name, "")):
            code.setdefault(path.stem, path)
    text = "\n".join(parts)
    new = "\n".join(entry)
    for _round in range(_CALLER_DEPTH):
        # Scripts named by the callers so far (as a file or an import) run automatically too.
        called = [stem for stem in _named_scripts(new) if stem in code]
        if not called:
            break
        new = "\n".join(files.read_text(code.pop(stem)) or "" for stem in called)
        text += "\n" + new
    return text


# A script named by its file name (catalog_gate.py, ./verify.mjs), the way a
# caller runs it. Imports are not followed: importing a module to use one
# helper does not run its check, and import graphs reach the whole project.
_NAMED_FILE = re.compile(r"([\w-]+)\.(?:py|js|mjs|cjs|ps1|sh|bat|cmd)\b")


def _named_scripts(text: str) -> set[str]:
    """File stems that *text* names as script files (whole names only, not substrings)."""
    return set(_NAMED_FILE.findall(text))


def _check_scripts(root: Path) -> list[Path]:
    """Localization check scripts under *root*, excluding tests and the callers themselves."""
    found = []
    for path in files.walk(root, files.CODE_SUFFIXES):
        name = files.rel(root, path)
        # Tests and hook or workflow files are callers or test code, not checks to wire.
        if files.is_test_path(name):
            continue
        if any(name.startswith(prefix + "/") for prefix in _CALLER_DIRS):
            continue
        if _CHECK_NAME.search(path.stem):
            found.append(path)
    return found


def _check_unwired(root: Path) -> list[ConfigFinding]:
    """A localization check script that no workflow, hook, publish script or package.json names."""
    scripts = _check_scripts(root)
    # Nothing to wire when the project has no l10n check scripts.
    if not scripts:
        return []
    callers = _caller_text(root)
    out = []
    for path in scripts:
        # A caller that names the script's file name (with or without suffix) runs it.
        if path.stem in callers:
            continue
        out.append(finding(UNWIRED, files.rel(root, path),
                           f"{path.name} is not called by any CI workflow, hook, publish script or "
                           "package.json script, so it runs only by hand"))
    return out


# A test file about localization: its name or a folder above it says l10n, i18n, locale or translation.
_L10N_TEST_WORD = re.compile(r"l10n|i18n|locale|translat|intl", re.IGNORECASE)
# Test source languages: Python, JS/TS, Dart.
_TEST_SUFFIXES = frozenset({".py", ".ts", ".js", ".mjs", ".cjs", ".dart"})
# A command that runs a test suite. A plain pytest, dart test or npm test runs every test the
# runner's settings include (plan: such a command counts as running them).
_TEST_COMMAND = re.compile(
    r"\bpytest\b|-m\s+(?:pytest|unittest)\b|\b(?:dart|flutter)\s+test\b|"
    r"\b(?:npm|pnpm|yarn)\s+(?:run\s+)?(?:test|t)\b|\b(?:jest|mocha|vitest|vscode-test)\b|"
    r"\bdotnet\s+test\b|\bbuild\.py\s+(?:full|test)\b|\bcmd_test\b")
# package.json script names that are themselves the test command, not callers of it.
_TEST_SCRIPT_NAME = re.compile(r"^(?:pre|post)?test(?::.*)?$")
# pytest settings files and the section each keeps its settings in.
_PYTEST_FILES = (("pytest.ini", "pytest"), ("pyproject.toml", "tool.pytest.ini_options"),
                 ("setup.cfg", "tool:pytest"), ("tox.ini", "pytest"))
# Mocha settings files whose "spec" lists the test files.
_MOCHA_FILES = (".mocharc.json", ".mocharc.jsonc", ".mocharc.yml", ".mocharc.yaml")
# A Dart test file's tags: @Tags(['slow', 'l10n']).
_DART_TAGS = re.compile(r"@Tags\(\s*\[([^\]]*)\]")


def _l10n_tests(root: Path) -> list[str]:
    """Relative paths of test files about localization (name or folder says so)."""
    out = []
    for path in files.walk(root, _TEST_SUFFIXES):
        name = files.rel(root, path)
        # Only test files; the word may sit in the file name or in a folder above it.
        if files.is_test_path(name) and _L10N_TEST_WORD.search(name):
            out.append(name)
    return out


def _test_caller_text(root: Path) -> str:
    """Text of automatic callers that can run tests: workflows, active hooks, publish scripts, package.json.

    In package.json only the scripts that are not themselves the test script count: "test": "mocha"
    defines the command, it does not run it; "vscode:prepublish": "npm test" does.
    """
    text = _caller_text(root)
    for path in files.walk(root, frozenset({".json"})):
        if path.name != "package.json":
            continue
        try:
            data = json.loads(files.read_text(path) or "{}")
        except ValueError:
            continue
        scripts = data.get("scripts") if isinstance(data, dict) else None
        if isinstance(scripts, dict):
            # The whole file was added by _caller_text; its test definitions are taken back out.
            for key, value in scripts.items():
                if _TEST_SCRIPT_NAME.match(str(key)) and isinstance(value, str):
                    text = text.replace(json.dumps(value), "")
    return text


def _glob_regex(pattern: str) -> re.Pattern[str]:
    """A regex for a test-runner glob: ``**`` any folders, ``*`` and ``?`` within one, ``{a,b}`` either."""
    out, i = "", 0
    while i < len(pattern):
        char = pattern[i]
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
            continue
        if pattern.startswith("**", i):
            out, i = out + ".*", i + 2
            continue
        if char == "*":
            out += "[^/]*"
        elif char == "?":
            out += "[^/]"
        elif char == "{":
            end = pattern.find("}", i)
            # An unclosed brace is a literal brace.
            if end < 0:
                out += re.escape(char)
            else:
                out += "(?:" + "|".join(re.escape(p) for p in pattern[i + 1:end].split(",")) + ")"
                i = end
        else:
            out += re.escape(char)
        i += 1
    return re.compile(out + "$")


def _name_matches(globs: list[str], test: str) -> bool:
    """True when a spec glob's file-name part matches the test file's name.

    Only the name is compared, with .js, .ts, .mjs and .cjs treated alike: a spec usually names the
    compiled copy (out/test/**/*.test.js) of a TypeScript source (src/test/x.test.ts), and comparing
    folders would report every compiled project. A glob that leaves out the name still says so.
    """
    stem = re.sub(r"\.(?:[cm]?js|ts)$", "", PurePosixPath(test).name)
    for glob in globs:
        last = glob.replace("\\", "/").rsplit("/", 1)[-1]
        if _glob_regex(re.sub(r"\.(?:\{[^}]*\}|[cm]?js|ts)$", "", last)).match(stem):
            return True
    return False


def _section_lines(text: str, section: str) -> list[str]:
    """Lines of one ``[section]`` of an INI or TOML file (flat; enough for the pytest settings)."""
    out, inside = [], False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            inside = stripped.strip("[]").strip() == section
            continue
        if inside:
            out.append(line)
    return out


def _setting(lines: list[str], name: str) -> str | None:
    """The value of ``name = value`` (TOML or INI), with indented continuation lines joined."""
    value: str | None = None
    for line in lines:
        match = re.match(rf"^{name}\s*[=:]\s*(.*)$", line.strip())
        if match:
            value = match.group(1)
            continue
        # INI continues a value on indented lines; TOML lists continue until the closing bracket.
        if value is not None and (line[:1].isspace() or (value.count("[") > value.count("]"))):
            value += " " + line.strip()
        elif value is not None:
            break
    return value


def _pytest_excludes(root: Path, test: str) -> str | None:
    """Why pytest's settings leave *test* out (testpaths or --ignore), or None."""
    for file_name, section in _PYTEST_FILES:
        path = root / file_name
        text = files.read_text(path) if path.is_file() else None
        if not text:
            continue
        lines = _section_lines(text, section)
        paths = _setting(lines, "testpaths")
        if paths:
            folders = [p.strip("/") for p in re.findall(r"[\w./-]+", paths.replace(",", " "))]
            # testpaths lists the folders pytest collects from; a test outside all of them is not collected.
            if folders and not any(test == f or test.startswith(f + "/") for f in folders):
                return f"{file_name} testpaths ({', '.join(folders)}) leaves it out"
        opts = _setting(lines, "addopts") or ""
        for ignored in re.findall(r"--ignore(?:-glob)?[= ]([^\s\"',\]]+)", opts):
            ignored = ignored.strip("/")
            if test == ignored or test.startswith(ignored + "/") or _glob_regex(ignored).match(test):
                return f"{file_name} addopts --ignore={ignored} leaves it out"
    return None


def _js_specs(root: Path) -> list[tuple[str, list[str]]]:
    """(settings file, spec globs) of the mocha and jest settings the project has."""
    found: list[tuple[str, list[str]]] = []
    for name in _MOCHA_FILES:
        path = root / name
        text = files.read_text(path) if path.is_file() else None
        if not text:
            continue
        if name.endswith(("json", "jsonc")):
            try:
                spec = json.loads(text).get("spec")
            except (ValueError, AttributeError):
                continue
        else:
            match = re.search(r"^spec\s*:\s*(.+)$", text, re.MULTILINE)
            spec = match.group(1).strip().strip("'\"") if match else None
        specs = [spec] if isinstance(spec, str) else [s for s in spec or [] if isinstance(s, str)]
        if specs:
            found.append((name, specs))
    package = root / "package.json"
    if package.is_file():
        try:
            data = json.loads(files.read_text(package) or "{}")
        except ValueError:
            data = {}
        jest = data.get("jest") if isinstance(data, dict) else None
        matches = jest.get("testMatch") if isinstance(jest, dict) else None
        if isinstance(matches, list) and matches:
            found.append(("package.json jest.testMatch", [m for m in matches if isinstance(m, str)]))
    return found


def _dart_skips(root: Path, test: str) -> str | None:
    """Why ``dart_test.yaml`` skips *test* (a tag it marks ``skip``), or None."""
    config = root / "dart_test.yaml"
    text = files.read_text(config) if config.is_file() else None
    source = files.read_text(root / test) or ""
    tags = _DART_TAGS.search(source)
    if not text or not tags:
        return None
    names = re.findall(r"[\"']([\w-]+)[\"']", tags.group(1))
    for name in names:
        # tags: <name>: skip: ... (any indentation, any reason text).
        if re.search(rf"^\s+{re.escape(name)}\s*:\s*\n(?:\s+.*\n)*?\s+skip\s*:", text + "\n", re.MULTILINE):
            return f"dart_test.yaml skips its tag '{name}'"
    return None


def _excluded_by_runner(root: Path, test: str, specs: list[tuple[str, list[str]]]) -> str | None:
    """Why the runner of *test*'s language leaves it out, or None when it is collected."""
    suffix = PurePosixPath(test).suffix
    if suffix == ".py":
        return _pytest_excludes(root, test)
    if suffix == ".dart":
        return _dart_skips(root, test)
    for source, globs in specs:
        if not _name_matches(globs, test):
            return f"{source} spec ({', '.join(globs)}) does not match it"
    return None


def _check_tests_unwired(root: Path) -> list[ConfigFinding]:
    """Localization tests that nothing automatic runs, or that the runner's settings leave out."""
    tests = _l10n_tests(root)
    # A project without localization tests has nothing to wire.
    if not tests:
        return []
    runs_tests = bool(_TEST_COMMAND.search(_test_caller_text(root)))
    specs = _js_specs(root)
    out = []
    for test in tests:
        if not runs_tests:
            out.append(finding(TESTS_UNWIRED, test,
                               "no CI workflow, hook, publish script or package.json script runs a test "
                               "command, so this localization test runs only by hand"))
            continue
        why = _excluded_by_runner(root, test, specs)
        if why:
            out.append(finding(TESTS_UNWIRED, test, f"the test command runs, but {why}"))
    return out


HOOKSPATH = Rule(
    rule_id="hooks.hookspath_unset", severity="high",
    summary="Tracked hook folder while core.hooksPath does not point at it",
    applies=_has_hook_folder, check=_check_hookspath,
    audit_refs={"contacts": "contacts #2", "saropa_workspace": "saropa_workspace #9"})

UNWIRED = Rule(
    rule_id="ci.l10n_check_unwired", severity="medium",
    summary="Localization check absent from CI, hooks and publish",
    applies=lambda _root: True, check=_check_unwired,
    audit_refs={"saropa_lints": "saropa_lints #3", "contacts": "contacts #3",
                "saropa-log-capture": "saropa-log-capture #10", "saropa_drift_advisor": "saropa_drift_advisor #4",
                "saropa.com": "saropa.com #5", "jupiter-tablet": "jupiter-tablet J3"})

TESTS_UNWIRED = Rule(
    rule_id="ci.l10n_tests_unwired", severity="medium",
    summary="Localization tests not run by CI, hooks or publish, or left out by the runner",
    applies=lambda _root: True, check=_check_tests_unwired)

RULES = [HOOKSPATH, UNWIRED, TESTS_UNWIRED]

"""Pick the test files that cover what changed since the last release tag.

Why: every publish ran all of about 7,000 tests, although a release changes a
part of the code. ``build.py`` and ``publish.py`` now run only the test files
that depend on a changed file; ``--all-tests`` (``SAROPA_ALL_TESTS=1``) runs
everything.

How a changed file selects tests, for the Python suites and the extension:

* a changed test file is selected;
* a test that imports it, itself or through its test helpers, is selected;
* a module no test imports is covered by the tests of the modules that import
  it (then of theirs, and so on: the nearest level that has any). Following
  every import to the end selected every test for nearly any change, because
  the hub's modules import each other; ``--all-tests`` is the check for that;
* a test (or test helper) that names the file in a string is selected: this
  covers scripts started as child processes and files read by path;
* a repository-wide check (``SCANNERS``) is selected when anything changes in
  the folder it reads, because it neither imports nor names those files; an
  extension test that lists a folder with ``readdirSync`` is such a check too,
  and its folders are read from the folder names in its code (``SCAN_FOLDERS``),
  so a new guard needs no entry in the table;
* a test that imports a module a changed test imports itself (a sibling test of
  the same module) is selected: a change that updated one test of a module
  usually needs the others updated too;
* a file none of those reaches (a module loaded by a computed name, a data
  file) selects the tests named after it (``after_run.py``: ``test_after_run*``);
* a changed source file that none of the above reaches selects the tests that
  depend on its folder (then the parent folder), and every test when no folder
  has any: an unknown dependency never selects nothing.

Only what cannot change a test's result is left out: documents no test names,
and a release's version number in the extension's two manifests.

Run as a script (``run-extension <file.test.ts> ...``) it compiles the
extension and runs just those test files.
"""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import suite_table

SHARED = Path(__file__).resolve().parent
REPO = SHARED.parents[1]
# The opt-in for the full suite: the flag on build.py and publish.py, and the variable it
# sets so the child processes between them need no extra argument.
ALL_FLAG = "--all-tests"
ALL_ENV = "SAROPA_ALL_TESTS"
# Fast inner-loop / publish-retry mode: compare against HEAD (dirty working tree only) and skip
# the "import what a changed test imports" sibling fan-out that pulls in 130-300+ unchanged tests.
DIRTY_FLAG = "--dirty-tests"
DIRTY_ENV = "SAROPA_DIRTY_TESTS"
# ``test --changed-since <ref>``: compare against a chosen ref (an agent's merge base) instead
# of the last release tag, so a branch proves only its own changes.
SINCE_FLAG = "--changed-since"
# The last release; the changes since it are what the next release has to prove.
TAG_PATTERN = "v[0-9]*"
# Folders (repo-relative) whose files are program source: a change there that no test
# reaches falls back to a wider selection instead of being ignored.
SOURCE_ROOTS = ("scripts/", "extension/", "dashboard/")
# Documents and pictures there change no test result unless a test names them.
NOT_SOURCE = (".md", ".png", ".jpg", ".gif")
# The extension's test files, and every folder whose files count as test code.
EXTENSION_TESTS = "extension/test/unit/"
TEST_FOLDERS = tuple(f"scripts/.shared/{folder}/" for name, folder in suite_table.SUITES.items()
                     if name not in suite_table.EXTERNAL) + ("extension/test/",)
# Roots a Python import name is looked up in (beside the importing file's own folder);
# these are the folders the entry scripts and tests put on sys.path.
IMPORT_ROOTS = ("scripts/.shared", "scripts/.shared/i18n", "scripts/.shared/commands", "scripts")
# Repository-wide checks: test file -> the folders it reads without importing or naming
# the files, so only this table can say that a change there concerns them.
SCANNERS: dict[str, tuple[str, ...]] = {
    "scripts/.shared/tests/test_data_paths.py": ("scripts/",),
    "scripts/.shared/hub/tests/test_l10n_hardcoded.py": ("scripts/", "extension/src/", "dashboard/"),
    "scripts/.shared/hub/tests/test_l10n_picker.py": ("scripts/.shared/hub/",),
    "scripts/.shared/hub/tests/test_write_source_scan.py": ("scripts/.shared/hub/",),
    # The tool's own strings are loaded folder by folder, never by file name.
    "scripts/.shared/hub/tests/test_l10n_t.py": ("scripts/.shared/hub/l10n/",),
    "scripts/.shared/hub/tests/test_l10n_resolve.py": ("scripts/.shared/hub/l10n/",),
    "scripts/.shared/hub/tests/test_locale_list_sync.py": ("scripts/.shared/hub/l10n/",),
    "extension/test/unit/contract.test.ts": ("dashboard/", "extension/src/"),
    "extension/test/unit/markers.guards.test.ts": ("dashboard/", "extension/src/"),
    "extension/test/unit/screens.kit.test.ts": ("dashboard/", "extension/src/"),
    "extension/test/unit/sidebar.test.ts": ("extension/src/", "scripts/.shared/hub/"),
    "extension/test/unit/steps.guard.test.ts": ("extension/src/",),
    "extension/test/unit/strings.keys.test.ts": ("dashboard/", "extension/src/", "extension/l10n/"),
    "extension/test/unit/style.guards.test.ts": ("dashboard/", "extension/src/"),
}
# Extension tests that list a folder with readdirSync scan it without importing its files.
# Folder name found in the test's code -> the repo-relative folder a change there concerns.
SCAN_FOLDERS: dict[str, str] = {
    "src": "extension/src/",
    "dashboard": "dashboard/",
    "l10n": "extension/l10n/",
}
# Settings of tools that are not tests (the linter): no test reads them.
NO_TEST_EFFECT = ("extension/eslint.config.mjs",)
# Names that tests give to their own temporary files; the repository's file of that name,
# outside the program source, is not what they read.
COMMON_NAMES = ("README.md", "config.yaml")
# Files every extension test depends on: how they are compiled.
EXTENSION_EVERYTHING = ("extension/tsconfig.json",)
# The manifests a release edits, and the package.json parts that change how every test
# compiles or runs (a new lint tool, say, does not).
MANIFESTS = ("extension/package.json", "extension/package-lock.json")
_BUILD_DEPENDENCIES = ("typescript", "@types/node", "@types/vscode")

_TS_IMPORT = re.compile(r"""(?:\bfrom\s*|\brequire\(\s*|\bimport\(\s*|\bimport\s+)["'](\.{1,2}/[^"']+)["']""")
_TS_STRING = re.compile(r""""([^"\n]*)"|'([^'\n]*)'|`([^`\n]*)`""")
_PATH_TEXT = re.compile(r"[\w.\-/\\]*[\w\-]")
_CODE_IMPORT = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_][\w.]*)", re.MULTILINE)


@dataclass
class Source:
    """One file of the dependency graph."""

    # Repo-relative paths this file imports (or, for Python, starts by file name).
    imports: set[str] = field(default_factory=set)
    # Path-like strings in it: the file and folder names it can read.
    names: set[str] = field(default_factory=set)
    # Whether the file lists a folder's contents (readdirSync): a guard that scans sources.
    scans: bool = False


@dataclass
class Selection:
    """Which test files run, and why."""

    # Repo-relative paths of the selected test files.
    files: set[str]
    # Every test file there is.
    every: set[str]
    # The release tag compared against; "" when everything runs without a comparison.
    tag: str = ""
    changed: int = 0
    # Why everything runs; "" for a real selection.
    all_reason: str = ""
    # test file -> the first reason it was picked, for the log.
    why: dict[str, str] = field(default_factory=dict)
    # Changed source files that fell back to a wider selection.
    fallbacks: list[str] = field(default_factory=list)
    # True when the ref was chosen with --changed-since; the run then also lists the files not run.
    explicit: bool = False

    def python(self, suite: str) -> set[str]:
        """The selected file names of one unittest suite."""
        folder = f"scripts/.shared/{suite_table.SUITES[suite]}/"
        return {f[len(folder):] for f in self.files if f.startswith(folder) and "/" not in f[len(folder):]}

    def extension(self) -> list[str]:
        """The selected extension test files (repo-relative), sorted."""
        return sorted(f for f in self.files if f.startswith(EXTENSION_TESTS))

    def headline(self, wanted: set[str]) -> str:
        """``N of M test files selected: why`` for the test files in *wanted*."""
        picked = self.files & wanted
        head = f"{len(picked)} of {len(wanted)} test files selected"
        if self.all_reason:
            return f"{head}: {self.all_reason}"
        counts: dict[str, int] = {}
        for name in picked:
            kind = self.why.get(name, "").split(":")[0]
            counts[kind] = counts.get(kind, 0) + 1
        detail = ", ".join(f"{n} {kind}" for kind, n in sorted(counts.items(), key=lambda item: -item[1]))
        return (f"{head}: they cover the {self.changed} file(s) changed since {self.tag}"
                + (f" ({detail})" if detail else "") + f"; {ALL_FLAG} runs all")


def split_since(words: list[str]) -> tuple[str, list[str]]:
    """``(ref, other words)`` from words holding ``--changed-since <ref>`` or ``--changed-since=<ref>``.

    The ref is "" when the option is absent. A missing value raises ValueError so the caller
    can print a usage error: without it the next word (a suite name) would be eaten as the ref.
    """
    ref = ""
    rest: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        if word == SINCE_FLAG:
            # The value is the next word; one that is another option is no ref.
            if index + 1 >= len(words) or words[index + 1].startswith("--"):
                raise ValueError(f"{SINCE_FLAG} needs a git ref (a branch, tag or commit)")
            ref = words[index + 1]
            index += 2
            continue
        if word.startswith(SINCE_FLAG + "="):
            ref = word[len(SINCE_FLAG) + 1:]
            if not ref:
                raise ValueError(f"{SINCE_FLAG} needs a git ref (a branch, tag or commit)")
        else:
            rest.append(word)
        index += 1
    return ref, rest


def not_run(chosen: "Selection", wanted: set[str]) -> list[str]:
    """The test files of *wanted* the selection leaves out, sorted: a report states both what ran and what did not."""
    return sorted(wanted - chosen.files)


def run_all_requested() -> bool:
    """Whether the owner asked for the full suite (the flag sets this variable)."""
    return os.environ.get(ALL_ENV) == "1"


def dirty_only_requested() -> bool:
    """Whether only tests directly covering uncommitted/dirty working-tree edits should run.

    Ignored when ``--all-tests`` (``SAROPA_ALL_TESTS=1``) is also set so the explicit
    full-suite switch still runs every test file.
    """
    return not run_all_requested() and os.environ.get(DIRTY_ENV) == "1"


def _git(repo: Path, *args: str) -> str:
    """One git command's output; raises when git fails."""
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL).stdout


def _listed(text: str) -> list[str]:
    """The names of a ``-z`` git listing."""
    return [name for name in text.split("\0") if name]


def test_files(files: list[str]) -> set[str]:
    """Every test file among *files*: ``test*.py`` directly in a suite folder, ``*.test.ts`` of the extension."""
    found = set()
    folders = {f"scripts/.shared/{folder}" for name, folder in suite_table.SUITES.items()
               if name not in suite_table.EXTERNAL}
    for name in files:
        path = PurePosixPath(name)
        if path.parent.as_posix() in folders and path.name.startswith("test") and path.suffix == ".py":
            found.add(name)
        elif name.startswith(EXTENSION_TESTS) and name.endswith(".test.ts"):
            found.add(name)
    return found


def _resolve_module(dotted: str, folder: str, files: set[str]) -> set[str]:
    """The files that ``import <dotted>`` in a file of *folder* loads (package inits included)."""
    parts = dotted.split(".")
    for root in (folder, *IMPORT_ROOTS):
        found: set[str] = set()
        prefix = root
        for index, part in enumerate(parts):
            prefix = f"{prefix}/{part}" if prefix else part
            # Importing a.b.c runs a/__init__.py and a/b/__init__.py on the way.
            if f"{prefix}/__init__.py" in files:
                found.add(f"{prefix}/__init__.py")
            if index == len(parts) - 1 and f"{prefix}.py" in files:
                found.add(f"{prefix}.py")
        if found:
            return found
    # A standard library or installed module: not part of this repository.
    return set()


def _starts_by_name(name: str) -> bool:
    """Whether *name* loads other scripts by file name: test code, an entry script or a command."""
    return (name.startswith(TEST_FOLDERS) or PurePosixPath(name).parent.as_posix()
            in ("scripts", "scripts/.shared/commands"))


def _python_source(name: str, text: str, files: set[str], by_name: dict[str, set[str]]) -> Source:
    """The imports and path strings of one Python file."""
    source = Source()
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        # An unparsable file has no readable edges; the syntax check reports it.
        return source
    folder = PurePosixPath(name).parent.as_posix()
    # Docstrings mention files they do not read, so they are not references.
    docstrings = {id(n.value) for n in ast.walk(tree)
                  if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                source.imports |= _resolve_module(alias.name, folder, files)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            where = folder
            # "from ..x import y": one folder up per dot after the first.
            if node.level:
                for _ in range(node.level - 1):
                    where = PurePosixPath(where).parent.as_posix()
            if base:
                source.imports |= _resolve_module(base, where, files)
            # "from package import module" loads the module too.
            for alias in node.names:
                dotted = f"{base}.{alias.name}" if base else alias.name
                source.imports |= _resolve_module(dotted, where, files)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            value = node.value
            if _PATH_TEXT.fullmatch(value):
                source.names.add(value.replace("\\", "/").rstrip("/").split("/")[-1])
                # A file started or loaded by its name (spec_from_file_location, a command table).
                # Only test code and the dispatchers count: a library module that merely
                # builds the path of translate.py would otherwise "import" every command,
                # and any change would select every test.
                if value.endswith(".py") and _starts_by_name(name):
                    near = by_name.get(value.replace("\\", "/").split("/")[-1], set())
                    # Only an unambiguous name is an edge; test code is covered by "names".
                    if len(near) == 1:
                        source.imports |= near
                # import_module("hub.cli.run")
                elif "." in value:
                    source.imports |= _resolve_module(value, folder, files)
            # A program text run in a child process ("import x\n...").
            elif "import " in value:
                for dotted in _CODE_IMPORT.findall(value.replace(";", "\n")):
                    source.imports |= _resolve_module(dotted, folder, files)
    source.imports.discard(name)
    return source


def _ts_source(name: str, text: str, files: set[str]) -> Source:
    """The relative imports and path strings of one TypeScript file."""
    source = Source()
    # Listing a folder is how a guard reaches every source file without importing any.
    # Fix: a test that lists a folder it just made with mkdtempSync (a rotation or cleanup test) reads no repository
    # file, so it is no scanner and no folder can select it; counting it left the scan-table guard failing for
    # errorReport.test.ts. Only a listing of a folder that is not a fresh temp folder marks a scanner.
    # Ignore readdirSync calls on temporary repo/folder helpers so temp-dir cleanup tests are not flagged as repo scanners.
    # Ignore readdirSync calls that only inspect a temp repo's .git folder (created via tempRepo/tempDir).
    source.scans = any(
        not re.search(rf"\b(?:const|let|var)\s+{re.escape(arg)}\b[^;\n]*mkdtempSync\(", text)
        for arg in re.findall(r"readdirSync\(\s*([A-Za-z_]\w*)\s*[,)]", text)
    ) or bool(re.search(r"readdirSync\(\s*(?![A-Za-z_]\w*\s*[,)]|path\.join\(\s*dir\s*,\s*[\"']\.git[\"']\s*\))", text))
    folder = PurePosixPath(name).parent.as_posix()
    for spec in _TS_IMPORT.findall(text):
        target = os.path.normpath(f"{folder}/{spec}").replace("\\", "/")
        for candidate in (target, f"{target}.ts", f"{target}.d.ts", f"{target}/index.ts"):
            if candidate in files:
                source.imports.add(candidate)
                break
    for groups in _TS_STRING.findall(text):
        value = "".join(groups)
        if value and _PATH_TEXT.fullmatch(value):
            source.names.add(value.replace("\\", "/").rstrip("/").split("/")[-1])
    return source


def graph(repo: Path, files: list[str]) -> dict[str, Source]:
    """The dependency graph of every Python and TypeScript file among *files*."""
    known = set(files)
    by_name: dict[str, set[str]] = {}
    for name in files:
        by_name.setdefault(PurePosixPath(name).name, set()).add(name)
    found: dict[str, Source] = {}
    for name in files:
        if not name.endswith((".py", ".ts")):
            continue
        try:
            text = (repo / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            # Deleted in the working tree: it has no edges of its own any more.
            continue
        found[name] = (_python_source(name, text, known, by_name) if name.endswith(".py")
                       else _ts_source(name, text, known))
    return found


def _direct(test: str, sources: dict[str, Source]) -> set[str]:
    """*test*, the test helpers it uses, and the modules those import themselves."""
    seen = {test}
    todo = [test]
    while todo:
        current = todo.pop()
        imports = sources.get(current, Source()).imports
        for found in imports:
            if found in seen:
                continue
            seen.add(found)
            # A helper is part of the test, so what it imports counts as the test's own.
            if found.startswith(TEST_FOLDERS):
                todo.append(found)
            # "import package" gives the test what the package's __init__ hands on. When the
            # test imports a module of the package, the __init__ is only passed through.
            elif found.endswith("/__init__.py"):
                folder = found[:-len("__init__.py")]
                if not any(other != found and other.startswith(folder) for other in imports):
                    todo.append(found)
    return seen


def _named_after(test_name: str, stem: str) -> bool:
    """Whether a test file's name says it is the test of the file called *stem*."""
    # "__init__" and one or two letters name nothing.
    if len(stem) <= 2 or stem.startswith("__"):
        return False
    return (re.fullmatch(rf"test_{re.escape(stem)}(_\w+)?\.py", test_name) is not None
            or (test_name.startswith(f"{stem}.") and test_name.endswith(".test.ts")))


def _is_source(name: str) -> bool:
    """Whether a change to *name* can change a test result even when no test is seen to use it."""
    return name.startswith(SOURCE_ROOTS) and not name.endswith(NOT_SOURCE)


def scan_table(every: set[str], direct: dict[str, set[str]], sources: dict[str, Source]) -> dict[str, tuple[str, ...]]:
    """``SCANNERS`` plus the extension tests (or their helpers) that list a folder, with the folders their code names."""
    table = dict(SCANNERS)
    for test in every:
        if test in table or not test.startswith(EXTENSION_TESTS):
            continue
        used = [f for f in direct[test] if f in sources and f.startswith(TEST_FOLDERS)]
        if not any(sources[f].scans for f in used):
            continue
        names = set().union(*(sources[f].names for f in used))
        folders = tuple(folder for name, folder in SCAN_FOLDERS.items() if name in names)
        if folders:
            table[test] = folders
    return table


def select(changed: list[str], files: list[str], sources: dict[str, Source], *,
           skip_siblings: bool = False) -> Selection:
    """The test files that cover *changed* (repo-relative paths) in a repository of *files*.

    When *skip_siblings* is True (``--dirty-tests`` / ``SAROPA_DIRTY_TESTS=1``), sibling tests
    that merely share a common imported helper with a changed test are not fanned out; direct
    changed tests, direct importers/namers of changed source files, and repo scanners still run.
    """
    every = test_files(files)
    result = Selection(set(), every, changed=len(changed))
    direct = {test: _direct(test, sources) for test in every}
    # module -> the modules that import it, test code left out (tests are looked up in "direct").
    importers: dict[str, set[str]] = {}
    for name, source in sources.items():
        if not name.startswith(TEST_FOLDERS):
            for found in source.imports:
                importers.setdefault(found, set()).add(name)
    # Names a test can read: its own and its helpers' strings, plus those of the modules it imports.
    test_names: dict[str, set[str]] = {}
    module_names: dict[str, set[str]] = {}
    for test, used in direct.items():
        test_names[test] = set().union(*(sources[f].names for f in used
                                         if f in sources and f.startswith(TEST_FOLDERS)), set())
        module_names[test] = set().union(*(sources[f].names for f in used if f in sources), set())

    scanners = scan_table(every, direct, sources)

    def modules_of(test: str) -> set[str]:
        """The program modules *test* imports itself, helpers and package inits left out."""
        return {f for f in direct[test] if not f.startswith(TEST_FOLDERS) and not f.endswith("/__init__.py")}

    def pick(tests, reason: str) -> None:
        """Select *tests*, remembering the first reason of each."""
        for test in tests:
            result.files.add(test)
            result.why.setdefault(test, reason)

    def users(target: str) -> tuple[set[str], set[str]]:
        """(tests that import *target* or its nearest tested importer, tests that name it)."""
        imported = {t for t, used in direct.items() if target in used}
        base = PurePosixPath(target).name
        # "__init__.py" is in every package, so its name says nothing.
        if base == "__init__.py":
            return imported, set()
        wanted = {base}
        # A TypeScript source is read in its compiled form too.
        if base.endswith(".ts"):
            wanted.add(f"{base[:-3]}.js")
        named = {t for t in every if wanted & test_names[t]}
        # A data file of the tool (a JSON table beside a module) is named by the module that reads it.
        if target.startswith("scripts/") and not target.endswith((".py", ".ts")):
            named |= {t for t in every if wanted & module_names[t]}
        return imported, named

    def through_importers(target: str) -> set[str]:
        """The tests of the nearest modules above *target* that any test imports."""
        seen = {target}
        level = {target}
        while level:
            level = {up for name in level for up in importers.get(name, ())} - seen
            seen |= level
            found = {t for t, used in direct.items() if used & level}
            if found:
                return found
        return set()

    # Changed tests first, so their reason reads as what it is.
    pick([name for name in changed if name in every], "changed test")
    # Sibling tests: another test of a module that a changed test covers. Selected by path,
    # one module at a time, so the selection stays a list of files and never a folder.
    # Skipped in dirty-only mode so editing one test file does not pull in 137-300+ sibling tests
    # that happen to import shared UI/hub helpers.
    if not skip_siblings:
        for name in changed:
            if name not in every:
                continue
            for module in sorted(modules_of(name)):
                pick(sorted(t for t in every if t != name and module in modules_of(t)),
                     f"import what a changed test imports: {name}")
    for name in changed:
        # A linter setting, or a document sharing its name with test fixtures, decides no test.
        if name in NO_TEST_EFFECT or (not _is_source(name) and PurePosixPath(name).name in COMMON_NAMES):
            continue
        if name in EXTENSION_EVERYTHING:
            pick([t for t in every if t.startswith(EXTENSION_TESTS)], f"compile settings: {name}")
        imported, named = users(name)
        pick(sorted(imported), f"import a changed file: {name}")
        pick(sorted(named), f"name a changed file: {name}")
        # No test touches it itself: the tests of what is built on it cover it.
        if not imported and not named and name not in every:
            imported = through_importers(name)
            pick(sorted(imported), f"cover an importer of a changed file: {name}")
        scanning = [t for t, folders in scanners.items()
                    if t in every and _is_source(name) and name.startswith(folders)]
        pick(scanning, f"repository check: {name}")
        # Reached directly (or a changed test itself): nothing more to guess.
        if imported or named or name in every or not _is_source(name):
            continue
        stem = PurePosixPath(name).name.split(".")[0]
        namesakes = {t for t in every if _named_after(PurePosixPath(t).name, stem)}
        pick(sorted(namesakes), f"named after a changed file: {name}")
        # A data file a repository check reads is covered by that check.
        if namesakes or (scanning and not name.endswith((".py", ".ts"))):
            continue
        result.fallbacks.append(name)
        folder = PurePosixPath(name).parent
        found: set[str] = set()
        # The nearest folder some test depends on, but never the repository or a whole source root.
        while not found and len(folder.parts) > 1:
            prefix = folder.as_posix() + "/"
            found = {t for t, used in direct.items() if any(f.startswith(prefix) for f in used)}
            # A two-letter folder ("en") is a language code that many tests mention.
            if len(folder.name) > 2:
                found |= {t for t in every if folder.name in test_names[t]}
            folder = folder.parent
        # Nothing at all depends on it as far as can be seen: every test, never none.
        pick(sorted(found or every), f"near an unmapped file: {name}")
    return result


def _version_only(repo: Path, tag: str, name: str) -> bool:
    """Whether a manifest differs from the tag in its version numbers only."""
    try:
        before = json.loads(_git(repo, "show", f"{tag}:{name}"))
        after = json.loads((repo / name).read_text(encoding="utf-8"))
        for data in (before, after):
            data.pop("version", None)
            data.get("packages", {}).get("", {}).pop("version", None)
    except (OSError, ValueError, AttributeError, subprocess.CalledProcessError):
        # Unreadable: treat it as a real change.
        return False
    return before == after


def _build_changed(repo: Path, tag: str) -> bool:
    """Whether package.json changed how the tests compile or run (dependencies, compiler, test script)."""
    def parts(data: dict) -> tuple:
        """The sections every extension test depends on."""
        tools = data.get("devDependencies", {})
        return (data.get("dependencies"), [tools.get(n) for n in _BUILD_DEPENDENCIES],
                data.get("scripts", {}).get("test"))
    try:
        before = json.loads(_git(repo, "show", f"{tag}:{MANIFESTS[0]}"))
        after = json.loads((repo / MANIFESTS[0]).read_text(encoding="utf-8"))
        return parts(before) != parts(after)
    except (OSError, ValueError, AttributeError, subprocess.CalledProcessError):
        return True


def everything(repo: Path, reason: str) -> Selection:
    """Every test file, with the reason."""
    try:
        files = _listed(_git(repo, "ls-files", "-z", "-c", "-o", "--exclude-standard"))
    except (OSError, subprocess.CalledProcessError):
        files = [p.relative_to(repo).as_posix() for p in repo.glob("scripts/.shared/**/test*.py")]
        files += [p.relative_to(repo).as_posix() for p in repo.glob(f"{EXTENSION_TESTS}*.test.ts")]
    every = {f for f in test_files(files) if (repo / f).is_file()}
    return Selection(set(every), every, all_reason=reason)


def for_repo(repo: Path = REPO, since: str = "") -> Selection:
    """The selection for the working tree of *repo*; everything when the changes cannot be known.

    *since* is a git ref chosen by the caller (``--changed-since``): the files changed against
    it, plus the working tree, are what the tests must cover. Only paths are ever selected,
    never a folder. An unknown ref raises ValueError: running everything on a typo would hide it.
    """
    if run_all_requested():
        return everything(repo, f"the full suite was asked for ({ALL_FLAG})")
    # When --dirty-tests / SAROPA_DIRTY_TESTS=1 is active (and no explicit --changed-since ref
    # was passed), compare against HEAD so only uncommitted working-tree changes are tested.
    dirty_only = dirty_only_requested()
    effective_since = since or ("HEAD" if dirty_only else "")
    try:
        if effective_since:
            try:
                # "^{commit}" so a file name or other non-commit object is refused too.
                tag = _git(repo, "rev-parse", "--verify", "--quiet", f"{effective_since}^{{commit}}").strip()
            except subprocess.CalledProcessError as error:
                raise ValueError(f"{SINCE_FLAG}: {effective_since!r} is not a commit, branch or tag of this repository") from error
        else:
            tag = _git(repo, "describe", "--tags", "--abbrev=0", "--match", TAG_PATTERN, "HEAD").strip()
        # Against the working tree, so uncommitted edits count; untracked files are changes too.
        changed = _listed(_git(repo, "diff", "--name-only", "--no-renames", "-z", tag))
        changed += _listed(_git(repo, "ls-files", "-z", "-o", "--exclude-standard"))
        files = _listed(_git(repo, "ls-files", "-z", "-c", "-o", "--exclude-standard"))
    except (OSError, subprocess.CalledProcessError):
        return everything(repo, "no release tag could be compared against, so everything runs")
    # A listed file deleted on disk is not a test that can run.
    present = [f for f in files if (repo / f).is_file()]
    build_changed = MANIFESTS[0] in changed and _build_changed(repo, tag)
    # In dirty-only mode, also ignore release-only edits to CHANGELOG.md and the generated l10n bundle
    # that publish.py step 3/4 writes before running build.py package, so a retry after step 3 only
    # tests actual dirty code/test files.
    dirty_ignored = {"CHANGELOG.md", "extension/l10n/bundle.l10n.json"} if dirty_only else set()
    changed = sorted({
        f for f in changed
        if f not in dirty_ignored and not (f in MANIFESTS and _version_only(repo, tag, f))
    })
    # Deleted files stay known to the graph, so an import of one still counts.
    result = select(changed, sorted(set(present) | set(changed)), graph(repo, present),
                    skip_siblings=dirty_only)
    result.every = {f for f in result.every if (repo / f).is_file()}
    result.files &= result.every
    # The reader sees the ref they typed (or "HEAD (dirty)" in dirty-only mode), not the raw hash.
    result.tag = since or ("HEAD (dirty)" if dirty_only else tag)
    result.explicit = bool(since)
    if build_changed:
        for name in result.every:
            if name.startswith(EXTENSION_TESTS):
                result.files.add(name)
                result.why.setdefault(name, f"compile settings: {MANIFESTS[0]}")
    return result


def compiled(test: str) -> str:
    """The compiled file of an extension test, relative to extension/."""
    return "out/" + test[len("extension/"):-len(".ts")] + ".js"


def extension_command(tests: list[str]) -> list[str]:
    """The command that compiles the extension and runs just *tests* (repo-relative paths)."""
    return [sys.executable, "-B", str(Path(__file__).resolve()), "run-extension", *tests]


def run_extension(tests: list[str], folder: Path = REPO / "extension") -> int:
    """``tsc -p .`` then ``node --test`` on *tests*: ``npm test`` limited to the selected files."""
    node = shutil.which("node")
    if not node:
        print("test: node was not found on PATH", file=sys.stderr)
        return 1
    # The compiler always checks the whole extension: a type error anywhere still fails.
    code = subprocess.run([node, str(folder / "node_modules" / "typescript" / "bin" / "tsc"), "-p", "."],
                          cwd=str(folder), check=False).returncode
    # With no test selected the compile is the whole check; "node --test" with no file runs all.
    if code or not tests:
        return code
    return subprocess.run([node, "--test", *(compiled(t) for t in tests)], cwd=str(folder), check=False).returncode


def main(argv: list[str]) -> int:
    """``run-extension <tests>``, or with no arguments print the current selection (runs nothing)."""
    if argv[:1] == ["run-extension"]:
        return run_extension(argv[1:])
    chosen = for_repo()
    for label, wanted in (("python", {f for f in chosen.every if f.endswith(".py")}),
                          ("extension", {f for f in chosen.every if f.endswith(".ts")})):
        print(f"{label}: {chosen.headline(wanted)}")
    for name in sorted(chosen.files):
        print(f"  {name}  [{chosen.why.get(name, chosen.all_reason)}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

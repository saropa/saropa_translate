"""Read-only file access shared by the configuration-check rules (WS06).

Why one module: every rule walks a project tree and reads text, and the
audit's rulings bind all of them the same way (``plans/workstreams/
ws06_config_check.md``, "Rulings that bind it"): never open credential or
``.env`` files, never run project code, never write into the project. Keeping
the walk, the refusal list and the ignore-file matching here means a rule
cannot forget one of them.

Paths given to callers are relative to the project root with forward
slashes, because findings cite ``path:line`` inside the project and real
projects mix backslash and forward-slash layouts (Windows: LOCAL-VERIFY).
"""
from __future__ import annotations

import contextlib
import fnmatch
import itertools
import os
import re
from collections.abc import Iterator
from pathlib import Path

from hub.project_config import detect

# Folders never walked: dependencies, build output, tool caches and VCS data
# are not the project's own configuration, and walking them would make a run
# slow and noisy. ``.git`` is read only through ``read_git_config``.
SKIP_DIRS = frozenset({
    ".git", "node_modules", ".venv", "venv", "env", "__pycache__", ".dart_tool", ".gradle",
    ".idea", ".vs", "build", "dist", "out", "Pods", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".tox", "bin", "obj",
    # A downloaded VS Code test install (hundreds of built-in extension
    # manifests) and agent worktrees (whole copies of the project) are not the
    # project's configuration; walking them flooded manifest.literal_string
    # with findings from other code and from duplicate checkouts.
    ".vscode-test", ".claude",
    # Third-party code copied into a project is not its configuration either.
    "vendor", "third_party", "third-party", "bower_components", "jspm_packages",
})
# Folder-name prefix of compiler output beside "out" (out-test, out-ux): copies
# of the sources whose findings were reported a second and third time.
OUT_PREFIX = "out-"

# File names that are never opened (ruling: credential and .env files are not
# read). Matched case-insensitively against the base name with fnmatch.
NEVER_OPEN = (
    ".env", ".env.*", "*.env", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore",
    "id_rsa*", "id_ed25519*", "credentials*", "*credential*.json", "*secret*", "key.properties",
    ".npmrc", ".pypirc", ".netrc", "google-services.json", "GoogleService-Info.plist",
)

# Largest file a rule reads, in bytes. Configuration and pipeline scripts are
# far smaller; a bigger file is generated data (a catalog or a cache) that no
# rule needs, and reading it would only slow a run down.
MAX_BYTES = 2_000_000

# Source files the code-pattern rules scan: the languages the audited
# pipelines and publish scripts are written in.
CODE_SUFFIXES = frozenset({".py", ".ts", ".js", ".mjs", ".cjs", ".dart", ".ps1", ".sh", ".bat",
                           ".cmd", ".cs", ".vb"})


def is_protected(name: str) -> bool:
    """True when *name* (a base name) must never be opened, by the credential ruling."""
    lowered = name.lower()
    return any(fnmatch.fnmatchcase(lowered, pattern.lower()) for pattern in NEVER_OPEN)


def rel(root: Path, path: Path) -> str:
    """*path* relative to *root* with forward slashes, for evidence strings.

    Inside :func:`session` each answer is kept. Fix for a slow settings check:
    the rules ask for the same files over and over, and ``relative_to`` builds
    several path objects each time. Keyed by the exact strings, because path
    objects compare without case on Windows.
    """
    # Outside a session nothing is kept.
    if _SESSION is None:
        return path.relative_to(root).as_posix()
    cache = _SESSION.setdefault("rel", {})
    key = (str(root), str(path))
    if key not in cache:
        cache[key] = path.relative_to(root).as_posix()
    return cache[key]


# One walk and one read per file for a whole run of rules (see session()).
# Fix for slow settings checks: every rule walked the whole tree and read the
# same files again, so a large project took minutes. None outside a session,
# so a single rule called alone (tests, tools) always sees the disk as it is.
_SESSION: dict | None = None


@contextlib.contextmanager
def session() -> Iterator[None]:
    """Share one tree walk and each file's text between every rule run inside the block.

    Safe because a check only reads: nothing inside the block changes the
    files it lists. Nested blocks reuse the outer one.
    """
    global _SESSION
    # An outer session already shares the walk; nesting must not reset it.
    if _SESSION is not None:
        yield
        return
    _SESSION = {"walk": {}, "text": {}}
    try:
        yield
    finally:
        _SESSION = None


def _skipped_dir(name: str) -> bool:
    """True for a folder that is build output, a dependency or tool state (never configuration)."""
    # "out-test", "out-ux" and the like are compiler output folders beside "out".
    return name in SKIP_DIRS or name.startswith(OUT_PREFIX)


def walk(root: Path, suffixes: frozenset[str] | None = None) -> Iterator[Path]:
    """Every readable file under *root*, sorted, skipping ``SKIP_DIRS`` and protected names.

    Sorted so findings come out in the same order on every machine. Symbolic
    links are not followed: a link could point outside the project, and the
    check is scoped to the project tree. Inside :func:`session` the tree is
    walked once and every later call filters that list.
    """
    # Outside a session: walk the disk directly, as before.
    if _SESSION is None:
        yield from _walk_disk(root, suffixes)
        return
    key = str(root)
    if key not in _SESSION["walk"]:
        _SESSION["walk"][key] = list(_walk_disk(root, None))
    for path in _SESSION["walk"][key]:
        # A suffix filter, when given, keeps the walk to the file kinds a rule reads.
        if suffixes is None or path.suffix.lower() in suffixes:
            yield path


def _walk_disk(root: Path, suffixes: frozenset[str] | None = None) -> Iterator[Path]:
    """The real walk behind :func:`walk`."""
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            # scandir reports each entry's kind with the listing. Fix: iterdir made the walk
            # ask the disk twice more per entry (is it a link, is it a folder).
            with os.scandir(current) as listing:
                children = sorted(listing, key=lambda e: e.name, reverse=True)
        except OSError:
            # An unreadable folder is skipped rather than failing the whole run;
            # the check reports what it can read.
            continue
        for entry in children:
            # Links are skipped entirely (see docstring).
            if _is_link(entry):
                continue
            if _is_folder(entry):
                if not _skipped_dir(entry.name):
                    stack.append(current / entry.name)
                continue
            if is_protected(entry.name):
                continue
            child = current / entry.name
            # A suffix filter, when given, keeps the walk to the file kinds a rule reads.
            if suffixes is not None and child.suffix.lower() not in suffixes:
                continue
            yield child


def _is_link(entry: os.DirEntry) -> bool:
    """True when *entry* is a link; an entry the disk refuses to describe is not one.

    Fix: Path.is_symlink (the walk before scandir) answered False on a disk
    error, but DirEntry.is_symlink may raise one, which ended the whole walk.
    """
    try:
        return entry.is_symlink()
    except OSError:
        return False


def _is_folder(entry: os.DirEntry) -> bool:
    """True when *entry* is a folder; an entry the disk refuses to describe is not one."""
    try:
        return entry.is_dir()
    except OSError:
        return False


def detected(root: Path) -> list[detect.Detected]:
    """The catalog sets under *root* (``detect.detect``), walked once per :func:`session`.

    Fix: detection walks the tree itself, and the settings check ran it again
    for each rule and note that needs the sets. Callers only read the result.
    """
    # Outside a session the disk is read as it is now.
    if _SESSION is None:
        return detect.detect(root)
    cache = _SESSION.setdefault("detected", {})
    key = str(root)
    if key not in cache:
        cache[key] = detect.detect(root)
    return cache[key]


def read_text(path: Path) -> str | None:
    """The text of *path*, or None when it is protected, too large or unreadable.

    Decoded as UTF-8 with replacement so a stray cp1252 byte in a Windows
    script does not hide the rest of the file from the rules; a leading BOM
    is dropped so line 1 matches like any other line.
    """
    # Inside a session each file is read once, however many rules read it. A kept text was
    # judged not protected when it was read, so that test is not repeated (a dozen name
    # patterns per call was a good part of a slow settings check).
    if _SESSION is not None:
        key = str(path)
        if key not in _SESSION["text"]:
            if is_protected(path.name):
                return None
            _SESSION["text"][key] = _read_disk(path)
        return _SESSION["text"][key]
    if is_protected(path.name):
        return None
    return _read_disk(path)


def _read_disk(path: Path) -> str | None:
    """The real read behind :func:`read_text`."""
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    return data.decode("utf-8", errors="replace").lstrip("﻿")


def lines(path: Path) -> list[str]:
    """Lines of *path* without line endings (CRLF and LF alike); empty when unreadable."""
    text = read_text(path)
    return [] if text is None else text.splitlines()


# Line prefixes that mark a whole-line comment in the scanned languages.
# Comment lines are skipped by code-pattern rules so a comment that explains
# why ``git add -A`` is avoided does not itself become a finding.
_COMMENT_PREFIXES = ("#", "//", "/*", "*", "--", "rem ", "REM ", "::", "'")


def is_comment(line: str) -> bool:
    """True when *line* is a whole-line comment in Python, TS/JS, Dart, PowerShell, shell or batch."""
    return line.lstrip().startswith(_COMMENT_PREFIXES)


# Comment and string syntax per file suffix, for the language-aware scan below.
# Fix for findings cited on prose: the old whole-line prefix test missed a
# trailing comment (`x()  # nested adds (git add -A)`), a Python docstring
# line (`ollama pull bge-m3` in a module docstring) and a block comment's
# middle lines, and it took a Python line starting with a quote for a VB
# comment. A per-language scan blanks comments and docstrings wherever they sit.
_FAMILY = {
    ".py": "py",
    ".ts": "c", ".js": "c", ".mjs": "c", ".cjs": "c", ".cs": "c", ".dart": "dart",
    ".sh": "sh", ".yaml": "yaml", ".yml": "yaml", ".ps1": "ps",
    ".bat": "bat", ".cmd": "bat", ".vb": "vb", ".json": "json",
}

# Characters kept when a span is blanked, so every line keeps its number
# under both str.split("\n") and str.splitlines().
_LINE_BREAKS = frozenset("\n\r\x0b\x0c\x1c\x1d\x1e\x85  ")

# Per family, the characters at which the scan has something to decide.
_SPECIAL = {
    "py": re.compile(r"""[\n#"'()\[\]{}]"""),
    "c": re.compile(r"""[\n/"'`]"""),
    "dart": re.compile(r"""[\n/"']"""),
    "sh": re.compile(r"""[\n#"']"""),
    "yaml": re.compile(r"""[\n#"']"""),
    "ps": re.compile(r"""[\n#"'<]"""),
    "vb": re.compile(r"""[\n'"rR]"""),
}

# Python string prefixes (r, b, f, u and their pairs) that may precede a quote.
_PY_PREFIX = frozenset("rRbBfFuU")


def _blank(out: list[str], start: int, end: int) -> None:
    """Replace ``out[start:end]`` with spaces, keeping line breaks."""
    for k in range(start, end):
        if out[k] not in _LINE_BREAKS:
            out[k] = " "


def _string_end(text: str, i: int, quote: str, multiline: bool, escape: str | None) -> int:
    """Index just past the string whose body starts at *i* and closes with *quote*.

    A single-line string that reaches a line end is closed there: an
    unterminated or misread quote (a JS regex literal, a Dart raw string)
    then costs one line instead of hiding the rest of the file.
    """
    n = len(text)
    while i < n:
        # The nearest closing quote, line end (single-line strings) and escape decide.
        close = text.find(quote, i)
        close = n if close == -1 else close
        newline = n
        if not multiline:
            newline = text.find("\n", i, close)
            newline = n if newline == -1 else newline
        escaped = n
        if escape is not None:
            escaped = text.find(escape, i, min(close, newline))
            escaped = n if escaped == -1 else escaped
        first = min(close, newline, escaped)
        # Nothing closes the string: it runs to the end of the text.
        if first >= n:
            return n
        # An escape hides the next character (an escaped quote does not close).
        if first == escaped:
            i = escaped + 2
            continue
        # A single-line string ends at the line end when no quote closes it first.
        if first == newline and newline < close:
            return newline
        return close + len(quote)
    return n


def _scan_bat(text: str, blank_strings: bool) -> str:
    """Batch files: ``rem`` and ``::`` lines are comments; strings are not tracked."""
    del blank_strings  # Batch quoting is not scanned; commands are judged as written.
    result = []
    for line in text.split("\n"):
        head = line.lstrip().lstrip("@").lower()
        # "rem" must be a whole word: "remove" is a command, not a comment.
        is_rem = head.startswith("rem") and (len(head) == 3 or head[3] in " \t\r")
        result.append(" " * len(line) if is_rem or head.startswith("::") else line)
    return "\n".join(result)


def strip_comments(text: str, suffix: str, blank_strings: bool = False) -> str:
    """*text* with comments (and Python docstrings) blanked; same length and line breaks.

    With *blank_strings* the inside of every string literal is blanked too,
    which leaves only bare code: a rule can then tell a command run as shell
    text (``ollama serve`` in a .ps1) from the same words in a message.
    Unknown suffixes fall back to the whole-line comment test.
    """
    family = _FAMILY.get(suffix.lower())
    # Files with no known syntax keep the old line-prefix behavior.
    if family is None:
        return "\n".join(" " * len(line) if is_comment(line) else line for line in text.split("\n"))
    # JSON has no comments; strings are its content and are left alone.
    if family == "json":
        return text
    if family == "bat":
        return _scan_bat(text, blank_strings)
    out = list(text)
    n = len(text)
    i = 0
    depth = 0  # Bracket depth (Python): a docstring is a string statement at depth 0.
    line_start = 0
    special = _SPECIAL[family]
    while i < n:
        # Jump to the next character that can open a comment or string (or
        # change the line or bracket depth); scanning every character in
        # Python made large trees slow.
        found = special.search(text, i)
        if found is None:
            break
        i = found.start()
        c = text[i]
        if c == "\n":
            line_start = i + 1
            i += 1
            continue
        # PowerShell block comment <# ... #>.
        if family == "ps" and text.startswith("<#", i):
            end = text.find("#>", i + 2)
            end = n if end == -1 else end + 2
            _blank(out, i, end)
            i = end
            continue
        # '#' comments: anywhere in Python; in shell, YAML and PowerShell only at
        # a word start, so "$#", "${#x}" and "a#b" stay code.
        if c == "#" and (family == "py" or (family in ("sh", "ps", "yaml")
                                            and (i == 0 or text[i - 1] in " \t\n\r;|&("))):
            end = text.find("\n", i)
            end = n if end == -1 else end
            _blank(out, i, end)
            i = end
            continue
        # C-family line and block comments (TS/JS, C#, Dart).
        if family in ("c", "dart") and text.startswith("//", i):
            end = text.find("\n", i)
            end = n if end == -1 else end
            _blank(out, i, end)
            i = end
            continue
        if family in ("c", "dart") and text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end == -1 else end + 2
            _blank(out, i, end)
            i = end
            continue
        # VB: an apostrophe outside a string, or REM as the first word, starts a comment.
        if family == "vb" and (c == "'" or (text[line_start:i].strip() == "" and text[i:i + 3].lower() == "rem"
                                            and (i + 3 >= n or text[i + 3] in " \t\r\n"))):
            end = text.find("\n", i)
            end = n if end == -1 else end
            _blank(out, i, end)
            i = end
            continue
        if c in "\"'`":
            i = _scan_string(text, out, i, family, depth, line_start, blank_strings)
            continue
        # Python bracket depth: a string at depth 0 that starts a line is a statement.
        if family == "py" and c in "([{":
            depth += 1
        elif family == "py" and c in ")]}":
            depth = max(0, depth - 1)
        i += 1
    return "".join(out)


def _scan_string(text: str, out: list[str], i: int, family: str, depth: int, line_start: int,
                 blank_strings: bool) -> int:
    """Skip the string literal opening at *i*; blank it when it is a docstring. Returns the index after it."""
    c = text[i]
    # Backticks are template literals in JS/TS only; elsewhere they are plain characters
    # (PowerShell's escape, Markdown in a shell string).
    if c == "`" and family != "c":
        return i + 1
    triple = text[i:i + 3] if text[i:i + 3] in ('"""', "'''") else None
    # Triple quotes exist in Python and Dart; in other languages "" is an empty string.
    if triple and family not in ("py", "dart"):
        triple = None
    # YAML plain scalars hold apostrophes ("don't"), so a quote there opens at
    # most a one-line string; scalars spanning lines use block styles instead.
    # A quote opens a string only where a value starts (after a space, a flow
    # bracket, a comma, a colon or a list dash).
    if family == "yaml" and i > 0 and text[i - 1] not in " \t\n[{,:-":
        return i + 1
    quote = triple or c
    multiline = bool(triple) or c == "`" or family in ("sh", "ps")
    # Escapes: backslash in most languages; none in VB, PowerShell single quotes and shell single quotes.
    escape: str | None = "\\"
    if family == "vb" or (family in ("sh", "ps") and c == "'"):
        escape = None
    elif family == "ps":
        escape = "`"
    body = i + len(quote)
    end = _string_end(text, body, quote, multiline, escape)
    if family == "py" and triple and depth == 0:
        # Prefix letters (r, b, f, u) directly before the quote belong to the literal.
        start = i
        while start > line_start and text[start - 1] in _PY_PREFIX:
            start -= 1
        before = text[line_start:start]
        line_end = text.find("\n", end)
        after = text[end:line_end if line_end != -1 else len(text)].strip()
        # A triple-quoted string alone on its statement is a docstring or a bare
        # string statement: prose, never executed, so it is blanked like a comment.
        if before.strip() == "" and (after == "" or after.startswith("#")):
            _blank(out, start, end)
            return end
    # Bare-code view: keep the quotes, blank what is inside them.
    if blank_strings:
        _blank(out, body, max(body, end - len(quote)))
    return end


def code_text(path: Path, blank_strings: bool = False) -> str:
    """Text of *path* with comments and docstrings blanked (see :func:`strip_comments`); "" when unreadable."""
    text = read_text(path)
    if text is None:
        return ""
    # Inside a session each file is scanned once per view.
    key = (str(path), blank_strings)
    if _SESSION is not None:
        cache = _SESSION.setdefault("code", {})
        if key not in cache:
            cache[key] = strip_comments(text, path.suffix, blank_strings)
        return cache[key]
    return strip_comments(text, path.suffix, blank_strings)


def code_lines(path: Path) -> Iterator[tuple[int, str]]:
    """(1-based line number, line) for each line of *path* that holds code once comments are blanked.

    The yielded line is the blanked one, so a trailing comment never matches.
    """
    for number, line in enumerate(code_text(path).splitlines(), start=1):
        # A line that was all comment or docstring is blank now and holds no code.
        if line.strip():
            yield number, line


# A call that runs a command given as text: Python subprocess and os.system,
# Node child_process, .NET Process.Start, PowerShell Start-Process and
# Invoke-Expression, and run*/exec* helpers. A command named in a message
# (print, log, an f-string hint) is not run, so it needs one of these on its line.
EXEC_CALL = re.compile(
    r"""\b(?:subprocess|Process)\.\w+\s*\(|"""
    r"""\b(?:Popen|check_output|check_call|system|popen|execSync|execFileSync|execFile|exec|spawnSync|spawn|"""
    r"""run\w*)\s*\(|shell\s*=\s*True|\bStart-Process\b|\bInvoke-Expression\b""")

# Languages whose bare code is a command line: there, shell text runs as written.
SHELL_SUFFIXES = frozenset({".sh", ".ps1", ".bat", ".cmd"})


def command_lines(path: Path) -> Iterator[tuple[int, str, str]]:
    """(line number, code line, bare line) for each code line of *path*.

    *bare line* has string contents blanked. A rule looking for a command run
    as shell text matches the bare line in a shell script, and the code line
    elsewhere only when :data:`EXEC_CALL` is on it too (see :func:`runs_text`).
    """
    code = code_text(path).splitlines()
    bare = code_text(path, blank_strings=True).splitlines()
    for index, line in enumerate(code):
        # Blank lines (all comment or docstring) hold no command.
        if line.strip():
            yield index + 1, line, bare[index] if index < len(bare) else line


def runs_text(path: Path, code_line: str, bare_line: str, pattern: re.Pattern[str]) -> re.Match[str] | None:
    """The match of *pattern* when this line runs it as a command, not when it only mentions it.

    Shell scripts run bare text; in other languages the text must be inside a
    call that runs a command. Fix for findings cited on printed hints such as
    ``print("Would run: git add -A")``.
    """
    match = pattern.search(bare_line)
    # Outside strings in a shell script: the words are the command itself.
    if match and path.suffix.lower() in SHELL_SUFFIXES:
        return match
    # Elsewhere the text runs only when a command-running call is on the same line.
    if EXEC_CALL.search(code_line):
        return pattern.search(code_line)
    return None


# Base-name endings of generated or minified files. They are written by a
# tool (a designer, a bundler, build_runner), so no rule's finding in them is
# something the project can fix by hand.
_GENERATED_NAME = re.compile(
    r"(?:\.designer\.(?:cs|vb)|\.g\.(?:cs|dart|ts)|\.freezed\.dart|\.gr\.dart|\.min\.(?:js|mjs|cjs)"
    r"|[.-]bundle\.js|\.pb\.dart)$", re.IGNORECASE)

# Header markers tools write into generated files (.NET, Dart, Go-style, protobuf).
_GENERATED_HEADER = re.compile(r"<auto-generated|GENERATED CODE - DO NOT MODIFY|@generated\b|DO NOT EDIT",
                               re.IGNORECASE)

# Minified code: a line this long is not hand-written. Fix for a minified
# jQuery under Website/Scripts reported as a locale gate.
_MINIFIED_LINE = 1500


def is_generated(name: str, text: str) -> bool:
    """True for a generated, designer or minified file (by name, header or line length)."""
    if _GENERATED_NAME.search(name):
        return True
    lines_of = text.splitlines()
    # Tools put their marker in the first lines; deeper mentions are prose.
    if _GENERATED_HEADER.search("\n".join(lines_of[:8])):
        return True
    # Any very long line marks minified or bundled output.
    return any(len(line) > _MINIFIED_LINE for line in lines_of)


def _generated_once(path: Path, text: str) -> bool:
    """:func:`is_generated` of one file, answered once per :func:`session`.

    Fix: each set of suffixes the rules ask for builds its own file list, and
    every list split every file into lines again for this test.
    """
    # Outside a session the text may differ between calls.
    if _SESSION is None:
        return is_generated(path.name, text)
    cache = _SESSION.setdefault("generated", {})
    key = str(path)
    if key not in cache:
        cache[key] = is_generated(path.name, text)
    return cache[key]


# Folder names that hold tests. Test code and its fixtures quote the very
# patterns the rules look for (a test of a git helper names "git add -A"),
# and they are not the project's configuration, so code rules skip them.
TEST_PARTS = frozenset({"test", "tests", "__tests__", "spec", "fixture", "fixtures", "testdata"})

# A file named as a fixture: ``avoid_hardcoded_locale_fixture.dart``, ``fixture_locales.py``,
# ``menu.fixture.ts``. Fix: lint packages keep fixtures outside test folders (saropa_lints
# ``example/lib/.../*_fixture.dart``), and a fixture's deliberately odd locale list was
# compared with the project's real lists.
_FIXTURE_NAME = re.compile(r"(?:^|[_.-])fixtures?(?:$|[_.-])", re.IGNORECASE)


def is_test_path(rel_path: str) -> bool:
    """True when *rel_path* is in a test folder or is a test or fixture file.

    Test files: ``test_*``, ``*_test``, ``*.test.*``, ``*.spec.*``. Fixture
    files: a name with a ``fixture`` part (_FIXTURE_NAME), wherever they sit.
    """
    parts = rel_path.split("/")
    name = parts[-1]
    stem = name.split(".", 1)[0]
    return (bool(TEST_PARTS & set(parts[:-1])) or name.startswith("test_") or stem.endswith("_test")
            or ".test." in name or ".spec." in name or bool(_FIXTURE_NAME.search(name.rsplit(".", 1)[0])))


def code_files(root: Path, suffixes: frozenset[str] = CODE_SUFFIXES) -> Iterator[tuple[str, Path, str]]:
    """(relative path, path, text) for each readable non-test, hand-written source file under *root*.

    Inside :func:`session` the list is built once per (root, suffixes) and
    replayed. Fix for a slow settings check: about twenty rules each called
    this over the same tree, so every file's test-path, generated-file and
    relative-path checks ran again per rule. They read only the path and the
    session's cached text, so the replayed list is exactly what a fresh walk
    would yield.
    """
    # Outside a session the disk is read as it is now, as before.
    if _SESSION is None:
        yield from _code_files_disk(root, suffixes)
        return
    cache = _SESSION.setdefault("code_files", {})
    key = (str(root), suffixes)
    # First call of this view in the session: build it fully so a rule that stops early cannot leave it short.
    if key not in cache:
        cache[key] = list(_code_files_disk(root, suffixes))
    yield from cache[key]


def _code_files_disk(root: Path, suffixes: frozenset[str]) -> Iterator[tuple[str, Path, str]]:
    """The uncached walk of :func:`code_files` (test, unreadable and generated files left out)."""
    for path in walk(root, suffixes):
        # Test code is not configuration (see TEST_PARTS).
        if is_test_path(rel(root, path)):
            continue
        text = read_text(path)
        # Unreadable, protected or oversized files are skipped (read_text);
        # generated and minified files are tool output, not the project's code.
        if text is not None and not _generated_once(path, text):
            yield rel(root, path), path, text


def read_git_config(root: Path) -> str | None:
    """Text of ``<root>/.git/config``, or None when ``.git`` is not a folder or has no config.

    Reads the file as text only and never calls git (ruling: no project tool
    runs). A worktree or submodule has a ``.git`` file pointing elsewhere;
    following it is left to the owner's real layouts (LOCAL-VERIFY), so this
    returns None for it and the hook rule does not guess.
    """
    git_dir = root / ".git"
    if not git_dir.is_dir():
        return None
    return read_text(git_dir / "config")


def git_config_value(text: str, section: str, key: str) -> str | None:
    """Last value of *key* in ``[section]`` of git config *text*, or None.

    Section and key names are case-insensitive in git; the last assignment
    wins, as in git. Subsections (``[remote "origin"]``) are not matched by
    a plain *section* name, which is what ``core.hooksPath`` needs.
    """
    current = None
    found = None
    for raw in text.splitlines():
        line = raw.strip()
        # Blank lines and comments carry no setting.
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("["):
            current = line.strip("[]").strip().lower()
            continue
        # Only lines in the requested section can hold the key.
        if current != section.lower() or "=" not in line:
            continue
        name, _, value = line.partition("=")
        if name.strip().lower() == key.lower():
            found = value.strip().strip('"')
    return found


def ignore_patterns(path: Path) -> list[str]:
    """Pattern lines of an ignore file (``.gitignore``, ``.vscodeignore``, ``.pubignore``).

    Comments and blank lines are dropped; trailing spaces are dropped because
    neither git nor vsce treats them as part of a pattern in practice.
    """
    result = []
    for line in lines(path):
        stripped = line.strip()
        # Blank lines and comments are not patterns.
        if stripped and not stripped.startswith("#"):
            result.append(stripped)
    return result


def _pattern_matches(pattern: str, path: str) -> bool:
    """True when one ignore *pattern* covers *path* (a file path relative to the ignore file).

    Approximates gitignore and vsce (minimatch) rules closely enough for the
    folders the packaging rules probe: a pattern without a slash matches any
    path component; a pattern with one is anchored; a folder pattern also
    covers everything under it. ``*`` in fnmatch crosses ``/``, which makes
    ``**`` behave as in both tools for these probes.
    """
    body = pattern.lstrip("/").rstrip("/")
    # "dir/**" and "dir/" both mean "everything under dir".
    body = body.removesuffix("/**")
    # A leading "**/" lets the rest match at any depth.
    any_depth = body.startswith("**/")
    if any_depth:
        body = body[3:]
    if not body:
        return False
    # A middle "**/" also matches zero folders ("l10n/**/*.tmp" covers
    # "l10n/a.tmp"), while fnmatch's "*/" needs one. Fix for a correct
    # "l10n/**/*.tmp" reported missing: each middle "**/" is tried both ways.
    if "/**/" in body:
        pieces = body.split("/**/")
        for choice in itertools.product(("/**/", "/"), repeat=len(pieces) - 1):
            variant = pieces[0] + "".join(sep + piece for sep, piece in zip(choice, pieces[1:]))
            if _pattern_matches_body(variant, path, any_depth, pattern.startswith("/")):
                return True
        return False
    return _pattern_matches_body(body, path, any_depth, pattern.startswith("/"))


def _pattern_matches_body(body: str, path: str, any_depth: bool, anchored_slash: bool) -> bool:
    """:func:`_pattern_matches` after the pattern's leading and trailing markers are removed."""
    parts = path.split("/")
    if not any_depth and (anchored_slash or "/" in body):
        # Anchored: the pattern names the path itself or one of its ancestors.
        candidates = ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]
    elif "/" in body:
        # Any depth with several components: any contiguous run of components.
        candidates = ["/".join(parts[i:j]) for i in range(len(parts)) for j in range(i + 1, len(parts) + 1)]
    else:
        # One component, unanchored: it matches any single path component.
        candidates = parts
    return any(fnmatch.fnmatchcase(candidate, body) for candidate in candidates)


def is_ignored(patterns: list[str], path: str) -> bool:
    """True when *patterns* (in file order) ignore *path*; a later ``!`` pattern re-includes it."""
    ignored = False
    for pattern in patterns:
        # Negation re-includes; the last matching pattern decides, as in git and vsce.
        if pattern.startswith("!"):
            if _pattern_matches(pattern[1:], path):
                ignored = False
        elif _pattern_matches(pattern, path):
            ignored = True
    return ignored


def git_ignored(root: Path, path: str) -> bool:
    """True when a ``.gitignore`` at *root* or in a folder above *path* ignores *path*.

    Text matching only (no ``git check-ignore`` call); global and
    ``.git/info/exclude`` rules are not read, so a folder ignored only there
    is reported as not ignored (LOCAL-VERIFY against real clones).
    """
    parts = path.split("/")
    for depth in range(len(parts)):
        folder = root.joinpath(*parts[:depth])
        ignore_file = folder / ".gitignore"
        # Each .gitignore applies to paths below its own folder.
        if ignore_file.is_file() and is_ignored(ignore_patterns(ignore_file), "/".join(parts[depth:])):
            return True
    return False


# A quoted string literal in any of the scanned languages (single or double
# quotes, no escapes across the quote): used to pull locale tags out of lists.
QUOTED = re.compile(r"""["']([^"'\n]{1,40})["']""")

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
import re
from collections.abc import Iterator
from pathlib import Path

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
    "vendor",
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
    """*path* relative to *root* with forward slashes, for evidence strings."""
    return path.relative_to(root).as_posix()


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
            children = sorted(current.iterdir(), key=lambda p: p.name, reverse=True)
        except OSError:
            # An unreadable folder is skipped rather than failing the whole run;
            # the check reports what it can read.
            continue
        for child in children:
            # Links are skipped entirely (see docstring).
            if child.is_symlink():
                continue
            if child.is_dir():
                if not _skipped_dir(child.name):
                    stack.append(child)
                continue
            if is_protected(child.name):
                continue
            # A suffix filter, when given, keeps the walk to the file kinds a rule reads.
            if suffixes is not None and child.suffix.lower() not in suffixes:
                continue
            yield child


def read_text(path: Path) -> str | None:
    """The text of *path*, or None when it is protected, too large or unreadable.

    Decoded as UTF-8 with replacement so a stray cp1252 byte in a Windows
    script does not hide the rest of the file from the rules; a leading BOM
    is dropped so line 1 matches like any other line.
    """
    if is_protected(path.name):
        return None
    # Inside a session each file is read once, however many rules read it.
    if _SESSION is not None:
        key = str(path)
        if key not in _SESSION["text"]:
            _SESSION["text"][key] = _read_disk(path)
        return _SESSION["text"][key]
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


def code_lines(path: Path) -> Iterator[tuple[int, str]]:
    """(1-based line number, line) for each non-comment line of *path*."""
    for number, line in enumerate(lines(path), start=1):
        if not is_comment(line):
            yield number, line


# Folder names that hold tests. Test code and its fixtures quote the very
# patterns the rules look for (a test of a git helper names "git add -A"),
# and they are not the project's configuration, so code rules skip them.
TEST_PARTS = frozenset({"test", "tests", "__tests__", "spec", "fixtures", "testdata"})


def is_test_path(rel_path: str) -> bool:
    """True when *rel_path* is in a test folder or is a ``test_*`` / ``*_test`` / ``*.test.*`` file."""
    parts = rel_path.split("/")
    name = parts[-1]
    stem = name.split(".", 1)[0]
    return (bool(TEST_PARTS & set(parts[:-1])) or name.startswith("test_") or stem.endswith("_test")
            or ".test." in name or ".spec." in name)


def code_files(root: Path, suffixes: frozenset[str] = CODE_SUFFIXES) -> Iterator[tuple[str, Path, str]]:
    """(relative path, path, text) for each readable non-test source file under *root*."""
    for path in walk(root, suffixes):
        # Test code is not configuration (see TEST_PARTS).
        if is_test_path(rel(root, path)):
            continue
        text = read_text(path)
        # Unreadable, protected or oversized files are skipped (read_text).
        if text is not None:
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
    parts = path.split("/")
    if not any_depth and (pattern.startswith("/") or "/" in body):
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

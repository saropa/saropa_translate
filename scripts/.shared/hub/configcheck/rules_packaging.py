"""Packaging rules: what a VSIX or a pub.dev package ships by mistake (WS06 task 3).

Source: saropa_lints #1 (VSIX ships ``out-test/`` and ``out-ux/``, two extra
copies of every catalog), saropa_workspace #2 and #3 (VSIX ships the
translation pipeline; its ``.cache/`` is neither git-ignored nor excluded,
the leak that blocked lints on Open VSX) and saropa_drift_advisor #22
(``.pubignore`` ships ``l10n/``).

Each rule probes an ignore file with a path that would exist after a build
or a pipeline run, so it finds the gap in a clean checkout where the
folder itself is absent (build output and caches are rarely tracked).
"""
from __future__ import annotations

import re
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.runner import ConfigFinding, Rule, finding

VSCODEIGNORE = ".vscodeignore"

# A TypeScript build output folder setting in a tsconfig file.
_OUT_DIR = re.compile(r'"outDir"\s*:\s*"([^"]+)"')

# Tool caches that appear next to Python code after a test or lint run.
_PY_CACHES = (".pytest_cache", "__pycache__")

# A literal ".cache" folder name in code: the pipeline writes its cache there.
_CACHE_LITERAL = re.compile(r"""["']\.cache["']""")

# Path components that mark translation pipeline code.
_PIPELINE_PARTS = frozenset({"i18n", "l10n"})

# File names that mark translation pipeline code outside such a folder.
_PIPELINE_NAME = re.compile(r"translat|locale", re.IGNORECASE)

# A Dart package that is never published ("publish_to: none").
_NOT_PUBLISHED = re.compile(r"""^publish_to:\s*["']?none["']?\s*$""", re.MULTILINE)


def _ignore_files(root: Path) -> list[Path]:
    """Every ``.vscodeignore`` under *root* (one per extension folder), outside test fixtures."""
    return [path for path in files.walk(root)
            if path.name == VSCODEIGNORE and not files.is_test_path(files.rel(root, path))]


def _has_vscodeignore(root: Path) -> bool:
    """The VSIX rules apply only to projects that package an extension."""
    return bool(_ignore_files(root))


def _probe(patterns: list[str], folder: str) -> bool:
    """True when a file inside *folder* (relative to the ignore file) would be excluded."""
    return files.is_ignored(patterns, f"{folder.strip('/')}/probe.txt")


def _python_files(base: Path) -> list[Path]:
    """Python files under *base*, by the shared walk (skips caches and dependencies)."""
    return list(files.walk(base, frozenset({".py"})))


def _check_test_output(root: Path) -> list[ConfigFinding]:
    """A secondary tsconfig output folder (``out-test``, ``out-ux``) the VSIX does not exclude."""
    out = []
    for ignore in _ignore_files(root):
        base = ignore.parent
        patterns = files.ignore_patterns(ignore)
        # The main tsconfig.json output is the shipped build; the others are tests and tools.
        for tsconfig in sorted(base.glob("tsconfig*.json")):
            if tsconfig.name == "tsconfig.json":
                continue
            match = _OUT_DIR.search(files.read_text(tsconfig) or "")
            if match is None:
                continue
            folder = match.group(1).removeprefix("./")
            if not _probe(patterns, folder):
                out.append(finding(TEST_OUTPUT, files.rel(root, ignore),
                                   f"{folder}/ (outDir of {tsconfig.name}) is not excluded, so the VSIX ships it"))
    return out


def _cache_folders(base: Path) -> list[str]:
    """Cache folders, relative to *base*, that a run of the Python code under *base* creates."""
    folders: list[str] = []
    python = _python_files(base)
    # Test and lint caches appear wherever Python code is tested.
    if python:
        folders.extend(_PY_CACHES)
    for path in python:
        # A module naming ".cache" writes that folder next to itself.
        if _CACHE_LITERAL.search(files.read_text(path) or ""):
            parent = path.parent.relative_to(base).as_posix()
            folder = ".cache" if parent == "." else f"{parent}/.cache"
            if folder not in folders:
                folders.append(folder)
    return folders


def _check_vsix_cache(root: Path) -> list[ConfigFinding]:
    """A cache folder under an extension that its ``.vscodeignore`` does not exclude."""
    out = []
    for ignore in _ignore_files(root):
        patterns = files.ignore_patterns(ignore)
        for folder in _cache_folders(ignore.parent):
            if not _probe(patterns, folder):
                out.append(finding(VSIX_CACHE, files.rel(root, ignore),
                                   f"{folder}/ is not excluded, so a local run's cache ships in the VSIX"))
    return out


def _check_vsix_pipeline(root: Path) -> list[ConfigFinding]:
    """Translation pipeline scripts under an extension that its ``.vscodeignore`` does not exclude."""
    out = []
    for ignore in _ignore_files(root):
        base = ignore.parent
        patterns = files.ignore_patterns(ignore)
        reported: set[str] = set()
        for path in _python_files(base):
            name = path.relative_to(base).as_posix()
            folder = path.parent.relative_to(base).as_posix()
            is_pipeline = bool(_PIPELINE_PARTS & set(name.split("/")[:-1])) or _PIPELINE_NAME.search(path.name)
            # One finding per folder; runtime Python (no l10n marker) is left alone.
            if not is_pipeline or folder in reported or files.is_ignored(patterns, name):
                continue
            reported.add(folder)
            out.append(finding(VSIX_PIPELINE, files.rel(root, ignore),
                               f"Translation pipeline code in {folder}/ is not excluded "
                               f"(first file: {path.name}), so the VSIX ships it"))
    return out


def _check_cache_not_ignored(root: Path) -> list[ConfigFinding]:
    """A pipeline cache folder that is neither git-ignored nor excluded from a package."""
    out = []
    ignores = {ignore.parent: files.ignore_patterns(ignore) for ignore in _ignore_files(root)}
    for path in _python_files(root):
        rel_path = files.rel(root, path)
        # Only translation pipeline caches are in scope (tool caches are covered
        # above), and test code is not the pipeline.
        if not _PIPELINE_PARTS & set(rel_path.split("/")[:-1]) or files.is_test_path(rel_path):
            continue
        if not _CACHE_LITERAL.search(files.read_text(path) or ""):
            continue
        parent = path.parent.relative_to(root).as_posix()
        folder = f"{parent}/.cache" if parent != "." else ".cache"
        if files.git_ignored(root, f"{folder}/probe.txt"):
            continue
        # Excluded by the package that contains it is the other accepted protection.
        excluded = any(_probe(patterns, (path.parent / ".cache").relative_to(base).as_posix())
                       for base, patterns in ignores.items() if base in path.parents)
        if not excluded:
            out.append(finding(CACHE_NOT_IGNORED, rel_path,
                               f"{folder}/ is written by this module but neither git-ignored nor "
                               "package-excluded: the first run makes the cache committable"))
    return out


def _is_published_dart(root: Path) -> bool:
    """A Dart package meant for pub.dev: ``pubspec.yaml`` without ``publish_to: none``."""
    pubspec = root / "pubspec.yaml"
    return pubspec.is_file() and not _NOT_PUBLISHED.search(files.read_text(pubspec) or "")


def _check_pubignore(root: Path) -> list[ConfigFinding]:
    """A root ``l10n/`` folder with files that the published package would include."""
    folder = root / "l10n"
    # Nothing to ship when there is no l10n folder or it is empty.
    if not folder.is_dir() or not any(folder.iterdir()):
        return []
    pubignore = root / ".pubignore"
    # pub uses .pubignore when present, otherwise .gitignore.
    source = pubignore if pubignore.is_file() else root / ".gitignore"
    patterns = files.ignore_patterns(source) if source.is_file() else []
    if _probe(patterns, "l10n"):
        return []
    return [finding(PUBIGNORE, source.name if source.is_file() else "pubspec.yaml",
                    f"l10n/ is not excluded by {source.name}, so its bundles and provenance ship to pub.dev")]


TEST_OUTPUT = Rule(
    rule_id="packaging.vscodeignore_test_output", severity="high",
    summary=".vscodeignore misses a test or tool build output folder (out-test/)",
    applies=_has_vscodeignore, check=_check_test_output,
    audit_refs={"saropa_lints": "saropa_lints #1"})

VSIX_CACHE = Rule(
    rule_id="packaging.vscodeignore_cache", severity="high",
    summary=".vscodeignore misses a cache folder",
    applies=_has_vscodeignore, check=_check_vsix_cache,
    audit_refs={"saropa_lints": "saropa_lints #1", "saropa_workspace": "saropa_workspace #3"})

VSIX_PIPELINE = Rule(
    rule_id="packaging.vscodeignore_pipeline", severity="high",
    summary=".vscodeignore misses the translation pipeline scripts",
    applies=_has_vscodeignore, check=_check_vsix_pipeline,
    audit_refs={"saropa_workspace": "saropa_workspace #2"})

CACHE_NOT_IGNORED = Rule(
    rule_id="packaging.cache_not_ignored", severity="high",
    summary="Pipeline cache folder neither git-ignored nor package-excluded",
    applies=lambda _root: True, check=_check_cache_not_ignored,
    audit_refs={"saropa_workspace": "saropa_workspace #3"})

PUBIGNORE = Rule(
    rule_id="packaging.pubignore_l10n", severity="low",
    summary="Published Dart package ships the l10n/ folder",
    applies=_is_published_dart, check=_check_pubignore,
    audit_refs={"saropa_drift_advisor": "saropa_drift_advisor #22"})

RULES = [TEST_OUTPUT, VSIX_CACHE, VSIX_PIPELINE, CACHE_NOT_IGNORED, PUBIGNORE]

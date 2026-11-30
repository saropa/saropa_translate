#!/usr/bin/env python3
"""Command ``package``: build the private VS Code install file (.vsix) from ``extension/``.

Run (from the repo root):
    py -3 scripts/build.py package

Steps: remove ``extension/out`` (no stale compiled file can ship), ``npm test``
(compile and unit tests), copy the root LICENSE next to the manifest and the
Python tool (git-tracked files of ``scripts/`` and ``dashboard/``, plus the
benchmark test set) into ``extension/tool`` for the duration of the packaging,
``vsce package``, then open the .vsix and refuse it when it holds a file outside
the allowlist, a local path or a secret.

A new tool file must be ``git add``-ed before it ships. The copy also gets a
marker file, so the bundled tool writes its data outside the extension folder
(``data_paths``).

Needs ``npm install`` in ``extension/`` once. Nothing is installed into VS
Code, published or uploaded; no model, translation or owner go-ahead is used.
The result is ``extension/saropa-translate-<version>.vsix`` (git-ignored).

Exit codes: 0 packaged and clean; 1 a step or the content check failed.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

# scripts/.shared/commands/cmd_package.py: the repo root is parents[3].
REPO = Path(__file__).resolve().parents[3]
# The marker's name has one source, data_paths, which reads it at run time.
if str(REPO / "scripts" / ".shared") not in sys.path:
    sys.path.append(str(REPO / "scripts" / ".shared"))

import data_paths  # noqa: E402 - needs the path entry above

EXTENSION = REPO / "extension"
# vsce's own entry script, run with node so no global install or npx lookup is involved.
VSCE = EXTENSION / "node_modules" / "@vscode" / "vsce" / "vsce"

# The bundled copy of the Python tool, made for packaging only. paths.ts repoRoot looks here first.
TOOL = EXTENSION / "tool"
# Repo folders copied into the bundle, and the one data file outside them that the
# engine trial and the benchmark read relative to the tool root.
TOOL_FOLDERS = ("scripts", "dashboard")
TOOL_DATA = ("bench/sets/round1.jsonl",)
# The test set records where each string came from as a full path on the machine that
# built it. The bundled copy keeps only the part below the source folder ("<project>/...").
# Its file hash therefore differs from the checkout's; the strings and checks do not.
SOURCE_ROOT = re.compile(rb"[A-Za-z]:(?:\\\\|/)src(?:\\\\|/)")
# Code and data only: notes (.md, .txt) and anything unknown stay out.
TOOL_SUFFIXES = (".py", ".json", ".js", ".css", ".html", ".svg")
# Folders that never ship, at any depth.
TOOL_EXCLUDED = frozenset({".cache", "research", "tests", "bugs", "reports", "__pycache__", "node_modules"})
# The one hidden folder that is part of the tool; every other dot folder or file is local state.
TOOL_HIDDEN = ".shared"
# Drive paths that are documentation examples or a fixed Windows location, accepted
# in bundled tool files only. Any other drive path still refuses the package.
# Written lowercase with forward slashes, the form the check compares in.
TOOL_PATH_EXAMPLES = (
    "c:/windows/system32",
    "d:/tmp",
    "d:/tools/python/",
    "d:/src/saropa_translate/scripts/",
    "d:/path/",
    "d:/data/",
    "d:/my run",
    "d:/x",
)

# Everything a .vsix may hold (names inside the zip). An allowlist, so a new
# private file is refused until someone adds it here on purpose.
ALLOWED = (
    r"extension\.vsixmanifest",
    r"\[Content_Types\]\.xml",
    r"extension/(package\.json|package\.nls\.json|readme\.md|changelog\.md|LICENSE\.txt)",
    r"extension/l10n/bundle\.l10n(\.[A-Za-z-]+)?\.json",
    r"extension/media/(error-bundle\.json|webviewTransport\.js)",
    # The extension icon and activity-bar glyph; the app SVG source stays out.
    r"extension/media/(icon\.png|saropa-translate-activitybar\.svg)",
    # The Get Started walkthrough pages, a translated copy (name.<tag>.md) included.
    r"extension/media/walkthrough/[a-z]+(\.[A-Za-z-]+)?\.md",
    # The top level and the screen rebuild's folders; without them every package was refused.
    r"extension/out/src/((screens|checks|services)/([A-Za-z0-9_]+/)*)?[A-Za-z0-9_]+\.js",
    # The one runtime dependency: the icon font the screens use, and its license.
    r"extension/node_modules/@vscode/codicons/(dist/codicon\.(css|ttf)|LICENSE)",
)
# Bundled tool files are not listed above: shippable() decides them, the same rule the copy uses.
TOOL_PREFIX = "extension/tool/"

# Text that must not be inside any packaged file: a drive path (a machine's
# layout), and the common secret shapes.
FORBIDDEN = {
    "drive path": re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:(\\{1,2}|/)(?!/)[A-Za-z0-9_.]"),
    "private key": re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"),
    "API key": re.compile(r"\b(sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|AIza[0-9A-Za-z_-]{30,})"),
}

# Removed from every child: packaging must never carry the owner's go-ahead.
DROPPED_ENV = ("SAROPA_TRANSLATE_OWNER_GO", "SAROPA_TRANSLATE_TARGET", "SAROPA_I18N_MACHINE_TRANSLATE")


def shippable(relative: str) -> bool:
    """True when a repo-relative path (forward slashes) belongs in the bundled tool."""
    if relative in TOOL_DATA:
        return True
    parts = relative.split("/")
    # Only files inside the two tool folders; ".." would escape them.
    if len(parts) < 2 or parts[0] not in TOOL_FOLDERS or ".." in parts:
        return False
    if any(part.lower() in TOOL_EXCLUDED for part in parts[:-1]):
        return False
    # Local state hides in dot names (.env, .cache, .saropa); ".shared" is the code itself.
    if any(part.startswith(".") and part != TOOL_HIDDEN for part in parts):
        return False
    return parts[-1].endswith(TOOL_SUFFIXES)


def tracked_files(repo: Path) -> list[str]:
    """Git-tracked files that may be copied, so an ignored or stray local file never ships."""
    # -z keeps names with spaces or non-ASCII characters unquoted.
    result = subprocess.run(["git", "-C", str(repo), "ls-files", "-z", "--", *TOOL_FOLDERS, *TOOL_DATA],
                            capture_output=True, check=True)
    return [name for name in result.stdout.decode("utf-8").split("\0") if name]


def copy_tool(repo: Path, dest: Path, names: list[str]) -> int:
    """Copy the shippable files among *names* from *repo* to *dest*; returns how many."""
    # A copy left by an interrupted run would keep files that have since been deleted.
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    # The folder ignores itself, so a leftover copy can never be committed. It is not
    # in .vscodeignore's list, so it does not ship.
    (dest / ".gitignore").write_text("*\n", encoding="utf-8")
    copied = 0
    for name in names:
        source = repo / name
        # A tracked file deleted in the working tree is still listed by git.
        if not shippable(name) or not source.is_file():
            continue
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        # Data files are rewritten to drop local paths; code is copied byte for byte.
        if name in TOOL_DATA:
            target.write_bytes(SOURCE_ROOT.sub(b"", source.read_bytes()))
        else:
            shutil.copyfile(source, target)
        copied += 1
    # Written, never tracked: a checkout must not have it, or it would move its own data.
    marker = dest / "scripts" / ".shared" / data_paths.BUNDLE_MARKER
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text('{"bundled": true}\n', encoding="utf-8")
    return copied


def _is_example_path(text: str) -> bool:
    """True when *text* (starting at a drive letter) is one of the accepted example paths."""
    # Source files write one or two backslashes; compare both as one forward slash.
    plain = re.sub(r"\\+", "/", text).lower()
    for example in TOOL_PATH_EXAMPLES:
        if not plain.startswith(example):
            continue
        # A one-letter example must not accept a longer name: it has to end where the example does.
        following = plain[len(example):len(example) + 1]
        if example.endswith("/") or not (following.isalnum() or following == "_"):
            return True
    return False


def check_vsix(path: Path, user: str) -> list[str]:
    """Problems with a built .vsix: unexpected files, and forbidden text inside any file.

    *user* is the account name of this machine; it must not appear either.
    """
    problems: list[str] = []
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            bundled = name.startswith(TOOL_PREFIX)
            # Tool files follow the copy rule; everything else follows the fixed allowlist.
            listed = shippable(name[len(TOOL_PREFIX):]) if bundled else any(
                re.fullmatch(pattern, name) for pattern in ALLOWED)
            if not listed:
                problems.append(f"{name}: not on the allowlist")
            text = archive.read(name).decode("utf-8", errors="replace")
            for label, pattern in FORBIDDEN.items():
                # Every match is looked at, so an accepted example cannot hide a later real path.
                found = next((m for m in pattern.finditer(text)
                              if not (bundled and label == "drive path"
                                      and _is_example_path(text[m.start():m.start() + 80]))), None)
                if found:
                    # The line number only: a secret must not be echoed to a log.
                    line = text.count("\n", 0, found.start()) + 1
                    problems.append(f"{name}:{line}: {label}")
            # A short or empty account name would match ordinary words.
            if len(user) >= 4 and re.search(rf"\b{re.escape(user)}\b", text, re.IGNORECASE):
                problems.append(f"{name}: this machine's user name")
    return problems


def _run(args: list[str], env: dict[str, str]) -> int:
    """Run one tool inside extension/ and return its exit code."""
    return subprocess.run(args, cwd=str(EXTENSION), env=env, check=False).returncode


def main() -> int:
    """Compile, test, package and check; exit 1 on the first failure."""
    node, npm = shutil.which("node"), shutil.which("npm")
    if not node or not npm:
        print("package: node and npm are required on PATH", file=sys.stderr)
        return 1
    if not VSCE.is_file():
        print(f"package: dev packages missing; run npm install in {EXTENSION}", file=sys.stderr)
        return 1
    env = {k: v for k, v in os.environ.items() if k not in DROPPED_ENV}
    version = json.loads((EXTENSION / "package.json").read_text(encoding="utf-8"))["version"]
    target = EXTENSION / f"saropa-translate-{version}.vsix"
    # A failed run must not leave an older file that looks like this run's result.
    target.unlink(missing_ok=True)
    # Compiled output of a deleted source file would otherwise be packaged.
    shutil.rmtree(EXTENSION / "out", ignore_errors=True)
    # A leftover tool copy would take over from the checkout while the unit tests run.
    shutil.rmtree(TOOL, ignore_errors=True)
    if _run([npm, "test"], env):
        print("package: compile or unit tests failed", file=sys.stderr)
        return 1
    # The list of tool files comes from git; without it nothing safe can be bundled.
    try:
        tool_names = tracked_files(REPO)
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"package: could not list the tool files with git: {error}", file=sys.stderr)
        return 1
    # The root LICENSE is the one copy in git; it sits beside the manifest only while packaging.
    license_copy = EXTENSION / "LICENSE"
    shutil.copyfile(REPO / "LICENSE", license_copy)
    try:
        print(f"package: bundling {copy_tool(REPO, TOOL, tool_names)} tool files", flush=True)
        # Dependencies are included so the icon font ships; .vscodeignore picks its three files.
        code = _run([node, str(VSCE), "package", "--out", target.name], env)
    finally:
        license_copy.unlink(missing_ok=True)
        # Under F5 a copy left in place would be used instead of the checkout's own scripts.
        shutil.rmtree(TOOL, ignore_errors=True)
    if code or not target.is_file():
        print("package: vsce failed", file=sys.stderr)
        return 1
    problems = check_vsix(target, Path.home().name)
    if problems:
        # A file with a leak is deleted so it cannot be installed or shared by mistake.
        target.unlink()
        print("package: refused:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
    # The tool files are counted, not listed: hundreds of lines would hide the rest.
    other = [name for name in names if not name.startswith(TOOL_PREFIX)]
    print(f"package: {len(names)} files, {len(names) - len(other)} of them under {TOOL_PREFIX}; the others:\n  "
          + "\n  ".join(other))
    print(f"package: {target} ({target.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

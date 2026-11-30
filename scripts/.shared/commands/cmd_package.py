#!/usr/bin/env python3
"""Command ``package``: build the private VS Code install file (.vsix) from ``extension/``.

Run (from the repo root):
    py -3 scripts/build.py package

Steps: remove ``extension/out`` (no stale compiled file can ship), ``npm test``
(compile and unit tests), copy the root LICENSE next to the manifest for the
duration of the packaging, ``vsce package``, then open the .vsix and refuse it
when it holds a file outside the allowlist, a local path or a secret.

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
EXTENSION = REPO / "extension"
# vsce's own entry script, run with node so no global install or npx lookup is involved.
VSCE = EXTENSION / "node_modules" / "@vscode" / "vsce" / "vsce"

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
    # The top level and the screen rebuild's folders; without them every package was refused.
    r"extension/out/src/((screens|checks|services)/([A-Za-z0-9_]+/)*)?[A-Za-z0-9_]+\.js",
    # The one runtime dependency: the icon font the screens use, and its license.
    r"extension/node_modules/@vscode/codicons/(dist/codicon\.(css|ttf)|LICENSE)",
)

# Text that must not be inside any packaged file: a drive path (a machine's
# layout), and the common secret shapes.
FORBIDDEN = {
    "drive path": re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:(\\{1,2}|/)(?!/)[A-Za-z0-9_.]"),
    "private key": re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"),
    "API key": re.compile(r"\b(sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|AIza[0-9A-Za-z_-]{30,})"),
}

# Removed from every child: packaging must never carry the owner's go-ahead.
DROPPED_ENV = ("SAROPA_TRANSLATE_OWNER_GO", "SAROPA_TRANSLATE_TARGET", "SAROPA_I18N_MACHINE_TRANSLATE")


def check_vsix(path: Path, user: str) -> list[str]:
    """Problems with a built .vsix: unexpected files, and forbidden text inside any file.

    *user* is the account name of this machine; it must not appear either.
    """
    problems: list[str] = []
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if not any(re.fullmatch(pattern, name) for pattern in ALLOWED):
                problems.append(f"{name}: not on the allowlist")
            text = archive.read(name).decode("utf-8", errors="replace")
            for label, pattern in FORBIDDEN.items():
                found = pattern.search(text)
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
    if _run([npm, "test"], env):
        print("package: compile or unit tests failed", file=sys.stderr)
        return 1
    # The root LICENSE is the one copy in git; it sits beside the manifest only while packaging.
    license_copy = EXTENSION / "LICENSE"
    shutil.copyfile(REPO / "LICENSE", license_copy)
    try:
        # Dependencies are included so the icon font ships; .vscodeignore picks its three files.
        code = _run([node, str(VSCE), "package", "--out", target.name], env)
    finally:
        license_copy.unlink(missing_ok=True)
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
    print(f"package: {len(names)} files:\n  " + "\n  ".join(names))
    print(f"package: {target} ({target.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Command ``package``: build the private VS Code install file (.vsix) from ``extension/``.

Run (from the repo root):
    py -3 scripts/build.py package

Steps: remove ``extension/out`` (no stale compiled file can ship), regenerate
``extension/l10n/bundle.l10n.json`` (``l10n_bundle``), ``npm test`` (compile and unit tests), ``npm run bundle`` (esbuild writes the one shipped file,
``out/extension.js``, that package.json ``main`` names), copy the root LICENSE next to the manifest and the
Python tool (git-tracked files of ``scripts/`` and ``dashboard/``, plus the
benchmark test set) into ``extension/tool`` for the duration of the packaging,
builds the translation memory service into that copy (``build_service``: ``dart build cli``
in ``tm/`` when the Dart SDK is on PATH; without it the package is made without the service, with a warning), ``vsce package`` (whose ``vscode:prepublish`` writes ``extension/CHANGELOG.md`` from the
root CHANGELOG.md), then open the .vsix and refuse it when it lacks the manifest, README
or changelog, when that changelog differs from the root CHANGELOG.md, holds a file outside
the allowlist, a local path or a secret, when a relative ``require`` in its
bundle names a file outside it, when ``main`` is not the bundle, when other extension code ships, or when it does not activate in a
throwaway VS Code (temp ``--user-data-dir`` and ``--extensions-dir``; needs
VS Code's ``code`` command on PATH). A refused .vsix is deleted.

A new tool file must be ``git add``-ed before it ships. The copy also gets a
marker file, so the bundled tool writes its data outside the extension folder
(``data_paths``).

Needs ``npm install`` in ``extension/`` once. Nothing is installed into the
owner's VS Code (only into the throwaway profile, deleted afterwards), published
or uploaded; no model, translation or owner go-ahead is used.
The result is ``saropa-translate-<version>.vsix`` in the repo root (git-ignored). It is
built inside ``extension/`` and moved to the root only after every check has passed, so a
refused package never reaches the root; a same-name file there is removed before building.

Exit codes: 0 packaged and clean; 1 a step or the content check failed.
"""
from __future__ import annotations

import json
import os
import posixpath  # zip names are always forward slashes
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path

# scripts/.shared/commands/cmd_package.py: the repo root is parents[3].
REPO = Path(__file__).resolve().parents[3]
# The marker's name has one source, data_paths, which reads it at run time.
if str(REPO / "scripts" / ".shared") not in sys.path:
    sys.path.append(str(REPO / "scripts" / ".shared"))

import data_paths  # noqa: E402 - needs the path entry above
import l10n_bundle  # noqa: E402 - refreshes the generated string bundle
import publish_log  # noqa: E402 - the publish's quiet test mode
import test_parallel  # noqa: E402 - find_dart, the canonical SDK path
import test_select  # noqa: E402 - which test files cover what changed

EXTENSION = REPO / "extension"
# vsce's own entry script, run with node so no global install or npx lookup is involved.
VSCE = EXTENSION / "node_modules" / "@vscode" / "vsce" / "vsce"

# The bundled copy of the Python tool, made for packaging only. paths.ts repoRoot looks here first.
TOOL = EXTENSION / "tool"
# Repo folders copied into the bundle, and the one data file outside them that the
# engine trial and the benchmark read relative to the tool root.
TOOL_FOLDERS = ("scripts", "dashboard")
TOOL_DATA = ("bench/sets/round1.jsonl",)
# License notices of third-party files inside the tool folders. Their names have no shipped
# suffix, so the suffix rule alone left them out; the flag pictures' MIT license asks that its
# notice go with every copy of them.
TOOL_NOTICES = ("dashboard/flags/LICENSE",)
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
    # Fix: the fallback when SystemRoot is unset (after_run/runner.py) is the bare Windows
    # folder, which "c:/windows/system32" did not cover; the one entry covers both.
    "c:/windows",
    # WS19 task 3: the development PC's own folders (scratch folder, Python tools folder, checkout)
    # are no longer accepted here; they live only in TOOL_PATH_DEFAULTS_FILE, as setting defaults.
    "d:/path/",
    "d:/data/",
    "d:/my run",
    "d:/x",
    # A comment's example of a drive-relative join (write/backup.py), like "d:/x" above.
    "c:/x",
)

# The translation memory service (WS12), compiled by ``dart build cli`` into the tool copy where
# hub.memory.tm_process looks for it: tm/build/bundle/bin/saropa_tm(.exe), with the libraries it
# loads (its own AOT code and SQLite) in tm/build/bundle/lib. Names relative to the tool folder.
SERVICE_BUILD = "tm/build"
SERVICE_FILE = re.compile(r"tm/build/bundle/(bin/saropa_tm(\.exe)?|lib/[A-Za-z0-9_.-]+\.(dll|so|dylib))")
# The service's entry script, relative to the repo; its file URI on the building PC is compiled into the
# binary (Dart keeps it for stack traces), so the scan removes that one URI before looking for this PC's names.
SERVICE_ENTRY = ("tm", "bin", "saropa_tm.dart")


def service_file(relative: str) -> bool:
    """True when a tool-relative path (forward slashes) is a file of the compiled memory service."""
    return SERVICE_FILE.fullmatch(relative) is not None


# The one tool file whose drive paths are machine setting defaults, not examples (WS19 task 3):
# each is used only when its folder exists, and an environment variable overrides it. Every
# other drive path in shipped code still refuses the package.
TOOL_PATH_DEFAULTS_FILE = "scripts/.shared/machine_defaults.py"

# Everything a .vsix may hold (names inside the zip). An allowlist, so a new
# private file is refused until someone adds it here on purpose.
ALLOWED = (
    r"extension\.vsixmanifest",
    r"\[Content_Types\]\.xml",
    # Fix: package.nls.<language>.json (the translated manifest text) was not allowed, so a
    # package holding package.nls.fr.json would have been refused.
    r"extension/(package\.json|package\.nls(\.[A-Za-z-]+)?\.json|readme\.md|changelog\.md|LICENSE\.txt)",
    r"extension/l10n/bundle\.l10n(\.[A-Za-z-]+)?\.json",
    # The extension icon and activity-bar glyph; the app SVG source stays out.
    r"extension/media/(icon\.png|saropa-translate-activitybar\.svg)",
    # The Get Started walkthrough pages, a translated copy (name.<tag>.md) included.
    r"extension/media/walkthrough/[a-z]+(\.[A-Za-z-]+)?\.md",
    # The extension's code ships as ONE esbuild bundle (npm run bundle). Fix: the 147 separate compiled
    # files under out/src made vsce warn "bundle your extension"; only the bundle is allowed now, so a
    # stray out/src file, source map or out/test file is refused instead of shipped.
    r"extension/out/extension\.js",
    # The one runtime dependency: the icon font the screens use, and its license.
    r"extension/node_modules/@vscode/codicons/(dist/codicon\.(css|ttf)|LICENSE)",
)
# Bundled tool files are not listed above: shippable() decides them, the same rule the copy uses.
TOOL_PREFIX = "extension/tool/"
# Files a .vsix must hold (names inside the zip; vsce lowercases readme and changelog). The
# changelog is a generated copy of the root CHANGELOG.md made by vscode:prepublish
# (extension/tools/changelog.js); a package run where that step did not run would otherwise
# ship with no Changelog tab on the Marketplace.
PACKAGED_CHANGELOG = "extension/changelog.md"
REQUIRED = ("extension/package.json", "extension/readme.md", PACKAGED_CHANGELOG)

# Text that must not be inside any packaged file: a drive path (a machine's
# layout), and the common secret shapes.
FORBIDDEN = {
    "drive path": re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:(\\{1,2}|/)(?!/)[A-Za-z0-9_.]"),
    "private key": re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"),
    "API key": re.compile(r"\b(sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|AIza[0-9A-Za-z_-]{30,})"),
}

# Account names that are also ordinary words in code and release notes. A whole-word search for
# one refused every package and failed ``build.py check`` on such a machine, and the bare word
# identifies nobody; for these only a home-folder path (USER_HOME) counts. Any other account
# name is still refused wherever it appears as a word.
GENERIC_USERS = frozenset({
    "admin", "administrator", "build", "builder", "code", "default", "developer", "docker", "guest",
    "home", "local", "model", "owner", "project", "public", "root", "runner", "server", "system",
    "test", "tester", "ubuntu", "user", "users", "vagrant", "work",
})
# What comes before a name that is a home folder: /home/x, /Users/x, \Users\x (one or more
# backslashes, as source files write them) and ~x.
USER_HOME = r"(?:(?<![A-Za-z0-9_])(?:home|users|documents and settings)(?:\\+|/+)|~)"

# Removed from every child: packaging must never carry the owner's go-ahead.
DROPPED_ENV = ("SAROPA_TRANSLATE_OWNER_GO", "SAROPA_TRANSLATE_TARGET", "SAROPA_I18N_MACHINE_TRANSLATE")


def shippable(relative: str) -> bool:
    """True when a repo-relative path (forward slashes) belongs in the bundled tool."""
    # Named files outside the suffix rule: the benchmark set and third-party notices.
    if relative in TOOL_DATA or relative in TOOL_NOTICES:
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


def missing_required(path: Path, changelog: Path = REPO / "CHANGELOG.md") -> list[str]:
    """Problems for each REQUIRED file a .vsix lacks, and for a changelog that is not *changelog*.

    Kept apart from check_vsix, which only judges the files that are there.
    """
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        problems = [f"{name}: missing from the package" for name in REQUIRED if name not in names]
        # Fix: presence alone let a stale copy ship (a prepublish step that did not run
        # leaves an earlier copy in extension/), so the bytes must be the root file's.
        if PACKAGED_CHANGELOG in names and archive.read(PACKAGED_CHANGELOG) != changelog.read_bytes():
            problems.append(f"{PACKAGED_CHANGELOG}: differs from the root CHANGELOG.md")
    return problems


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


def examples_allowed(name: str, bundled: bool) -> bool:
    """True when a packaged file may hold the documented example paths: a tool file or compiled extension code."""
    return bundled or name.startswith(COMPILED_PREFIX)


def text_problems(name: str, text: str, user: str, bundled: bool = False, built_from: str | None = None) -> list[str]:
    """Forbidden text in one file's content, each reported as ``name:line: kind``.

    The one scan for packaged files and, in ``build.py check``, for the root
    CHANGELOG.md before a release edits any file. *bundled* marks a tool file;
    there and in compiled extension code the documented example paths are accepted. *user* is refused as a word,
    or only as a home-folder path when it is one of GENERIC_USERS. *built_from*
    marks a compiled memory service file: that file URI (the entry script on the
    building PC) is removed first, and drive paths, which a third-party library's
    build leaves in its binary, are not looked for; secrets and *user* still are.
    """
    problems: list[str] = []
    service = bundled and built_from is not None
    # Fix: compiled extension code keeps its doc comments, so the paths.ts example "C:\\x\\run-1"
    # refused every package while tests/test_no_drive_paths.py passed it. Code files (tool files and
    # compiled extension code) accept the documented examples; the readme and changelog do not.
    examples = examples_allowed(name, bundled)
    # Only the one known URI is removed, so any other path or name in the binary is still found.
    if service:
        text = re.sub(re.escape(built_from), "", text, flags=re.IGNORECASE)
    for label, pattern in FORBIDDEN.items():
        # Every match is looked at, so an accepted example cannot hide a later real path.
        # The defaults file is exempt from the drive-path rule only, never from the secret rules.
        if bundled and label == "drive path" and name.endswith(TOOL_PATH_DEFAULTS_FILE):
            continue
        # A compiled service file is exempt from the drive-path rule for the same reason as above.
        if service and label == "drive path":
            continue
        found = next((m for m in pattern.finditer(text)
                      if not (examples and label == "drive path"
                              and _is_example_path(text[m.start():m.start() + 80]))), None)
        if found:
            # The line number only: a secret must not be echoed to a log.
            line = text.count("\n", 0, found.start()) + 1
            problems.append(f"{name}:{line}: {label}")
    # A short or empty account name would match ordinary words.
    if len(user) >= 4:
        # A generic name such as "build" is prose almost anywhere; it names this machine only in a path.
        before = USER_HOME if user.lower() in GENERIC_USERS else r"\b"
        if re.search(rf"{before}{re.escape(user)}\b", text, re.IGNORECASE):
            problems.append(f"{name}: this machine's user name")
    return problems


def check_vsix(path: Path, user: str, repo: Path | None = None) -> list[str]:
    """Problems with a built .vsix: unexpected files, and forbidden text inside any file.

    *user* is the account name of this machine; it must not appear either. *repo*
    is the checkout the memory service was built in (REPO by default).
    """
    problems: list[str] = []
    entry_uri = Path(repo or REPO, *SERVICE_ENTRY).as_uri()
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            bundled = name.startswith(TOOL_PREFIX)
            relative = name[len(TOOL_PREFIX):]
            service = bundled and service_file(relative)
            # Tool files follow the copy rule or are the compiled service; everything else follows the allowlist.
            listed = (shippable(relative) or service) if bundled else any(
                re.fullmatch(pattern, name) for pattern in ALLOWED)
            if not listed:
                problems.append(f"{name}: not on the allowlist")
            text = archive.read(name).decode("utf-8", errors="replace")
            problems += text_problems(name, text, user, bundled, entry_uri if service else None)
    return problems


# ---- guards that the packaged extension can start ----------------------------------
# Fix: 0.2.1 passed the content check above but did not activate, because a compiled
# folder (out/src/siblings) was left out of the .vsix. The extension is now one bundle, so the
# guards below look at the built file the way VS Code will: main must be that bundle, nothing
# else of the extension's JavaScript may ship, and no relative require may point outside it.

# require("./x") and require('../y') as a bundler leaves them when it kept a module external by
# mistake; a non-relative name is a Node built-in or "vscode", which the .vsix does not carry.
REQUIRE = re.compile(r"""\brequire\(\s*(["'])(\.{1,2}/[^"']+)\1\s*\)""")
# What Node tries for a relative require without an extension, in its order.
REQUIRE_SUFFIXES = ("", ".js", ".json", "/index.js")
# The compiled code inside the .vsix; the tool's dashboard scripts run in a webview, not Node.
COMPILED_PREFIX = "extension/out/"
# The one file of the extension's own code: package.json main must name it (same file the
# "bundle" script in extension/package.json writes, and .vscodeignore lists).
BUNDLE = "extension/out/extension.js"
# The bundler step, run through the package.json script so the esbuild flags live in one place.
BUNDLE_SCRIPT = "bundle"

# Seconds. Installing unpacks thousands of tool files; the first start of a fresh profile is slow.
INSTALL_LIMIT = 300
ACTIVATION_LIMIT = 240
CLOSE_LIMIT = 30

# The extension-host side of the activation check, written into the throwaway folder at run time
# (it is part of this check, never of the extension). It activates the installed extension,
# compares its registered commands with the ones package.json contributes, opens every screen
# tab, writes one JSON answer and returns, which closes the window.
ACTIVATION_DRIVER = r"""
"use strict";
const fs = require("fs");
const vscode = require("vscode");

exports.run = async function run() {
  const out = process.env.SAROPA_VSIX_RESULT;
  const id = process.env.SAROPA_VSIX_ID;
  const tabs = (process.env.SAROPA_VSIX_TABS || "").split(",").filter(Boolean);
  const answer = { found: false, active: false, error: null, version: null, missingCommands: [], tabs: {} };
  try {
    const ext = vscode.extensions.getExtension(id);
    answer.found = !!ext;
    if (ext) {
      answer.version = ext.packageJSON.version;
      try {
        await ext.activate();
      } catch (err) {
        // The failure 0.2.1 had ("Cannot find module ...") arrives here.
        answer.error = String((err && err.stack) || err);
      }
      answer.active = ext.isActive;
      if (answer.active) {
        // A command the manifest lists but activation never registered fails when clicked.
        const registered = new Set(await vscode.commands.getCommands(true));
        const listed = ((ext.packageJSON.contributes || {}).commands || []).map((c) => c.command);
        answer.missingCommands = listed.filter((c) => !registered.has(c));
        for (const tab of tabs) {
          try {
            await vscode.commands.executeCommand("saropaTranslate.openScreen", tab);
            answer.tabs[tab] = "ok";
          } catch (err) {
            answer.tabs[tab] = String((err && err.message) || err);
          }
        }
      }
    }
  } catch (err) {
    answer.error = answer.error || String((err && err.stack) || err);
  }
  // Written through a rename so the Python side never reads half a file.
  fs.writeFileSync(out + ".tmp", JSON.stringify(answer));
  fs.renameSync(out + ".tmp", out);
};
"""
# The development extension VS Code needs beside --extensionTestsPath; it does nothing itself.
DRIVER_MANIFEST = {"name": "saropa-vsix-activation-check", "publisher": "local", "version": "0.0.1",
                   "engines": {"vscode": "^1.101.0"}, "main": "./noop.js"}
# An extension-host log line that says this extension failed while starting; {id} is filled
# with the escaped extension id before it is compiled.
# Only the activation line: other error lines naming the extension (a check that failed in the
# empty throwaway folder) are the screens' business, not a reason to refuse the package.
ACTIVATION_FAILED = r"Activating extension .?{id}.? failed"


def unresolved_requires(path: Path) -> list[str]:
    """Bundle problems in a .vsix: main is not the bundle, stray extension code, an escaping require.

    Fix: the old check followed every relative require between the 147 compiled files; in a
    bundle none remain, so it would pass with nothing to verify. The failure it guarded against
    (a module left out of the package, 0.2.1) is now: the bundle missing, main pointing elsewhere,
    out/src files shipping beside it, or the bundler leaving a relative require external.
    """
    problems: list[str] = []
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        manifest = json.loads(archive.read("extension/package.json").decode("utf-8")) \
            if "extension/package.json" in names else {}
        main = manifest.get("main")
        # No main is a theme-only extension; this one always has it, so its absence is reported too.
        if not main or not _resolves("extension", main, names):
            problems.append(f"extension/package.json: main {main!r} is not in the package")
        elif posixpath.normpath(posixpath.join("extension", main)) != BUNDLE:
            # main resolving to some other file would activate unbundled code (or a stale file).
            problems.append(f"extension/package.json: main {main!r} is not the bundle ./out/extension.js")
        if BUNDLE not in names:
            problems.append(f"{BUNDLE}: the bundle is missing from the package")
        # Extension JavaScript outside the bundle: the out/src tree, or any other loose .js. The tool
        # payload and the icon font package are not the extension's own code.
        for name in sorted(names):
            if name.startswith("extension/") and name.endswith(".js") and name != BUNDLE \
                    and not name.startswith(TOOL_PREFIX) and not name.startswith("extension/node_modules/"):
                problems.append(f"{name}: extension code outside the bundle")
        if BUNDLE in names:
            text = archive.read(BUNDLE).decode("utf-8", errors="replace")
            for match in REQUIRE.finditer(text):
                # The bundle is the only extension file, so a relative require resolves to a file
                # only when that file is in the package; one that does not escapes it.
                if not _resolves("extension/out", match.group(2), names):
                    line = text.count("\n", 0, match.start()) + 1
                    problems.append(f"{BUNDLE}:{line}: require({match.group(2)!r}) escapes the package")
    return problems


def _resolves(folder: str, spec: str, names: set[str]) -> bool:
    """True when the require *spec* written in *folder* names a file in *names* (zip paths)."""
    target = posixpath.normpath(posixpath.join(folder, spec))
    # A require that climbs out of the extension folder can never be inside the package.
    if not target.startswith("extension/"):
        return False
    return any(target + suffix in names for suffix in REQUIRE_SUFFIXES)


def _code_command() -> str | None:
    """VS Code's command-line launcher, or None when it is not on PATH."""
    # code.cmd on Windows, code elsewhere; the .cmd is named first so a stray "code" script loses.
    return shutil.which("code.cmd") or shutil.which("code")


def activation_problems(path: Path, code_cmd: str | None = None) -> list[str]:
    """Install *path* into a throwaway VS Code profile, start it once and report what failed.

    The profile (``--user-data-dir``) and extensions folder (``--extensions-dir``) are new temp
    folders, so the owner's VS Code, its settings and its extensions are never touched; the
    tool's data and cache folders are temp folders too. Nothing is downloaded: the .vsix has no
    extension dependencies, and the profile turns updates and telemetry off.
    """
    # Imported here: the helpers are shared with build.py screens, which owns them.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import cmd_screens as screens  # noqa: PLC0415

    code_cmd = code_cmd or _code_command()
    if not code_cmd:
        return ["VS Code's 'code' command is not on PATH, so the packaged extension could not be started"]
    with zipfile.ZipFile(path) as archive:
        manifest = json.loads(archive.read("extension/package.json").decode("utf-8"))
    ext_id = f"{manifest['publisher']}.{manifest['name']}"
    tabs = screens.tab_ids(screens.PROTOCOL.read_text(encoding="utf-8"))
    work = Path(tempfile.mkdtemp(prefix="saropa-vsix-"))
    try:
        return _activate(screens, code_cmd, path, ext_id, tabs, work)
    finally:
        screens.remove_work(work)


def _activate(screens, code_cmd: str, vsix: Path, ext_id: str, tabs: list[str], work: Path) -> list[str]:
    """The steps of activation_problems inside its throwaway folder *work*."""
    marker = f"SaropaVsixCheck-{uuid.uuid4().hex}"
    user_data, extensions, project, driver = work / "user-data", work / "extensions", work / "project", work / "driver"
    for folder in (user_data / "User", extensions, project, driver):
        folder.mkdir(parents=True, exist_ok=True)
    (user_data / "User" / "settings.json").write_text(
        json.dumps(screens.user_settings(marker, screens.THEMES["dark"], False)), encoding="utf-8")
    (driver / "package.json").write_text(json.dumps(DRIVER_MANIFEST), encoding="utf-8")
    (driver / "noop.js").write_text("exports.activate = function () {};\n", encoding="utf-8")
    (driver / "run.js").write_text(ACTIVATION_DRIVER, encoding="utf-8")
    # A throwaway project the screens can open, so no real project is read.
    (project / "README.md").write_text("Throwaway folder of the package activation check.\n", encoding="utf-8")
    result = work / "result.json"
    env = screens.clean_env(dict(os.environ))
    # Fixture mode would freeze the screens; this check wants the real start-up.
    env.pop("SAROPA_SCREEN_FIXTURE", None)
    env.update({"SAROPA_VSIX_RESULT": str(result), "SAROPA_VSIX_ID": ext_id, "SAROPA_VSIX_TABS": ",".join(tabs),
                "SAROPA_TRANSLATE_SETTINGS_DIR": str(work / "data"), "SAROPA_TRANSLATE_CACHE_DIR": str(work / "cache")})
    profile = [f"--user-data-dir={user_data}", f"--extensions-dir={extensions}"]
    # The shared once-a-second timer; loaded here so importing this module (cmd_check and
    # publish_flow read its scans) does not pull in the console helpers.
    from publish_console import Ticker  # noqa: PLC0415
    print(f"package: installing {vsix.name} into a throwaway VS Code profile", flush=True)
    try:
        # Fix: the install is captured and can take minutes, so it printed nothing and looked
        # like a hang; the ticker shows the running time on a terminal (nothing in a log).
        with Ticker("installing the .vsix"):
            installed = subprocess.run([code_cmd, *profile, "--install-extension", str(vsix), "--force"],
                                       env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                       errors="replace", timeout=INSTALL_LIMIT, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return [f"installing the .vsix into a throwaway profile failed: {error}"]
    # The install command exits 0 on success; anything else is the reason, in its own words.
    if installed.returncode:
        last = (installed.stderr or installed.stdout).strip().splitlines()[-1:] or ["no output"]
        return [f"installing the .vsix into a throwaway profile failed (exit {installed.returncode}): {last[0]}"]
    print("package: starting it once in a throwaway VS Code window", flush=True)
    args = [code_cmd, str(project), "--new-window", f"--extensionDevelopmentPath={driver}",
            f"--extensionTestsPath={driver / 'run.js'}", *profile, "--disable-workspace-trust", "--skip-welcome",
            "--skip-release-notes", "--disable-telemetry", "--disable-updates"]
    # Output goes to a file: a pipe nobody reads would stall VS Code.
    with (work / "code.log").open("wb") as log:
        subprocess.Popen(args, env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    try:
        # Same silent wait (up to ACTIVATION_LIMIT seconds) while VS Code starts; the ticker shows it is alive.
        with Ticker("waiting for the packaged extension to start"):
            answer = screens.wait_for(lambda: screens.read_json(result), ACTIVATION_LIMIT, "the extension to start")
    except screens.ScreensError as error:
        answer = None
        problems = [f"the packaged extension gave no answer: {error}"]
    else:
        problems = activation_report(answer, ext_id, tabs)
    _close_window(screens, marker)
    problems += host_log_problems(user_data, ext_id)
    return problems


def activation_report(answer: dict, ext_id: str, tabs: list[str]) -> list[str]:
    """Problems in the driver's answer: not installed, not active, a command or tab that failed."""
    if not answer.get("found"):
        return [f"{ext_id} was not installed in the throwaway profile"]
    problems = []
    # The error text is the extension host's own: it names the module or line that failed.
    if answer.get("error"):
        problems.append(f"{ext_id} failed to activate: {str(answer['error']).splitlines()[0]}")
    elif not answer.get("active"):
        problems.append(f"{ext_id} did not activate")
    for command in answer.get("missingCommands") or []:
        problems.append(f"command {command} is listed in package.json but was not registered")
    # Tabs are only opened once the extension is active; an inactive one already failed above.
    if answer.get("active"):
        opened = answer.get("tabs") or {}
        for tab in tabs:
            if opened.get(tab) != "ok":
                problems.append(f"screen tab {tab} did not open: {opened.get(tab, 'not tried')}")
    return problems


def host_log_problems(user_data: Path, ext_id: str) -> list[str]:
    """Extension-host log lines of the throwaway profile that say this extension failed to start."""
    pattern = re.compile(ACTIVATION_FAILED.format(id=re.escape(ext_id)), re.IGNORECASE)
    found = []
    for log in sorted((user_data / "logs").rglob("exthost*.log")):
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            if pattern.search(line):
                found.append(f"extension host log: {line.strip()[:300]}")
    return found


def _close_window(screens, marker: str) -> None:
    """Make sure the check's own window is gone: the driver closes it; WM_CLOSE is the fallback."""
    # Only Windows can find a window by its title here; elsewhere the driver's return closes it.
    if os.name != "nt":
        return
    win = screens.Win32()
    for handle in screens.own_windows(win.windows(), marker):
        try:
            screens.wait_for(lambda h=handle: not win.exists(h), CLOSE_LIMIT, "the check window to close")
        except screens.ScreensError:
            # Only the window with this run's marker is ever closed; no process is killed.
            win.close(handle)


def verify_vsix(path: Path) -> list[str]:
    """Both start-up guards on a built .vsix: requires first (no window needed), then activation."""
    problems = unresolved_requires(path)
    # A missing module would fail activation the same way; the require list is the clearer report.
    if problems:
        return problems
    try:
        return activation_problems(path)
    except Exception as error:  # noqa: BLE001 - any failure of the check itself refuses the package
        # Fail closed: a check that could not run must not let an unproven .vsix through.
        return [f"the activation check could not run: {type(error).__name__}: {error}"]


def vsce_args(node: str, out_name: str) -> list[str]:
    """The ``vsce package`` command line that writes *out_name*.

    Fix: by default vsce rewrites ``#12`` issue references and relative links in the
    README and changelog it packages, so the packaged changelog never matched the root
    file byte for byte and the package was refused. ``--no-rewrite-relative-links``
    (vsce 4.1.1) leaves both files as written, issue references included. The README
    must therefore use absolute links only (a unit test checks it).
    """
    return [node, str(VSCE), "package", "--no-rewrite-relative-links", "--out", out_name]


def _run(args: list[str], env: dict[str, str]) -> int:
    """Run one tool inside extension/ and return its exit code."""
    return subprocess.run(args, cwd=str(EXTENSION), env=env, check=False).returncode


def build_service(repo: Path, tool: Path, env: dict[str, str]) -> str | None:
    """Compile the translation memory service into *tool*; returns why it failed, or None.

    ``dart build cli`` (not ``dart compile exe``, which refuses packages with build hooks such
    as sqlite3) writes ``<tool>/tm/build/bundle/bin/saropa_tm[.exe]`` and the libraries it needs
    beside it in ``lib/``. The packages come from ``tm/pubspec.lock`` as committed.
    """
    # Canonical dart.exe spelling: the build hooks re-launch this path (see test_parallel.find_dart).
    dart = test_parallel.find_dart()
    # main() skips this step with a warning when the SDK is missing; this answer covers a direct call.
    if not dart:
        return "the Dart SDK (dart) must be on PATH to build the translation memory service"
    source = repo / "tm"
    if not (source / "pubspec.yaml").is_file():
        return f"no translation memory service source at {source}"
    # The packages are fetched once per checkout, exactly as the lock file names them.
    if not (source / ".dart_tool" / "package_config.json").is_file():
        if subprocess.run([dart, "pub", "get", "--enforce-lockfile"], cwd=str(source), env=env, check=False).returncode:
            return "dart pub get failed in tm/"
    out = tool / SERVICE_BUILD
    shutil.rmtree(out, ignore_errors=True)
    args = [dart, "build", "cli", "--target", "bin/saropa_tm.dart", "--output", str(out)]
    if subprocess.run(args, cwd=str(source), env=env, check=False).returncode:
        return "dart build cli failed in tm/"
    program = out / "bundle" / "bin" / ("saropa_tm.exe" if sys.platform == "win32" else "saropa_tm")
    # A build that reported success but wrote no program would ship a package with no service.
    if not program.is_file():
        return f"dart build cli wrote no {program.name}"
    # Anything else the build left (a name the allowlist does not know) would refuse the package later
    # with a less clear message, so it is named here.
    strays = [str(f.relative_to(tool).as_posix()) for f in out.rglob("*")
              if f.is_file() and not service_file(f.relative_to(tool).as_posix())]
    if strays:
        return "the service build wrote files the package does not allow: " + ", ".join(sorted(strays))
    return None


def _npm_test(npm: str, env: dict[str, str]) -> int:
    """Compile, then the extension tests that cover what changed since the last release.

    The full suite (``--all-tests``) is ``npm test``. Under a publish the report goes to
    the log and a progress bar. The publish's test step leaves the extension suite to this
    step, so no extension test runs twice in one release.
    """
    chosen = test_select.for_repo(REPO)
    tests = None if chosen.all_reason else chosen.extension()
    wanted = {f for f in chosen.every if f.startswith(test_select.EXTENSION_TESTS)}
    # Unmarked, so a publish shows it on the terminal.
    print(f"[package] {chosen.headline(wanted)}", flush=True)
    command = [npm, "test"] if tests is None else test_select.extension_command(tests)
    if not publish_log.quiet():
        return _run(command, env)
    publish_log.emit("plan", total=publish_log.count_node_tests(EXTENSION, tests), estimate=True)
    return publish_log.run_npm_test(npm, EXTENSION, env, command=command)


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
    # vsce writes inside extension/ and the checks run on that copy; the project root, where
    # the owner and publish.py look, receives the file only after every check has passed.
    target = EXTENSION / f"saropa-translate-{version}.vsix"
    final = REPO / target.name
    # A failed run must not leave an older file that looks like this run's result, in either place.
    target.unlink(missing_ok=True)
    final.unlink(missing_ok=True)
    # Compiled output of a deleted source file would otherwise be packaged.
    shutil.rmtree(EXTENSION / "out", ignore_errors=True)
    # A leftover tool copy would take over from the checkout while the unit tests run.
    shutil.rmtree(TOOL, ignore_errors=True)
    # Fix: a stale generated bundle failed the tests below and stopped a release; it is rebuilt first.
    line, problem = l10n_bundle.refresh(EXTENSION, node, env)
    if problem:
        print(f"package: {problem}", file=sys.stderr)
        return 1
    print(f"package: {line}", flush=True)
    if _npm_test(npm, env):
        print("package: compile or unit tests failed", file=sys.stderr)
        return 1
    # Bundle after the tests, which load the tsc output under out/test and out/src: those stay
    # unshipped, and only this one file (package.json main) is listed in .vscodeignore.
    if _run([npm, "run", BUNDLE_SCRIPT], env):
        print("package: the esbuild bundle step failed", file=sys.stderr)
        return 1
    if not (EXTENSION / "out" / "extension.js").is_file():
        print("package: the bundle step wrote no out/extension.js", file=sys.stderr)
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
        # The memory service is compiled into the copy, so the bundled hub starts it like a checkout does.
        # Fix: a PC without the Dart SDK could not make any package. Translating works without the
        # memory (tm_process reports it "unavailable" and the screens say so), so the package is made
        # without it and the warning says what is missing.
        if not shutil.which("dart"):
            print("package: WARNING: the Dart SDK (dart) is not on PATH, so this package has no "
                  "translation memory service. Translating works; the memory shows as not installed. "
                  "Install Dart and package again to include it.", file=sys.stderr, flush=True)
        else:
            failed = build_service(REPO, TOOL, env)
            if failed:
                print(f"package: {failed}", file=sys.stderr)
                return 1
            print(f"package: built the translation memory service into {TOOL.name}/{SERVICE_BUILD}", flush=True)
        # Dependencies are included so the icon font ships; .vscodeignore picks its three files.
        code = _run(vsce_args(node, target.name), env)
    finally:
        license_copy.unlink(missing_ok=True)
        # Under F5 a copy left in place would be used instead of the checkout's own scripts.
        shutil.rmtree(TOOL, ignore_errors=True)
    if code or not target.is_file():
        print("package: vsce failed", file=sys.stderr)
        return 1
    # A required file that vsce left out, or a changelog that is not the root one, refuses
    # the package like a leak does.
    problems = missing_required(target) + check_vsix(target, Path.home().name)
    if problems:
        # A file with a leak is deleted so it cannot be installed or shared by mistake.
        target.unlink()
        print("package: refused:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    # A clean file can still fail to start (0.2.1 lacked a compiled folder); publish.py runs this
    # step before any upload, so a package that does not activate never leaves the machine.
    problems = verify_vsix(target)
    if problems:
        # Deleted for the same reason: a broken install file must not be installed or shared.
        target.unlink()
        print("package: refused, the packaged extension does not start:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    print("package: main is the one bundle and nothing escapes it; the packaged extension activated and opened every tab")
    # Moved only now, so a refused package never reaches the project root.
    try:
        target.replace(final)
    except OSError as error:
        # The checked file stays in extension/; the message names it so it is not lost.
        print(f"package: could not move {target} to {final}: {error}", file=sys.stderr)
        return 1
    # Everything below reads the final path: the old one no longer exists.
    with zipfile.ZipFile(final) as archive:
        names = archive.namelist()
    # The tool files are counted, not listed: hundreds of lines would hide the rest.
    other = [name for name in names if not name.startswith(TOOL_PREFIX)]
    print(f"package: {len(names)} files, {len(names) - len(other)} of them under {TOOL_PREFIX}; the others:\n  "
          + "\n  ".join(other))
    print(f"package: {final} ({final.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

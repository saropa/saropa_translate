"""Release flow of the VS Code extension: the library behind ``scripts/publish.py``.

Adapted from saropa_lints ``scripts/publish.py`` and its modules
``_extension_publish.py`` (Marketplace and Open VSX upload, stored vsce login
check), ``_git_ops.py`` (annotated tag, GitHub release with a notes file) and
``_version_changelog.py`` (Unreleased heading renamed to the version). The
pub.dev, Dart format and analyze, rule audit, CI wait and locale gate parts
were left out: this repo ships only the VS Code extension. See
``docs/PROVENANCE.md``.

The checks, tests and packaging are not repeated here: they run through
``scripts/build.py`` (``full``, then ``package``), the one place they live.

Steps of a full run, in order:
    1 preflight      tools, credentials, git state, version, changelog
    2 checks/tests   ``build.py full`` with every suite but the extension's npm test,
                     which step 4 runs (it was run twice)
    3 version        package.json, package-lock.json, the CHANGELOG.md open heading
    4 package        ``build.py package`` (compile, tests, .vsix content check, every
                     relative require resolves, and the .vsix activates in a throwaway
                     VS Code; a failure stops the run before any upload)
    5 marketplace    ``vsce publish --packagePath <vsix>``
    6 open vsx       left to ``.github/workflows/release.yml`` when HEAD holds it (see
                     below); otherwise ``ovsx publish <vsix>`` (or skipped by flag)
    7 commit, push   the three release files, by explicit path
    8 tag            annotated ``v<version>``, pushed
    9 release        GitHub release with the changelog section and the .vsix

The stores come before the commit on purpose: when an upload fails, nothing
is pushed and the version edits are undone with one ``git checkout``.

No release package, no release: unless step 4 passed in this run and this
version's .vsix is still there (``release_package_problem``), steps 5 to 9 are
blocked. Ignore cannot get around it; the version edits stay uncommitted and the
next run resumes that version.

Changelog: the root CHANGELOG.md is the only one edited. ``extension/CHANGELOG.md``
is a git-ignored copy that ``vscode:prepublish`` (``extension/tools/changelog.js``)
writes during ``build.py package``, so step 4 ships the heading step 3 wrote.

Open VSX through GitHub Actions: when the committed release.yml publishes with
trusted publishing, this flow uploads nothing to Open VSX and needs no OVSX_PAT.
The workflow takes the .vsix from the GitHub release once the release is
published (a release made by gh with a user sign-in starts it). The run never
reports Open VSX as published and does not count it toward a finished release.
``--skip-open-vsx`` cannot stop the workflow. The OVSX_PAT upload remains for a
checkout without the workflow.

Tokens: only their presence is read (``VSCE_PAT``, ``OVSX_PAT``); the value is
never printed, logged or passed on a command line (vsce and ovsx read the
environment themselves). Child output is printed through ``redact``. A token
missing from this process's environment is looked up in the Windows user and
system environment (the registry), so one set with ``setx`` after the terminal
opened is found on the next check; a token pasted at the prompt lives in this
process's environment only.

Every check and step reports its problems instead of stopping the run; the
entry script asks Ignore, Retry or Abort for each (``publish_console``). The
uploads, the commit, the tag and the GitHub release are safe to run again:
an upload the store already has (its own message naming this extension and
version), a release commit already made, a tag already on the release commit
and an existing GitHub release all count as done. A rerun after a partial
release resumes that version (``unfinished_release``) instead of planning the
next one; a release whose every part is confirmed done (``release_missing``) is
not resumed, and the version check says there is nothing new to release. The
tag and the GitHub release run only on the release commit confirmed on the
remote branch by ``ls-remote`` (``release_head_problem``). npx runs the pinned
ovsx (``OVSX_VERSION``); vsce is the release locked in extension/package-lock.json.
"""
from __future__ import annotations

import json
import os
import re
import shlex  # quoting for the printed POSIX commands
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import l10n_bundle
import publish_log
import suite_table
from i18n import term_color

# clock and elapsed live with the console helpers; re-exported here for existing callers.
from publish_console import Ticker, clock, elapsed  # noqa: F401 - clock/elapsed are re-exported

# The hook helpers folder: the open-heading pattern lives with the changelog guard, so the
# guard and the release can never accept different forms.
sys.path.append(str(Path(__file__).resolve().parent / "hooks"))

from changelog_guard import UNRELEASED_HEADING as _UNRELEASED  # noqa: E402 - needs the path entry
from changelog_guard import log_link_problems  # noqa: E402 - needs the path entry

# scripts/.shared/publish_flow.py: the repo root is two folders up.
REPO = Path(__file__).resolve().parents[2]
SHARED = REPO / "scripts" / ".shared"
EXTENSION = REPO / "extension"
PACKAGE_JSON = EXTENSION / "package.json"
PACKAGE_LOCK = EXTENSION / "package-lock.json"
# The one hand-written changelog; the extension's copy is generated from it at package time.
ROOT_CHANGELOG = REPO / "CHANGELOG.md"
BUILD = REPO / "scripts" / "build.py"
# vsce's own entry script, the same one build.py package runs (no global install).
VSCE = EXTENSION / "node_modules" / "@vscode" / "vsce" / "vsce"

# The branch a release is cut from; publishing from any other branch is refused.
RELEASE_BRANCH = "main"
REMOTE = "origin"
# The generated string bundle: the package step refreshes it, so the release commit must take it.
L10N_BUNDLE = REPO / l10n_bundle.BUNDLE_REL
# Files the release commit holds; committed by explicit path, never "git add -A".
# The generated extension/CHANGELOG.md is git-ignored, so it is not one of them.
RELEASE_FILES = (PACKAGE_JSON, PACKAGE_LOCK, ROOT_CHANGELOG, L10N_BUNDLE)

# Other variable names that hold a secret (an engine key, an npm token); masked in the same way.
_SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|APIKEY|API_KEY|_KEY|_PAT$", re.IGNORECASE)
# A sign-in written into a remote address (https://user:token@host), as git can print it.
_URL_CREDENTIAL = re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+@")
# Token variables whose values must never reach the console.
SECRET_ENV = ("VSCE_PAT", "OVSX_PAT", "GH_TOKEN", "GITHUB_TOKEN")
MARKETPLACE_MANAGE_URL = "https://marketplace.visualstudio.com/manage/publishers/"
MARKETPLACE_TOKEN_HELP = "https://code.visualstudio.com/api/working-with-extensions/publishing-extension#get-a-personal-access-token"
OPEN_VSX_TOKEN_URL = "https://open-vsx.org/user-settings/tokens"
# Open VSX's public read API; GET <api>/<namespace>/<name>/<version> answers 404 for a version it lacks.
OPEN_VSX_API = "https://open-vsx.org/api"

# The ovsx release npx runs. ovsx is not a dev package of extension/ (the lock file has no entry for
# it), so this constant is its one source; a bare "npx ovsx" would run whatever release is newest on
# the day. Raise it deliberately (npm view ovsx version) and check the "is already published"
# wording in already_published against the new release.
OVSX_VERSION = "1.4.0"
# The workflow that publishes to Open VSX with OIDC. The name is part of the trusted publisher
# registered at open-vsx.org, so renaming the file means registering again.
RELEASE_WORKFLOW = ".github/workflows/release.yml"
WORKFLOW_URL = "https://github.com/saropa/saropa_translate/actions/workflows/release.yml"
# The lock-file entry of vsce; its "version" is the one source of the vsce release (see vsce_version).
_VSCE_LOCK_KEY = "node_modules/@vscode/vsce"

# Step names in run order; progress lines and the summary read them from here.
# Suites of the "checks and tests" step: every suite but the npm ones. Fix: the extension's
# npm test ran there and again in the package step ("build.py package" compiles and tests the
# extension before it packages), the same tests twice in one release; the package step keeps it.
BUILD_TEST_SUITES = [name for name in suite_table.SUITES if name not in suite_table.NPM]
# Set in this process by --force-tests; build.py and the test runner read it, so every test runs
# even when an identical clean pass is recorded.
FORCE_TESTS_ENV = "SAROPA_FORCE_TESTS"

STEPS = ("preflight", "checks and tests", "version and changelog", "package",
         "marketplace", "open vsx", "commit and push", "tag", "github release")

# A release version is plain X.Y.Z: vsce rejects a hyphenated version.
_VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
# A changelog version heading: "## 0.1.0", "## [0.2.0] - 2026-11-30". Group 2 is the rest of
# the line, read to leave out "## [0.2.3] - Unreleased" (a planned number, not a release).
_VERSION_HEADING = re.compile(r"^## \[?(\d+\.\d+\.\d+)\]?(.*)$", re.MULTILINE)
# The "---" line that closes a section in the published-release changelog format.
_SEPARATOR_TAIL = re.compile(r"(?:^|\n)-{3,}[ \t]*\Z")


# --------------------------------------------------------------------------
# Pure helpers (unit tested)
# --------------------------------------------------------------------------

def parse_version(text: str) -> tuple[int, int, int] | None:
    """``(major, minor, patch)`` for a plain X.Y.Z version, else None."""
    match = _VERSION.match(text.strip())
    # Anything with a suffix or missing part is not a release version.
    if not match:
        return None
    return int(match[1]), int(match[2]), int(match[3])


def changelog_versions(text: str) -> list[str]:
    """Every released version named by a ``## `` heading of a changelog, in file order.

    The open section's planned number (``## [0.2.3] - Unreleased``) is left out: it is
    not a release yet, and counting it would block releasing that very version.
    """
    return [m[1] for m in _VERSION_HEADING.finditer(text) if "unreleased" not in m[2].lower()]


def unreleased_version(text: str) -> str | None:
    """The version the open heading plans (``## [0.2.3] - Unreleased``), or None when it names none."""
    match = _UNRELEASED.search(text)
    return match[1] if match else None


def next_version(package_version: str, changelog_texts: list[str]) -> str:
    """The default release version: one patch above the highest known version.

    The manifest and the changelog can disagree (the changelog recorded tool
    releases before the extension had any), so the highest of all of them is
    bumped; a release can then never reuse a recorded number.
    """
    known = [v for v in [package_version, *(v for t in changelog_texts for v in changelog_versions(t))]
             if parse_version(v)]
    # No usable version anywhere: start the first public line at 0.1.0.
    if not known:
        return "0.1.0"
    major, minor, patch = max(parse_version(v) for v in known)  # type: ignore[type-var]
    return f"{major}.{minor}.{patch + 1}"


def is_newer(candidate: str, current: str) -> bool:
    """True when *candidate* is a higher X.Y.Z than *current* (an unreadable current counts as lower)."""
    new, old = parse_version(candidate), parse_version(current)
    # A malformed candidate is never accepted as newer.
    if new is None:
        return False
    return old is None or new > old


def _section_body(rest: str) -> str:
    """The text of one section: *rest* up to the next ``## `` heading, without its ``---`` separator.

    Fix (review): the published-release changelog format ends every section
    with a ``---`` line before the next heading, so the GitHub release notes
    ended in a stray horizontal rule and an empty open section was not empty.
    """
    following = re.search(r"^## ", rest, re.MULTILINE)
    # The section may be the last one in the file.
    body = (rest[:following.start()] if following else rest).strip()
    return _SEPARATOR_TAIL.sub("", body).strip()


def unreleased_body(text: str) -> str | None:
    """The text under the Unreleased heading up to the next ``## `` heading, or None without one."""
    match = _UNRELEASED.search(text)
    if not match:
        return None
    return _section_body(text[match.end():])


def rename_unreleased(text: str, heading: str, version: str) -> str:
    """Replace the Unreleased heading with *heading*; refuses a version already recorded.

    Raises ``ValueError`` when there is no Unreleased heading or *version*
    already has a section, since either means the release state is not what
    the run expects and an edit would hide that.
    """
    if not _UNRELEASED.search(text):
        raise ValueError("no Unreleased section")
    # A second section for the same version would make the changelog ambiguous.
    if version in changelog_versions(text):
        raise ValueError(f"version {version} already has a section")
    return _UNRELEASED.sub(heading, text, count=1)


def set_json_version(text: str, version: str, occurrences: int) -> str:
    """Set the first *occurrences* ``"version"`` values of a JSON text, keeping its layout.

    A regex edit instead of ``json.dumps`` so npm's formatting and key order
    stay byte for byte. package.json has one top-level version; package-lock
    has two (the root and ``packages[""]``), and both come before any
    dependency's version. The caller re-reads the result as JSON to confirm.
    """
    new_text, count = re.subn(r'("version":\s*")[^"]*(")', rf"\g<1>{version}\g<2>", text, count=occurrences)
    # Fewer matches than expected means the file is not shaped as assumed.
    if count != occurrences:
        raise ValueError(f"expected {occurrences} version field(s), found {count}")
    return new_text


def redact(text: str, env: dict[str, str] | None = None) -> str:
    """*text* with the value of every token or key variable, and any sign-in in an address, as ``***``.

    The publish log is a file that outlives the run, so more than the four
    release tokens is masked: any variable whose name says it holds a secret.
    """
    env = os.environ if env is None else env
    for name in [*SECRET_ENV, *(n for n in list(env) if _SECRET_NAME.search(n))]:
        value = env.get(name, "")
        # Very short values would mask ordinary words; real tokens are long.
        if len(value) >= 8:
            text = text.replace(value, "***")
    return _URL_CREDENTIAL.sub("***@", text)


def already_published(output: str, publisher: str, name: str, version: str) -> bool:
    """Whether a store refused an upload only because it already holds *this* extension at *this* version.

    vsce says ``<publisher>.<name>@<version> already exists`` (or ``... v<version>``),
    ovsx ``Extension <publisher>.<name> <version> is already published``. Counting
    that as done makes a retry after a half-finished run (or a lagging store
    listing) safe.

    Fix (review): the phrase was matched anywhere in the output, so an npm
    ``EEXIST: file already exists`` (or any other tool's "already exists") counted
    a failed upload as published. The line must now name the full extension ID
    followed by this exact version, and an EEXIST line never counts.
    """
    # Without an ID and a version nothing can be matched safely; the upload stays failed.
    if not (publisher and name and version):
        return False
    pattern = re.compile(
        rf"(?<![\w.-]){re.escape(f'{publisher}.{name}')}(?:@|\s+v?){re.escape(version)}(?![\w.])"
        r".*\b(?:already exists|is already published)", re.IGNORECASE)
    for line in output.splitlines():
        # A file-system "already exists" (npm, node) is never the store's answer.
        if "eexist" in line.lower():
            continue
        if pattern.search(line):
            return True
    return False


def porcelain_entries(output: str) -> list[tuple[str, list[str]]]:
    """Parse ``git status --porcelain -z`` into (XY status, paths); a rename or copy lists new path, then old.

    Fix (review): the plain porcelain lines were cut at column 3, which kept
    ``old -> new`` as one "path" for a rename or copy and left C-style quotes
    and escapes on paths with spaces or non-ASCII letters. With ``-z`` every
    path is a raw NUL-terminated field and a rename's original path is its own
    following field, so no quoting or arrow has to be undone.
    """
    fields = output.split("\0")
    entries: list[tuple[str, list[str]]] = []
    index = 0
    while index < len(fields):
        field = fields[index]
        index += 1
        # "XY path" needs at least 4 characters; the empty field after the last NUL is skipped.
        if len(field) < 4:
            continue
        status, paths = field[:2], [field[3:]]
        # A rename or copy (in the index or the work tree) is followed by its original path.
        if ("R" in status or "C" in status) and index < len(fields):
            paths.append(fields[index])
            index += 1
        entries.append((status, paths))
    return entries


def dirty_effect(paths: list[str], release_files: list[str]) -> str:
    """What Ignore on an unclean tree means for these changed paths, in plain words.

    Fix (owner report): the dirty-tree blocker gave a count only and no way on.
    The release commit names its files, so other changes are never committed;
    but a changed release file carries its edits into the commit, and a changed
    file under extension/ is packed into the .vsix. Both are said out loud.
    *paths* are raw paths from ``porcelain_entries`` (both sides of a rename).
    """
    effect = [f"only {', '.join(release_files)} are committed; the other changes stay uncommitted."]
    in_release = [p for p in paths if p in release_files]
    # Edits already in a release file are swept into the release commit, so they are named.
    if in_release:
        effect.append("Uncommitted edits already in " + ", ".join(in_release) + " become part of the release commit.")
    in_extension = [p for p in paths if p.startswith("extension/") and p not in release_files]
    # The package is built from the working tree, so changed extension files ship unrecorded.
    if in_extension:
        effect.append(f"{len(in_extension)} changed file(s) under extension/ go into the .vsix but not into git.")
    return " ".join(effect)


# --------------------------------------------------------------------------
# Running commands
# --------------------------------------------------------------------------

def child_env() -> dict[str, str]:
    """This process's environment without the hub's go-ahead and target variables.

    The list comes from ``cmd_package.DROPPED_ENV`` (its one source): a
    release must never carry the owner's translation go-ahead into a child.
    """
    commands = str(SHARED / "commands")
    # cmd_package lives in commands/, which is not on the path by default.
    if commands not in sys.path:
        sys.path.append(commands)
    import cmd_package  # noqa: PLC0415 - loaded on first use only

    return {k: v for k, v in os.environ.items() if k not in cmd_package.DROPPED_ENV}


def run(args: list[str], cwd: Path = REPO, *, capture: bool = False,
        label: str = "") -> subprocess.CompletedProcess[str]:
    """Run one command; captured output comes back as text, uncaptured output streams live.

    Live output is fine for build.py, git and gh: none of them prints a token.
    The store uploads are captured and printed through ``redact`` by the caller.
    A captured command with a *label* shows a once-a-second running time on a
    terminal, since it prints nothing until it ends. stdin is closed for
    captured commands and git, gh and npm are told not to prompt: a hidden
    credential question would otherwise hang the run with no visible reason.
    """
    env = child_env()
    # A captured child cannot show its prompt, so prompting is switched off instead.
    if capture:
        env.update(GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1")
    with Ticker(label if capture else ""):
        return subprocess.run(args, cwd=str(cwd), env=env, check=False, text=True, encoding="utf-8",
                              errors="replace", capture_output=capture,
                              stdin=subprocess.DEVNULL if capture else None)


def git(*args: str, label: str = "") -> subprocess.CompletedProcess[str]:
    """``git -C <repo> <args>`` with captured output (a *label* shows the live timer)."""
    return run(["git", "-C", str(REPO), *args], capture=True, label=label)


def current_branch() -> str:
    """The checked-out branch name (``HEAD`` when detached)."""
    return git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


# --------------------------------------------------------------------------
# Tokens: environment, then the Windows registry, then a paste
# --------------------------------------------------------------------------

def registry_env(name: str) -> str:
    """*name* from the Windows user environment, else the system one; ``""`` elsewhere or when unset.

    A variable set with ``setx`` or the Environment Variables dialog after this
    terminal opened is in the registry but not in this process; reading it
    here lets Retry see it without restarting. No sibling project does this
    (they read the environment, a git-ignored ``.env`` or a paste); it is added
    because the owner's terminals outlive token changes.
    """
    # The registry exists only on Windows; elsewhere a paste is the way in.
    if os.name != "nt":
        return ""
    import winreg  # noqa: PLC0415 - Windows only

    places = ((winreg.HKEY_CURRENT_USER, r"Environment"),
              (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"))
    for root, path in places:
        try:
            with winreg.OpenKey(root, path) as key:
                value, kind = winreg.QueryValueEx(key, name)
        except OSError:
            # Missing key or value: try the next place.
            continue
        # A REG_EXPAND_SZ value may name other variables (%USERPROFILE%); expand them like Windows does.
        if kind == winreg.REG_EXPAND_SZ:
            value = winreg.ExpandEnvironmentStrings(value)
        if str(value).strip():
            return str(value).strip()
    return ""


def reload_token(name: str) -> str:
    """On Retry: take *name* from the Windows settings when it differs from the value in use.

    Returns ``Windows registry`` when a new value was taken, ``""`` when the
    settings hold nothing new (the caller then offers a hidden paste).

    Fix (review): Retry used ``refresh_env``, which returns as soon as any
    value is set, so a rejected or expired token could never be replaced: the
    paste was never offered and a newer ``setx`` value was never read.
    """
    before = os.environ.get(name, "").strip()
    value = registry_env(name)
    # Only a value different from the one that just failed is worth a re-check without a paste.
    if value and value != before:
        os.environ[name] = value
        return "Windows registry"
    return ""


def refresh_env(name: str) -> str:
    """Make sure *name* is in this process's environment; returns where it came from, ``""`` when nowhere.

    ``environment`` when it was already set, ``Windows registry`` when it was
    read from there now. The value is never returned or printed.
    """
    # Already in the environment: nothing to look up.
    if os.environ.get(name, "").strip():
        return "environment"
    value = registry_env(name)
    if value:
        os.environ[name] = value
        return "Windows registry"
    return ""


def accept_token(name: str, value: str) -> None:
    """Keep a pasted token for this run only: in this process's environment, which children inherit.

    Never written to a file, the registry or the repo, and never printed;
    ``redact`` masks it in child output because it reads the same environment.
    """
    # An empty paste means "re-check only"; it must not blank a value that is set.
    if value.strip():
        os.environ[name] = value.strip()


def print_captured(result: subprocess.CompletedProcess[str]) -> None:
    """Print a captured child's output with tokens masked."""
    for stream in (result.stdout, result.stderr):
        # Empty streams would print blank lines.
        if stream and stream.strip():
            print(redact(stream.rstrip()))


# --------------------------------------------------------------------------
# Preflight
# --------------------------------------------------------------------------

@dataclass
class Plan:
    """What a run will do, gathered by the preflight step."""

    dry_run: bool
    skip_open_vsx: bool
    version: str = ""
    current_version: str = ""
    publisher: str = ""
    name: str = ""
    marketplace_auth: str = ""
    # The --version the owner asked for; kept so a retried version check reads it again.
    requested: str | None = None
    # Targets switched off when the owner ignores a missing sign-in: the step cannot work without it.
    skip_marketplace: bool = False
    skip_github: bool = False
    # True when Open VSX is off because its missing token was ignored (not because of --skip-open-vsx).
    open_vsx_token_ignored: bool = False
    # True when an earlier run already applied this version (heading renamed, package.json set)
    # but did not finish; the run then picks up where that one stopped instead of planning
    # the next patch.
    resume: bool = False
    # True when the committed release workflow publishes to Open VSX (set by preflight).
    open_vsx_by_actions: bool = False
    # True once this run created the GitHub release: only a new release starts that workflow.
    release_created: bool = False
    # True only when this run's package step passed. A .vsix on disk alone proves nothing: it
    # can be left from an earlier build (see release_package_problem).
    packaged: bool = False
    # The stores this run actually uploaded to (or that already had the version); the release
    # commit body and the verdict say only what is listed here.
    uploaded: list[str] = field(default_factory=list)
    # The working tree's porcelain lines from the last clean-tree check (shown, and read by Ignore).
    dirty: list[str] = field(default_factory=list)
    # Every path in those changes (both sides of a rename), unquoted; read by the Ignore text.
    dirty_paths: list[str] = field(default_factory=list)
    # The release commit's hash, recorded when this run makes (or finds) it. HEAD can move on
    # while a release runs (another session commits in the same checkout), so the tag and the
    # GitHub release name this commit, not whatever HEAD is by then.
    release_sha: str = ""
    # Problems found by preflight; each is offered Ignore, Retry or Abort.
    blockers: list[str] = field(default_factory=list)
    # Facts worth showing that do not stop anything.
    notes: list[str] = field(default_factory=list)

    @property
    def tag(self) -> str:
        """The git tag and GitHub release name of this version."""
        return f"v{self.version}"

    @property
    def vsix(self) -> Path:
        """The file build.py package writes for this version."""
        # The repo root: package moves the .vsix there once it has passed every check.
        return REPO / f"{self.name}-{self.version}.vsix"


def read_manifest() -> dict:
    """extension/package.json as a dict (an unreadable file is a hard error for the caller)."""
    return json.loads(PACKAGE_JSON.read_text(encoding="utf-8"))


def manifest_version() -> str:
    """The version extension/package.json holds right now (read again on every call)."""
    return str(read_manifest().get("version", ""))


def vsce_version() -> str:
    """The vsce release installed by ``npm ci``, read from extension/package-lock.json (``""`` when unreadable).

    The lock file is the one source: the uploads run that installed copy from
    node_modules, and a printed ``npx @vscode/vsce@<version>`` names the same
    release, so a hand-run command never picks up a newer vsce.
    """
    try:
        entry = json.loads(PACKAGE_LOCK.read_text(encoding="utf-8")).get("packages", {}).get(_VSCE_LOCK_KEY, {})
    except (OSError, ValueError, AttributeError):
        # A missing or malformed lock file: the caller prints the unpinned name instead.
        return ""
    return str(entry.get("version", "")) if isinstance(entry, dict) else ""


def vsce_package() -> str:
    """``@vscode/vsce@<locked version>`` for a printed npx command (unpinned only when the lock is unreadable)."""
    version = vsce_version()
    return f"@vscode/vsce@{version}" if version else "@vscode/vsce"


def ovsx_package() -> str:
    """``ovsx@<OVSX_VERSION>``: the pinned ovsx release, for the upload and the printed command alike."""
    return f"ovsx@{OVSX_VERSION}"


def release_subject_for(version: str) -> str:
    """The release commit's subject for *version*; the one place the ``release: v<version>`` text lives."""
    return f"release: v{version}"


def head_subject() -> str:
    """The subject line of the commit at HEAD (``""`` when git cannot read it)."""
    return git("log", "-1", "--format=%s").stdout.strip()


def head_manifest_version() -> str:
    """The version of extension/package.json as committed at HEAD (``""`` when unreadable)."""
    shown = git("show", f"HEAD:{PACKAGE_JSON.relative_to(REPO).as_posix()}")
    # No such file at HEAD, or git failed: nothing to compare against.
    if shown.returncode != 0:
        return ""
    try:
        return str(json.loads(shown.stdout).get("version", ""))
    except ValueError:
        return ""


def find_release_commit(version: str) -> str:
    """The hash of *version*'s release commit among the recent commits of HEAD (``""`` when none).

    Fix: resume detection compared HEAD's own subject with the release subject, so a run
    aborted after another commit landed on top of the release commit never recognized its
    partial release (the version check then said there was nothing to release). The commit
    is found by its exact subject instead, the same way ``release_commit`` does for the tag step.
    """
    subject = release_subject_for(version)
    # The common case: HEAD is the release commit.
    if head_subject() == subject:
        return git("rev-parse", "HEAD").stdout.strip()
    # HEAD moved on: the newest recent commit with exactly this subject.
    for line in git("log", "-n", str(RELEASE_COMMIT_SEARCH), "--format=%H%x09%s").stdout.splitlines():
        sha, _tab, found = line.partition("\t")
        if found == subject and sha:
            return sha
    return ""


def unfinished_release(current_version: str, changelog_text: str) -> bool:
    """Whether *current_version* was applied by an earlier run that did not finish.

    Fix (review): rerunning ``full`` after a partial release planned the next
    patch (the heading was already renamed), so the version step raised, no
    files were "changed" and the commit step failed without looking for the
    release commit already made. An unfinished release is recognized by:
    package.json's version already has a dated changelog section, the
    changelog has no open section with entries, and either HEAD is that
    version's release commit or package.json was changed to it after HEAD.
    """
    # A new open section with entries means the next release is planned, not a leftover.
    if unreleased_body(changelog_text):
        return False
    # The version must be one the run itself recorded in the changelog.
    if not parse_version(current_version) or current_version not in changelog_versions(changelog_text):
        return False
    # Committed by the earlier run (push, tag or release left to do) ...
    # The release commit may sit below newer commits, so it is searched for, not read from HEAD.
    if find_release_commit(current_version):
        return True
    # ... or written but not committed yet (an upload or the commit was left to do).
    committed = head_manifest_version()
    return bool(committed) and committed != current_version


def uncommitted_version(current_version: str, changelog_text: str) -> str:
    """*current_version* when it was applied but not committed and a new open section now has entries, else ``""``.

    The one case ``unfinished_release`` cannot resume: planning goes on to the
    next version, so the owner is told before the version is bumped twice.
    """
    # Without new entries the run resumes; without a dated section the version was never applied.
    if not unreleased_body(changelog_text) or current_version not in changelog_versions(changelog_text):
        return ""
    committed = head_manifest_version()
    # An unreadable HEAD says nothing; only a real difference means the edit is uncommitted.
    return current_version if committed and committed != current_version else ""


def remote_branch_commit(branch: str) -> str | None:
    """The commit *branch* points at on the remote right now; ``""`` when it has no such branch, None when unreadable.

    Asked of the remote itself (``ls-remote``), not read from the local
    ``refs/remotes/<remote>/<branch>``: that ref is missing when the branch was
    never fetched, and stale when the remote moved since the last fetch.
    """
    listing = git("ls-remote", "--heads", REMOTE, f"refs/heads/{branch}", label=f"reading {REMOTE}/{branch}")
    # Network, sign-in or remote-name failure: the state is unknown, not "absent".
    if listing.returncode != 0:
        return None
    for line in listing.stdout.splitlines():
        sha, _, ref = line.partition("\t")
        # Exact ref only: ls-remote matches patterns by their tail, so "x/main" could be listed too.
        if ref.strip() == f"refs/heads/{branch}":
            return sha.strip()
    return ""


def pushed_problem(branch: str, commit: str = "HEAD") -> str:
    """Why *commit* (default HEAD) is not confirmed on *branch* of the remote (``""`` when it is).

    Fix (review): the check read ``refs/remotes/<remote>/<branch>``, which is
    missing on a clone without that fetch refspec and stale after the remote
    moved, so a pushed release commit could be reported unpushed (or the
    reverse). The remote's head now comes from ``ls-remote``; when it is a
    commit this clone lacks, the branch is fetched before the ancestry test.
    """
    remote = remote_branch_commit(branch)
    # Unknown is reported as unknown; the tag and release then wait rather than guess.
    if remote is None:
        return f"{REMOTE} could not be read, so it is unknown whether the release commit is pushed"
    if not remote:
        return f"{REMOTE} has no branch {branch}, so the release commit is not pushed"
    head = git("rev-parse", commit).stdout.strip()
    # The common case right after the push: the remote branch is exactly the commit.
    if head and remote == head:
        return ""
    # The remote moved on past HEAD (or elsewhere); the ancestry test needs its commit locally.
    if git("cat-file", "-e", f"{remote}^{{commit}}").returncode != 0:
        git("fetch", "--quiet", REMOTE, branch, label=f"fetching {REMOTE}/{branch}")
    if git("merge-base", "--is-ancestor", commit, remote).returncode != 0:
        return f"the release commit is not pushed to {REMOTE}/{branch}"
    return ""


def github_release_assets(tag: str) -> list[str] | None:
    """File names attached to GitHub release *tag*; None when there is no such release (or gh cannot say)."""
    # Without gh nothing can be read; the tools check reports the missing tool.
    if not shutil.which("gh"):
        return None
    view = run(["gh", "release", "view", tag, "--json", "assets"], capture=True,
               label="checking the GitHub release")
    if view.returncode != 0:
        return None
    try:
        assets = json.loads(view.stdout).get("assets", [])
    except (ValueError, AttributeError):
        # The release exists but its asset list could not be read: treated as holding nothing.
        return []
    return [str(a.get("name", "")) for a in assets if isinstance(a, dict)] if isinstance(assets, list) else []


def marketplace_has_version(publisher: str, name: str, version: str) -> bool | None:
    """Whether the VS Code Marketplace lists *version* of the extension; None when it cannot be read.

    Read-only: ``vsce show <id> --json`` (the locked vsce) prints the store
    listing, whose ``versions`` hold every published version.
    """
    node = shutil.which("node")
    # Nothing to ask with: unknown, so the caller resumes rather than calls the release finished.
    if not (publisher and name and node and VSCE.is_file()):
        return None
    shown = run([node, str(VSCE), "show", f"{publisher}.{name}", "--json"], EXTENSION, capture=True,
                label="reading the VS Code Marketplace listing")
    if shown.returncode != 0:
        return None
    try:
        versions = json.loads(shown.stdout).get("versions")
    except (ValueError, AttributeError):
        return None
    # A listing without a version list is not a "no": the shape is unknown.
    if not isinstance(versions, list):
        return None
    return any(isinstance(v, dict) and v.get("version") == version for v in versions)


def open_vsx_has_version(publisher: str, name: str, version: str,
                         opener: Callable = urllib.request.urlopen) -> bool | None:
    """Whether Open VSX holds *version* of the extension; None when it cannot be read.

    One read-only GET of the public API (no token). *opener* is a parameter
    so tests answer without the network.
    """
    if not (publisher and name and version):
        return None
    url = "/".join([OPEN_VSX_API, *(urllib.parse.quote(part, safe="") for part in (publisher, name, version))])
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "release-check"})
    try:
        with Ticker("reading the Open VSX listing"), opener(request, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        # The error carries the open response; closed here so no socket is left to the collector.
        error.close()
        # 404 is the API's "no such version"; any other status says nothing about the version.
        return False if error.code == 404 else None
    except (OSError, ValueError):
        # Network failure or a body that is not JSON: unknown.
        return None
    if not isinstance(data, dict):
        return None
    # The API can answer 200 with an "error" field for an entry it does not have.
    if data.get("error"):
        return False
    return data.get("version") == version


def open_vsx_counted(plan: Plan) -> bool:
    """Whether Open VSX counts toward a finished release: not ``--skip-open-vsx`` and a token is available.

    Fix (review): ``release_missing`` runs inside the version check, before the
    Open VSX token check can switch the target off, so with no OVSX_PAT a
    release finished without Open VSX was resumed on every run and never
    reported as released. Without a token this run cannot upload there either,
    so Open VSX is left out of the count. The token is looked up read-only
    (environment, then the Windows settings); nothing is set or printed.
    """
    # The workflow uploads after this run has ended, or fails on its own: counting it would
    # resume a release that this flow has no step to finish.
    if plan.skip_open_vsx or plan.open_vsx_by_actions:
        return False
    return bool(os.environ.get("OVSX_PAT", "").strip() or registry_env("OVSX_PAT"))


def release_missing(plan: Plan) -> list[str]:
    """The parts of *plan.version*'s release not confirmed done; ``[]`` means the release is finished.

    Fix (review): ``full`` right after a finished release, with no new
    changelog entries, saw HEAD at the release commit, resumed that release and
    uploaded the .vsix to GitHub again. A release counts as finished only when
    every part is confirmed: release commit pushed, tag on the remote at that
    commit, GitHub release with the .vsix, the Marketplace and (when
    ``open_vsx_counted``) Open VSX listing the version. A part that cannot be
    read counts as missing, so an unreadable store never hides a partial
    release; resuming is safe because every step keeps work already done.
    """
    missing: list[str] = []
    branch = current_branch()
    # A detached HEAD has no branch to be pushed to.
    # The release commit itself, not HEAD: later commits may sit on top of it.
    head = find_release_commit(plan.version) or git("rev-parse", "HEAD").stdout.strip()
    pushed = (pushed_problem(branch, head or "HEAD") if branch and branch != "HEAD"
              else "no branch is checked out, so the release commit is not pushed")
    if pushed:
        missing.append(pushed)
    tag_commit = _remote_tag_commit(plan.tag)
    # The tag must be on the remote and name the release commit itself.
    if not head or tag_commit != head:
        missing.append(f"tag {plan.tag} on {REMOTE}" + (" (could not be read)" if tag_commit is None else ""))
    assets = github_release_assets(plan.tag)
    if assets is None:
        missing.append(f"GitHub release {plan.tag}")
    elif plan.vsix.name not in assets:
        missing.append(f"{plan.vsix.name} on GitHub release {plan.tag}")
    on_marketplace = marketplace_has_version(plan.publisher, plan.name, plan.version)
    if on_marketplace is not True:
        missing.append("VS Code Marketplace" + (" (could not be read)" if on_marketplace is None else ""))
    # --skip-open-vsx, or no token: Open VSX is not part of this release, so it cannot be missing.
    if open_vsx_counted(plan):
        on_open_vsx = open_vsx_has_version(plan.publisher, plan.name, plan.version)
        if on_open_vsx is not True:
            missing.append("Open VSX" + (" (could not be read)" if on_open_vsx is None else ""))
    return missing


def marketplace_credential(publisher: str) -> str:
    """How vsce will sign in for *publisher*: ``VSCE_PAT``, ``stored vsce login``, or ``""`` for none.

    ``vsce verify-pat`` checks VSCE_PAT when it is set and the stored
    ``vsce login`` otherwise, without publishing (same check as the source
    script's ``_has_stored_vsce_credential``). Its output is discarded: only
    the exit code is used.
    """
    # Without vsce installed nothing can be verified; the tools check reports that.
    if not publisher or not VSCE.is_file() or not shutil.which("node"):
        return ""
    result = run([shutil.which("node") or "node", str(VSCE), "verify-pat", publisher], EXTENSION, capture=True,
                 label="checking the Marketplace sign-in")
    if result.returncode != 0:
        return ""
    # Presence only; the value is never read into a string that is printed.
    return "VSCE_PAT" if os.environ.get("VSCE_PAT", "").strip() else "stored vsce login"


def _note(plan: Plan, text: str) -> None:
    """Add a note once; a retried check must not repeat it."""
    if text not in plan.notes:
        plan.notes.append(text)


def check_tools(plan: Plan) -> list[str]:
    """git, node, npm, gh, the vsce dev package and VS Code's ``code`` command."""
    problems = [f"{tool} is not on PATH" for tool in ("git", "node", "npm", "gh") if not shutil.which(tool)]
    if not VSCE.is_file():
        problems.append(f"dev packages missing: run npm ci in {EXTENSION}")
    # The package step starts the built .vsix once in a throwaway VS Code before any upload;
    # without VS Code's command it would fail after the version edits, so it is checked here.
    if not (shutil.which("code.cmd") or shutil.which("code")):
        problems.append("VS Code's 'code' command is not on PATH (the package step starts the .vsix once)")
    return problems


def check_version(plan: Plan) -> list[str]:
    """Read the manifest and changelog into *plan* and judge the release version."""
    problems: list[str] = []
    manifest = read_manifest()
    plan.publisher, plan.name = manifest.get("publisher", ""), manifest.get("name", "")
    plan.current_version = manifest.get("version", "")
    # vsce needs both to address the store listing.
    if not plan.publisher or not plan.name:
        problems.append("extension/package.json has no publisher or name")
    root_text = ROOT_CHANGELOG.read_text(encoding="utf-8")
    planned = unreleased_version(root_text)
    # An earlier run that stopped part-way is finished at its own version, unless another
    # version was asked for explicitly.
    plan.resume = (plan.requested in (None, plan.current_version)
                   and unfinished_release(plan.current_version, root_text))
    if plan.resume:
        plan.version = plan.current_version
        # HEAD at the release commit also describes a release that finished; only then can every
        # part be done, so only then is the release state read (it asks the remote and the stores).
        # The commit may be below newer ones (find_release_commit), so release_missing judges it, not HEAD.
        missing = release_missing(plan) if find_release_commit(plan.version) else None
        if missing == []:
            # Fix (review): a finished release was resumed and its .vsix uploaded to GitHub again.
            # It is not resumed; the normal planning below names what is missing for a new one.
            plan.resume = False
            problems.append(f"{plan.tag} is already released (pushed, tagged, GitHub release, "
                            # Open VSX is named only when release_missing actually checked it.
                            + ("VS Code Marketplace, Open VSX)" if open_vsx_counted(plan)
                               else "VS Code Marketplace)")
                            + "; there is nothing new to release")
        else:
            # Partial: say what is left (when it was read), so the owner sees why it resumes.
            left = f"; not done yet: {'; '.join(missing)}" if missing else ""
            _note(plan, f"resuming the unfinished release of {plan.version}: its version and changelog edits "
                        f"are already made; steps already done count as done{left}")
            return problems
    # A version applied but never committed (a blocked or aborted run) followed by a new open
    # section would be bumped a second time, leaving that version's section never released.
    stranded = uncommitted_version(plan.current_version, root_text)
    if stranded:
        problems.append(f"version {stranded} was applied by an earlier run and is not committed, but CHANGELOG.md "
                        f"has a new open section: move its entries under the {stranded} heading to release {stranded}")
    # Version: the one asked for, else the open heading's planned number, else one patch
    # above every recorded version.
    plan.version = plan.requested or planned or next_version(plan.current_version, [root_text])
    if not parse_version(plan.version):
        problems.append(f"version {plan.version!r} is not X.Y.Z")
    elif not is_newer(plan.version, plan.current_version):
        problems.append(f"version {plan.version} is not above package.json's {plan.current_version}")
    # The one changelog ships in the .vsix (as a generated copy); its open section is the release notes.
    if not unreleased_body(root_text):
        problems.append("CHANGELOG.md has no Unreleased section with entries")
    if plan.version in changelog_versions(root_text):
        problems.append(f"CHANGELOG.md already has a section for {plan.version}")
    # A heading that plans another number would publish notes under the wrong version.
    if planned and planned != plan.version:
        problems.append(f"CHANGELOG.md's open heading plans {planned}, not {plan.version}")
    return problems


def check_branch(plan: Plan) -> list[str]:
    """Releases are cut from main; another branch would tag a commit main does not have."""
    branch = current_branch()
    # rev-parse --abbrev-ref prints the literal "HEAD" when no branch is checked out.
    if branch == "HEAD":
        return [f"detached HEAD (no branch checked out); releases are cut from {RELEASE_BRANCH}"]
    return [] if branch == RELEASE_BRANCH else [f"on branch {branch!r}; releases are cut from {RELEASE_BRANCH}"]


def branch_ignore_effect(plan: Plan) -> str:
    """What Ignore on the branch check means: another branch is pushed, a detached HEAD cannot be."""
    branch = current_branch()
    # Fix (review): a detached HEAD would have pushed to a new remote branch named "HEAD".
    if branch == "HEAD":
        return ("the push is refused from a detached HEAD, so the tag and GitHub release are skipped; "
                "the commit step asks again")
    return f"the release commit goes on branch {branch!r} and is pushed to that branch"


# How many changed files the clean-tree problem lists before summing up the rest.
DIRTY_SHOWN = 30

# Folders of notes, plans and bug reports: never shipped in the .vsix and never read by a test, so an
# edit there cannot make the release differ from what git records.
NON_RELEASE_FOLDERS = ("bugs/", "plans/", "research/", "reports/")


def harmless_dirty_path(path: str) -> bool:
    """True for a changed path that does not stop a release: the changelog, the generated bundle or notes.

    CHANGELOG.md is the one release file the owner edits by hand before a run (the entries
    become the release notes); the release commit names it, so its edits are expected. The string
    bundle is rewritten by the package step and committed too, so one left changed by a dry run
    or a blocked run must not stop the next.
    """
    # The two release files that change outside the version step.
    expected = (ROOT_CHANGELOG.relative_to(REPO).as_posix(), l10n_bundle.BUNDLE_REL)
    return path in expected or path.startswith(NON_RELEASE_FOLDERS)


def check_clean(plan: Plan) -> list[str]:
    """No uncommitted changes; the problem names the files (fix: the owner saw only a count)."""
    # -z: raw paths and renames as separate fields (see porcelain_entries).
    entries = porcelain_entries(git("status", "--porcelain", "-z").stdout)
    # Resuming: the earlier run's own uncommitted version edits are expected, not a problem.
    # A rename touching any other path is not the run's own edit, so it stays.
    if plan.resume:
        release = {p.relative_to(REPO).as_posix() for p in RELEASE_FILES}
        entries = [(status, paths) for status, paths in entries if not all(p in release for p in paths)]
    # Fix (the clean-tree check stopped 9 of 30 logged runs): edits that cannot change what is
    # released are not a failure. CHANGELOG.md is where the owner records the release's entries
    # and the release commit takes it by name; bugs/, plans/ and similar folders are notes that
    # neither ship in the .vsix nor are read by a test. They are named in a note instead, so
    # nothing is hidden, and only real source edits stop the run.
    harmless = [entry for entry in entries if all(harmless_dirty_path(p) for p in entry[1])]
    entries = [entry for entry in entries if entry not in harmless]
    if harmless:
        _note(plan, f"{len(harmless)} uncommitted change(s) are not part of any release and do not stop it: "
                    + ", ".join(sorted({p for _s, paths in harmless for p in paths}))
                    + " (CHANGELOG.md and string bundle edits join the release commit)")
    # Shown as "XY new (from old)" with path kind tags so worktrees and untracked folders stand out.
    plan.dirty = []
    for status, paths in entries:
        target = paths[0]
        full = REPO / target
        kind = "worktree/dir" if full.is_dir() else ("untracked" if status == "??" else "tracked")
        scope = " [in extension/]" if target.startswith("extension/") else ""
        base = f"{status} {target}" + (f" (from {paths[1]})" if len(paths) > 1 else "")
        plan.dirty.append(f"{base} ({kind}{scope})")
    plan.dirty_paths = [path for _status, paths in entries for path in paths]
    # Uncommitted files would either ship unrecorded or be swept into the release commit.
    if not plan.dirty:
        return []
    shown = "\n".join(f"  {line}" for line in plan.dirty[:DIRTY_SHOWN])
    more = f"\n  ... and {len(plan.dirty) - DIRTY_SHOWN} more" if len(plan.dirty) > DIRTY_SHOWN else ""
    # Said as what failed, why it matters and what to do (the file list is the clickable part).
    return [f"{len(plan.dirty)} uncommitted change(s) in files a release ships or tests; they would be "
            f"packaged without being recorded in git. Commit or stash them (git -C \"{REPO}\" stash push -u), "
            f"then press R. Changed files:\n{shown}{more}"]


def _tracked_changes() -> list[str]:
    """Paths with uncommitted changes to tracked files (untracked files cannot conflict with a rebase)."""
    entries = porcelain_entries(git("status", "--porcelain", "--untracked-files=no", "-z").stdout)
    return [path for _status, paths in entries for path in paths]


def sync_with_remote(plan: Plan, behind: str) -> list[str]:
    """Bring a branch that is behind (or diverged from) origin level with it, or say why that cannot be done.

    Fix (the check failed 4 runs on "main is N commit(s) behind origin"): a safe repair was left
    to the owner. ``git pull --rebase`` is run here when it cannot lose or conflict with
    anything: the branch is main and no incoming commit touches a file with uncommitted edits
    (those are set aside with --autostash and put back untouched). A rebase that still stops is
    undone with ``--abort`` so the tree is exactly as it was, and the problem says what to do.
    """
    # Another branch must not receive main's commits; the owner switches first.
    if current_branch() != RELEASE_BRANCH:
        return [f"{RELEASE_BRANCH} is {behind} commit(s) behind {REMOTE}; the current branch is not {RELEASE_BRANCH}, "
                f"so nothing was pulled. Fix: git -C \"{REPO}\" switch {RELEASE_BRANCH}, then press R"]
    local = _tracked_changes()
    # Files the incoming commits change (merge base to what was just fetched).
    incoming = set(git("diff", "--name-only", "HEAD...FETCH_HEAD").stdout.splitlines())
    clash = sorted(set(local) & incoming)
    # An edit to a file origin also changed could conflict when put back, so it is not pulled over.
    if clash:
        return [f"{RELEASE_BRANCH} is {behind} commit(s) behind {REMOTE}, and the new commits change files that "
                f"have uncommitted edits here, so they were not pulled automatically: {', '.join(clash)}. "
                f"Fix: commit or stash those edits, then press R (the next check pulls by itself)"]
    args = ["pull", "--rebase", *(["--autostash"] if local else []), REMOTE, RELEASE_BRANCH]
    pulled = git(*args, label=f"pulling {REMOTE}/{RELEASE_BRANCH}")
    if pulled.returncode != 0:
        # Leave no half-finished rebase behind: the tree goes back to exactly what it was.
        git("rebase", "--abort")
        return [f"{RELEASE_BRANCH} is {behind} commit(s) behind {REMOTE} and git pull --rebase stopped: "
                f"{redact((pulled.stderr or pulled.stdout).strip())[:400]}. The tree was left as it was. "
                f"Fix: resolve it by hand (git -C \"{REPO}\" pull --rebase {REMOTE} {RELEASE_BRANCH}), then press R"]
    _note(plan, f"{RELEASE_BRANCH} was {behind} commit(s) behind {REMOTE}; pulled them (git pull --rebase)"
                + (", uncommitted edits kept" if local else ""))
    return []


def check_remote(plan: Plan) -> list[str]:
    """The branch is fetchable and level with its remote (a behind branch is pulled; see ``sync_with_remote``)."""
    # Branch only, no --tags: a rewritten remote tag would make the fetch fail;
    # the remote tag is checked with ls-remote in check_tag instead.
    fetch = git("fetch", "--quiet", REMOTE, RELEASE_BRANCH, label=f"fetching {REMOTE}")
    if fetch.returncode != 0:
        return [f"git fetch {REMOTE} failed: {redact(fetch.stderr.strip())}"]
    # FETCH_HEAD is what this fetch just read; refs/remotes/origin/main is only updated when the
    # clone's fetch refspec covers it, so it could be missing or stale (fix, review).
    counts = git("rev-list", "--left-right", "--count", "HEAD...FETCH_HEAD").stdout.split()
    # Behind or diverged: the push of the release commit would be refused, so pull first.
    if len(counts) == 2 and counts[1] != "0":
        problems = sync_with_remote(plan, counts[1])
        if problems:
            return problems
        counts = git("rev-list", "--left-right", "--count", "HEAD...FETCH_HEAD").stdout.split()
        # The pull reported success but the branch is still behind: do not go on.
        if len(counts) == 2 and counts[1] != "0":
            return [f"{RELEASE_BRANCH} is still {counts[1]} commit(s) behind {REMOTE} after pulling"]
    if len(counts) == 2 and counts[0] != "0":
        _note(plan, f"{counts[0]} local commit(s) will be pushed with the release commit")
    return []


def check_tag(plan: Plan) -> list[str]:
    """The version's tag is free; an existing one means a release (or half of one) happened before."""
    problems = []
    if git("tag", "-l", plan.tag).stdout.strip():
        problems.append(f"tag {plan.tag} already exists locally")
    if git("ls-remote", "--tags", REMOTE, plan.tag, label="checking remote tags").stdout.strip():
        problems.append(f"tag {plan.tag} already exists on {REMOTE}")
    # Resuming: the earlier run may have made the tag; the tag step keeps it only on the release commit.
    if plan.resume and problems:
        _note(plan, f"tag {plan.tag} already exists; the tag step keeps it if it is on the release commit")
        return []
    return problems


def _token_fix(name: str, where: str) -> str:
    """How to supply token *name*: per platform, since only Windows has a registry to re-read."""
    # Windows: a user variable set in another window is read back from the registry on Retry.
    if os.name == "nt":
        return (f"{where}; then either run  setx {name} <token>  in another terminal and press R, "
                f"or press R and paste it (kept for this run only)")
    return f"{where}; then press R and paste it (kept for this run only), or export {name} and start again"


def check_marketplace(plan: Plan) -> list[str]:
    """A vsce sign-in for the publisher: VSCE_PAT (environment or Windows registry) or a stored login."""
    # Read first so a VSCE_PAT set after the terminal opened is used by verify-pat.
    source = refresh_env("VSCE_PAT")
    plan.marketplace_auth = marketplace_credential(plan.publisher)
    if not plan.marketplace_auth:
        return [f"no VS Code Marketplace sign-in for publisher '{plan.publisher}' (VSCE_PAT unset or rejected, "
                "no stored vsce login)"]
    # Say where a registry token came from, never its value.
    if source == "Windows registry":
        _note(plan, "VSCE_PAT read from the Windows environment settings")
    return []


def workflow_handles_open_vsx() -> bool:
    """Whether the commit at HEAD holds a release workflow that publishes with trusted publishing.

    HEAD, not the working tree: a release event runs the workflow of the tagged
    commit, so an uncommitted file would publish nothing.
    """
    shown = git("show", f"HEAD:{RELEASE_WORKFLOW}")
    # Both are needed: without the release trigger a new release starts nothing.
    return (shown.returncode == 0 and "--trusted-publishing" in shown.stdout
            and "types: [published]" in shown.stdout)


def check_open_vsx(plan: Plan) -> list[str]:
    """No token with the release workflow; else OVSX_PAT (environment, Windows registry or a paste)."""
    # The workflow signs in with OIDC, so nothing on this PC is needed or read.
    if plan.open_vsx_by_actions:
        _note(plan, f"Open VSX is handled by GitHub Actions ({RELEASE_WORKFLOW}) when the GitHub release "
                    "is published; no OVSX_PAT is needed")
        # The flag only ever stopped the local upload; saying otherwise would be false.
        if plan.skip_open_vsx:
            _note(plan, "--skip-open-vsx cannot stop that workflow: a new GitHub release still goes to Open VSX")
        return []
    # The owner can leave Open VSX out; then no token is needed.
    if plan.skip_open_vsx:
        _note(plan, "Open VSX skipped (--skip-open-vsx)")
        return []
    source = refresh_env("OVSX_PAT")
    if not source:
        return ["OVSX_PAT is not set (not in this terminal's environment"
                + (" nor in the Windows environment settings)" if os.name == "nt" else ")")]
    if source == "Windows registry":
        _note(plan, "OVSX_PAT read from the Windows environment settings")
    return []


def check_github(plan: Plan) -> list[str]:
    """gh is signed in; gh prints a masked token in its status, so only the exit code is used."""
    # Without gh the tools check already reports it; no second problem for the same cause.
    if not shutil.which("gh"):
        return []
    status = run(["gh", "auth", "status"], capture=True, label="checking the GitHub sign-in")
    return [] if status.returncode == 0 else ["GitHub CLI is not signed in"]


@dataclass(frozen=True)
class Check:
    """One preflight check and what the owner's three answers mean for it."""

    name: str
    run: Callable[[Plan], list[str]]
    # How to fix it, in one line the owner can act on.
    fix: str | Callable[[Plan], str]
    # What happens if the owner chooses Ignore.
    ignore_effect: str | Callable[[Plan], str]
    # Run on Ignore: switches off a target that cannot work without what is missing.
    on_ignore: Callable[[Plan], None] | None = None
    # The token variable a Retry re-reads (registry) and offers to take as a hidden paste.
    token: str = ""
    # True when the result depends on the version (or resume state) the version check
    # chose; the check runs again when a Retry of the version check changes them.
    uses_version: bool = False


def _skip(*attrs: str) -> Callable[[Plan], None]:
    """An on_ignore hook that sets *attrs* of *plan*, switching one target off."""
    def hook(plan: Plan) -> None:
        """Turn the target off so its step is skipped and listed as such."""
        for attr in attrs:
            setattr(plan, attr, True)
    return hook


CHECKS: tuple[Check, ...] = (
    Check("tools", check_tools,
          f"install the missing tool and put it on PATH (dev packages: npm ci in {EXTENSION})",
          "a later step that needs the missing tool fails and asks again"),
    # Runs before the git and sign-in checks: they need the version, tag and publisher it reads.
    Check("version and changelog", check_version,
          "add entries under the open CHANGELOG.md heading, or pass --version X.Y.Z (above package.json's)",
          "the version step refuses a bad version and asks again"),
    Check("branch", check_branch,
          f"git switch {RELEASE_BRANCH}",
          branch_ignore_effect),
    # Depends on the version check: a resumed release expects its own edits in the tree.
    Check("working tree", check_clean,
          "commit or stash them (git stash push -u), then press R",
          lambda plan: dirty_effect(plan.dirty_paths, [p.relative_to(REPO).as_posix() for p in RELEASE_FILES]),
          uses_version=True),
    Check("remote", check_remote,
          f"git pull --rebase {REMOTE} {RELEASE_BRANCH} (or fix the network), then press R",
          "the push may be refused; that step asks again"),
    Check("tag", check_tag,
          lambda plan: (f"if it is a leftover, delete it (git tag -d {plan.tag}; git push {REMOTE} "
                        f":refs/tags/{plan.tag}), or release another version with --version"),
          "the tag step keeps a tag that is on the release commit and asks again otherwise",
          uses_version=True),
    Check("Marketplace sign-in", check_marketplace,
          lambda plan: _token_fix("VSCE_PAT", f"run  npx {vsce_package()} login {plan.publisher}  in {EXTENSION}, "
                                              f"or get a token ({MARKETPLACE_TOKEN_HELP})"),
          "the VS Code Marketplace upload is skipped", _skip("skip_marketplace"), token="VSCE_PAT"),
    Check("Open VSX token", check_open_vsx,
          _token_fix("OVSX_PAT", f"create a token at {OPEN_VSX_TOKEN_URL}"),
          "the Open VSX upload is skipped", _skip("skip_open_vsx", "open_vsx_token_ignored"),
          token="OVSX_PAT"),
    Check("GitHub sign-in", check_github,
          "run  gh auth login  in another terminal, then press R",
          "the GitHub release is skipped", _skip("skip_github")),
)


def run_check(check: Check, plan: Plan) -> list[str]:
    """One check's problems; a crash (unreadable package.json, say) is a problem, not a stop.

    Fix (review): only OSError and ValueError were caught, so any other crash
    in the first preflight pass escaped the prompt and the summary as a
    traceback. Every Exception is now a problem the owner decides about;
    Ctrl+C (not an Exception) still reaches the caller, which aborts cleanly.
    """
    try:
        return check.run(plan)
    except Exception as error:  # noqa: BLE001 - any crash is a failure the owner decides about
        return [f"{check.name}: {type(error).__name__}: {error}"]


def preflight(plan: Plan, requested_version: str | None) -> dict[str, list[str]]:
    """Run every check once, fill *plan* and list every blocker; changes no file of the release.

    The one thing it may do is ``git pull --rebase`` when the branch is behind origin and the
    pull cannot conflict (``sync_with_remote``); a dry run needs the same, or it would fail on
    what a full run repairs.

    Returns each check's problems by name, so the entry script can offer
    Ignore, Retry or Abort per check after showing them all at once.
    """
    plan.requested = requested_version
    # Read first: the version check (resume state) and the Open VSX check both depend on it.
    plan.open_vsx_by_actions = workflow_handles_open_vsx()
    found = {check.name: run_check(check, plan) for check in CHECKS}
    plan.blockers = [problem for problems in found.values() for problem in problems]
    return found


def _check_git(plan: Plan) -> None:
    """Branch, clean tree, remote state and tag; adds blockers to *plan* (kept for callers of the old API)."""
    for check in (check_branch, check_clean, check_remote, check_tag):
        plan.blockers.extend(check(plan))


def _check_credentials(plan: Plan) -> None:
    """Marketplace, Open VSX and GitHub sign-in; adds plain blockers to *plan* (old API)."""
    for check in (check_marketplace, check_open_vsx, check_github):
        plan.blockers.extend(check(plan))


# --------------------------------------------------------------------------
# Steps 2-9
# --------------------------------------------------------------------------

def run_build(mode: str, tests: dict[str, str] | None = None, suites: list[str] | None = None) -> bool:
    """``build.py <mode> [suite ...]`` in a child process; True when it passed.

    With a publish log open, the child's output is piped: all of it goes to the
    log, test reports are replaced on the terminal by a progress bar,
    ``tests["skipped"]`` receives what was skipped and ``tests["slow"]`` why the
    tests ran below full speed. Without a log the output streams live. *suites* limits the test step (None: every suite).
    """
    # --no-prompt: the child inherits the console, so without it a failed step would be
    # asked about twice (by build.py, then by publish.py's question about the whole build).
    args = [sys.executable, "-B", str(BUILD), mode, *(suites or []), "--no-prompt"]
    log = publish_log.active()
    if log is None:
        return run(args).returncode == 0
    env = child_env()
    # The build, its tests and the packaging need no release token, and their whole output is
    # written to a file, so the tokens are not handed to them at all.
    for name in SECRET_ENV:
        env.pop(name, None)
    env.update({publish_log.QUIET_ENV: "1", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"})
    if term_color.enabled():
        env[publish_log.COLOR_ENV] = "1"
    log.line(f"--- build.py {mode}, {clock()} ---")
    view = publish_log.BuildView(log)
    code = publish_log.pump(args, str(REPO), env, view.line, view.redraw)
    view.finish(code == 0)
    if tests is not None:
        tests["skipped"] = view.tally.skip_note()
        tests["slow"] = view.tally.slow
    return code == 0


def apply_version(plan: Plan) -> list[str]:
    """Write the version into the manifest, the lock file and the changelog's open heading.

    Returns the repo-relative paths it changed. The heading becomes
    ``## [X.Y.Z] - date``; the extension's copy picks it up at package time.
    All three new texts are built and checked before the first one is written, so a
    ``ValueError`` leaves every file as it was.
    """
    pending: list[tuple[Path, str]] = []
    for path, occurrences in ((PACKAGE_JSON, 1), (PACKAGE_LOCK, 2)):
        text = set_json_version(path.read_text(encoding="utf-8"), plan.version, occurrences)
        data = json.loads(text)
        # The regex edit must have hit the fields npm reads, not a dependency's.
        found = [data.get("version"), data.get("packages", {}).get("", {}).get("version")][:occurrences]
        if any(v != plan.version for v in found):
            raise ValueError(f"{path.name}: version fields not where expected")
        pending.append((path, text))
    today = time.strftime("%Y-%m-%d")
    root_text = ROOT_CHANGELOG.read_text(encoding="utf-8")
    # Preflight required an open section; rename_unreleased raises if it has vanished since.
    renamed = rename_unreleased(root_text, f"## [{plan.version}] - {today}", plan.version)
    # Fix: a bare "## Unreleased" heading names no version, so build.py check cannot judge its
    # [log] link; only the renamed heading can, and a wrong link must stop the release here.
    problems = log_link_problems(renamed)
    if problems:
        raise ValueError("; ".join(problems))
    pending.append((ROOT_CHANGELOG, renamed))
    # Nothing is written until every edit has passed, so there is never a half-versioned tree.
    for path, text in pending:
        path.write_text(text, encoding="utf-8", newline="")
    return [path.relative_to(REPO).as_posix() for path, _ in pending]


def remove_stale_vsix(plan: Plan) -> None:
    """Delete a .vsix with this release's file name before packaging.

    Fix (review): a file left by an earlier package run carries the new
    version's name; if ``build.py package`` then failed to write a new one (or
    the version edit was ignored), the old file passed the "was it written"
    check and was uploaded. Removing it first means only this run's package
    can satisfy that check.
    """
    # Only an existing file needs removing; the message says what was removed.
    if plan.vsix.is_file():
        plan.vsix.unlink()
        print(f"  removed the earlier {plan.vsix.name} so only this run's package can be uploaded")


def package_problems(plan: Plan) -> list[str]:
    """What is wrong with the package of a full run: the version not applied, or no .vsix written."""
    problems = []
    applied = manifest_version()
    # Fix (review): with the version step ignored, the package carries the old version
    # under no matching file name, so the uploads would have nothing right to send.
    if applied != plan.version:
        problems.append(f"extension/package.json is at {applied or 'no version'}, not {plan.version}: "
                        "the version step did not apply, so this package is not the release")
    # build.py package names the file from package.json; after the version edit that is plan.vsix.
    if not plan.vsix.is_file():
        problems.append(f"build.py package did not write {plan.vsix.name}")
    return problems


# The steps that need this run's release package; without it none of them runs.
PACKAGE_GATED_STEPS = ("marketplace", "open vsx", "commit and push", "tag", "github release")
# The one thing to do about a blocked step, shown wherever a block is reported.
PACKAGE_BLOCK_FIX = "fix the package step, then run full again"


def release_package_problem(plan: Plan) -> str:
    """Why there is no release package to publish, commit or tag (``""`` when there is one).

    Fix (owner report): with a failed package step ignored, the run committed,
    pushed and tagged v0.6.2 with no .vsix. The package step must have passed in
    this run (so a stale .vsix never counts), and its file and version are read
    again now, in case they changed since.
    """
    # Ignored or never run: whatever file is on disk is not this run's package.
    if not plan.packaged:
        return f"the package step did not pass in this run, so there is no release {plan.vsix.name}"
    return "; ".join(package_problems(plan))


def _upload(result: subprocess.CompletedProcess[str], store: str, plan: Plan) -> bool:
    """Judge an upload: success, or a refusal only because the store already has this version."""
    print_captured(result)
    if result.returncode == 0:
        return True
    # A retry after a half-finished run re-uploads; the store's "already there" is the goal reached.
    if already_published((result.stdout or "") + "\n" + (result.stderr or ""), plan.publisher, plan.name,
                         plan.version):
        print(f"{store} already has {plan.name} {plan.version}; counted as done.")
        return True
    return False


def publish_marketplace(plan: Plan) -> bool:
    """Upload the .vsix to the VS Code Marketplace; vsce signs in from VSCE_PAT or its stored login.

    ``--skip-duplicate`` (listed by the locked vsce's ``publish --help``) makes
    vsce succeed when the Marketplace already has this version, so a rerun does
    not depend on the wording of its "already exists" error;
    ``already_published`` stays as the second line of defense.
    """
    result = run([shutil.which("node") or "node", str(VSCE), "publish", "--packagePath", str(plan.vsix),
                  "--skip-duplicate"], EXTENSION, capture=True, label="uploading to the VS Code Marketplace")
    done = _upload(result, "The Marketplace", plan)
    if not done:
        print(f"Marketplace upload failed. Publisher page: {MARKETPLACE_MANAGE_URL}{plan.publisher}")
    return done


def publish_open_vsx(plan: Plan) -> bool:
    """Upload the .vsix to Open VSX; ovsx reads OVSX_PAT from the environment (never a -p argument).

    Fix (review): ``npx --yes ovsx`` ran whatever ovsx release was newest that
    day; the release is now pinned (``OVSX_VERSION``), so its messages match
    what ``already_published`` expects.
    """
    npx = shutil.which("npx") or "npx"
    result = run([npx, "--yes", ovsx_package(), "publish", str(plan.vsix)], EXTENSION, capture=True,
                 label="uploading to Open VSX")
    return _upload(result, "Open VSX", plan)


def release_subject(plan: Plan) -> str:
    """The release commit's subject line; also how a retry recognizes a commit already made."""
    return release_subject_for(plan.version)


def commit_body(plan: Plan) -> str:
    """The release commit's body: the version edit and only the stores that really have this version.

    Fix (review): the body said "Published to" every store that was not
    switched off, so an upload that failed and was ignored was still recorded
    as published. It now names only ``plan.uploaded``.
    """
    stores = (" Published to " + " and ".join(plan.uploaded) + ".") if plan.uploaded \
        else " Not uploaded to a store."
    return (f"Set the extension version to {plan.version} and rename the Unreleased "
            f"changelog section to {plan.version}." + stores)


def commit_and_push(plan: Plan, changed: list[str]) -> bool:
    """Commit only the release files and push the current branch; safe to run again.

    Fix (owner report): ``git commit`` without paths committed the whole index,
    so a file staged before the run rode along in the release commit; the
    paths are now named on the commit itself. A retry after a failed push finds
    the release commit at HEAD and only pushes again. The current branch is
    pushed (not always ``main``) so an ignored branch check still pushes the
    commit it made.

    Fix (review): with no version edits listed (an ignored version step, or a
    rerun after a partial release) the commit step failed before looking for
    the release commit already at HEAD; HEAD is now checked first. A detached
    HEAD is refused before anything is committed, since ``current_branch()``
    returns the literal ``HEAD`` there and the push would have created a remote
    branch named ``HEAD``.
    """
    branch = current_branch()
    # No branch checked out: nothing can be pushed to a real branch, so nothing is committed either.
    if branch == "HEAD" or not branch:
        print(f"no branch is checked out (detached HEAD); the push is refused. Fix: git switch {RELEASE_BRANCH}")
        return False
    pending = git("status", "--porcelain", "--", *changed).stdout.strip() if changed else ""
    # Fix (review): with HEAD already the release commit, pending edits to the release files
    # made a second commit with the same subject; the tag then landed on that second commit
    # while the uploaded .vsix was built from the first. Refused instead: the step fails and
    # the owner gets Ignore, Retry or Abort with the reason.
    if pending and head_subject() == release_subject(plan):
        print(f"HEAD is already the release commit ({release_subject(plan)}), but the release files "
              f"changed after it:\n{pending}\n"
              "a second release commit would not match the .vsix already built. Fix: stash the edits "
              f'(git -C "{REPO}" stash push -- {" ".join(changed)}) or undo them '
              f'(git -C "{REPO}" checkout -- {" ".join(changed)}), then press R')
        return False
    if pending:
        if git("add", "--", *changed).returncode != 0:
            print("git add failed")
            return False
        # The paths after "--" limit the commit to these files, whatever else is staged.
        commit = git("commit", "-m", release_subject(plan), "-m", commit_body(plan), "--", *changed)
        print_captured(commit)
        if commit.returncode != 0:
            return False
    elif head_subject() == release_subject(plan):
        # Already committed by an earlier attempt or run; only the push is left.
        print(f"the release commit is already made ({release_subject(plan)}); pushing it")
    elif not changed:
        # Release files were already updated prior to this run, so `changed` is empty even though
        # HEAD is not yet the release commit; stage existing RELEASE_FILES to create it now.
        targets = [p.relative_to(REPO).as_posix() for p in RELEASE_FILES if p.is_file()]
        if not targets:
            print("nothing to commit: no release files exist on disk")
            return False
        if git("add", "--", *targets).returncode != 0:
            print("git add failed")
            return False
        commit = git("commit", "-m", release_subject(plan), "-m", commit_body(plan), "--", *targets)
        print_captured(commit)
        if commit.returncode != 0:
            return False
    else:
        # Stage existing RELEASE_FILES alongside `changed` so already-current release manifests/logs
        # are still included in the release commit even when no diff is reported against HEAD.
        targets = sorted({*changed, *(p.relative_to(REPO).as_posix() for p in RELEASE_FILES if p.is_file())})
        if git("add", "--", *targets).returncode != 0:
            print("git add failed")
            return False
        commit = git("commit", "-m", release_subject(plan), "-m", commit_body(plan), "--", *targets)
        print_captured(commit)
        if commit.returncode != 0:
            return False
    # HEAD is the release commit here (just made, or found above): remember it so the tag and the
    # GitHub release name it even if another session commits before they run.
    plan.release_sha = git("rev-parse", "HEAD").stdout.strip()
    push = git("push", REMOTE, f"HEAD:refs/heads/{branch}", label=f"pushing to {REMOTE}")
    print_captured(push)
    return push.returncode == 0


RELEASE_COMMIT_SEARCH = 200


def release_commit(plan: Plan) -> str:
    """The hash of this version's release commit (``""`` when there is none on this branch).

    Fix (v0.6.5 was tagged but its GitHub release was skipped with "HEAD is not the release
    commit (release: v0.6.5)"): another session committed on main between the push and the tag
    step, and every later step compared against HEAD. The commit is found by its subject among
    the recent commits instead, and remembered in the plan.
    """
    if plan.release_sha:
        return plan.release_sha
    subject = release_subject(plan)
    # The common case: HEAD is the release commit.
    if head_subject() == subject:
        plan.release_sha = git("rev-parse", "HEAD").stdout.strip()
        return plan.release_sha
    # HEAD moved on: the newest recent commit with exactly this subject.
    listing = git("log", "-n", str(RELEASE_COMMIT_SEARCH), "--format=%H%x09%s").stdout.splitlines()
    for line in listing:
        sha, _tab, found = line.partition("\t")
        if found == subject and sha:
            plan.release_sha = sha
            return sha
    return ""


def release_head_problem(plan: Plan) -> str:
    """Why the tag and GitHub release must not run now (``""`` when HEAD is the pushed release commit).

    Fix (review): when the version or commit step failed and was ignored, the
    tag (and ``gh release create``, which makes a missing tag itself) were
    still made from whatever HEAD was. Both now run only on the release
    commit, and only once it is on the remote branch.
    """
    try:
        # The release commit must exist on this branch, or the tag would name other code. HEAD may
        # be past it (another session committed since); the tag then still names the release commit.
        commit = release_commit(plan)
        if not commit:
            return f"HEAD is not the release commit ({release_subject(plan)}) and no recent commit is"
        branch = current_branch()
        # A detached HEAD has no remote branch to be pushed to.
        if branch == "HEAD" or not branch:
            return "no branch is checked out, so the release commit is not pushed"
        # Asked of the remote itself; the local remote-tracking ref can be missing or stale.
        pushed = pushed_problem(branch, commit)
        if pushed:
            return pushed
    except OSError as error:
        # git could not be started: the state is unknown, so nothing is tagged.
        return f"git state could not be read ({error})"
    return ""


def _remote_tag_commit(tag: str) -> str | None:
    """The commit *tag* points at on the remote; ``""`` when absent, None when the remote cannot be read."""
    listing = git("ls-remote", "--tags", REMOTE, f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}",
                  label="checking remote tags")
    if listing.returncode != 0:
        return None
    lines = dict(reversed(line.split("\t", 1)) for line in listing.stdout.splitlines() if "\t" in line)
    # An annotated tag lists its peeled commit as "^{}"; a lightweight tag only itself.
    return lines.get(f"refs/tags/{tag}^{{}}") or lines.get(f"refs/tags/{tag}", "")


def tag_and_push(plan: Plan) -> bool:
    """Create the annotated tag on the release commit and push it; safe to run again.

    A tag already on HEAD (local or remote) is kept, so a retry after a failed
    push does not fail on "already exists". A tag on another commit is refused
    with the reason: moving a published tag is the owner's call.
    """
    # The release commit itself, not HEAD: HEAD may have moved on since the push (see release_commit).
    head = release_commit(plan) or git("rev-parse", "HEAD").stdout.strip()
    local = git("rev-parse", "-q", "--verify", f"refs/tags/{plan.tag}^{{commit}}").stdout.strip()
    # A leftover tag on another commit would publish the wrong code under this version.
    if local and local != head:
        print(f"tag {plan.tag} exists on {local[:10]}, not on the release commit {head[:10]}; "
              f"delete it with: git tag -d {plan.tag}")
        return False
    if not local:
        created = git("tag", "-a", plan.tag, "-m", f"Release {plan.tag}", head)
        print_captured(created)
        if created.returncode != 0:
            return False
    else:
        print(f"tag {plan.tag} is already on the release commit")
    remote = _remote_tag_commit(plan.tag)
    if remote == head:
        print(f"tag {plan.tag} is already on {REMOTE}")
        return True
    # A remote tag on another commit is refused for the same reason as a local one.
    if remote:
        print(f"tag {plan.tag} on {REMOTE} points at {remote[:10]}, not {head[:10]}")
        return False
    pushed = git("push", REMOTE, f"refs/tags/{plan.tag}", label=f"pushing {plan.tag}")
    print_captured(pushed)
    return pushed.returncode == 0


def release_notes(version: str) -> str:
    """The CHANGELOG.md section of *version* (after the rename), for the GitHub release."""
    text = ROOT_CHANGELOG.read_text(encoding="utf-8")
    match = re.search(rf"^## \[?{re.escape(version)}\]?.*$", text, re.MULTILINE)
    # Missing means apply_version did not run; the release still gets a line.
    if not match:
        return f"Release v{version}."
    # The same section reading as the open section, so the "---" separator stays out of the notes.
    return _section_body(text[match.end():])


def gh_supports_verify_tag() -> bool:
    """Whether the installed gh's ``release create`` has ``--verify-tag`` (read from its own help).

    Older gh releases lack the flag and would refuse the whole command as an
    unknown flag; reading the help (no network, nothing changed) lets the step
    fall back to checking the remote tag itself.
    """
    shown = run(["gh", "release", "create", "--help"], capture=True)
    return "--verify-tag" in (shown.stdout or "") + (shown.stderr or "")


def _unverified_tag_problem(plan: Plan) -> str:
    """Without ``--verify-tag``: why the release must not be created (``""`` when the remote tag is on HEAD)."""
    head = release_commit(plan) or git("rev-parse", "HEAD").stdout.strip()
    remote = _remote_tag_commit(plan.tag)
    # Unreadable remote: gh might create the tag elsewhere, so nothing is created.
    if remote is None:
        return (f"this gh has no --verify-tag and {REMOTE} could not be read; the release is not created, "
                f"so gh cannot make tag {plan.tag} on another commit")
    if not head or remote != head:
        return (f"this gh has no --verify-tag and tag {plan.tag} is not on {REMOTE} at the release commit; "
                "the release is not created, so gh cannot make the tag on another commit (or update gh)")
    return ""


def github_release(plan: Plan) -> bool:
    """Create the GitHub release with the changelog section as notes and the .vsix attached; safe to run again.

    An existing release (an earlier attempt that got that far) is kept, like
    the siblings' ``gh release view`` check, instead of failing on "already
    exists". Fix (review): the .vsix was uploaded again with ``--clobber``
    even when the release already had it; a file of that name is now kept and
    only a missing one is attached.
    """
    assets = github_release_assets(plan.tag)
    # The release is already there: make sure the .vsix is attached, nothing else.
    if assets is not None:
        if plan.vsix.name in assets:
            print(f"GitHub release {plan.tag} already has {plan.vsix.name}; kept")
            return True
        print(f"GitHub release {plan.tag} already exists; attaching {plan.vsix.name}")
        upload = run(["gh", "release", "upload", plan.tag, str(plan.vsix), "--clobber"], capture=True,
                     label="uploading the .vsix to GitHub")
        print_captured(upload)
        return upload.returncode == 0
    verify = gh_supports_verify_tag()
    # Older gh has no --verify-tag; without it gh would make a missing tag itself on the remote
    # default branch's head, so the tag is confirmed on the remote at the release commit first.
    if not verify:
        refusal = _unverified_tag_problem(plan)
        if refusal:
            print(refusal)
            return False
    # A notes file, not --notes: a long section overflows the Windows command line.
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as notes:
        notes.write(release_notes(plan.version))
    try:
        # --verify-tag: gh would otherwise create a missing tag itself, on the remote default
        # branch's head, which need not be the release commit.
        result = run(["gh", "release", "create", plan.tag, *(["--verify-tag"] if verify else []),
                      "--title", plan.tag, "--notes-file", notes.name, str(plan.vsix)], capture=True,
                     label="creating the GitHub release")
    finally:
        Path(notes.name).unlink(missing_ok=True)
    print_captured(result)
    # A newly published release is the event that starts the Open VSX workflow; attaching a
    # file to an existing release (above) raises no such event.
    plan.release_created = result.returncode == 0
    return plan.release_created


def open_vsx_follow_up(plan: Plan) -> str:
    """What to say about Open VSX after a run that leaves it to the workflow (``""`` otherwise).

    Never says published: this run does not see the workflow's result. The
    command that starts the workflow by hand is offered only when the GitHub
    release is there: without a release or tag it could only fail.
    """
    if not plan.open_vsx_by_actions:
        return ""
    if plan.release_created:
        return f"Open VSX: handled by GitHub Actions, not confirmed by this run. Check {WORKFLOW_URL}"
    # Read from GitHub: an earlier run may have made the release. None also covers "gh cannot say".
    if github_release_assets(plan.tag) is None:
        return (f"Open VSX: not started; no GitHub release {plan.tag} was found. "
                "A full run that creates the release starts the workflow.")
    return ("Open VSX: this run published no new GitHub release, so it did not start the workflow. "
            f"Once release {plan.tag} has {plan.vsix.name}: gh workflow run release.yml -f tag={plan.tag}")


# How long and how often the release is watched after the GitHub release starts the workflow.
WATCH_CAP_SECONDS = 600
WATCH_INTERVAL_SECONDS = 30


def _gh_json(args: list[str], runner: Callable) -> object | None:
    """Run ``gh`` with *args* and return its parsed JSON; None on any failure.

    One place for the failure handling so every poll treats a hiccup (network, rate limit,
    bad output) as "no answer this time" and the loop simply asks again.
    """
    try:
        result = runner(["gh", *args])
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    try:
        return json.loads(result.stdout or "")
    except ValueError:
        return None


def _failed_step(view: object) -> str:
    """``job / step`` of the first failed step in a ``gh run view --json jobs`` answer, else ``""``."""
    jobs = view.get("jobs") if isinstance(view, dict) else None
    for job in jobs if isinstance(jobs, list) else []:
        if not isinstance(job, dict) or job.get("conclusion") != "failure":
            continue
        # Name the step when gh lists one; a job that failed before any step still names the job.
        for step in job.get("steps") or []:
            if isinstance(step, dict) and step.get("conclusion") == "failure":
                return f"{job.get('name', '?')} / {step.get('name', '?')}"
        return str(job.get("name", "?"))
    return ""


def _mss(seconds: float) -> str:
    """Elapsed time as m:ss (``3:05``) for the watch's progress lines."""
    seconds = int(seconds)
    return f"{seconds // 60}:{seconds % 60:02d}"


def watch_release_run(plan: Plan, *, runner: Callable | None = None, sleep: Callable = time.sleep,
                      clock_fn: Callable[[], float] = time.monotonic, opener: Callable = urllib.request.urlopen,
                      out: Callable[[str], None] = print, cap: int = WATCH_CAP_SECONDS,
                      interval: int = WATCH_INTERVAL_SECONDS) -> str:
    """Watch the release.yml run for ``plan.tag`` and return the final Open VSX status line.

    Polls ``gh run list`` / ``gh run view`` every *interval* seconds for at most *cap* seconds,
    printing ``check N of M`` with the elapsed m:ss each time. Never blocks past the cap, and
    Ctrl+C ends the watch cleanly with a status line. Every dependency is a parameter so tests
    run with no gh, no network and no real sleeping. When gh is missing or not signed in, the
    old pointer line is returned unchanged.
    """
    pointer = open_vsx_follow_up(plan)
    if runner is None:
        # Captured text output; stdin closed and prompts off so a hidden question cannot hang the watch.
        def runner(args: list[str]) -> subprocess.CompletedProcess[str]:
            return subprocess.run(args, cwd=str(REPO), env={**child_env(), "GH_PROMPT_DISABLED": "1"},
                                  check=False, text=True, encoding="utf-8", errors="replace",
                                  capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    # gh missing or signed out: nothing can be watched, so say why and keep the pointer.
    try:
        auth = runner(["gh", "auth", "status"])
    except FileNotFoundError:
        return f"GitHub CLI (gh) is not installed, so the Open VSX run was not watched. {pointer}"
    except (OSError, subprocess.SubprocessError):
        return f"GitHub CLI (gh) could not be run, so the Open VSX run was not watched. {pointer}"
    if auth.returncode != 0:
        return f"GitHub CLI (gh) is not signed in (gh auth login), so the Open VSX run was not watched. {pointer}"

    total = max(1, cap // interval)
    started = clock_fn()
    out(f"[publish] Watching {RELEASE_WORKFLOW} for {plan.tag} (up to {_mss(cap)}; Ctrl+C stops the watch).")
    run_id: object = None
    run_url = WORKFLOW_URL
    try:
        for check in range(1, total + 1):
            listing = _gh_json(["run", "list", "--workflow", "release.yml", "--limit", "20", "--json",
                                "databaseId,headBranch,status,conclusion,url"], runner)
            # A release-event run carries the tag as its head branch; other runs are not ours.
            mine = [r for r in listing if isinstance(r, dict) and r.get("headBranch") == plan.tag]                 if isinstance(listing, list) else []
            state = "run not started yet"
            if mine:
                run_id, run_url = mine[0].get("databaseId"), mine[0].get("url") or WORKFLOW_URL
                view = _gh_json(["run", "view", str(run_id), "--json", "status,conclusion,url,jobs"], runner)
                if isinstance(view, dict):
                    run_url = view.get("url") or run_url
                    if view.get("status") == "completed":
                        if view.get("conclusion") == "success":
                            return _confirmed_line(plan, run_url, opener)
                        failed = _failed_step(view)
                        return (f"Open VSX NOT confirmed: the release run {view.get('conclusion') or 'failed'}"
                                + (f" at {failed}" if failed else "") + f". Run: {run_url} "
                                f"Fix the cause, then: gh run rerun {run_id} --failed")
                    state = f"run {view.get('status') or 'in progress'}"
            out(f"[publish] Open VSX check {check} of {total}, {_mss(clock_fn() - started)} elapsed "
                f"(at {clock()}): {state}")
            # No sleep after the last check: the cap is reached right then.
            if check < total:
                sleep(interval)
    except KeyboardInterrupt:
        # Ctrl+C ends the watch, not the verdict: the workflow keeps running on GitHub.
        return f"Open VSX watch stopped by Ctrl+C; the run may still finish. {run_url}"
    if run_id is None:
        return (f"Open VSX NOT confirmed: no release.yml run for {plan.tag} started within {_mss(cap)}. "
                f"Check {WORKFLOW_URL} or start it: gh workflow run release.yml -f tag={plan.tag}")
    return f"Open VSX NOT confirmed: the release run is still running after {_mss(cap)}. Run: {run_url}"


def _confirmed_line(plan: Plan, run_url: str, opener: Callable) -> str:
    """The success line; adds the Open VSX listing check (one cheap GET) to say what it found."""
    listed = open_vsx_has_version(plan.publisher, plan.name, plan.version, opener)
    # The run passed, so a failed or unknown listing read is reported, not treated as a failure.
    if listed is True:
        return f"Open VSX confirmed: the release run succeeded and {plan.version} is listed. {run_url}"
    if listed is False:
        return (f"Open VSX: the release run succeeded but {plan.version} is not listed yet; "
                f"recheck open-vsx.org shortly. {run_url}")
    return f"Open VSX confirmed by the release run (the listing could not be read). {run_url}"


def cd_command(folder: Path | str, windows: bool | None = None) -> str:
    """The command that changes into *folder*, for this platform's shell.

    *windows* defaults to the running platform; it is a parameter so both forms can be tested.
    """
    windows = os.name == "nt" if windows is None else windows
    # cmd needs /d to change drive as well, and takes double quotes.
    if windows:
        return f'cd /d "{folder}"'
    # POSIX shells reject /d; shlex quotes spaces, "$" and quotes so nothing expands.
    return f"cd {shlex.quote(str(folder))}"


def step_commands(plan: Plan) -> dict[str, str]:
    """The command line of each step from the Marketplace on, as a person would type it.

    Shown by the dry run ("would run") and after a failure ("to finish by
    hand"). No token appears: vsce, ovsx and gh read their own sign-in.
    """
    node_vsce = f'node "{VSCE}"'
    # Both uploads run from extension/, as publish_marketplace and publish_open_vsx do.
    enter = cd_command(EXTENSION)
    files = " ".join(p.relative_to(REPO).as_posix() for p in RELEASE_FILES)
    return {
        # The same flags and pinned releases as the uploads themselves.
        "marketplace": f'{enter} && {node_vsce} publish --packagePath "{plan.vsix}" --skip-duplicate',
        "open vsx": f'{enter} && npx --yes {ovsx_package()} publish "{plan.vsix}"',
        # The paths after "--" keep anything else that is staged out of the release commit.
        "commit and push": (f'git -C "{REPO}" add -- {files}'
                            # Fix (review): the subject was a second copy of the literal; it now
                            # comes from release_subject, the text a rerun looks for.
                            f' && git -C "{REPO}" commit -m "{release_subject(plan)}" -- {files}'
                            f' && git -C "{REPO}" push {REMOTE} HEAD'),
        "tag": f'git -C "{REPO}" tag -a {plan.tag} -m "Release {plan.tag}" && git -C "{REPO}" push {REMOTE} {plan.tag}',
        # --verify-tag so a hand-run release never creates the tag on another commit. Printed for a
        # current gh; with an older gh (no such flag) drop it only after checking the remote tag.
        "github release": (f'gh release create {plan.tag} --verify-tag --title {plan.tag} '
                           f'--notes-file <notes.md> "{plan.vsix}"'),
    }


def remaining_commands(plan: Plan, from_step: str) -> list[str]:
    """Commands that finish a release by hand from *from_step* on (printed after a failure)."""
    commands = step_commands(plan)
    # A target the run left out (flag or ignored sign-in) is not listed.
    names = [s for s in STEPS[STEPS.index(from_step):] if s in commands and not skip_reason(plan, s)]
    return [commands[s] for s in names]


def skip_reason(plan: Plan, step: str) -> str:
    """Why *step* is left out of this run (``""`` when it runs): flag, ignored sign-in or workflow."""
    # The workflow owns Open VSX: the local upload never runs, and the reason says what will.
    if step == "open vsx" and plan.open_vsx_by_actions:
        if plan.skip_github:
            return "not published: the release workflow needs the GitHub release, which is skipped"
        if plan.skip_open_vsx:
            return "--skip-open-vsx does not stop the release workflow on a new GitHub release"
        return "handled by GitHub Actions after the GitHub release; not published by this run"
    if step == "marketplace" and plan.skip_marketplace:
        return "Marketplace sign-in ignored"
    # The flag and an ignored missing token both set skip_open_vsx; the reason tells them apart.
    if step == "open vsx" and plan.skip_open_vsx:
        return "Open VSX token ignored" if plan.open_vsx_token_ignored else "--skip-open-vsx"
    if step == "github release" and plan.skip_github:
        return "GitHub sign-in ignored"
    return ""

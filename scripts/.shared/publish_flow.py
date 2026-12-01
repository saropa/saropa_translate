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
    2 checks/tests   ``build.py full``
    3 version        package.json, package-lock.json, the CHANGELOG.md open heading
    4 package        ``build.py package`` (compile, tests, .vsix content check, every
                     relative require resolves, and the .vsix activates in a throwaway
                     VS Code; a failure stops the run before any upload)
    5 marketplace    ``vsce publish --packagePath <vsix>``
    6 open vsx       ``ovsx publish <vsix>`` (or skipped by flag)
    7 commit, push   the three release files, by explicit path
    8 tag            annotated ``v<version>``, pushed
    9 release        GitHub release with the changelog section and the .vsix

The stores come before the commit on purpose: when an upload fails, nothing
is pushed and the version edits are undone with one ``git checkout``.

Changelog: the root CHANGELOG.md is the only one edited. ``extension/CHANGELOG.md``
is a git-ignored copy that ``vscode:prepublish`` (``extension/tools/changelog.js``)
writes during ``build.py package``, so step 4 ships the heading step 3 wrote.

Tokens: only their presence is read (``VSCE_PAT``, ``OVSX_PAT``); the value is
never printed, logged or passed on a command line (vsce and ovsx read the
environment themselves). Child output is printed through ``redact``.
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
from dataclasses import dataclass, field
from pathlib import Path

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
# Files the release commit holds; committed by explicit path, never "git add -A".
# The generated extension/CHANGELOG.md is git-ignored, so it is not one of them.
RELEASE_FILES = (PACKAGE_JSON, PACKAGE_LOCK, ROOT_CHANGELOG)

# Token variables whose values must never reach the console.
SECRET_ENV = ("VSCE_PAT", "OVSX_PAT", "GH_TOKEN", "GITHUB_TOKEN")
MARKETPLACE_MANAGE_URL = "https://marketplace.visualstudio.com/manage/publishers/"
MARKETPLACE_TOKEN_HELP = "https://code.visualstudio.com/api/working-with-extensions/publishing-extension#get-a-personal-access-token"
OPEN_VSX_TOKEN_URL = "https://open-vsx.org/user-settings/tokens"

# Step names in run order; progress lines and the summary read them from here.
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
    """*text* with the value of every token variable replaced by ``***``."""
    env = os.environ if env is None else env
    for name in SECRET_ENV:
        value = env.get(name, "")
        # Very short values would mask ordinary words; real tokens are long.
        if len(value) >= 8:
            text = text.replace(value, "***")
    return text


def clock(moment: float | None = None) -> str:
    """Local time as a 12-hour clock with minutes, e.g. ``2:14 PM``."""
    return time.strftime("%I:%M %p", time.localtime(moment)).lstrip("0")


def elapsed(seconds: float) -> str:
    """Elapsed time as ``45s``, ``3m 05s`` or ``1h 02m``."""
    seconds = int(seconds)
    # Three ranges so short steps stay short and long runs stay readable.
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60:02d}s"
    return f"{seconds // 3600}h {seconds % 3600 // 60:02d}m"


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


def run(args: list[str], cwd: Path = REPO, *, capture: bool = False) -> subprocess.CompletedProcess[str]:
    """Run one command; captured output comes back as text, uncaptured output streams live.

    Live output is fine for build.py, git and gh: none of them prints a token.
    The store uploads are captured and printed through ``redact`` by the caller.
    """
    return subprocess.run(args, cwd=str(cwd), env=child_env(), check=False, text=True,
                          encoding="utf-8", errors="replace", capture_output=capture)


def git(*args: str) -> subprocess.CompletedProcess[str]:
    """``git -C <repo> <args>`` with captured output."""
    return run(["git", "-C", str(REPO), *args], capture=True)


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
    # Problems that stop a full run (a dry run lists them and goes on).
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
    result = run([shutil.which("node") or "node", str(VSCE), "verify-pat", publisher], EXTENSION, capture=True)
    if result.returncode != 0:
        return ""
    # Presence only; the value is never read into a string that is printed.
    return "VSCE_PAT" if os.environ.get("VSCE_PAT", "").strip() else "stored vsce login"


def preflight(plan: Plan, requested_version: str | None) -> None:
    """Fill *plan* and list every blocker; never changes a file."""
    # Tools first: without them the later checks cannot run.
    for tool in ("git", "node", "npm", "gh"):
        if not shutil.which(tool):
            plan.blockers.append(f"{tool} is not on PATH")
    if not VSCE.is_file():
        plan.blockers.append(f"dev packages missing: run npm ci in {EXTENSION}")
    # The package step starts the built .vsix once in a throwaway VS Code before any upload;
    # without VS Code's command it would fail after the version edits, so it is a blocker here.
    if not (shutil.which("code.cmd") or shutil.which("code")):
        plan.blockers.append("VS Code's 'code' command is not on PATH (the package step starts the .vsix once)")

    manifest = read_manifest()
    plan.publisher, plan.name = manifest.get("publisher", ""), manifest.get("name", "")
    plan.current_version = manifest.get("version", "")
    # vsce needs both to address the store listing.
    if not plan.publisher or not plan.name:
        plan.blockers.append("extension/package.json has no publisher or name")
    root_text = ROOT_CHANGELOG.read_text(encoding="utf-8")
    planned = unreleased_version(root_text)

    # Version: the one asked for, else the open heading's planned number, else one patch
    # above every recorded version.
    plan.version = requested_version or planned or next_version(plan.current_version, [root_text])
    if not parse_version(plan.version):
        plan.blockers.append(f"version {plan.version!r} is not X.Y.Z")
    elif not is_newer(plan.version, plan.current_version):
        plan.blockers.append(f"version {plan.version} is not above package.json's {plan.current_version}")
    # The one changelog ships in the .vsix (as a generated copy); its open section is the release notes.
    if not unreleased_body(root_text):
        plan.blockers.append("CHANGELOG.md has no Unreleased section with entries")
    if plan.version in changelog_versions(root_text):
        plan.blockers.append(f"CHANGELOG.md already has a section for {plan.version}")
    # A heading that plans another number would publish notes under the wrong version.
    if planned and planned != plan.version:
        plan.blockers.append(f"CHANGELOG.md's open heading plans {planned}, not {plan.version}")

    _check_git(plan)
    _check_credentials(plan)


def _check_git(plan: Plan) -> None:
    """Branch, clean tree, remote state and tag; adds blockers to *plan*."""
    branch = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    # A release from a side branch would tag a commit main does not have.
    if branch != RELEASE_BRANCH:
        plan.blockers.append(f"on branch {branch!r}; releases are cut from {RELEASE_BRANCH}")
    dirty = [line for line in git("status", "--porcelain").stdout.splitlines() if line.strip()]
    # Uncommitted files would either ship unrecorded or be swept into the release commit.
    if dirty:
        plan.blockers.append(f"{len(dirty)} uncommitted change(s); commit or stash them first")
    # Branch only, no --tags: a rewritten remote tag would make the fetch fail;
    # the remote tag is checked with ls-remote below instead.
    fetch = git("fetch", "--quiet", REMOTE, RELEASE_BRANCH)
    if fetch.returncode != 0:
        plan.blockers.append(f"git fetch {REMOTE} failed: {redact(fetch.stderr.strip())}")
    else:
        counts = git("rev-list", "--left-right", "--count", f"HEAD...{REMOTE}/{RELEASE_BRANCH}").stdout.split()
        # Behind or diverged: the push of the release commit would be refused.
        if len(counts) == 2 and counts[1] != "0":
            plan.blockers.append(f"{RELEASE_BRANCH} is {counts[1]} commit(s) behind {REMOTE}; pull first")
        elif len(counts) == 2 and counts[0] != "0":
            plan.notes.append(f"{counts[0]} local commit(s) will be pushed with the release commit")
    tag = f"v{plan.version}"
    # An existing tag means this version was released (or half released) before.
    if git("tag", "-l", tag).stdout.strip():
        plan.blockers.append(f"tag {tag} already exists locally")
    if git("ls-remote", "--tags", REMOTE, tag).stdout.strip():
        plan.blockers.append(f"tag {tag} already exists on {REMOTE}")


def _check_credentials(plan: Plan) -> None:
    """Marketplace, Open VSX and GitHub sign-in; adds plain blockers to *plan*."""
    plan.marketplace_auth = marketplace_credential(plan.publisher)
    if not plan.marketplace_auth:
        plan.blockers.append(
            f"no VS Code Marketplace sign-in for publisher '{plan.publisher}': set VSCE_PAT or run "
            f"\"npx @vscode/vsce login {plan.publisher}\" in {EXTENSION} (token help: {MARKETPLACE_TOKEN_HELP})")
    # Open VSX takes its token from the environment only.
    if plan.skip_open_vsx:
        plan.notes.append("Open VSX skipped (--skip-open-vsx)")
    elif not os.environ.get("OVSX_PAT", "").strip():
        plan.blockers.append(
            f"OVSX_PAT is not set: create a token at {OPEN_VSX_TOKEN_URL} and set OVSX_PAT, "
            "or pass --skip-open-vsx")
    # gh prints a masked token in its status; only the exit code is used.
    if shutil.which("gh") and run(["gh", "auth", "status"], capture=True).returncode != 0:
        plan.blockers.append("GitHub CLI is not signed in: run gh auth login")


# --------------------------------------------------------------------------
# Steps 2-9
# --------------------------------------------------------------------------

def run_build(mode: str) -> bool:
    """``build.py <mode>`` in a child process; its own output and summary stream live."""
    return run([sys.executable, "-B", str(BUILD), mode]).returncode == 0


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


def publish_marketplace(plan: Plan) -> bool:
    """Upload the .vsix to the VS Code Marketplace; vsce signs in from VSCE_PAT or its stored login."""
    result = run([shutil.which("node") or "node", str(VSCE), "publish", "--packagePath", str(plan.vsix)],
                 EXTENSION, capture=True)
    print_captured(result)
    if result.returncode != 0:
        print(f"Marketplace upload failed. Publisher page: {MARKETPLACE_MANAGE_URL}{plan.publisher}")
    return result.returncode == 0


def publish_open_vsx(plan: Plan) -> bool:
    """Upload the .vsix to Open VSX; ovsx reads OVSX_PAT from the environment (never a -p argument)."""
    npx = shutil.which("npx") or "npx"
    result = run([npx, "--yes", "ovsx", "publish", str(plan.vsix)], EXTENSION, capture=True)
    print_captured(result)
    return result.returncode == 0


def commit_and_push(plan: Plan, changed: list[str]) -> bool:
    """Commit the release files by explicit path and push the branch."""
    if git("add", "--", *changed).returncode != 0:
        print("git add failed")
        return False
    commit = git("commit", "-m", f"release: v{plan.version}", "-m",
                 f"Set the extension version to {plan.version} and rename the Unreleased "
                 f"changelog section to {plan.version}. Published to the VS Code Marketplace"
                 + ("" if plan.skip_open_vsx else " and Open VSX") + ".")
    print_captured(commit)
    if commit.returncode != 0:
        return False
    push = git("push", REMOTE, RELEASE_BRANCH)
    print_captured(push)
    return push.returncode == 0


def tag_and_push(plan: Plan) -> bool:
    """Create the annotated tag on the release commit and push it."""
    created = git("tag", "-a", plan.tag, "-m", f"Release {plan.tag}")
    print_captured(created)
    if created.returncode != 0:
        return False
    pushed = git("push", REMOTE, plan.tag)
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


def github_release(plan: Plan) -> bool:
    """Create the GitHub release with the changelog section as notes and the .vsix attached."""
    # A notes file, not --notes: a long section overflows the Windows command line.
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as notes:
        notes.write(release_notes(plan.version))
    try:
        result = run(["gh", "release", "create", plan.tag, "--title", plan.tag,
                      "--notes-file", notes.name, str(plan.vsix)], capture=True)
    finally:
        Path(notes.name).unlink(missing_ok=True)
    print_captured(result)
    return result.returncode == 0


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
    return {
        "marketplace": f'{enter} && {node_vsce} publish --packagePath "{plan.vsix}"',
        "open vsx": f'{enter} && npx --yes ovsx publish "{plan.vsix}"',
        "commit and push": (f'git -C "{REPO}" add -- {" ".join(p.relative_to(REPO).as_posix() for p in RELEASE_FILES)}'
                            f' && git -C "{REPO}" commit -m "release: {plan.tag}" && git -C "{REPO}" push {REMOTE} {RELEASE_BRANCH}'),
        "tag": f'git -C "{REPO}" tag -a {plan.tag} -m "Release {plan.tag}" && git -C "{REPO}" push {REMOTE} {plan.tag}',
        "github release": f'gh release create {plan.tag} --title {plan.tag} --notes-file <notes.md> "{plan.vsix}"',
    }


def remaining_commands(plan: Plan, from_step: str) -> list[str]:
    """Commands that finish a release by hand from *from_step* on (printed after a failure)."""
    commands = step_commands(plan)
    # Open VSX is not listed when the run was told to leave it out.
    names = [s for s in STEPS[STEPS.index(from_step):] if s in commands
             and not (s == "open vsx" and plan.skip_open_vsx)]
    return [commands[s] for s in names]

"""Where the i18n pipeline reads and writes, and the gates in front of it.

In saropa_lints every module derived its target from its own location
(``EXT = Path(__file__).parent.parent`` = the lints ``extension/`` folder).
Copied into saropa_translate that derivation would point at this repo's
``scripts/`` folder, which holds no catalogs, so every location is now
resolved here, from one place:

* ``SAROPA_TRANSLATE_TARGET`` names the consumer's extension root: the folder
  holding ``package.nls.json`` and ``src/i18n/locales/en.json``. When it is
  unset, modules fall back to ``UNSET_TARGET`` inside this repo (git-ignored,
  never created by this module), so importing a module, as the unit tests do,
  touches no other project.
* ``require_target()`` is what an entry point calls before reading or writing.
  It fails loudly when the target is unset, missing, or inside a protected
  project. saropa_lints is always protected: this repo must never write into
  it. ``SAROPA_TRANSLATE_PROTECTED`` adds more roots (``os.pathsep``-separated).
* ``require_owner_go()`` gates every action that starts a model, pulls or
  downloads one, or runs machine translation. It passes only when
  ``SAROPA_TRANSLATE_OWNER_GO=run-it`` is set for that one run, because the
  owner's rule is that no translation, model run or pull happens without the
  owner saying "run it" for that run.
* ``agent_variables()`` names the agent-session variables present in an
  environment (``AGENT_ENV_NAMES``, ``AGENT_ENV_PREFIXES``, less the owner's
  persistent ``USER_CONFIG_ENV_NAMES``). The benchmark, the daemon and the
  hub's engine gate all refuse a model run when any is present; this is the
  one list they share.
* ``CACHE_DIR`` holds the MT cache, provenance and engine config. Its default
  and ``TOOL_REPORTS`` come from ``data_paths``, which moves them out of a
  bundled copy. ``SAROPA_TRANSLATE_CACHE_DIR`` overrides it; the test isolation helper sets
  it to a temporary folder before any module is imported.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import NoReturn

HERE = Path(__file__).resolve().parent
# scripts/.shared/i18n -> repo root is three levels up.
REPO_ROOT = HERE.parents[2]
# data_paths sits in scripts/.shared, which is not on the path when this file runs as a script
# (the extension's protected-folder check). Appended, so nothing here can be shadowed.
if str(HERE.parent) not in sys.path:
    sys.path.append(str(HERE.parent))

import data_paths  # noqa: E402 - needs the path entry above

TARGET_ENV = "SAROPA_TRANSLATE_TARGET"
PROTECTED_ENV = "SAROPA_TRANSLATE_PROTECTED"
OWNER_GO_ENV = "SAROPA_TRANSLATE_OWNER_GO"
OWNER_GO_VALUE = "run-it"
CACHE_ENV = "SAROPA_TRANSLATE_CACHE_DIR"

# Harmless import-time default; /workspace/ is git-ignored. Nothing creates it.
UNSET_TARGET = REPO_ROOT / "workspace" / "no_target_configured"

# Folder names that are never a valid write target, whatever their parent.
# Matching on the name (not a fixed drive path) also covers other clones.
_PROTECTED_NAMES = {"saropa_lints"}


def _cache_dir() -> Path:
    """MT cache folder: env override first, else the default of ``data_paths.cache_dir``."""
    raw = os.environ.get(CACHE_ENV, "").strip()
    return Path(raw).resolve() if raw else data_paths.cache_dir()


CACHE_DIR = _cache_dir()


def target_root() -> Path:
    """The configured target, or ``UNSET_TARGET``. Never raises; used at import."""
    raw = os.environ.get(TARGET_ENV, "").strip()
    return Path(raw).resolve() if raw else UNSET_TARGET


def protected_reason(path: Path) -> dict[str, str] | None:
    """Why *path* is never written, or None when it may be.

    ``rule`` is ``name`` (a folder name protected in code), ``folder`` (added on
    Setup > Settings > Folders) or ``variable`` (``SAROPA_TRANSLATE_PROTECTED``);
    ``value`` is that name or protected folder. The screens show it, so they never
    work the reason out themselves. The added folders come before the variable:
    they are the ones a person can change from a screen.
    """
    resolved = Path(path).resolve()
    for part in resolved.parts:
        if part.lower() in _PROTECTED_NAMES:
            return {"rule": "name", "value": part}
    for rule, roots in (("folder", data_paths.protected_folders()),
                        ("variable", os.environ.get(PROTECTED_ENV, "").split(os.pathsep))):
        for raw in roots:
            if not raw.strip():
                continue
            try:
                resolved.relative_to(Path(raw.strip()).resolve())
            except ValueError:
                continue
            return {"rule": rule, "value": raw.strip()}
    return None


def is_protected(path: Path) -> bool:
    """True when *path* is inside saropa_lints or an extra protected root.

    Extra roots come from ``SAROPA_TRANSLATE_PROTECTED`` and from the folders
    added on Setup > Settings > Folders (``data_paths.protected_folders``,
    settings UI ruling O-S5). Both only add protection: saropa_lints is
    matched by name here, before either list is read, so neither can remove it.
    """
    return protected_reason(path) is not None


# Where output meant for a protected project goes instead: the tool's own reports (git-ignored in
# a checkout; in the data folder for a bundled copy).
TOOL_REPORTS = data_paths.reports_dir()
# Exit code of this module run as a script when the folder is protected.
PROTECTED_EXIT = 3


def redirect_output(path: Path | str) -> Path:
    """*path*, or its place in the tool's reports folder when it is inside a protected project.

    For logs and exports: a protected project is read-only, and the person still gets the file.
    The move is said on stderr so nobody looks for it in the project.
    """
    if not is_protected(Path(path)):
        return Path(path)
    name = Path(path).resolve().name
    # A project's own reports folder maps onto the tool's reports folder itself.
    moved = TOOL_REPORTS if name.lower() in ("reports", *_PROTECTED_NAMES) else TOOL_REPORTS / name
    sys.stderr.write(f"[saropa_translate] {path} is in a protected project; writing to {moved}\n")
    return moved


def _fail(message: str) -> NoReturn:
    """Exit with a loud, specific message; entry points never continue past this."""
    sys.stderr.write(f"\n[saropa_translate] REFUSED: {message}\n\n")
    raise SystemExit(2)


def require_target(purpose: str, path: Path | str | None = None) -> Path:
    """Validated target root for *purpose*, or a loud exit.

    *path* is an explicit ``--ext``/``--root`` value from a CLI; when absent
    the env target is used. Either way the same checks apply.
    """
    root = Path(path).resolve() if path else target_root()
    if root == UNSET_TARGET.resolve():
        _fail(f"{purpose}: no target configured. Set {TARGET_ENV} to the "
              "consumer's extension root (the folder holding package.nls.json).")
    if is_protected(root):
        _fail(f"{purpose}: target {root} is inside a protected project "
              "(saropa_lints is read-only for this repo).")
    if not root.is_dir():
        _fail(f"{purpose}: target {root} does not exist.")
    return root


def require_writable(path: Path | str, purpose: str) -> Path:
    """Refuse an output path inside a protected project; returns it resolved."""
    resolved = Path(path).resolve()
    if is_protected(resolved):
        _fail(f"{purpose}: output {resolved} is inside a protected project.")
    return resolved


def owner_go_given() -> bool:
    """Whether the owner's per-run go-ahead is present in the environment."""
    return os.environ.get(OWNER_GO_ENV, "").strip().lower() == OWNER_GO_VALUE


def require_owner_go(action: str) -> None:
    """Loud exit unless the owner's go-ahead is set for this run."""
    if not owner_go_given():
        _fail(f"{action} starts or pulls a model / runs machine translation. "
              f"It needs the owner's explicit 'run it' for this run, recorded as "
              f"{OWNER_GO_ENV}={OWNER_GO_VALUE}.")


# Variables that agent tools set in the shells they spawn. Exact names plus
# the CLAUDE_CODE_ prefix (Claude Code sets a growing family of them).
AGENT_ENV_NAMES = frozenset({
    "CLAUDECODE", "AI_AGENT", "CLAUDE_PID", "CLAUDE_EFFORT", "CLAUDE_AGENT_SDK_VERSION",
    "CURSOR_AGENT", "CURSOR_TRACE_ID", "CODEX_SANDBOX", "CODEX_SANDBOX_NETWORK_DISABLED",
    "GEMINI_CLI", "AIDER_MODEL",
})
AGENT_ENV_PREFIXES = ("CLAUDE_CODE_",)
# Names under the prefix that a user sets persistently (User/Machine scope) as
# configuration, so the owner's own terminal has them too. Counting them refused
# the owner's real run. They say nothing either way: every other marker still
# refuses. Fixed list on purpose - reading the persistent scopes at run time
# would let anything that persists a marker (setx) switch the guard off.
USER_CONFIG_ENV_NAMES = frozenset({"CLAUDE_CODE_TMPDIR"})


def agent_variables(environ=None) -> list[str]:
    """Names of agent-session variables present (non-empty) in *environ* (default ``os.environ``)."""
    env = os.environ if environ is None else environ
    # User configuration is skipped before the prefix match would catch it.
    return sorted(name for name, value in env.items()
                  if value and name not in USER_CONFIG_ENV_NAMES
                  and (name in AGENT_ENV_NAMES or name.startswith(AGENT_ENV_PREFIXES)))


def unadapted(entry_point: str, reason: str) -> NoReturn:
    """Loud exit for an entry point whose port from saropa_lints is not finished."""
    _fail(f"{entry_point} is UNADAPTED and disabled: {reason} "
          "See docs/PROVENANCE.md, section 'Unadapted entry points'.")


def main(argv: list[str] | None = None) -> int:
    """``target_paths.py FOLDER``: exit 0 when it may be written, PROTECTED_EXIT when protected."""
    args = sys.argv[1:] if argv is None else argv
    # Anything else is a usage error, which the caller must not read as "may be written".
    if len(args) != 1:
        sys.stderr.write("usage: target_paths.py FOLDER\n")
        return 2
    return PROTECTED_EXIT if is_protected(Path(args[0])) else 0


if __name__ == "__main__":
    raise SystemExit(main())

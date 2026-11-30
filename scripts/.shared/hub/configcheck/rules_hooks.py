"""Hook and CI rules: tracked hooks that never run, l10n checks with no automatic caller (WS06 task 4).

Source: contacts #2 and #3 (``core.hooksPath`` unset, so the tracked
``.githooks/pre-commit`` l10n guards never run; the guard runner has no
caller), saropa_workspace #9 and saropa_lints #3 (locale checks in no
workflow, hook or publish module).

``.git/config`` is read as text; git is never called. Real clones,
worktrees (a ``.git`` file) and global hook settings are LOCAL-VERIFY.
"""
from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from hub.configcheck import files
from hub.configcheck.runner import ConfigFinding, Rule, finding

# Tracked hook folders and the hooksPath values that activate each one.
# Husky 9 installs to ".husky/_"; older husky and plain setups use the folder.
_HOOK_DIRS = {".githooks": (".githooks",), ".husky": (".husky", ".husky/_")}

# Script names of a localization check: verify_locales.py, check_l10n_keys.py,
# verify-nls.mjs, validate_tm_integrity.py, l10n_audit.py, ...
_CHECK_NAME = re.compile(
    r"(?:verify|check|audit|validate|guard|lint)[\w-]*(?:l10n|locale|nls|i18n|translat|arb|tm_)"
    r"|(?:l10n|locale|nls|i18n|translat|arb)[\w-]*(?:verify|check|audit|validate|guard|parity)",
    re.IGNORECASE)

# Folders whose files are automatic callers: CI workflows and hooks.
_CALLER_DIRS = (".github/workflows", ".githooks", ".husky", "scripts/git-hooks", "scripts/hooks")

# Script names on the publish path that also count as automatic callers.
_PUBLISH_NAME = re.compile(r"publish|release|deploy|build", re.IGNORECASE)

def _hooks_present(root: Path) -> list[str]:
    """Tracked hook folders under *root* that hold at least one file."""
    present = []
    for name in _HOOK_DIRS:
        folder = root / name
        # An empty folder installs nothing, so it cannot be a missed hook.
        if folder.is_dir() and any(p.is_file() for p in folder.iterdir()):
            present.append(name)
    return present


def _check_hookspath(root: Path) -> list[ConfigFinding]:
    """A tracked hook folder while ``.git/config`` does not point ``core.hooksPath`` at it."""
    text = files.read_git_config(root)
    # No readable .git/config (a worktree, a bare export): nothing to compare.
    if text is None:
        return []
    value = files.git_config_value(text, "core", "hooksPath")
    normalized = None if value is None else PurePosixPath(value.replace("\\", "/")).as_posix().rstrip("/")
    out = []
    for name in _hooks_present(root):
        # Set to this hook folder (or husky's install folder), relative or as an
        # absolute path that ends in it: the hooks run.
        if normalized is not None and any(normalized == allowed or normalized.endswith("/" + allowed)
                                          for allowed in _HOOK_DIRS[name]):
            continue
        state = "unset" if value is None else f"set to '{value}'"
        out.append(finding(HOOKSPATH, ".git/config",
                           f"{name}/ is tracked but core.hooksPath is {state}, so its hooks never run"))
    return out


def _has_hook_folder(root: Path) -> bool:
    """The hooksPath rule applies when a tracked hook folder exists."""
    return bool(_hooks_present(root))


# Rounds of following callers into the scripts they name (a workflow runs
# catalog_gate.py, which runs verify_locales.py). Three covers the audited
# chains; the bound keeps a run linear on large trees.
_CALLER_DEPTH = 3

# Script languages followed from a caller. App code (Dart, TS, C#, VB) is not:
# its imports reach the whole app, not a chain of check scripts.
_FOLLOWED_SUFFIXES = frozenset({".py", ".js", ".mjs", ".cjs", ".sh", ".ps1", ".bat", ".cmd"})


def _inactive_hook_dirs(root: Path) -> tuple[str, ...]:
    """Tracked hook folders whose hooks never run (``core.hooksPath`` not pointing at them).

    Fix: a check named only in such a hook counted as wired (contacts), while
    the hooksPath rule reports the same folder as never running.
    """
    return tuple(_finding_folder(item.detail) for item in _check_hookspath(root))


def _finding_folder(detail: str) -> str:
    """The hook folder a hooksPath finding names (its detail starts with "<folder>/ ")."""
    return detail.split("/", 1)[0]


def _caller_text(root: Path) -> str:
    """Text of every automatic caller and of the scripts they call, a few levels deep.

    Callers: workflows, active hooks, publish scripts, package.json. Fix: a
    check run through an intermediate script (saropa_lints: ci.yml runs
    catalog_gate.py, which runs verify_locales.py) was reported as unwired.
    """
    inactive = _inactive_hook_dirs(root)
    parts = []
    entry = []
    code: dict[str, Path] = {}
    for path in files.walk(root):
        name = files.rel(root, path)
        # Hooks in a folder git never runs are not automatic callers.
        if any(name.startswith(folder + "/") for folder in inactive):
            continue
        in_caller_dir = any(name.startswith(prefix + "/") for prefix in _CALLER_DIRS)
        is_code = path.suffix.lower() in files.CODE_SUFFIXES
        is_publish = is_code and _PUBLISH_NAME.search(path.name)
        # package.json scripts (compile, pretest, vscode:prepublish) run checks too.
        if in_caller_dir or is_publish or path.name == "package.json":
            text = files.read_text(path) or ""
            parts.append(text)
            # Only workflows, hooks and package.json are followed: publish/build
            # names are broad (contact_building.dart) and following their
            # imports would pull in the whole app.
            if not is_publish:
                entry.append(text)
        # Followed candidates: hand-written scripts only (a web bundle that
        # mentions a file name is tool output, not a caller).
        elif (path.suffix.lower() in _FOLLOWED_SUFFIXES and not files.is_test_path(name)
              and not files.is_generated(path.name, "")):
            code.setdefault(path.stem, path)
    text = "\n".join(parts)
    new = "\n".join(entry)
    for _round in range(_CALLER_DEPTH):
        # Scripts named by the callers so far (as a file or an import) run automatically too.
        called = [stem for stem in _named_scripts(new) if stem in code]
        if not called:
            break
        new = "\n".join(files.read_text(code.pop(stem)) or "" for stem in called)
        text += "\n" + new
    return text


# A script named by its file name (catalog_gate.py, ./verify.mjs), the way a
# caller runs it. Imports are not followed: importing a module to use one
# helper does not run its check, and import graphs reach the whole project.
_NAMED_FILE = re.compile(r"([\w-]+)\.(?:py|js|mjs|cjs|ps1|sh|bat|cmd)\b")


def _named_scripts(text: str) -> set[str]:
    """File stems that *text* names as script files (whole names only, not substrings)."""
    return set(_NAMED_FILE.findall(text))


def _check_scripts(root: Path) -> list[Path]:
    """Localization check scripts under *root*, excluding tests and the callers themselves."""
    found = []
    for path in files.walk(root, files.CODE_SUFFIXES):
        name = files.rel(root, path)
        # Tests and hook or workflow files are callers or test code, not checks to wire.
        if files.is_test_path(name):
            continue
        if any(name.startswith(prefix + "/") for prefix in _CALLER_DIRS):
            continue
        if _CHECK_NAME.search(path.stem):
            found.append(path)
    return found


def _check_unwired(root: Path) -> list[ConfigFinding]:
    """A localization check script that no workflow, hook, publish script or package.json names."""
    scripts = _check_scripts(root)
    # Nothing to wire when the project has no l10n check scripts.
    if not scripts:
        return []
    callers = _caller_text(root)
    out = []
    for path in scripts:
        # A caller that names the script's file name (with or without suffix) runs it.
        if path.stem in callers:
            continue
        out.append(finding(UNWIRED, files.rel(root, path),
                           f"{path.name} is not called by any CI workflow, hook, publish script or "
                           "package.json script, so it runs only by hand"))
    return out


HOOKSPATH = Rule(
    rule_id="hooks.hookspath_unset", severity="high",
    summary="Tracked hook folder while core.hooksPath does not point at it",
    applies=_has_hook_folder, check=_check_hookspath,
    audit_refs={"contacts": "contacts #2", "saropa_workspace": "saropa_workspace #9"})

UNWIRED = Rule(
    rule_id="ci.l10n_check_unwired", severity="medium",
    summary="Localization check absent from CI, hooks and publish",
    applies=lambda _root: True, check=_check_unwired,
    audit_refs={"saropa_lints": "saropa_lints #3", "contacts": "contacts #3",
                "saropa-log-capture": "saropa-log-capture #10", "saropa_drift_advisor": "saropa_drift_advisor #4",
                "saropa.com": "saropa.com #5", "jupiter-tablet": "jupiter-tablet J3"})

RULES = [HOOKSPATH, UNWIRED]

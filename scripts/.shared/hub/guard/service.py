"""What ``guard status|install|remove`` does; returns the ``guard.v1`` document.

Writes happen only in ``install`` and ``remove`` without preview, only into a
registered project with the owner's approval (D30), never into a protected
folder, and only to the hook and the check script beside it (plus
``<data>/tool.json`` in the tool's own folder).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from hub.engines.gate import _target_paths
from hub.l10n import t
from hub.project_config import config_path
from hub.settings import paths, registry
from hub.write.atomic import atomic_write_bytes

from . import hookfiles, publish, repo, tool_file
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

SCHEMA = "guard.v1"
STATUS, INSTALL, REMOVE = "status", "install", "remove"
# Stable reason ids; their text is in l10n/locales/en/guard.json.
NOT_GIT = "guard.refused.not_git"
PROTECTED = "guard.refused.protected"
NOT_APPROVED = "guard.refused.not_approved"
NO_SETTINGS = "guard.refused.no_settings"
FOREIGN_HOOK = "guard.refused.foreign_hook"
NO_TOOL_FILE = "guard.refused.no_tool_file"
# Publish target (findings surfacing item 6).
NO_STEP = "guard.refused.no_step"
UNSUPPORTED_STEP = "guard.refused.unsupported_step"
NO_COMMIT_CHECK = "guard.refused.no_commit_check"
PUBLISH_USES_IT = "guard.refused.publish_uses_it"
# Merge target: the check also runs for a merge that git completes without a conflict.
MERGE_USES_IT = "guard.refused.merge_uses_it"
TARGET_COMMIT, TARGET_PUBLISH, TARGET_MERGE = "commit", "publish", "merge"
TARGETS = (TARGET_COMMIT, TARGET_PUBLISH, TARGET_MERGE)
# Mode of hook files; POSIX git skips a hook that is not executable.
HOOK_MODE = 0o755


@dataclass
class State:
    """The two files as they are now, for one project of one repository."""

    repo: repo.Repo
    project: str
    hook: bytes | None
    script: bytes | None
    covered: list[str]

    @property
    def script_path(self) -> Path:
        """The check script beside the hook."""
        return self.repo.hook.with_name(hookfiles.CHECK_NAME)

    @property
    def installed(self) -> bool:
        """True when a commit would check this project."""
        return self.hook is not None and hookfiles.has_block(self.hook) and self.project in self.covered


def _read(path: Path) -> bytes | None:
    """The file's bytes, or None when there is no file."""
    return safe_read.read_bytes(path, "service._read") if path.is_file() else None


def _state(found: repo.Repo, folder: Path) -> State:
    """Read the hook and the check script of *found* for the project at *folder*."""
    # "." for a project at the root; a subfolder of a larger repository keeps its path.
    project = Path(folder).resolve().relative_to(found.top).as_posix()
    script = _read(found.hook.with_name(hookfiles.CHECK_NAME))
    covered = hookfiles.projects_in(script.decode("utf-8", "replace")) if script else []
    return State(found, project, _read(found.hook), script, covered)


def _approved(data_root: Path, folder: Path) -> bool:
    """True when *folder* is a registered project the owner approved for changes (D30)."""
    wanted = str(Path(folder).resolve()).casefold()
    return any(entry.migration_approved and str(entry.path.resolve()).casefold() == wanted
               for entry in registry.load(data_root))


def _editable(state: State) -> bool:
    """True when the existing hook (if any) can take or give up the two lines."""
    return _hook_editable(state.repo, state.hook)


def _hook_editable(found: repo.Repo, data: bytes | None) -> bool:
    """True when the hook file *found* names, holding *data* (None: absent), can take or give up the two lines.

    One rule for the pre-commit and the pre-merge-commit hook, so the merge target is never laxer than the commit one.
    """
    # A shared hooks folder outside the repository would affect other repositories.
    if not found.hook_is_ours_to_edit:
        return False
    hook = found.hook
    # A link points at a file someone else manages.
    if hook.is_symlink() or (hook.exists() and not hook.is_file()):
        return False
    if data is None:
        return True
    # POSIX: a hook without the execute bit is switched off; adding to it would switch it on.
    if os.name != "nt" and not os.access(hook, os.X_OK):
        return False
    return hookfiles.is_shell_hook(data)


def _refusals(action: str, data_root: Path, folder: Path, state: State) -> list[str]:
    """Every reason applying *action* would be refused."""
    out: list[str] = []
    gates = _target_paths()
    # saropa_lints and other protected folders are never written, approved or not.
    if any(gates.is_protected(p) for p in (folder, state.repo.top, state.repo.hook)):
        out.append(PROTECTED)
    if not _approved(data_root, folder):
        out.append(NOT_APPROVED)
    # The hook runs catalog_check on the folder, which reads only the project's own settings;
    # without them every commit would be blocked.
    if action == INSTALL and config_path(folder) is None:
        out.append(NO_SETTINGS)
    # The hook itself changes when install has to add the block or remove has to take it out.
    block = bool(state.hook and hookfiles.has_block(state.hook))
    touches_hook = block if action == REMOVE else not block
    # Outside the repository even the check script beside the hook is not written.
    if not state.repo.hook_is_ours_to_edit or (touches_hook and not _editable(state)):
        out.append(FOREIGN_HOOK)
    # A publish step calls this check script: removing the commit check would leave that step failing.
    if action == REMOVE and state.project in state.covered and _publish_steps_using(folder, state):
        out.append(PUBLISH_USES_IT)
    # The merge hook runs the same check script; taking this project out would leave that hook checking nothing for it.
    if action == REMOVE and state.project in state.covered and _merge_hook_has_block(state.repo):
        out.append(MERGE_USES_IT)
    return out


def _merge_hook_path(found: repo.Repo) -> Path:
    """The pre-merge-commit hook beside the pre-commit hook (git keeps all hooks of a work tree in one folder)."""
    return found.hook.with_name(repo.MERGE_HOOK_NAME)


def _merge_hook_has_block(found: repo.Repo) -> bool:
    """True when the pre-merge-commit hook of *found* calls the check script."""
    data = _read(_merge_hook_path(found))
    return bool(data and hookfiles.has_block(data))


def _relative(path: Path, folder: Path) -> str:
    """*path* as seen from the project folder, with forward slashes."""
    try:
        return Path(os.path.relpath(path, Path(folder).resolve())).as_posix()
    except ValueError:
        # Another drive has no relative form.
        return Path(path).as_posix()


def _preview(action: str, folder: Path, state: State) -> dict | None:
    """What applying *action* would change, or None when there is nothing to do."""
    block = bool(state.hook and hookfiles.has_block(state.hook))
    if action == INSTALL:
        if state.installed:
            return None
        # The hook already calls the script for another project: only the script gains a line.
        if block:
            target, lines = state.script_path, [hookfiles.project_line(state.project)]
        else:
            target, lines = state.repo.hook, hookfiles.added_lines(state.hook)
    else:
        # Not covered: nothing to take out, unless the hook calls a script that lists no project.
        if state.project not in state.covered and (state.covered or not block):
            return None
        # Other projects stay checked, so only this project's line goes.
        if len(state.covered) > 1 or not block:
            target, lines = state.script_path, [hookfiles.project_line(state.project)]
        else:
            target, lines = state.repo.hook, hookfiles.without_block(state.hook)[1]
    return {"action": action, "file": _relative(target, folder), "lines": lines,
            "chains_existing": hookfiles.has_other_lines(state.hook)}


def _write(path: Path, data: bytes) -> None:
    """Replace a hook file in one step and keep it executable."""
    # An existing hook keeps its own mode (it was checked to be runnable).
    mode = path.stat().st_mode if path.is_file() else HOOK_MODE
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, data)
    # The temporary file behind the atomic write is private to the user; restore the mode.
    os.chmod(path, mode)


def _baked_root(data_root: Path, found: repo.Repo) -> str | None:
    """The data folder to write into the check script, or None to let the hook find the default."""
    # A committed script must hold no path of this PC.
    if not found.hook_is_private:
        return None
    env = {k: v for k, v in os.environ.items() if k != paths.SETTINGS_ENV}
    default = env.get("LOCALAPPDATA", "").strip()
    usual = Path(default) / paths.APP_FOLDER if default else Path.home() / f".{paths.APP_FOLDER}"
    # The usual folder is computed by the script itself.
    if Path(data_root).resolve() == usual.resolve():
        return None
    return str(Path(data_root).resolve())


def _install(data_root: Path, state: State) -> None:
    """Write the check script, then make the hook call it."""
    covered = state.covered if state.project in state.covered else [*state.covered, state.project]
    script = hookfiles.check_script(covered, _baked_root(data_root, state.repo)).encode("utf-8")
    # The script goes first: a hook must never call a file that is not there yet.
    _write(state.script_path, script)
    if not (state.hook and hookfiles.has_block(state.hook)):
        _write(state.repo.hook, hookfiles.with_block(state.hook))


def _remove(data_root: Path, state: State) -> None:
    """Stop checking this project; take the hook lines out when it was the last one."""
    # A project that was never covered must not take another project's check away.
    if state.project not in state.covered and state.covered:
        return
    left = [p for p in state.covered if p != state.project]
    if left:
        _write(state.script_path, hookfiles.check_script(left, _baked_root(data_root, state.repo)).encode("utf-8"))
        return
    # The hook goes first: it must never call a file that is already gone.
    if state.hook and hookfiles.has_block(state.hook):
        content, _lines = hookfiles.without_block(state.hook)
        if content is None:
            state.repo.hook.unlink()
        else:
            _write(state.repo.hook, content)
    state.script_path.unlink(missing_ok=True)


def _document(installed: bool, hook: str | None, preview: dict | None, reasons: list[str]) -> dict:
    """The ``guard.v1`` document, every field present."""
    return {"schema": SCHEMA, "installed": installed, "hook": hook, "preview": preview,
            "refused": [{"reason_key": key, "reason": t(key)} for key in reasons]}


def run(action: str, folder: Path, data_root: Path, *, preview: bool = False, target: str | None = None,
        step: str | None = None) -> dict:
    """Do *action* for the project at *folder* (an existing folder) and describe the result.

    *target* None or "commit" is the commit check; "publish" the publish step (*step* names which one,
    default the first found). Without a target the document is the commit output, unchanged.
    Raises repo.GitError, registry.RegistryError or OSError when it cannot run.
    """
    folder = Path(folder).resolve()
    if target == TARGET_PUBLISH:
        return _run_publish(action, folder, data_root, preview, step)
    if target == TARGET_MERGE:
        return _run_merge(action, folder, data_root, preview)
    document = _run_commit(action, folder, data_root, preview)
    # Only an asked-for target is named, so callers that never pass one read the same document as before.
    if target == TARGET_COMMIT:
        document["target"] = TARGET_COMMIT
    return document


def _run_commit(action: str, folder: Path, data_root: Path, preview: bool) -> dict:
    """The commit check (``guard.v1`` without a target)."""
    found = repo.find(folder)
    if found is None:
        return _document(False, None, None, [NOT_GIT])
    state = _state(found, folder)
    hook = _relative(found.hook, folder)
    # Status only reads, so nothing about it can be refused.
    if action == STATUS:
        return _document(state.installed, hook, None, [])
    reasons = _refusals(action, data_root, folder, state)
    if preview:
        # A preview shows both the change and why applying it would be refused.
        change = None if FOREIGN_HOOK in reasons else _preview(action, folder, state)
        return _document(state.installed, hook, change, reasons)
    # The record is written only once everything else allows the install.
    if action == INSTALL and not reasons and not tool_file.ensure(data_root):
        reasons = [NO_TOOL_FILE]
    if reasons:
        return _document(state.installed, hook, None, reasons)
    (_install if action == INSTALL else _remove)(data_root, state)
    # Read back from disk, so "installed" reports what is there, not what was meant.
    return _document(_state(found, folder).installed, hook, None, [])


# ---- publish target (findings surfacing item 6) ------------------------------------------------------------


def _check_script_from_top(found: repo.Repo) -> str | None:
    """The commit check script as the publish call names it: from the work tree top, or None when outside it."""
    script = found.hook.with_name(hookfiles.CHECK_NAME)
    # A script outside the work tree (a shared hooks folder, another work tree's git folder) has no path a
    # committed publish step may name.
    if not repo.inside(script, found.top):
        return None
    return Path(script.resolve()).relative_to(found.top.resolve()).as_posix()


def _project_arg(state: State) -> str:
    """The project as the check script's lines name it (``.`` or ``./sub``)."""
    return "." if state.project == "." else f"./{state.project}"


def _read_step(folder: Path, step: publish.Step) -> bytes | None:
    """The step file's bytes, or None when it is gone."""
    return _read(folder / step.file)


def _publish_steps_using(folder: Path, state: State) -> list[str]:
    """Ids of the publish steps that already call the check for this project."""
    script = _check_script_from_top(state.repo)
    if script is None:
        return []
    out = []
    for step in publish.find_steps(folder):
        lines = publish.lines_for(step.kind, script, _project_arg(state))
        if step.kind in publish.SUPPORTED and publish.has_block(step.kind, _read_step(folder, step), step.script, lines):
            out.append(step.id)
    return out


def _publish_document(installed: bool, step: publish.Step | None, steps: list[dict], preview: dict | None,
                      reasons: list[str]) -> dict:
    """The ``guard.v1`` document of the publish target, every field present."""
    return {"schema": SCHEMA, "target": TARGET_PUBLISH, "installed": installed, "hook": step.file if step else None,
            "step": step.id if step else None, "steps": steps, "preview": preview,
            "refused": [{"reason_key": key, "reason": t(key)} for key in reasons]}


def _run_publish(action: str, folder: Path, data_root: Path, preview: bool, wanted: str | None) -> dict:
    """status, install or remove of the check in one publish step."""
    found = repo.find(folder)
    if found is None:
        return _publish_document(False, None, [], None, [NOT_GIT])
    state = _state(found, folder)
    script = _check_script_from_top(found)
    project = _project_arg(state)
    steps = publish.find_steps(folder)
    rows = []
    for s in steps:
        data = _read_step(folder, s)
        lines = publish.lines_for(s.kind, script or hookfiles.CHECK_NAME, project)
        rows.append({"id": s.id, "file": s.file, "kind": s.kind, "supported": publish.editable(s.kind, data, s.script),
                     "installed": bool(script) and publish.has_block(s.kind, data, s.script, lines)})
    # The asked-for step, else the first found (the picker's default).
    step = next((s for s in steps if s.id == wanted), None) if wanted else (steps[0] if steps else None)
    row = next((r for r in rows if step and r["id"] == step.id), None)
    installed = bool(row and row["installed"])
    if action == STATUS:
        return _publish_document(installed, step, rows, None, [] if step or not wanted else [NO_STEP])
    reasons = _publish_refusals(action, data_root, folder, state, step, row, script, project)
    change = _publish_preview(action, step, row, script, project, installed)
    if preview:
        # A refused step that is only refused for its kind still shows the line to add by hand.
        shown = change if not reasons or reasons == [UNSUPPORTED_STEP] else None
        return _publish_document(installed, step, rows, shown, reasons)
    if action == INSTALL and not reasons and not tool_file.ensure(data_root):
        reasons = [NO_TOOL_FILE]
    if reasons:
        return _publish_document(installed, step, rows, None, reasons)
    # Nothing to do (a second install, a remove of an absent check) writes nothing.
    if change is not None:
        path = folder / step.file
        data = safe_read.read_bytes(path, "service._run_publish")
        lines = publish.lines_for(step.kind, script, project)
        new = (publish.with_block if action == INSTALL else publish.without_block)(step.kind, data, step.script, lines)
        _write_step(path, new)
    # Read back from disk, so "installed" reports what is there, not what was meant.
    return _run_publish(STATUS, folder, data_root, False, step.id)


def _publish_refusals(action: str, data_root: Path, folder: Path, state: State, step: publish.Step | None,
                      row: dict | None, script: str | None, project: str) -> list[str]:
    """Every reason applying *action* to the publish step would be refused (the commit refusals kept)."""
    out: list[str] = []
    gates = _target_paths()
    if any(gates.is_protected(p) for p in (folder, state.repo.top)):
        out.append(PROTECTED)
    if not _approved(data_root, folder):
        out.append(NOT_APPROVED)
    if action == INSTALL and config_path(folder) is None:
        out.append(NO_SETTINGS)
    if step is None:
        out.append(NO_STEP)
        return out
    # The call names the check script from the top; one outside it, or a path the shells cannot hold, is refused.
    if script is None or not publish.safe(script) or not publish.safe(project):
        out.append(FOREIGN_HOOK)
    # The publish call runs the commit check script; without the commit check for this project it is not there.
    if action == INSTALL and not state.installed:
        out.append(NO_COMMIT_CHECK)
    # A kind this tool cannot edit: the preview gives the line to add by hand.
    if action == INSTALL and row is not None and not row["supported"] and not row["installed"]:
        out.append(UNSUPPORTED_STEP)
    return out


def _publish_preview(action: str, step: publish.Step | None, row: dict | None, script: str | None, project: str,
                     installed: bool) -> dict | None:
    """What applying *action* would change in the step, or None when there is nothing to do."""
    if step is None or script is None:
        return None
    # Install of an installed check, or remove of an absent one: nothing to do.
    if (action == INSTALL) == installed:
        return None
    by_hand = action == INSTALL and row is not None and not row["supported"]
    lines = [publish.hand_line(script, project)] if by_hand else publish.lines_for(step.kind, script, project)
    return {"action": action, "file": step.file, "lines": lines, "chains_existing": True, "by_hand": by_hand}


def _write_step(path: Path, data: bytes) -> None:
    """Replace a publish step file in one step, keeping its mode (a shell script stays executable)."""
    mode = path.stat().st_mode
    atomic_write_bytes(path, data)
    os.chmod(path, mode)


# ---- merge target (gap #6: contacts commit/CI gates) --------------------------------------------------------


def _merge_document(installed: bool, hook: str | None, preview: dict | None, reasons: list[str]) -> dict:
    """The ``guard.v1`` document of the merge target, every field present (``target`` names it)."""
    document = _document(installed, hook, preview, reasons)
    document["target"] = TARGET_MERGE
    return document


def _merge_refusals(action: str, data_root: Path, folder: Path, state: State, merge: repo.Repo,
                    merge_data: bytes | None) -> list[str]:
    """Every reason applying *action* to the pre-merge-commit hook would be refused (the commit refusals kept)."""
    out: list[str] = []
    gates = _target_paths()
    # Same protected gate as the commit hook, applied to the file this target writes.
    if any(gates.is_protected(p) for p in (folder, state.repo.top, merge.hook)):
        out.append(PROTECTED)
    if not _approved(data_root, folder):
        out.append(NOT_APPROVED)
    if action == INSTALL and config_path(folder) is None:
        out.append(NO_SETTINGS)
    # The merge hook calls the commit check's script; without the commit check for this project it is not there.
    if action == INSTALL and not state.installed:
        out.append(NO_COMMIT_CHECK)
    block = bool(merge_data and hookfiles.has_block(merge_data))
    touches_hook = block if action == REMOVE else not block
    # The same editability rule as for pre-commit: a foreign, linked or non-shell hook is never changed.
    if not merge.hook_is_ours_to_edit or (touches_hook and not _hook_editable(merge, merge_data)):
        out.append(FOREIGN_HOOK)
    return out


def _merge_preview(action: str, folder: Path, merge: repo.Repo, merge_data: bytes | None,
                   installed: bool) -> dict | None:
    """What applying *action* would change in the merge hook, or None when there is nothing to do."""
    block = bool(merge_data and hookfiles.has_block(merge_data))
    if action == INSTALL:
        # A hook that already holds the block (this check, or another project's) needs no change.
        if block:
            return None
        lines = hookfiles.added_lines(merge_data)
    else:
        # Nothing to take out when the hook does not call the check.
        if not block:
            return None
        lines = hookfiles.without_block(merge_data)[1]
    return {"action": action, "file": _relative(merge.hook, folder), "lines": lines,
            "chains_existing": hookfiles.has_other_lines(merge_data)}


def _run_merge(action: str, folder: Path, data_root: Path, preview: bool) -> dict:
    """status, install or remove of the check in the pre-merge-commit hook.

    The hook calls the check script shared with the commit check, so it checks every project that script
    covers; ``catalog_check <project> --staged`` reads the merged index, which is what the merge would commit.
    """
    found = repo.find(folder)
    if found is None:
        return _merge_document(False, None, None, [NOT_GIT])
    merge = repo.find(folder, repo.MERGE_HOOK_NAME)
    # Both finds ask the same repository; a None here would mean it vanished between the two calls.
    if merge is None:
        return _merge_document(False, None, None, [NOT_GIT])
    state = _state(found, folder)
    merge_data = _read(merge.hook)
    hook = _relative(merge.hook, folder)
    # Installed means: the hook calls the script AND the script lists this project (commit check installed).
    installed = bool(merge_data and hookfiles.has_block(merge_data) and state.project in state.covered)
    if action == STATUS:
        return _merge_document(installed, hook, None, [])
    reasons = _merge_refusals(action, data_root, folder, state, merge, merge_data)
    if preview:
        # A preview shows both the change and why applying it would be refused.
        change = None if FOREIGN_HOOK in reasons else _merge_preview(action, folder, merge, merge_data, installed)
        return _merge_document(installed, hook, change, reasons)
    if action == INSTALL and not reasons and not tool_file.ensure(data_root):
        reasons = [NO_TOOL_FILE]
    if reasons:
        return _merge_document(installed, hook, None, reasons)
    has_block = bool(merge_data and hookfiles.has_block(merge_data))
    # A second install or a remove of an absent check writes nothing.
    if action == INSTALL and not has_block:
        _write(merge.hook, hookfiles.with_block(merge_data))
    elif action == REMOVE and has_block:
        content, _lines = hookfiles.without_block(merge_data)
        if content is None:
            # A hook this tool created and nobody added to goes away completely.
            merge.hook.unlink()
        else:
            _write(merge.hook, content)
    # Read back from disk, so "installed" reports what is there, not what was meant.
    return _run_merge(STATUS, folder, data_root, False)

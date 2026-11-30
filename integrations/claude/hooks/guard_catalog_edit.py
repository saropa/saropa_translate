"""PreToolUse hook: refuse hand edits of translation files the hub manages (WS25 task 4).

Claude Code runs this before every Edit, Write, MultiEdit or NotebookEdit
call and passes the call as JSON on stdin. When the target file is a
translation catalog of a registered project (not its US English source), the
hook answers ``permissionDecision: deny`` with a message naming the
saropa-translate tools to use instead. Anything else is allowed.

Where the hub is: ``SAROPA_TRANSLATE_HOME``, the folder of the
saropa_translate checkout (the plugin is copied into Claude Code's cache, so
it cannot find the hub by its own location). Without it, or when the hub
cannot be loaded, the hook allows the edit and says why on stderr: it is a
guard against a common mistake, not a security boundary, and a broken guard
must not stop unrelated work.

Standard library only; runs on the owner's Python 3.14 and the cloud 3.13.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HOME_ENV = "SAROPA_TRANSLATE_HOME"
# Tools whose input names one file to change.
FILE_TOOLS = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}


def decide(event: dict, home: str | None, hub_root: str | None = None) -> dict | None:
    """The hook answer for one PreToolUse *event*, or None to allow."""
    field = FILE_TOOLS.get(event.get("tool_name", ""))
    target = (event.get("tool_input") or {}).get(field) if field else None
    if not isinstance(target, str) or not target:
        return None
    if not home:
        print(f"saropa-translate guard: {HOME_ENV} is not set; edit allowed", file=sys.stderr)
        return None
    shared = Path(home) / "scripts" / ".shared"
    if str(shared) not in sys.path:
        sys.path.insert(0, str(shared))
    try:
        from hub.mcp import guard  # noqa: PLC0415 - the hub's own catalog list
        from hub.settings import paths  # noqa: PLC0415
        root = paths.hub_root(hub_root)
        path = Path(target)
        # A relative path is relative to the session's working folder.
        if not path.is_absolute():
            path = Path(event.get("cwd") or os.getcwd()) / path
        found = guard.check(path, root)
        reason = guard.refusal(found) if found else None
    except Exception as exc:  # noqa: BLE001 - a broken guard allows the edit and says why
        print(f"saropa-translate guard: hub not loaded ({type(exc).__name__}); edit allowed", file=sys.stderr)
        return None
    if reason is None:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def main() -> int:
    """Read the event from stdin, print the answer; always exit 0 (the JSON carries the decision)."""
    try:
        event = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return 0
    answer = decide(event if isinstance(event, dict) else {}, os.environ.get(HOME_ENV))
    if answer is not None:
        sys.stdout.write(json.dumps(answer) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

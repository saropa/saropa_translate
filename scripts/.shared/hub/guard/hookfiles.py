"""Text of the pre-commit hook and of the check script beside it (pure functions, no I/O).

Two files, so that an existing hook gets only two lines:

* the hook (``pre-commit``): a marked block right after the first line. At the
  top, because a hook that ends in ``exit 0`` or ``exec`` would never reach a
  line added at the end. A failed check stops the commit; a passed one falls
  through to whatever the hook already did.
* the check script (``saropa-translate-check``): finds the tool through
  ``<data>/tool.json`` at commit time and runs ``catalog_check <p> --staged``
  for every project of this repository that has the check.

The check script holds no path of this PC when it can be committed
(``core.hooksPath`` inside the work tree).
"""
from __future__ import annotations

import re
import shlex

from hub.l10n import t

CHECK_NAME = "saropa-translate-check"
MARKER = "# saropa-translate commit check"
CALL = f'sh "$(dirname "$0")/{CHECK_NAME}" || exit 1'
# Written below the block only in a hook this tool created, so removal may delete the file.
CREATED = "# saropa-translate created this file"
SHEBANG = "#!/bin/sh"
# Interpreters that understand the added shell lines.
SHELLS = ("sh", "bash", "dash", "zsh", "ash", "ksh")
# Starts each project line of the check script; also how the list is read back.
PROJECT_CALL = "check_project "


def is_shell_hook(data: bytes) -> bool:
    """True when two shell lines can safely be added to this existing hook."""
    # A byte order mark hides the shebang from the system; binary hooks have NULs.
    if data.startswith(b"\xef\xbb\xbf") or b"\0" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    first = data.split(b"\n", 1)[0].decode("utf-8").strip()
    # Without a shebang the interpreter is unknown.
    if not first.startswith("#!"):
        return False
    words = first[2:].split()
    # "#!/usr/bin/env bash" names the shell in the second word.
    if words and words[0].rsplit("/", 1)[-1] == "env":
        words = [w for w in words[1:] if not w.startswith("-")]
    return bool(words) and words[0].rsplit("/", 1)[-1] in SHELLS


def _lines(data: bytes) -> list[bytes]:
    """The lines with their own endings, so untouched lines stay byte for byte."""
    return data.splitlines(keepends=True)


def _is(line: bytes, text: str) -> bool:
    """True when *line* is exactly *text*, with either line ending."""
    return line.rstrip(b"\r\n") == text.encode("utf-8")


def has_block(data: bytes) -> bool:
    """True when the marker is directly followed by the call (an edited block does not count)."""
    lines = _lines(data)
    return any(_is(a, MARKER) and _is(b, CALL) for a, b in zip(lines, lines[1:]))


def added_lines(data: bytes | None) -> list[str]:
    """The lines ``with_block`` adds to *data* (None: there is no hook yet)."""
    return [SHEBANG, MARKER, CALL, CREATED] if data is None else [MARKER, CALL]


def with_block(data: bytes | None) -> bytes:
    """The hook with the block: a new hook, or the old one with two lines after its shebang."""
    block = "".join(line + "\n" for line in added_lines(data)).encode("utf-8")
    if data is None:
        return block
    lines = _lines(data)
    head = lines[0]
    # A shebang-only file may lack its line end; the block must not join that line.
    if not head.endswith(b"\n"):
        head += b"\n"
    return head + block + b"".join(lines[1:])


def without_block(data: bytes) -> tuple[bytes | None, list[str]]:
    """``(new content, removed lines)``; None content means the file can be deleted."""
    lines = _lines(data)
    kept: list[bytes] = []
    removed: list[str] = []
    index = 0
    while index < len(lines):
        # Only the exact pair is removed, never a line the owner edited.
        if _is(lines[index], MARKER) and index + 1 < len(lines) and _is(lines[index + 1], CALL):
            removed += [MARKER, CALL]
            index += 2
            continue
        kept.append(lines[index])
        index += 1
    # A hook this tool created and nobody added to goes away completely.
    if removed and len(kept) == 2 and _is(kept[0], SHEBANG) and _is(kept[1], CREATED):
        return None, [SHEBANG, *removed, CREATED]
    return b"".join(kept), removed


def has_other_lines(data: bytes | None) -> bool:
    """True when the hook does anything besides this check."""
    if data is None:
        return False
    rest, _removed = without_block(data)
    # Blank lines, the shebang and the created marker do nothing by themselves.
    return any(line.strip() and not line.startswith(b"#!") and not _is(line, CREATED)
               for line in _lines(rest or b""))


def project_line(rel: str) -> str:
    """The check script line of one project; *rel* is its folder from the work tree root."""
    # "./" keeps a folder name from being read as a registered project name.
    arg = "." if rel == "." else f"./{rel}"
    return PROJECT_CALL + shlex.quote(arg)


def projects_in(script: str) -> list[str]:
    """The project folders (from the work tree root, ``.`` for the root) a check script covers."""
    found: list[str] = []
    for line in script.splitlines():
        if not line.startswith(PROJECT_CALL):
            continue
        try:
            words = shlex.split(line[len(PROJECT_CALL):])
        except ValueError:
            # A hand-damaged line is dropped; the next install writes it again.
            continue
        if len(words) == 1:
            found.append(re.sub(r"^\./", "", words[0]))
    return found


def check_script(projects: list[str], data_root: str | None) -> str:
    """The check script for *projects*.

    *data_root* is written into the script only for a data folder that is not
    the default of this PC, and only into a hook that is never committed.
    """
    bake = ""
    if data_root:
        # The environment still wins, as it does for every command of the tool.
        bake = (f": \"${{SAROPA_TRANSLATE_SETTINGS_DIR:={_in_double_quotes(data_root)}}}\"\n"
                "export SAROPA_TRANSLATE_SETTINGS_DIR\n")
    calls = "".join(project_line(p) + "\n" for p in projects)
    return (_HEAD.replace("@BAKE@", bake)
            .replace("@NO_TOOL@", shlex.quote(t("guard.hook.no_tool")))
            .replace("@TOOL_GONE@", shlex.quote(t("guard.hook.tool_gone")))
            + calls + _TAIL.replace("@NOT_COVERED@", shlex.quote(t("guard.hook.not_covered"))))


def _in_double_quotes(text: str) -> str:
    """*text* escaped for use inside a double-quoted shell word."""
    # Forward slashes first, so a Windows path needs no escaping of its separators.
    return re.sub(r'([\\"$`}])', r"\\\1", text.replace("\\", "/"))


# The fixed part of the check script. Plain sh: git for Windows runs hooks with its own sh.
_HEAD = r"""#!/bin/sh
# Generated by saropa-translate: "translate.py guard <folder> install". Changes here are overwritten.
# Stops a commit that adds broken translations. Remove with "translate.py guard <folder> remove".
@BAKE@data="${SAROPA_TRANSLATE_SETTINGS_DIR:-}"
# A hook that is not committed has the data folder written in above. A committed hook cannot hold a path of this
# PC, so it tries the places the tool puts its data, in the tool's own order (hub/settings/paths.py default_root):
# the saropa-translate-data folder INSIDE the Ollama model folder (not the drive root: default_root puts it there),
# then the old per-user folder (data not yet moved), then the home folder.
if [ -z "$data" ]; then
  models_data=$(printf '%s' "${OLLAMA_MODELS:-}" | sed -n 's|^\([A-Za-z]:[\\/].*[^\\/]\)[\\/]*$|\1/saropa-translate-data|p')
  for candidate in "$models_data" "${LOCALAPPDATA:+$LOCALAPPDATA/saropa-translate}" "$HOME/.saropa-translate"; do
    # The first folder that holds the tool record is the data folder.
    if [ -n "$candidate" ] && [ -f "$candidate/tool.json" ]; then
      data="$candidate"
      break
    fi
  done
fi
record="${data:-$HOME/.saropa-translate}/tool.json"
# One value of tool.json; JSON-escaped backslashes become forward slashes.
field() {
  sed -n "s/.*\"$1\"[[:space:]]*:[[:space:]]*\"\([^\"]*\)\".*/\1/p" "$record" 2>/dev/null | head -n 1 | sed 's|\\\\|/|g'
}
tool=$(field tool)
python=$(field python)
# A check that cannot run blocks the commit: passing would let broken text in unseen.
if [ -z "$tool" ] || [ -z "$python" ]; then
  echo @NO_TOOL@ >&2
  exit 1
fi
if [ ! -f "$tool" ] || [ ! -f "$python" ]; then
  echo @TOOL_GONE@ >&2
  exit 1
fi
# Git may give the index as a path from the work tree root; the check runs git in project folders.
case "${GIT_INDEX_FILE:-}" in
  ""|/*|[A-Za-z]:*) ;;
  *) GIT_INDEX_FILE="$PWD/$GIT_INDEX_FILE"; export GIT_INDEX_FILE ;;
esac
# In a linked work tree GIT_DIR is set, which would make a project subfolder look like the root.
if [ -e .git ]; then
  unset GIT_DIR GIT_WORK_TREE
fi
PYTHONUTF8=1
export PYTHONUTF8
status=0
# "--publish <folder>": the publish step's call (guard --target publish). It checks that one project's every file,
# not the commit's staged bytes, so the same tool record and refusals serve the commit and the publish check.
mode="--staged"
only=""
found=0
if [ "${1:-}" = "--publish" ]; then
  mode=""
  only="${2:-.}"
fi
check_project() {
  # A branch without this folder has nothing to check.
  [ -d "$1" ] || return 0
  # A publish call checks only its own project.
  if [ -n "$only" ] && [ "$1" != "$only" ]; then
    return 0
  fi
  found=1
  "$python" -B "$tool" catalog_check "$1" $mode || status=1
}
"""

# After the project lines: a publish call for a project this script does not list must stop, never pass unchecked.
_TAIL = r"""if [ -n "$only" ] && [ "$found" = 0 ]; then
  echo @NOT_COVERED@ >&2
  exit 1
fi
exit $status
"""

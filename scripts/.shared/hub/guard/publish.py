"""The publish target of ``guard`` (findings surfacing item 6): the same check before every publish.

Why: a release could ship broken translations that a commit check never saw (an old file, a file committed
with the check off). The publish step gets one read-only call of the commit check script in its
``--publish`` mode (no ``--staged``: every file of the project), and the publish stops when it fails.

Which steps: the project's ``package.json`` scripts named publish, release or deploy, and the publish,
release and deploy scripts the settings check finds (``configcheck.rules_publish.release_files``). CI
workflows are not offered: the owner runs checks from local scripts, never from CI.

Supported kinds, each with two exact lines (or one exact prefix) that ``remove`` takes out byte for byte:

* ``package_json``: the script entry's command gains ``<call> && `` in front.
* ``shell`` (``.sh``) and ``powershell`` (``.ps1``): a marker line and the call, after the shebang (or at
  the top), in the file's own line ending.

Any other kind (a Python publish script, a PowerShell script that must start with ``param``) is refused, and
the preview gives the one line to add by hand.

The call runs the check script through a one-off git alias, ``git -c "alias.<name>=!sh <script> --publish
<project>" <name>``: git runs ``!`` aliases with its own ``sh`` on every platform, from the top of the work
tree, so the same text works in cmd, PowerShell and sh, and needs nothing but git, which the check needs
anyway. Pure functions except :func:`find_steps`, which only reads.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.rules_publish import PUBLISH_NAME, release_files

KIND_PACKAGE = "package_json"
KIND_SHELL = "shell"
KIND_POWERSHELL = "powershell"
KIND_OTHER = "other"
SUPPORTED = (KIND_PACKAGE, KIND_SHELL, KIND_POWERSHELL)
PACKAGE_JSON = "package.json"
# The marker line of the shell and PowerShell block; directly followed by the call, as in the commit hook.
MARKER = "# saropa-translate publish check"
# The one-off alias name; also how a reader tells the call apart from the project's own commands.
ALIAS = "saropa-translate-check"
# Workflow files are found by the settings rule; the owner's checks never run from CI.
_WORKFLOW_DIR = ".github/workflows/"
# Characters a path in the call cannot hold: they would break one of the three shells' quoting.
_UNSAFE = re.compile(r"""["'$`%!\\\r\n]""")
# A PowerShell script whose first statement must stay first (param block, cmdlet binding).
_PS_FIRST = re.compile(r"^\s*(param\s*\(|\[CmdletBinding)", re.IGNORECASE)


@dataclass(frozen=True)
class Step:
    """One publish, release or deploy step of a project.

    ``id`` is what ``--step`` names: the project-relative file, plus ``#<script>`` for a package.json entry.
    """

    id: str
    file: str
    kind: str
    script: str | None = None


def find_steps(folder: Path) -> list[Step]:
    """The project's publish steps in a fixed order: package.json entries first, then script files."""
    out: list[Step] = []
    out.extend(_package_steps(folder))
    # One shared walk for the finder (it reads the tree like a settings rule).
    with files.session():
        for name, path in release_files(folder):
            # The owner's rule: no CI. A workflow is never offered as a publish step.
            if name.startswith(_WORKFLOW_DIR):
                continue
            suffix = path.suffix.lower()
            kind = KIND_SHELL if suffix == ".sh" else KIND_POWERSHELL if suffix == ".ps1" else KIND_OTHER
            out.append(Step(name, name, kind))
    return out


def _package_steps(folder: Path) -> list[Step]:
    """The package.json script entries named publish, release or deploy, in file order."""
    path = Path(folder) / PACKAGE_JSON
    # No manifest, or one that cannot be read: no package steps (the file steps still count).
    if not path.is_file():
        return []
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    scripts = doc.get("scripts") if isinstance(doc, dict) else None
    # A manifest without a scripts object has no entry to extend.
    if not isinstance(scripts, dict):
        return []
    return [Step(f"{PACKAGE_JSON}#{name}", PACKAGE_JSON, KIND_PACKAGE, name)
            for name, value in scripts.items() if isinstance(value, str) and PUBLISH_NAME.search(name)]


def safe(path: str) -> bool:
    """True when *path* can sit in the call unquoted-safe in cmd, PowerShell and sh."""
    return not _UNSAFE.search(path)


def call(check_script: str, project: str) -> str:
    """The command that runs the check for *project* (``.`` or ``./sub``); *check_script* is from the top."""
    return f'git -c "alias.{ALIAS}=!sh {check_script} --publish {project}" {ALIAS}'


def lines_for(kind: str, check_script: str, project: str) -> list[str]:
    """The lines a step of *kind* gains (shell and PowerShell), or the one entry prefix (package.json)."""
    command = call(check_script, project)
    # Each shell stops its own way on a failed command; the check's exit 1 or 2 stops the publish.
    if kind == KIND_POWERSHELL:
        return [MARKER, f"{command}; if ($LASTEXITCODE -ne 0) {{ exit 1 }}"]
    if kind == KIND_PACKAGE:
        return [f"{command} && "]
    return [MARKER, f"{command} || exit 1"]


def hand_line(check_script: str, project: str) -> str:
    """The line to add by hand to a step this tool cannot edit (its own language runs it)."""
    return call(check_script, project)


def _newline(data: bytes) -> bytes:
    """The file's own line ending (CRLF when its first line has one), so added lines match."""
    first = data.split(b"\n", 1)[0]
    return b"\r\n" if first.endswith(b"\r") and b"\n" in data else b"\n"


def _split_bom(data: bytes) -> tuple[bytes, bytes]:
    """``(bom, rest)``: a byte order mark stays first, before anything added."""
    bom = b"\xef\xbb\xbf"
    return (bom, data[len(bom):]) if data.startswith(bom) else (b"", data)


def _insert_at(rest: bytes) -> int:
    """Where the block goes: after a shebang line, else at the top."""
    # A shebang must stay the first line or the file stops running.
    if rest.startswith(b"#!"):
        end = rest.find(b"\n")
        return len(rest) if end < 0 else end + 1
    return 0


def editable(kind: str, data: bytes | None, script: str | None) -> bool:
    """True when this tool can add the block to this step file without changing what else it does."""
    if kind not in SUPPORTED or data is None:
        return False
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    if kind == KIND_PACKAGE:
        return _entry_span(data, script) is not None
    # A param block or cmdlet binding must be the first statement; a line above it breaks the script.
    if kind == KIND_POWERSHELL:
        for line in text.splitlines():
            stripped = line.strip()
            # Blank lines and comments do not count as the first statement.
            if not stripped or stripped.startswith("#"):
                continue
            return not _PS_FIRST.match(line)
    return True


def _entry_span(data: bytes, script: str | None) -> tuple[int, int] | None:
    """Byte offsets of the entry's string value (inside its quotes), or None when not found exactly once."""
    if not script:
        return None
    try:
        text = data.decode("utf-8-sig")
        doc = json.loads(text)
    except (UnicodeDecodeError, ValueError):
        return None
    scripts = doc.get("scripts") if isinstance(doc, dict) else None
    value = scripts.get(script) if isinstance(scripts, dict) else None
    if not isinstance(value, str):
        return None
    # Offsets are counted in the decoded text; a byte order mark sits before it in the bytes.
    bom = 3 if data.startswith(b"\xef\xbb\xbf") else 0
    key = re.escape(json.dumps(script, ensure_ascii=False))
    spans = []
    decoder = json.JSONDecoder()
    for match in re.finditer(key + r'\s*:\s*"', text):
        start = match.end()
        # The string literal from its opening quote: json's own scanner, so escapes are read as JSON reads them.
        try:
            parsed, length = decoder.raw_decode(text[start - 1:])
        except ValueError:
            continue
        # Same name and same value: the entry itself (a key of the same name elsewhere holds other text).
        if parsed == value:
            spans.append((start, start - 1 + length - 1))
    # Only one place may be changed: two equal entries (or one in another object) leave the choice unknown.
    if len(spans) != 1:
        return None
    start, end = spans[0]
    return len(text[:start].encode("utf-8")) + bom, len(text[:end].encode("utf-8")) + bom


def has_block(kind: str, data: bytes | None, script: str | None, lines: list[str]) -> bool:
    """True when the step already runs the check (the exact lines, or the exact entry prefix)."""
    if data is None:
        return False
    if kind == KIND_PACKAGE:
        span = _entry_span(data, script)
        prefix = json.dumps(lines[0], ensure_ascii=False)[1:-1].encode("utf-8")
        return span is not None and data[span[0]:span[1]].startswith(prefix)
    nl = _newline(data)
    block = b"".join(line.encode("utf-8") + nl for line in lines)
    return block in data


def with_block(kind: str, data: bytes, script: str | None, lines: list[str]) -> bytes:
    """The step file with the check added; the caller checked :func:`editable` first."""
    if kind == KIND_PACKAGE:
        span = _entry_span(data, script)
        assert span is not None  # editable() said so
        # The prefix is written JSON-escaped right after the opening quote, so the rest stays byte for byte.
        prefix = json.dumps(lines[0], ensure_ascii=False)[1:-1].encode("utf-8")
        return data[:span[0]] + prefix + data[span[0]:]
    bom, rest = _split_bom(data)
    nl = _newline(rest)
    at = _insert_at(rest)
    head = rest[:at]
    # A shebang-only file may lack its line end; the block must not join that line.
    if head and not head.endswith(b"\n"):
        head += nl
    block = b"".join(line.encode("utf-8") + nl for line in lines)
    return bom + head + block + rest[at:]


def without_block(kind: str, data: bytes, script: str | None, lines: list[str]) -> bytes:
    """The step file with the check taken out; what :func:`with_block` added, and only that."""
    if kind == KIND_PACKAGE:
        span = _entry_span(data, script)
        prefix = json.dumps(lines[0], ensure_ascii=False)[1:-1].encode("utf-8")
        # Only the exact prefix goes; an entry the owner edited keeps its text.
        if span is None or not data[span[0]:span[1]].startswith(prefix):
            return data
        return data[:span[0]] + data[span[0] + len(prefix):]
    nl = _newline(data)
    block = b"".join(line.encode("utf-8") + nl for line in lines)
    return data.replace(block, b"", 1)

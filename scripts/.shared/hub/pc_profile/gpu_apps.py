"""Which apps the person can close to free graphics memory, and how much each holds.

Why this module: "close apps that use the graphics card" left the person to guess which. Windows
reports dedicated graphics memory per process. Read only: nothing here closes or ends a process.

Why the WMI performance class and not ``Get-Counter``: counter paths are translated on a localized
Windows, while class and property names are the same in every language. Any failure gives None, so
the caller keeps its general sentence instead of naming apps it did not measure.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable

MIB = 1024 * 1024
# Freed memory moves while apps close, so the list covers the shortfall plus this.
CLOSE_MARGIN = 256 * MIB
# Closing something that holds less than this is not worth a mention.
SMALLEST_APP = 10 * MIB

# One call reads everything: memory per process id, the process table (for parents, sessions and
# program paths) and each program's description.
_SCRIPT = (
    "$ErrorActionPreference='Stop';"
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "$d=@{};Get-Process|ForEach-Object{try{$d[[int]$_.Id]=$_.Description}catch{}};"
    "[pscustomobject]@{"
    "session=(Get-Process -Id $PID).SessionId;"
    "memory=@(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory|"  # secret-guard: allow (a Windows class name)
    "ForEach-Object{[pscustomobject]@{name=$_.Name;bytes=$_.DedicatedUsage}});"
    "processes=@(Get-CimInstance Win32_Process|ForEach-Object{[pscustomobject]@{"
    "pid=$_.ProcessId;parent=$_.ParentProcessId;name=$_.Name;session=$_.SessionId;"
    "path=$_.ExecutablePath;description=$d[[int]$_.ProcessId]}})"
    "}|ConvertTo-Json -Depth 3 -Compress"
)
QUERY = ["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT]

# Never offered: Windows itself and its shell; the driver's own services; and what the translation
# needs (Ollama, Python, and the editor that shows this screen).
_NEVER = frozenset((
    "applicationframehost", "csrss", "dwm", "explorer", "fontdrvhost", "lockapp", "logonui", "lsass",
    "searchapp", "searchhost", "services", "shellexperiencehost", "shellhost", "sihost", "smss",
    "startmenuexperiencehost", "svchost", "system", "taskhostw", "textinputhost", "widgets",
    "widgetservice", "wininit", "winlogon",
    "nvcontainer", "nvdisplay.container",
    "ollama", "ollama app", "ollama_llama_server", "llama-server", "python", "pythonw", "py",
    "code", "code - insiders",
))
# A web view is part of the app that opened it; it cannot be closed on its own.
_EMBEDDED = "msedgewebview2"
# Program descriptions that do not read as the app's name.
_NAMES = {"whatsapp.root": "WhatsApp", "lghub": "Logitech G HUB", "lghub_agent": "Logitech G HUB",
          "lghub_system_tray": "Logitech G HUB", "msedge": "Microsoft Edge", "chrome": "Google Chrome",
          "githubdesktop": "GitHub Desktop"}


def _stem(name: object) -> str:
    """A program name without ``.exe``, lower case, for matching."""
    return re.sub(r"\.exe$", "", str(name or "").strip().lower())


def _owner(process: dict, table: dict) -> dict | None:
    """The app a process belongs to: itself, or for a web view the first parent that is not one."""
    seen: set = set()
    while process is not None and _stem(process.get("name")) == _EMBEDDED:
        # Process ids are reused, so a parent chain can loop.
        if process.get("pid") in seen:
            return None
        seen.add(process.get("pid"))
        process = table.get(process.get("parent"))
    return process


def _closable(process: dict, session: object) -> bool:
    """True only for the person's own program outside the Windows folder."""
    path = str(process.get("path") or "").lower().replace("/", "\\")
    # No readable path means another user's or a protected process: the person cannot be told to close it.
    if not path or process.get("session") != session:
        return False
    if _stem(process.get("name")) in _NEVER:
        return False
    return not re.match(r"^[a-z]:\\windows\\", path)


def _friendly(process: dict) -> str:
    """The name a person knows the app by."""
    stem = _stem(process.get("name"))
    description = str(process.get("description") or "").strip()
    return _NAMES.get(stem) or description or re.sub(r"\.exe$", "", str(process.get("name")), flags=re.I)


def parse(text: str) -> list[tuple[str, int]] | None:
    """(app name, bytes held) of every closable app, largest first; None when the text is unusable."""
    try:
        doc = json.loads(text.lstrip("﻿").strip())
        table = {p["pid"]: p for p in doc["processes"]}
        held: dict[str, int] = {}
        measured = 0
        for row in doc["memory"]:
            # Instance names read "pid_1234_luid_..."; one process has a row per adapter.
            found = re.match(r"pid_(\d+)_", str(row.get("name")))
            if not found:
                continue
            measured += 1
            process = table.get(int(found.group(1)))
            owner = _owner(process, table) if process else None
            if owner is None or not _closable(owner, doc["session"]):
                continue
            name = _friendly(owner)
            # Processes of one app are one line: closing the app frees them all.
            held[name] = held.get(name, 0) + int(row.get("bytes") or 0)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    # No per-process rows at all means the counter gave nothing, not that no app holds memory.
    if not measured:
        return None
    return sorted(((n, b) for n, b in held.items() if b >= SMALLEST_APP), key=lambda a: (-a[1], a[0]))


def closing_plan(apps: Iterable[tuple[str, int]], short_bytes: int) -> dict:
    """The fewest apps, largest first, that cover *short_bytes* plus the margin.

    ``apps_enough`` is False when even closing all of them leaves the model short; the list is then
    empty, because closing apps is not the fix.
    """
    ordered = list(apps)
    if sum(size for _name, size in ordered) < short_bytes:
        return {"apps": [], "apps_enough": False}
    chosen, freed = [], 0
    for name, size in ordered:
        if freed >= short_bytes + CLOSE_MARGIN:
            break
        chosen.append({"name": name, "bytes": size})
        freed += size
    return {"apps": chosen, "apps_enough": True}

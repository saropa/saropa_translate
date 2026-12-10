"""Which apps the person can close to free system memory, and how much each holds.

Why this module: a model refused for too little free system memory said only "needs X GB, Y GB is
free", so the person had to guess what to close. Windows reports each process's private memory (the
part closing it gives back). The same filters as ``gpu_apps`` decide what is the person's own app
(never Windows, the driver, Ollama, Python or the editor). Read only: nothing here closes a process.
Any failure gives None, so the caller keeps its general sentence instead of naming apps it did not measure.
"""
from __future__ import annotations

import json

from hub.pc_profile import gpu_apps

# Closing something that holds less than this is not worth a mention.
SMALLEST_APP = 100 * 1024 * 1024

# One call: the session, and per process its parent, name, session, program path, description and
# private memory (PrivatePageCount, bytes). Win32_Process names are the same in every Windows language.
_SCRIPT = (
    "$ErrorActionPreference='Stop';"
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "$d=@{};Get-Process|ForEach-Object{try{$d[[int]$_.Id]=$_.Description}catch{}};"
    "[pscustomobject]@{"
    "session=(Get-Process -Id $PID).SessionId;"
    "processes=@(Get-CimInstance Win32_Process|ForEach-Object{[pscustomobject]@{"
    "pid=$_.ProcessId;parent=$_.ParentProcessId;name=$_.Name;session=$_.SessionId;"
    "path=$_.ExecutablePath;description=$d[[int]$_.ProcessId];bytes=$_.PrivatePageCount}})"
    "}|ConvertTo-Json -Depth 3 -Compress"
)
QUERY = ["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT]


def parse(text: str) -> list[tuple[str, int]] | None:
    """(app name, bytes held) of every closable app, largest first; None when the text is unusable."""
    try:
        doc = json.loads(text.lstrip("﻿").strip())
        table = {p["pid"]: p for p in doc["processes"]}
        held: dict[str, int] = {}
        for process in table.values():
            # A web view's memory belongs to the app that opened it (the same rule as graphics memory).
            owner = gpu_apps._owner(process, table)  # noqa: SLF001 - one rule for both readers
            if owner is None or not gpu_apps._closable(owner, doc["session"]):  # noqa: SLF001
                continue
            name = gpu_apps._friendly(owner)  # noqa: SLF001
            # Processes of one app are one line: closing the app frees them all.
            held[name] = held.get(name, 0) + int(process.get("bytes") or 0)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    # An empty process table means the query gave nothing, not that no app holds memory.
    if not table:
        return None
    return sorted(((n, b) for n, b in held.items() if b >= SMALLEST_APP), key=lambda a: (-a[1], a[0]))

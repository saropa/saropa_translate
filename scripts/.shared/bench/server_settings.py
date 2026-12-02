"""Ollama server setting OLLAMA_NUM_PARALLEL: probe, record, and refuse a multi-slot run that cannot measure (WS15 task 4).

Plan 5.6 measured ``OLLAMA_NUM_PARALLEL=1`` on the owner's server. With one
server slot, the timing phase's 2 and 4 "slots" send 2 or 4 requests at once
but the server answers them one after another: the numbers measure queueing,
not throughput. So:

* the setting is probed and written into run_meta.json and the report;
* a run whose timing phase uses a slot count above the setting, or whose
  setting is unknown, is refused before anything is contacted. The owner
  changes the setting (ruling D9 is theirs) or runs with ``--slots 1``.

Ollama's HTTP API does not report the setting, so it is read where the owner
sets it: the process environment first, then on Windows the user and machine
environment in the registry (where ``setx`` writes, and what a server started
from the tray app sees). This is the configured value; a server started
before the value changed runs with the old one until it restarts. Both
limits are stated in the refusal. Registry reading is Windows-only
(LOCAL-VERIFY).
"""
from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

NAME = "OLLAMA_NUM_PARALLEL"
# Registry places, in the order Windows applies them to a new process
# (user scope overrides machine scope).
_USER_KEY = r"Environment"
_MACHINE_KEY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"


@dataclass(frozen=True)
class Setting:
    """The probed value (None when unknown) and where it came from."""
    value: int | None
    source: str

    def as_dict(self) -> dict:
        """JSON form for run_meta.json."""
        return {"name": NAME, "value": self.value, "source": self.source}


def _parse(raw) -> int | None:
    """A positive integer from a setting string, else None."""
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    # Zero or negative is not a slot count; Ollama treats it as "auto", which is unknown here.
    return value if value > 0 else None


def _registry_reader() -> Callable[[str], "str | None"] | None:
    """Reader for the user and machine environment on Windows, None elsewhere."""
    if sys.platform != "win32":
        return None
    import winreg  # noqa: PLC0415 - Windows-only module

    def read(name: str) -> str | None:
        """User scope first, then machine scope (LOCAL-VERIFY)."""
        for root, key in ((winreg.HKEY_CURRENT_USER, _USER_KEY), (winreg.HKEY_LOCAL_MACHINE, _MACHINE_KEY)):
            try:
                with winreg.OpenKey(root, key) as handle:
                    return str(winreg.QueryValueEx(handle, name)[0])
            except OSError:
                # Missing key or value: try the next scope.
                continue
        return None
    return read


def probe_num_parallel(environ: dict | None = None, registry: Callable[[str], "str | None"] | None = None,
                       use_registry: bool = True) -> Setting:
    """OLLAMA_NUM_PARALLEL from the environment, then the registry; tests inject both."""
    env = os.environ if environ is None else environ
    if NAME in env:
        value = _parse(env[NAME])
        return Setting(value, "process environment" if value else f"process environment (unreadable: {env[NAME]!r})")
    reader = registry if registry is not None else (_registry_reader() if use_registry else None)
    if reader is not None:
        raw = reader(NAME)
        if raw is not None:
            value = _parse(raw)
            return Setting(value, "Windows user or machine environment" if value
                           else f"Windows environment (unreadable: {raw!r})")
    return Setting(None, "not set anywhere the harness can read")


def slots_problem(slots: list[int], setting: Setting) -> str | None:
    """Why the timing slot counts cannot be measured with *setting*, or None when they can."""
    multi = sorted({n for n in slots if n > 1})
    # One slot measures one request at a time whatever the server allows.
    if not multi:
        return None
    if setting.value is None:
        return (f"--slots {','.join(map(str, slots))} needs {NAME} to be known, but it is {setting.source}. "
                f"Set it to at least {multi[-1]} and restart Ollama (D9 is the owner's), or use --slots 1")
    over = [n for n in multi if n > setting.value]
    if over:
        return (f"{NAME} is {setting.value} ({setting.source}), so slot count(s) {over} would measure only "
                f"queueing. Set it to at least {over[-1]} and restart Ollama (D9 is the owner's), "
                f"or drop those slot counts")
    return None


def queueing_only(slots: int, recorded: dict | None) -> bool:
    """True when a timing row's slot count exceeds the recorded server setting (or the setting is unknown)."""
    value = (recorded or {}).get("value")
    return slots > 1 and (value is None or slots > value)


# llama-server states its real slot count when it loads a model.
_SLOT_LINE = re.compile(r"\bn_slots\s*=\s*(\d+)")
# Only the end of the server log is read: it grows with every request.
LOG_TAIL_BYTES = 4 * 1024 * 1024


def server_log_path(environ: dict | None = None) -> Path | None:
    """Ollama's server log on Windows, None where its folder is not known."""
    base = (os.environ if environ is None else environ).get("LOCALAPPDATA")
    return Path(base) / "Ollama" / "server.log" if base else None


def loaded_slots(path: Path | None = None) -> int | None:
    """Slot count of the newest model load in the server log, or None when it cannot be read.

    The configured setting is not proof: a server started before the change,
    or a model Ollama runs with fewer slots, loads with fewer.
    """
    path = path or server_log_path()
    if path is None:
        return None
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - LOG_TAIL_BYTES))
            text = handle.read().decode("utf-8", "replace")
    except OSError:
        # No log (another install, or no right to read it): the count stays unconfirmed.
        return None
    found = _SLOT_LINE.findall(text)
    return int(found[-1]) if found else None

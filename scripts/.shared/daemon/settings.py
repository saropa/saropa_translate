"""The daemon's user settings and their defaults (WS11 task 7, owner guidance R32).

Every value is a user setting in the hub's shared settings (contract C15),
edited on the Configuration page or with ``translate.py settings set``. The
daemon reads them again before every batch, so a change takes effect on the
next batch without a restart.

Where each value lives in the C15 shared block:

| Setting | C15 path | Default |
|---|---|---|
| overnight window | ``schedule.overnight`` (``start``, ``stop_by``, ``days``) | 23:30-06:30, every day (plan 9.3) |
| overnight GPU-hours (0: no limit) | ``schedule.max_gpu_hours_per_night`` | 6 |
| job limits | ``limits.max_strings``, ``limits.max_hours``, ``limits.max_validation_failures`` | none, none, 3 (plan 8.2 ``max_attempts``) |
| daily GPU-hours cap (0: no limit) | ``daemon.daily_cap_hours`` | 4 |
| keep the PC awake | ``daemon.keep_awake`` (``while_running`` or ``never``) | ``while_running``; the display may sleep (D25) |
| auto-pause thresholds | ``daemon.auto_pause`` (the ``admission.Thresholds`` fields) | plan 6.4 starting values |
| job toasts | ``daemon.alerts`` (``start``, ``finish``, ``failure``, ``progress_pct``, ``max_per_hour``) | all on, every 25 percent (settings UI plan 4.6 item 1: the step the notifications name), 3 progress toasts per hour (plan 8.2) |
| logs | ``daemon.logs`` (``level``, ``keep_days``) | ``info``, 30 days, JSON lines in ``logs\\`` under the hub folder |

No project is selected for overnight runs until the user picks one: an
overnight run happens only for a job the owner queued with the
``overnight`` window (plan 9.3 default "no project selected").
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace

from . import admission
from . import scheduler as sch

KEEP_AWAKE = ("while_running", "never")
LOG_LEVELS = ("debug", "info", "warning", "error")
DEFAULT_MAX_FAILURES = 3

DEFAULTS: dict = {
    "daily_cap_hours": 4.0,
    "keep_awake": "while_running",
    "auto_pause": {},          # empty: every admission.Thresholds default
    "alerts": {"start": True, "finish": True, "failure": True, "progress_pct": 25, "max_per_hour": 3},
    "logs": {"level": "info", "keep_days": 30},
}
_THRESHOLDS = {f.name: f.type for f in fields(admission.Thresholds)}


@dataclass(frozen=True)
class AlertSettings:
    """Which job alerts become toasts (all of them are always logged and listed on the page)."""

    start: bool = True
    finish: bool = True
    failure: bool = True
    # 25, not 10: one progress step for the helper and the extension's notifications (settings UI plan 4.6 item 1).
    progress_pct: int = 25
    max_per_hour: int = 3


@dataclass(frozen=True)
class LogSettings:
    """Log level and retention."""

    level: str = "info"
    keep_days: int = 30


@dataclass(frozen=True)
class DaemonSettings:
    """Everything the daemon reads from the settings, resolved with defaults."""

    thresholds: admission.Thresholds = field(default_factory=admission.Thresholds)
    schedule: sch.Schedule = field(default_factory=sch.Schedule.default)
    keep_awake: str = "while_running"
    limits: dict = field(default_factory=lambda: {"max_strings": None, "max_gpu_hours": None,
                                                  "max_attempts": DEFAULT_MAX_FAILURES})
    alerts: AlertSettings = field(default_factory=AlertSettings)
    logs: LogSettings = field(default_factory=LogSettings)


def _number(value: object) -> bool:
    """A real number that is not a bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def check(value: object, where: str = "daemon") -> list[str]:
    """Problems of the ``daemon`` section (C15 validator; empty when valid)."""
    if not isinstance(value, Mapping):
        return [f"{where}: must be an object"]
    problems = []
    for key in value:
        if key not in DEFAULTS:
            problems.append(f"{where}.{key}: unknown key; known: {', '.join(DEFAULTS)}")
    cap = value.get("daily_cap_hours")
    if cap is not None and not (_number(cap) and 0 <= cap <= 24):
        problems.append(f"{where}.daily_cap_hours: must be a number from 0 (no limit) to 24")
    if "keep_awake" in value and value["keep_awake"] not in KEEP_AWAKE:
        problems.append(f"{where}.keep_awake: must be one of {', '.join(KEEP_AWAKE)}")
    pause = value.get("auto_pause", {})
    if not isinstance(pause, Mapping):
        problems.append(f"{where}.auto_pause: must be an object")
    else:
        for key, number in pause.items():
            if key not in _THRESHOLDS:
                problems.append(f"{where}.auto_pause.{key}: unknown threshold; known: {', '.join(_THRESHOLDS)}")
            elif key == "require_ac":
                if not isinstance(number, bool):
                    problems.append(f"{where}.auto_pause.require_ac: must be true or false")
            # NaN fails ">= 0"; infinity passes it, switches the rule off and is not valid JSON.
            elif not (_number(number) and 0 <= number < math.inf):
                problems.append(f"{where}.auto_pause.{key}: must be a number of 0 or more")
    alerts = value.get("alerts", {})
    if not isinstance(alerts, Mapping):
        problems.append(f"{where}.alerts: must be an object")
    else:
        for key, item in alerts.items():
            if key in ("start", "finish", "failure"):
                if not isinstance(item, bool):
                    problems.append(f"{where}.alerts.{key}: must be true or false")
            elif key in ("progress_pct", "max_per_hour"):
                # 0 turns progress toasts off; a percent above 100 would never fire.
                if not (isinstance(item, int) and not isinstance(item, bool) and 0 <= item <= 100):
                    problems.append(f"{where}.alerts.{key}: must be a whole number from 0 to 100")
            else:
                problems.append(f"{where}.alerts.{key}: unknown key")
    logs = value.get("logs", {})
    if not isinstance(logs, Mapping):
        problems.append(f"{where}.logs: must be an object")
    else:
        if "level" in logs and logs["level"] not in LOG_LEVELS:
            problems.append(f"{where}.logs.level: must be one of {', '.join(LOG_LEVELS)}")
        days = logs.get("keep_days")
        if days is not None and not (isinstance(days, int) and not isinstance(days, bool) and days >= 1):
            problems.append(f"{where}.logs.keep_days: must be a whole number of 1 or more")
        for key in logs:
            if key not in ("level", "keep_days"):
                problems.append(f"{where}.logs.{key}: unknown key")
    return problems


def resolve(shared: Mapping) -> DaemonSettings:
    """Settings from a C15 ``shared`` block; anything absent or invalid keeps its default.

    An invalid section never reaches here through C15 (the validator refuses
    it); an older file edited by hand falls back to defaults section by
    section instead of stopping the daemon.
    """
    daemon = shared.get("daemon") or {}
    if check(daemon):
        daemon = {}
    out = DaemonSettings()
    th = replace(out.thresholds, **{k: v for k, v in (daemon.get("auto_pause") or {}).items()})
    cap = daemon.get("daily_cap_hours")
    if cap is not None:
        th = replace(th, daily_cap_hours=float(cap))
    sched = out.schedule
    raw = shared.get("schedule") or {}
    window = raw.get("overnight") or {}
    try:
        if window.get("start") and window.get("stop_by"):
            sched = sch.Schedule(sch.Window.parse(f"{window['start']}-{window['stop_by']}",
                                                  tuple(window.get("days") or sch.DAYS)), sched.night_cap_hours)
    except ValueError:
        sched = out.schedule
    if _number(raw.get("max_gpu_hours_per_night")):
        sched = sch.Schedule(sched.window, float(raw["max_gpu_hours_per_night"]))
    lim = shared.get("limits") or {}
    limits = {"max_strings": lim.get("max_strings"), "max_gpu_hours": lim.get("max_hours"),
              "max_attempts": lim.get("max_validation_failures") or DEFAULT_MAX_FAILURES}
    alerts = AlertSettings(**{**DEFAULTS["alerts"], **(daemon.get("alerts") or {})})
    logs = LogSettings(**{**DEFAULTS["logs"], **(daemon.get("logs") or {})})
    return DaemonSettings(thresholds=th, schedule=sched, keep_awake=daemon.get("keep_awake", "while_running"),
                          limits=limits, alerts=alerts, logs=logs)


def load(hub_root) -> DaemonSettings:
    """Read the hub's shared settings now; a damaged settings file gives the defaults."""
    from hub import settings  # noqa: PLC0415 - avoids a cycle (hub.settings validates the daemon section)
    try:
        return resolve(settings.view(hub_root).get("shared") or {})
    except settings.SettingsError:
        return DaemonSettings()


def effective_limits(job: Mapping, current: DaemonSettings) -> dict:
    """The job's own limits where set, else the current settings (read every batch)."""
    own = job.get("limits") or {}
    out = dict(current.limits)
    for key, value in own.items():
        # A job's explicit value wins; its default max_attempts follows the setting.
        if value is not None and not (key == "max_attempts" and value == DEFAULT_MAX_FAILURES):
            out[key] = value
    return out

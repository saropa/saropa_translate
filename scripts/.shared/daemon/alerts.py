"""Job alerts: start, finish, failure and progress, with the toast limit (WS11 task 7, plan 6.9 and 8.2).

Every alert goes into the status document (the Jobs and alerts page) and
the log. ``toast`` says whether the extension shows it as a notification:

* start, finish and failure toast when their setting is on;
* progress toasts every ``progress_pct`` percent (25 by default), at most
  ``max_per_hour`` in a rolling hour (plan 8.2: at most 3 toasts per hour).
  Start, finish and failure are not held back by that limit: a finished or
  failed job is always shown.

Alert text comes from the ``daemon`` catalog (``daemon.alert.<code>``).
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta

from hub.l10n import t

from . import clock as _clock
from .settings import AlertSettings

STARTED, FINISHED, FAILED, PROGRESS, STOPPED = "job_started", "job_finished", "job_failed", "job_progress", "job_stopped"
SEVERITY = {STARTED: "info", FINISHED: "info", PROGRESS: "info", STOPPED: "warning", FAILED: "error"}


class Alerter:
    """Turns job events into alert records; remembers progress steps and the toast budget."""

    def __init__(self, settings: AlertSettings | None = None):
        """Defaults are the task 7 values."""
        self.settings = settings or AlertSettings()
        self._steps: dict[str, int] = {}
        self._progress_toasts: list[datetime] = []

    def _make(self, code: str, now: datetime, toast: bool, job: Mapping | None = None, *, key: str | None = None,
              **params: object) -> dict:
        """One alert record; an agent job's text names the agent (WS25, D36).

        *key* picks another sentence for the same code (severity and toast switch stay the code's own).
        """
        text = t(f"daemon.alert.{key or code}", **params)
        agent = _agent(job)
        if agent is not None:
            params["agent"] = agent
            text = t("daemon.alert.by_agent", text=text, agent=agent)
        return {"time": _clock.stamp(now), "severity": SEVERITY[code], "code": code, "params": dict(params),
                "text": text, "toast": toast}

    def started(self, job: Mapping, now: datetime) -> dict:
        """A job started."""
        return self._make(STARTED, now, self.settings.start, job, project=job["scope"]["project"],
                          locales=", ".join(job["scope"]["locales"]))

    def ended(self, job: Mapping, state: str, reason: str | None, done: int, total: int, now: datetime) -> dict | None:
        """A job ended: finished, failed or stopped (a yield back to the queue is not an end)."""
        params = {"project": job["scope"]["project"], "done": done, "total": total, "reason": reason or ""}
        # A job with no texts read "0 of 0 strings"; the sentences without counts say what happened instead.
        if state == "done":
            return self._make(FINISHED, now, self.settings.finish, job,
                              key=None if total else "job_finished_nothing", **params)
        if state == "failed":
            return self._make(FAILED, now, self.settings.failure, job, **params)
        if state == "stopped":
            return self._make(STOPPED, now, self.settings.finish, job,
                              key=None if total else "job_stopped_uncounted", **params)
        return None

    def progress(self, job: Mapping, done: int, total: int, now: datetime) -> dict | None:
        """An alert when *done* crosses the next ``progress_pct`` step; None otherwise."""
        step = self.settings.progress_pct
        if not step or not total:
            return None
        reached = (100 * done // total) // step
        job_id = job["job_id"]
        # Same step as last time (or a 100 percent step, which is the finish alert): nothing new.
        if reached <= self._steps.get(job_id, 0) or reached * step >= 100:
            self._steps[job_id] = max(self._steps.get(job_id, 0), reached)
            return None
        self._steps[job_id] = reached
        hour_ago = now - timedelta(hours=1)
        self._progress_toasts = [x for x in self._progress_toasts if x > hour_ago]
        toast = len(self._progress_toasts) < self.settings.max_per_hour
        if toast:
            self._progress_toasts.append(now)
        return self._make(PROGRESS, now, toast, job, project=job["scope"]["project"], pct=reached * step,
                          done=done, total=total)


def _agent(job: Mapping | None) -> str | None:
    """The client name of an agent job (WS25), or None."""
    from .queue import agent_label  # noqa: PLC0415 - queue imports this module's siblings; avoid a cycle
    return agent_label(job) if isinstance(job, Mapping) else None

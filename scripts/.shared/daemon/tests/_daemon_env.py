"""Shared setup for the daemon tests. Import AFTER ``_isolation`` and ``_hub_env``.

Usage, at the top of every daemon test file (contributor rules 2.1 and 2.2)::

    import sys
    from pathlib import Path
    _SHARED = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
    import _isolation  # noqa: E402,F401
    import _hub_env  # noqa: E402,F401  (after _isolation)
    import _daemon_env  # noqa: E402

``_hub_env`` blocks sockets and subprocesses for the whole test process and
puts ``scripts/.shared`` on ``sys.path``, so ``import daemon`` works. This
module adds the fixed start time and job builders every daemon test uses;
it refuses to load without ``_hub_env``.
"""
from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Order guard: without _hub_env a daemon test could open a socket.
if "_hub_env" not in sys.modules:
    raise RuntimeError("import _isolation and _hub_env before _daemon_env (repo test isolation rule)")

from daemon import clock, schema  # noqa: E402

# A fixed local zone (UTC+1) so window tests do not depend on the runner's zone.
TZ = timezone(timedelta(hours=1))
# Monday 2026-11-30 12:00 local.
START = datetime(2026, 11, 30, 12, 0, tzinfo=TZ)


def fake_clock(when: datetime = START) -> clock.FakeClock:
    """A fake clock at *when* (Monday noon by default)."""
    return clock.FakeClock(when)


def owner(now: datetime = START, surface: str = "cli", **kw) -> dict:
    """A valid owner record from *surface* (token checked for API surfaces)."""
    if surface in schema.TOKEN_SURFACES:
        kw.setdefault("session_verified", True)
    return schema.owner_record(surface, now, **kw)


def job(now: datetime = START, *, project: str = "demo", locales=("fr",), **kw) -> dict:
    """A valid job record with an owner record."""
    return schema.new_job(owner(now), project, locales, now, **kw)


def temp_dir(test) -> Path:
    """A temp folder removed when *test* ends."""
    tmp = tempfile.TemporaryDirectory(prefix="saropa_daemon_test_")
    test.addCleanup(tmp.cleanup)
    return Path(tmp.name)

"""Carry out a queued ``change`` job in this process, as the helper's child would (tests only).

Import after ``_isolation``.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from unittest import mock

# translate.py sits beside the shared folder; its hub_argv builds the command a job child runs.
sys.path.append(str(Path(__file__).resolve().parents[3]))


def child_env(job: Mapping) -> dict:
    """The child's environment from a helper with no agent markers (the owner's PC; this session may have them)."""
    from daemon import runner  # noqa: PLC0415
    from hub.engines.gate import agent_variables  # noqa: PLC0415
    agent = {name.upper() for name in agent_variables(os.environ)}
    base = {k: v for k, v in os.environ.items() if k.upper() not in agent}
    return runner.job_env(job, base, job["job_id"])


def run_change(job: Mapping) -> int:
    """Run the job's command with the job's environment; its exit code."""
    import translate  # noqa: PLC0415
    from hub import cli  # noqa: PLC0415
    args = job["command"]["args"]
    with mock.patch.dict(os.environ, child_env(job), clear=True), \
            contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return cli.main(translate.hub_argv(args[0], args[1:]))

"""Run one hub CLI subcommand in this process and capture what it prints (WS25 task 2).

Most read and preview tools return exactly what the matching CLI command
returns with its ``--json`` or ``--format json`` flag, so an agent sees the
same document as a person at a terminal and the shapes stay owned by their
workstreams (C5 audit, C17 key scan, C16 setup items, the run estimate).
This is a function call into ``hub.cli.main``, not a shell: no process is
started and nothing reaches a command line.

While a command runs, ``stdin`` is an empty stream: the MCP protocol owns the
real ``stdin``, and a command that would ask for a typed "yes" sees no
console and refuses, as it does in any pipe. ``stdout`` and ``stderr`` are
captured. Arguments are built by the tools, never taken whole from the
agent, and every value an agent supplies is checked first (``plain``) so it
cannot be read as an option.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Names, locale tags, check ids, keys: text that can never be an option or a path.
_PLAIN = re.compile(r"^[^\x00-\x1f\x7f-][^\x00-\x1f\x7f]{0,299}$")


class BadArgument(ValueError):
    """An agent-supplied value that cannot go on a command line."""


def plain(value: object, what: str) -> str:
    """*value* when it is safe as one argument: text, not empty, not starting with a dash, no control characters."""
    if not isinstance(value, str) or not _PLAIN.match(value):
        raise BadArgument(f"{what}: must be text that does not start with '-' (at most 300 characters)")
    return value


@dataclass
class Output:
    """What one command did: its exit code, stdout and stderr."""

    code: int
    out: str
    err: str

    def json(self) -> object:
        """stdout as JSON; raises ValueError when the command printed none."""
        return safe_read.loads(self.out, "bridge.json")


def run(root: Path, argv: Sequence[str]) -> Output:
    """``translate.py <argv>`` against hub root *root*, in this process."""
    from hub import cli  # noqa: PLC0415 - loads every subcommand module; only when a tool runs
    out, err = io.StringIO(), io.StringIO()
    saved_in = sys.stdin
    code = 0
    try:
        # No console: prompts refuse, and the protocol's own stdin is never read.
        sys.stdin = io.StringIO("")
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = int(cli.main(["--settings-dir", str(root), *argv]) or 0)
            except SystemExit as exc:
                # argparse usage errors and --help end with SystemExit; keep the code.
                code = exc.code if isinstance(exc.code, int) else 2
    finally:
        sys.stdin = saved_in
    return Output(code, out.getvalue(), err.getvalue())

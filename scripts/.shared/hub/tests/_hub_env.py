"""Test environment for the hub tests. Import AFTER ``_isolation`` and before ``hub``.

Usage, at the top of every hub test file (contributor rules 2.1 and 2.2)::

    import _isolation  # noqa: E402,F401
    import _hub_env  # noqa: E402,F401  (after _isolation)

Modeled on ``scripts/.shared/bench/tests/_bench_env.py``. Why each step:

* ``_isolation`` (the repo rule for every test) must load first: it points
  the MT cache at a temporary folder and removes the owner go-ahead and
  target variables. This module refuses to load without it, so a hub test
  that forgot the first import fails at collection instead of running
  against real paths.
* ``socket.socket`` and ``socket.create_connection`` are replaced with
  callables that raise, so a hub test that reached the network (Ollama, a
  cloud provider, a dashboard server) fails loudly instead of contacting it.
* ``subprocess.Popen`` raises too (``subprocess.run`` and ``check_output``
  go through it), so no hub test can spawn ollama, nvidia-smi, PowerShell
  or git.
* ``scripts/.shared`` goes on ``sys.path`` so ``import hub...`` works.
* ``REPO``, ``SHARED`` and ``fixture_dir`` give each hub stream its own
  fixtures folder, so no two workstreams share a fixture file.
"""
from __future__ import annotations

import contextlib
import os
import socket
import subprocess
import sys
from pathlib import Path
from unittest import mock

# Import order guard: without _isolation the cache and target variables of
# the developer's shell would still be live for every hub module.
if "_isolation" not in sys.modules:
    raise RuntimeError("import _isolation before _hub_env (repo test isolation rule)")

# This file lives at scripts/.shared/hub/tests/_hub_env.py.
SHARED = Path(__file__).resolve().parents[2]
REPO = SHARED.parents[1]
FIXTURES = SHARED / "hub" / "tests" / "fixtures"

# Only add the path once: several hub test files import this module, and a
# repeated insert would push other entries further down for no gain.
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

# Tests import ``target_paths`` (the read-only gate) flat. Only hub.storage put the
# i18n folder on sys.path, so a test that reached ``import target_paths`` before
# any module imported hub.storage (test order under the parallel runner) failed
# with ModuleNotFoundError. Adding the folder here makes the import order-proof.
_I18N_DIR = SHARED / "i18n"
if str(_I18N_DIR) not in sys.path:
    sys.path.insert(0, str(_I18N_DIR))


class _NoSocket(socket.socket):
    """Every construction fails: hub tests must never open a socket."""

    def __init__(self, *args, **kwargs):
        """Refuse; the message names the rule."""
        raise RuntimeError("hub tests must not open sockets")


def _no_connection(*args, **kwargs):
    """socket.create_connection replacement that refuses."""
    raise RuntimeError("hub tests must not open sockets")


class _NoPopen:
    """subprocess.Popen replacement that refuses (no ollama, nvidia-smi, PowerShell or git)."""

    def __init__(self, *args, **kwargs):
        """Refuse with the rule."""
        raise RuntimeError("hub tests must not start processes")


# Kept for the one hub test file that needs real processes (test_guard runs
# git): the patch below is process-wide, so it has no other way back to them
# when a file that imported this module shares its process.
REAL_POPEN = subprocess.Popen

socket.socket = _NoSocket
socket.create_connection = _no_connection
subprocess.Popen = _NoPopen


@contextlib.contextmanager
def only_go_ahead_missing():
    """A shell where the owner's go-ahead is the one thing missing, with every way out watched.

    Agent variables are taken away for the block: with them a command is refused for being run by an agent, which
    proves nothing about the go-ahead. The go-ahead is removed, never set. Sockets and processes already raise in
    hub tests, but a command could swallow that error, so they are also checked for having been tried at all.
    """
    import target_paths  # noqa: PLC0415 - imported after _isolation, like every user of it

    drop = {*target_paths.agent_variables(dict(os.environ)), target_paths.OWNER_GO_ENV}
    env = {name: value for name, value in os.environ.items() if name not in drop}
    tried = RuntimeError("contacted without the owner's go-ahead")
    with mock.patch.dict(os.environ, env, clear=True), \
            mock.patch.object(socket, "socket", side_effect=tried) as sockets, \
            mock.patch.object(socket, "create_connection", side_effect=tried) as connections, \
            mock.patch.object(subprocess, "Popen", side_effect=tried) as processes:
        yield
    for watched in (sockets, connections, processes):
        watched.assert_not_called()


def fixture_dir(stream: str) -> Path:
    """Return ``scripts/.shared/hub/tests/fixtures/<stream>/`` for one hub stream.

    The folder is not created: a stream adds its own fixtures in its own PR.
    *stream* must be a single plain folder name (for example ``spans``),
    because a separator or ``..`` would let a test read or write outside
    the hub fixtures folder.
    """
    # Reject empty names, path separators and dot names; each would resolve
    # to the fixtures root itself or to a folder outside it.
    if not stream or stream in (".", "..") or any(sep in stream for sep in ("/", "\\", ":")):
        raise ValueError(f"fixture stream must be a plain folder name, got {stream!r}")
    return FIXTURES / stream

"""The go-ahead a real model run needs (contributor rule 1, ruling D1, WS10 task 5).

The Ollama client will not open a connection without a ``GoAhead``, and it
checks the go-ahead again before every request. Two kinds exist:

* ``owner_run``: the owner typed a run in their own terminal and set
  ``SAROPA_TRANSLATE_OWNER_GO`` for that one run (rule 1.2; the name and
  value come from ``target_paths``, the repository's one definition).
* ``owner_job`` (and ``owner_action`` for one clicked setup fix, R30): a
  daemon job the owner queued or scheduled (D1); its owner
  record must pass ``daemon.schema.check_owner`` (an owner actor, a known
  surface, no agent variables at creation, a checked session token for API
  surfaces).

Both refuse whenever agent environment variables are present in the
process (``target_paths.agent_variables``, the one list the benchmark and
the daemon use too): an agent session never starts a model, whatever it set.
"""
from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

OWNER_RUN = "owner_run"
OWNER_JOB = "owner_job"
_I18N = Path(__file__).resolve().parents[2] / "i18n"


class NoGoAhead(PermissionError):
    """A real model run was refused: no owner go-ahead, or an agent session."""


def _target_paths():
    """The repository's gate module (``OWNER_GO_ENV``, ``OWNER_GO_VALUE``); it is imported flat."""
    # Same import as hub/storage.py: target_paths sits in the i18n folder.
    if str(_I18N) not in sys.path:
        sys.path.insert(0, str(_I18N))
    import target_paths  # noqa: PLC0415 - deferred so importing the hub has no side effect
    return target_paths


def agent_variables(environ: Mapping[str, str]) -> list[str]:
    """Agent-session variables present in *environ* (``target_paths``' one list)."""
    return _target_paths().agent_variables(dict(environ))


@dataclass(frozen=True)
class GoAhead:
    """Proof that the owner asked for this run. Build one with ``owner_run`` or ``owner_job``.

    Fields:
        kind: ``owner_run`` or ``owner_job``.
        owner: the job's owner record (``owner_job`` only).
        environ: the environment checked; None means ``os.environ`` at each check.
    """

    kind: str
    owner: Mapping | None = None
    environ: Mapping[str, str] | None = field(default=None, compare=False)
    # The agents.access level in force for an agent job (D36, WS25); None for an owner job.
    agent_level: str | None = None

    @classmethod
    def owner_run(cls, environ: Mapping[str, str] | None = None) -> GoAhead:
        """The go-ahead of a terminal run; raises ``NoGoAhead`` when it is not given."""
        go = cls(OWNER_RUN, None, environ)
        go.check()
        return go

    @classmethod
    def owner_job(cls, job: Mapping, environ: Mapping[str, str] | None = None, *,
                  agent_level: str | None = None) -> GoAhead:
        """The go-ahead of an owner-queued daemon job (D1); raises ``NoGoAhead`` otherwise.

        An agent job (D36) passes only with *agent_level*, the access level in
        force for its project, at a level that allows it.
        """
        go = cls(OWNER_JOB, dict(job.get("owner") or {}), environ, agent_level)
        go.check()
        return go

    @classmethod
    def owner_action(cls, owner: Mapping, environ: Mapping[str, str] | None = None) -> GoAhead:
        """The go-ahead of one action the owner clicked (a WS22 setup fix, ruling R30).

        *owner* is an owner record in the daemon's shape
        (``daemon.schema.owner_record``: surface, confirmation, time, agent
        variables, checked session token); it is checked like a job's.
        """
        return cls.owner_job({"owner": owner}, environ)

    def check(self) -> None:
        """Raise ``NoGoAhead`` unless the go-ahead holds right now."""
        env = os.environ if self.environ is None else self.environ
        found = agent_variables(env)
        # Checked first: an agent is stopped even when it also set the other gates.
        if found:
            raise NoGoAhead(f"agent environment variables are present ({', '.join(found)}); "
                            "a model run starts only from the owner's own terminal or an owner-queued job")
        if self.kind == OWNER_RUN:
            tp = _target_paths()
            # Rule 1.2: only the owner sets this, for one run.
            if env.get(tp.OWNER_GO_ENV, "").strip().lower() != tp.OWNER_GO_VALUE:
                raise NoGoAhead(f"a real run needs {tp.OWNER_GO_ENV}={tp.OWNER_GO_VALUE}, set by the owner "
                                "for this run; use --dry-run to see the requests without contacting anything")
            return
        if self.kind == OWNER_JOB:
            from daemon import (
                schema,  # noqa: PLC0415 - the daemon's D1 owner rules, loaded on use
            )
            problems = schema.check_owner(self.owner, agent_level=self.agent_level)
            if problems:
                raise NoGoAhead("the job's owner record is not valid: " + "; ".join(problems))
            return
        raise NoGoAhead(f"unknown go-ahead kind {self.kind!r}")

"""Translating strings (WS10 tasks 4 and 6): the attempt ladder, parking, and the run parts.

* ``ladder``: ``LadderEngine``, the C7 ``Engine`` (plan 3.9 steps 1-5).
* ``parking``: parked strings, the review queue's source (plan 3.9 step 5).
* ``runner``: one run over a project's strings, writing only through C6
  (``hub.write.commit_value``); used by ``translate.py run`` and the daemon.
* ``jobs``: the daemon's ``RunParts`` (WS11) built on ``runner``.

Nothing here writes a catalog except through ``commit_value``.
"""
from __future__ import annotations

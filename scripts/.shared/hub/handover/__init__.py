"""Brief for AI Tool: the hub side (``translate.py handover``; contract ``docs/contracts/handover.v1.md``).

* ``groups``: which problems go into a brief, and the cut into parts of at most 40 texts;
* ``build``: the plan, the briefs and their manifests (and the Markdown page);
* ``store``: the saved briefs in the tool's data folder;
* ``check``: the files against a manifest, per text fixed / still open / other problem / untouched / removed.

Nothing here is written into the project. A brief is made only after the files it lists are copied into
the hub's backup folder (``hub.write.file_undo``), and a check arms that copy as the Undo.
"""
from __future__ import annotations

from . import build, check, groups, store

__all__ = ["build", "check", "groups", "store"]

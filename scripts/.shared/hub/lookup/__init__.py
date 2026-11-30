"""One text in every language of a project, for hover in code (contract ``lookup``).

Read only by construction: this package imports the adapters (read side),
the validators, the project config and the registry reader, and nothing
that writes, translates or talks to a model.

* ``index``: finds the project's translation files and keeps them in memory,
  rereading the ones that changed on disk.
* ``serve``: the request and reply lines of ``docs/contracts/lookup.md``.
"""
from __future__ import annotations

from .index import NoFiles, ProjectIndex, UnknownKey
from .serve import answer, serve

__all__ = ["NoFiles", "ProjectIndex", "UnknownKey", "answer", "serve"]

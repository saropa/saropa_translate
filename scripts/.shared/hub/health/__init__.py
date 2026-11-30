"""The unified project check behind ``translate.py health`` (contract ``project-check.v1``).

* ``check``: the one pass (``check.run``), its steps and saving.
* ``project``: which project a folder is, its settings and silent registration.
* ``catalogs``: reading and judging each language file, reusing unchanged ones.
* ``unused``: the unused-text scan and where code uses each text.
* ``document``: the counting rules that turn the results into the document.
* ``kinds``: which validator check belongs to which plain problem kind.
* ``store``: what is kept between checks, in the tool's data folder only.

Read only for the project; it runs no model.
"""
from __future__ import annotations

from .check import Outcome, run
from .document import FAILED, NO_FILES, OK, ONLY_ENGLISH, SCHEMA

__all__ = ["FAILED", "NO_FILES", "OK", "ONLY_ENGLISH", "SCHEMA", "Outcome", "run"]

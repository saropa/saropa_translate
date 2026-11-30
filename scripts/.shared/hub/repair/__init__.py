"""Safe repair engine: mechanical, provable repairs of broken translations (WOW 2).

No model, no guessing. Three repairs only (contract ``docs/contracts/repair.v1.md``):

* ``restore_placeholder_name``: a placeholder renamed one to one
  (``{anzahl}`` back to ``{count}``);
* ``restore_lost_placeholder``: a placeholder that was dropped, put back
  where its English neighbor pins it without doubt;
* ``add_plural_form``: a plural form the language needs, copied from the
  value's own ``other`` form and marked for review.

Every repair is re-validated before it is offered, and every write goes
through ``hub.write.commit.commit_value`` with a backup.

Modules: ``kinds`` (project-check kinds and ids), ``fixes`` (the three
repairs on parsed text), ``engine`` (scan, plan, apply).
"""
from __future__ import annotations

"""Find and redo translations made by older engines (owner request "find and redo old translations").

Parts, each a module of this package:

* ``oldcache``: read-only reader of the old generators' caches
  (``mt_strings.json`` with ``mt_provenance.json`` beside it), keyed the way
  ``i18n/mt_fallback.py`` keys them.
* ``find``: the engine behind each shipped value of a project, from the
  hub's own provenance records first and the old caches second.
* ``generator``: whether a project's old generator would later put its
  cached values back over values the hub wrote (reads project code only).
* ``journal``: old and new value of every redone string, kept in the hub
  folder so the owner can keep the new value or restore the old one.

Nothing here writes into a project: catalog writes go through
``hub.write.commit_value`` from the CLI (``hub.cli.redo``), and only for a
registered project whose migration the owner approved.
"""

"""The brand list as one document for a screen (``brand-list.v1`` view), and the one edit the store lacks.

``brand_list`` owns the stored decisions and the effective answer. A screen needs the layers apart, so a developer
who does not read the target language can see WHICH words are kept as written, WHERE each came from and which of
them can be changed: the shipped defaults (each switchable off per project), the tool-wide words, the project's own
``dnt_terms`` and the words the developer accepted. This module only reads those layers and shapes them; it never
decides what a brand is.

``forget`` is the Undo of an accept or a not-a-brand decision: the word leaves both decision lists and is offered
as a suggestion again (``reject`` would store the opposite decision, ``accept`` the same one).
"""
from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from . import brand_list

# The document kind a screen checks before it reads the rest.
VIEW_SCHEMA = "brand-list-view.v1"


def _is_off(stored: dict, project: str, term: str) -> str | None:
    """Where a shipped term is switched off: ``"project"``, ``"all"`` (every project) or None while it is on."""
    if term in stored["switched_off"].get(project, ()):
        return "project"
    if term in stored["switched_off"].get(brand_list.ALL_PROJECTS, ()):
        return "all"
    return None


def view(project: str, project_terms: Sequence[str] = (), root: Path | None = None) -> dict:
    """The layers of the brand list for *project*, ready for a screen.

    ``shipped`` lists each built-in word once (a word several scopes share is one row) with its switched-off state
    for this project: ``off`` is None while it applies. ``effective`` is the parser's answer, the words that are
    masked before translation and checked afterwards; it is what the plain explanation counts.
    """
    base = root or brand_list.hub_root()
    stored = brand_list.state(base)
    seen: dict[str, None] = {}
    for term, _scopes in brand_list.SHIPPED:
        seen.setdefault(term)
    shipped = [{"term": term, "off": _is_off(stored, project, term)} for term in seen]
    return {
        "schema": VIEW_SCHEMA,
        "project": project,
        "shipped": shipped,
        "tool_wide": list(brand_list.tool_wide(base)),
        "project_terms": list(project_terms),
        "accepted": list(stored["accepted"].get(project, ())),
        "rejected": list(stored["rejected"].get(project, ())),
        "effective": list(brand_list.effective(brand_list.SCOPE_PARSER, project=project,
                                               project_terms=tuple(project_terms), root=base)),
    }


def forget(project: str, term: str, root: Path | None = None) -> bool:
    """Take *term* out of the accepted and the refused lists of *project*; True when the stored file changed."""
    # Both edits run (no short circuit): a word can only be on one list, but the second is cheap and a hand-edited
    # file may hold it on both.
    first = brand_list._edit("accepted", project, term, False, root)  # noqa: SLF001 - same package, one store
    second = brand_list._edit("rejected", project, term, False, root)  # noqa: SLF001
    return first or second

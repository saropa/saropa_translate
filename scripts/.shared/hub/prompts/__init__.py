"""Prompts for the hub's translation engines (WS10 tasks 1-2, hub plan 3.6, 3.7, 4.2).

* ``modes``: the placeholder representation per span kind, as
  configuration (ruling D8 waits on E1b; only the default changes then).
* ``catalog``: the wording that names a masked brand term to the model (single source).
* ``encode``: raw, tag and sentinel encoders and their exact decoders.
* ``units``: what goes to the model (edges, ICU branches, sentences) and
  how code puts the answer back together.
* ``element_notes``: what the fixed elements hold, from catalog metadata.
* ``builder``: the prompt contract, the per-model prompt adapters, retry
  defect lines and answer parsing.

``PROMPT_VERSION`` is stored with every engine value (C6 provenance), so a
later prompt change can be told apart in the history. Bump it on any change
to wording, element naming, encoders or answer parsing.
"""
from __future__ import annotations

from . import builder, catalog, element_notes, encode, languages, modes, units

# 4: ordinal branch hints name the written form.
# 5: Chinese region tags read their own names (zh-TW "Traditional Chinese (Taiwan)", zh-HK,
#    zh-CN), and the WS27 Spanish and French region varieties are named.
# 6: ARB "=N" forms Flutter shows for other counts are asked for as their keyword, or (count written
#    outside the block) told to hold no number; a retry line names that defect.
# 7: answer parsing turns typed backslash-n into real line breaks when they stand one for one for the
#    English breaks; retry lines name typed line breaks, letters of another alphabet, invented tags
#    and chat replies.
# 8: a "one" (or "zero", "two") form asked for in place of an ARB "=N", or from an English literal "one{1 file}",
#    is sent the singular words with the count in place of the digit, not the English "other" text, with a
#    hint saying to keep them. Every text held under 7 (run-dry.v1 held[], hold plural_number_outside) is sent again
#    once on the first run under 8, since runner.held_reason holds only a park made with the current prompt version;
#    a text that parks again on the same case is held again from then on.
# 9: placeholder metadata reaches the prompt ("What the elements hold:": ARB type, sample value and
#    description; a VS Code comment naming a placeholder), and a general VS Code comment is sent as "Where it
#    appears". Present values are not touched; texts held under 8 are sent once more on the next run.
#    The same version also covers the project's "About the product" and "Its users" lines (builder.PRODUCT_KEYS):
#    they are the project's own setting, absent unless set, so no separate bump is made for them; a project
#    without them gets the version 9 prompt word for word.
#    Also under 9: with the project's nearby texts setting on (default), a string goes with up to three finished
#    translations of its screen, and an ICU branch or sentence part with its whole English message, both marked
#    reference only; an answer that copies them is refused and retried (reference_echo). With the setting off no
#    reference block is sent. Stored values are not marked outdated by any of this (levels compare the English
#    only); a text held under 8 is sent again once by the next run the person starts, as on the bump to 8.
# 10: a retry after a repeated word (loop.echo, loop.run) says to write each word once. First prompts are
#     unchanged; as on every bump, a text held under 9 is sent again once.
# 11: the ordinal branch hint names the written form for four more languages (bn, ru, uk, ur, from the CLDR 49
#     RBNF rulesets in hub/validate/ordinal_forms.py). Other languages get the version 10 prompt word for word.
# 12: the same hint for de, pl, tr (2.), fa (2م) and fil (ika-2), the spelling in common use (owner ruling 2026-12-13:
#     no native speakers to ask; fixed on a report). Other languages get the version 11 prompt word for word.
# 13: a masked brand term is named in the element line: '<x1/> (1 time, the product name "Saropa": keep it
#     exactly)' instead of '<x1/> (1 time, a product name)' (wording in prompts/catalog.py; the Chinese
#     adapter names it too). The stand-in form and the post-check are unchanged. Only prompts of a text
#     holding a brand term differ from version 12; a text held under 12 is sent again once only when its English holds a brand term (PLAIN_TEXT_SAME_AS).
# A model with a profile (hub.prompts.profiles) stores "<PROMPT_VERSION>+<profile>.<revision>" in the provenance of its
# values (profiles.stamp). A change to one profile's prompt bumps that profile's ``revision``, not this version: a bump
# here makes runner.held_reason send every held text of every model again. Readers that compare with PROMPT_VERSION
# use profiles.base_of.
PROMPT_VERSION: str = "13"
# Earlier versions whose prompt is word for word the current one for a text that holds NO masked brand term (the
# version 13 change names a brand term; nothing else moved). A held (parked) text of such a version stays held
# unless its English holds a brand term; add the previous version here when a bump touches one feature only.
# Used by hub.translate.runner.held_reason, which otherwise needs the park's version to equal PROMPT_VERSION.
PLAIN_TEXT_SAME_AS: frozenset[str] = frozenset({"12"})
# The PROMPT_VERSION the set above was last reviewed for. MAINTENANCE STEP on every PROMPT_VERSION bump: decide
# whether the new prompt is word for word the old one for a brand-free text. If yes, add the previous version to
# PLAIN_TEXT_SAME_AS; if not (the bump touches every prompt), leave the set out of it so parked texts are sent
# again. Either way set this to the new PROMPT_VERSION. test_held_prompt_revision fails until you do, because a
# forgotten set would keep brand-free parked texts held forever (or release them for nothing).
PLAIN_TEXT_SAME_AS_REVIEWED_AT: str = "13"

__all__ = ["PROMPT_VERSION", "PLAIN_TEXT_SAME_AS", "builder", "catalog", "element_notes", "encode", "languages", "modes", "units"]

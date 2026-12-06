"""Prompts for the hub's translation engines (WS10 tasks 1-2, hub plan 3.6, 3.7, 4.2).

* ``modes``: the placeholder representation per span kind, as
  configuration (ruling D8 waits on E1b; only the default changes then).
* ``encode``: raw, tag and sentinel encoders and their exact decoders.
* ``units``: what goes to the model (edges, ICU branches, sentences) and
  how code puts the answer back together.
* ``builder``: the prompt contract, the per-model prompt adapters, retry
  defect lines and answer parsing.

``PROMPT_VERSION`` is stored with every engine value (C6 provenance), so a
later prompt change can be told apart in the history. Bump it on any change
to wording, element naming, encoders or answer parsing.
"""
from __future__ import annotations

from . import builder, encode, languages, modes, units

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
# 9: with the project's nearby texts setting on (default), a string goes with up to three finished translations of
#    its screen, and an ICU branch or sentence part with its whole English message, both marked reference only; an
#    answer that copies them is refused and retried (reference_echo). With the setting off the prompts are exactly
#    those of 8. Stored values are not marked outdated by this (levels compare the English only); a text held under
#    8 is sent again once by the next run the person starts, as on the bump to 8.
PROMPT_VERSION: str = "9"

__all__ = ["PROMPT_VERSION", "builder", "encode", "languages", "modes", "units"]

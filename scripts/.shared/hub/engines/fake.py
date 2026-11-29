"""Scripted fake backend (WS10 task 3): every ladder test runs on it, no model, no socket.

``FakeBackend(script)`` answers each call with the next entry of *script*;
the last entry repeats once the script runs out. An entry is either a
literal answer (text the "model" returns, in the encoded form it saw) or a
behavior name applied to the unit the call carries:

* ``ok``: a pseudo-translation that keeps every element and changes every
  word (each word gets ``FAKE_SUFFIX``), so it passes the hard checks and
  never equals the English;
* ``echo``: the unit text unchanged (an English copy);
* ``drop``: ``ok`` with the first element removed (T5's cause);
* ``duplicate``: ``ok`` with the first element twice;
* ``residue``: ``ok`` with the first element replaced by a mangled sentinel;
* ``preamble``: ``ok`` after prompt wording the leak check catches;
* ``empty``: an empty answer;
* ``runaway``: ``ok`` repeated far past four times the source length;
* ``truncated``: ``ok`` with ``done_reason`` "length";
* ``bad_json``: not JSON (for structured calls);
* ``timeout``, ``down``: raise ``Transient`` (not attempts);
* ``stall``: raise ``Stalled`` (a streamed answer that stopped mid-answer).

Structured calls get ``{"translation": ...}`` around the answer, except
``bad_json``. A batch call (``ModelCall.batch``) gets ``{"items": [...]}``
with the behavior applied to every string of the batch. Every call is
recorded in ``calls`` for assertions.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from .base import ModelCall, ModelReply, Stalled, Transient

FAKE_SUFFIX = "ë"
FAKE_DIGEST = "sha256:fake"
BEHAVIORS = ("ok", "echo", "drop", "duplicate", "residue", "preamble", "empty", "runaway",
             "truncated", "bad_json", "timeout", "down", "stall")
# A mangled sentinel the C2 residue check reports.
MANGLED = "ZZ 9 ZZ"
# Prompt wording the C2 leak check reports (a phrase from the contract).
LEAK = "Translate every other word."
_WORD = re.compile(r"\w+", re.UNICODE)


def pseudo_translate(text: str, forms: Sequence[str]) -> str:
    """Every word outside the element forms gets ``FAKE_SUFFIX``; elements are kept byte for byte."""
    if not forms:
        return _WORD.sub(lambda m: m.group() + FAKE_SUFFIX, text)
    # Split on the forms (longest first), so no element is touched.
    pattern = re.compile("(" + "|".join(re.escape(f) for f in sorted(set(forms), key=len, reverse=True)) + ")")
    parts = pattern.split(text)
    return "".join(p if i % 2 else _WORD.sub(lambda m: m.group() + FAKE_SUFFIX, p) for i, p in enumerate(parts))


@dataclass
class FakeBackend:
    """A backend that answers from a script (see the module doc)."""

    # Default: always the clean pseudo-translation (BEHAVIORS[0] is "ok").
    script: Sequence[str | Callable[[ModelCall], str]] = (BEHAVIORS[0],)
    calls: list[ModelCall] = field(default_factory=list)
    digest: str | None = FAKE_DIGEST

    def complete(self, call: ModelCall) -> ModelReply:
        """The next scripted answer for *call*."""
        self.calls.append(call)
        entry = self.script[min(len(self.calls), len(self.script)) - 1]
        # A callable entry computes its answer from the call (tests that need the prompt).
        if callable(entry):
            # A batch answer is returned as the callable wrote it (the test builds the items JSON).
            if call.batch:
                return ModelReply(entry(call), "stop", {})
            return self._wrap(call, entry(call), None)
        if entry in ("timeout", "down"):
            raise Transient(entry)
        if entry == "stall":
            raise Stalled("no token for stall_seconds")
        if entry not in BEHAVIORS:
            return self._wrap(call, entry, None)
        if call.batch:
            return self._batch(call, entry)
        return self._behave(call, entry)

    def _batch(self, call: ModelCall, entry: str) -> ModelReply:
        """A batch answer: the behavior applied to each string, as ``{"items": [...]}``."""
        if entry == "bad_json":
            return ModelReply("{not json", "stop", {})
        items = []
        for n, (text, forms) in enumerate(call.batch, 1):
            one = ModelCall(call.model, call.messages, call.options, False, call.keep_alive, text, forms)
            items.append({"id": n, "translation": self._behave(one, entry).content})
        return ModelReply(json.dumps({"items": items}, ensure_ascii=False), "stop",
                          {"prompt_tokens": 10 * len(items), "output_tokens": 5 * len(items), "model_ms": len(items)})

    def model_digest(self, model: str) -> str | None:
        """The fake digest, so provenance tests see one."""
        return self.digest

    def _behave(self, call: ModelCall, entry: str) -> ModelReply:
        """Apply one behavior to the call's unit."""
        ok = pseudo_translate(call.unit_text, call.forms)
        first = call.forms[0] if call.forms else None
        done = None
        if entry == "ok":
            text = ok
        elif entry == "echo":
            text = call.unit_text
        elif entry == "drop":
            text = ok.replace(first, "", 1) if first else ok
        elif entry == "duplicate":
            text = ok.replace(first, first + " " + first, 1) if first else ok
        elif entry == "residue":
            text = ok.replace(first, MANGLED, 1) if first else ok + " " + MANGLED
        elif entry == "preamble":
            text = f"{LEAK} {ok}"
        elif entry == "empty":
            text = ""
        elif entry == "runaway":
            # Five copies are always over the plan 6.7 limit of four times the source.
            text = " ".join([ok] * 5)
        elif entry == "truncated":
            text, done = ok, "length"
        else:   # bad_json
            return ModelReply("{not json", "stop", {})
        return self._wrap(call, text, done)

    @staticmethod
    def _wrap(call: ModelCall, text: str, done: str | None) -> ModelReply:
        """Structured calls get the JSON wrapper; plain calls the text."""
        content = json.dumps({"translation": text}, ensure_ascii=False) if call.structured else text
        return ModelReply(content, done or "stop", {"prompt_tokens": 10, "output_tokens": 5, "model_ms": 1})

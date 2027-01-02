"""The attempt ladder (WS10 task 4, hub plan 3.9): the ``Engine`` of contract C7.

For one string, each translation unit (``hub.prompts.units``: the top level
and every ICU branch) climbs the ladder on its own and stops at the first
answer that passes:

1. the configured mode and prompt;
2. the same mode again, the prompt naming the exact defect, temperature raised;
3. the alternate mode for the failing span kinds (raw to tag, tag to raw);
4. a split: at the line breaks when an answer lost or changed them (any
   length), else at sentence gaps for a unit longer than ``split_chars``;
   each part climbs steps 1-3, then the joined unit is checked again;
5. park: status ``parked``, the reason and findings kept, no value.

The assembled string is then validated as a whole (C2) and checked against
the English copy rule; any hard finding parks it.

Never (plan 3.9): append a missing token or strip an unknown one (the
decoder only swaps stand-ins), write English as a translation, or count a
transient failure (timeout, server down, yield) as an attempt: a
``Transient`` from the backend ends the request with status ``transient``
and the caller tries again later. An answer over four times the source
length is a runaway (plan 6.7) and parks at once; so does a streamed
answer that stops sending tokens mid-answer (``Stalled``, plan 6.7).
A backend that refuses one runaway answer (Ollama's "token repeat limit
reached") replies with ``done_reason`` ``runaway`` and parks the same way
(W2). A server error (``Transient("server_error")``) is sent again, up to
``SERVER_ERROR_LIMIT`` in a row, before it ends the request as transient.

``translate_many`` sends several short strings of one locale in one request
(plan 3.6 batches, ``batch_size`` setting). Each answer of the batch is
checked exactly as a single answer is; a string whose batch answer fails,
or that cannot be batched (ICU branches, longer than ``split_chars``, an
adapter without batch wording), climbs the single-string ladder instead,
so a batch only ever saves calls and never lowers the bar.

A request's nearby texts (``references``) go with every call as reference
only; an ICU branch or sentence part also sees the whole message
(``show_whole``). Neither may make ``num_ctx`` grow, and an answer that
copies them is refused (``builder.REFERENCE_ECHO``) and retried with the
defect named, like any other.

The ladder never writes; callers commit ``ok`` values through C6.
"""
from __future__ import annotations

import dataclasses
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from hub.engines.base import (
    OK,
    PARKED,
    REASON_FINDINGS,
    REASON_FORMAT,
    REASON_RUNAWAY,
    REASON_SERVER_ERROR,
    REASON_STALLED,
    RUNAWAY_DONE,
    RUNAWAY_FACTOR,
    TRANSIENT,
    Backend,
    ModelCall,
    ModelReply,
    Stalled,
    Transient,
    TranslateRequest,
    TranslateResult,
)
from hub.prompts import PROMPT_VERSION, builder, profiles, units
from hub.prompts import encode as enc
from hub.prompts import modes as md
from hub.spans import IcuBlock, Parsed, Span
from hub.translate import parking
from hub.validate import HARD, Finding, ValidateContext, finding, validate
from hub.validate.format import has_words
from hub.validate.icu import outside_case
from hub.validate.edge_repair import repair_output
from hub.validate.leaks import strip_control_tokens
from hub.validate.passthrough import is_invariant_term, is_latin_locale, only_units

# Words of this many letters or more make a text worth translating (the same bar as ``script.english_leftover``).
_WORD_RE = re.compile(r"[^\W\d_]{4,}")
# Any word at all (two letters or more): what is left of a text once placeholders and symbols are gone.
_ANY_WORD_RE = re.compile(r"[^\W\d_]{2,}")
# A placeholder such as {multiplier} or {0}; its name is a code, not a word to translate.
_PLACEHOLDER_RE = re.compile(r"\{[^{}]*\}")
# An identical answer is accepted (Latin-script language only) for a text of fewer words than this: a sentence
# kept in English is a real untranslated string, a word or two ("Standard", "Alex Morgan") is often the same.
ECHO_MAX_WORDS = 3

DEFAULT_RETRY_TEMPERATURE = 0.3
# The checks whose failure means the model could not keep the line breaks.
_BREAK_CHECKS = frozenset({"parity.newline_count", "newline.escaped"})
DEFAULT_SPLIT_CHARS = 200
DEFAULT_KEEP_ALIVE = "10m"
# num_ctx grows in these steps when a prompt does not fit (plan 5.6).
CTX_STEP = 1024
# A short unit still gets room for a longer language: runaway is measured
# against at least this many characters.
RUNAWAY_FLOOR = 8
# W2: a server error stops the run only when it comes this many times in a row for one call. One 500
# (a passing memory squeeze) used to end a whole run.
SERVER_ERROR_LIMIT = 3
# Seconds between sends of a call that met a server error, so a passing squeeze has a moment to clear.
SERVER_ERROR_PAUSE = 1.0


class _Runaway(Exception):
    """An answer far longer than its source (plan 6.7): park now, no further step."""


@dataclass
class _Tally:
    """Counters across all calls of one request."""

    attempts: int = 0
    calls: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0
    model_ms: int = 0
    step: int = 1
    # Kinds of whitespace/line-break repair (edge_repair) that rescued an answer this request used.
    repairs: list[str] = field(default_factory=list)
    # True once a unit's identical answer was accepted because two separate asks returned it (``_echo_twice``).
    # The whole-string check reads it so it does not park that same copy, and the result tells the caller to
    # remember it (meta ``echo_accepted``) so later runs and the write gate do not refuse it again.
    echo_accepted: bool = False

    def add(self, timings: Mapping[str, int]) -> None:
        """Add one reply's counters."""
        self.calls += 1
        self.prompt_tokens += int(timings.get("prompt_tokens", 0))
        self.output_tokens += int(timings.get("output_tokens", 0))
        self.model_ms += int(timings.get("model_ms", 0))


@dataclass
class _Outcome:
    """One unit's result: the decoded answer, or why it failed."""

    text: str | None
    findings: list[Finding] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    raw: str | None = None
    encoded: enc.Encoded | None = None
    # Repair kinds applied to this answer before it was judged (edge_repair); empty when it came as it was.
    repairs: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        """True when the answer has no hard finding and no format problem."""
        return self.text is not None and not self.problems and all(f.severity != HARD for f in self.findings)

    def failing_kinds(self) -> set[str]:
        """Span kinds the failure is about: from findings, and elements whose count changed."""
        kinds = {f.span_kind for f in self.findings if f.span_kind and f.severity == HARD}
        if self.encoded is not None and self.raw is not None:
            counts = builder.count_forms(self.encoded, self.raw)
            kinds |= {e.kind for e in self.encoded.elements if counts[e.form] != e.count}
        return kinds


def _looped_answer(level, unit, outcome) -> str | None:
    """The whole answer of a one-part string that failed only for repeated words, else None.

    Such a text is held (``parking.HOLD_REPEAT``) and its answer is offered with
    the word said once, so the answer must travel with the park. A string of
    several parts has no whole answer once one part fails.
    """
    hard = [f for f in outcome.findings if f.severity == HARD]
    if outcome.text is None or outcome.problems or not hard or len(level.units()) != 1:
        return None
    # Every repeated-word check (parking.LOOP_IDS is the one list of them), so a held text carries its answer.
    if any(f.check_id not in parking.LOOP_IDS for f in hard):
        return None
    return units.assemble(level, {unit.path: outcome.text})


class LadderEngine:
    """C7 ``Engine`` over a ``Backend`` (the Ollama backend or the fake)."""

    def __init__(self, backend: Backend, *, retry_temperature: float = DEFAULT_RETRY_TEMPERATURE,
                 split_chars: int = DEFAULT_SPLIT_CHARS, keep_alive: str = DEFAULT_KEEP_ALIVE,
                 server_error_pause: float = SERVER_ERROR_PAUSE) -> None:
        """Bind the backend and the ladder's settings (``hub.engines.settings`` supplies them).

        *server_error_pause* is the wait before a call that met a server error is sent again (tests pass 0).
        """
        self.backend = backend
        self.retry_temperature = retry_temperature
        self.split_chars = split_chars
        self.keep_alive = keep_alive
        self.server_error_pause = server_error_pause
        self._batch_reason = "transient"
        # The plain cause of the last transient failure (``Transient.detail``), put on transient results' meta so
        # the daemon job and its log say what failed instead of only the reason code.
        self._transient_detail = ""

    # -- public ---------------------------------------------------------------
    def translate(self, req: TranslateRequest) -> TranslateResult:
        """Climb the ladder for *req*; never raises for a model failure (see the module doc)."""
        started = time.perf_counter()
        self._model = req.model
        tally = _Tally()
        ctx = req.validate_context()
        level = units.plan(req.parsed, req.locale, req.context.get("language"))
        modes = md.ModeConfig(req.mode, req.kind_modes)
        answers: dict[tuple[str, ...], str] = {}
        last: _Outcome | None = None
        try:
            for unit in level.units():
                outcome = self._unit(req, unit, modes, ctx, tally)
                last = outcome
                if not outcome.passed:
                    # Fix: 'format' needed no findings at all, so a format problem beside a soft finding (an
                    # identical answer also raises english.leftover) was reported as 'findings' although only the
                    # problem failed the unit. Only a hard finding makes it a findings park.
                    hard = any(f.severity == HARD for f in outcome.findings)
                    return self._result(None, outcome.findings, tally, PARKED,
                                        REASON_FORMAT if outcome.problems and not hard else REASON_FINDINGS,
                                        started, 5, answer=_looped_answer(level, unit, outcome),
                                        problems=outcome.problems)
                answers[unit.path] = outcome.text
            # Inside the try: the retry is a model call and may be transient too.
            self._redo_shared(req, level, answers, modes, ctx, tally)
        except Transient as exc:
            # Plan 3.9: not an attempt; the caller retries the string later. The plain cause goes with it.
            self._transient_detail = getattr(exc, "detail", "") or ""
            return self._result(None, [], tally, TRANSIENT, exc.reason, started, tally.step)
        except _Runaway:
            return self._result(None, last.findings if last else [], tally, PARKED, REASON_RUNAWAY, started, 5)
        except Stalled:
            return self._result(None, last.findings if last else [], tally, PARKED, REASON_STALLED, started, 5)
        return self._whole(req, level, answers, ctx, tally, started)

    def _redo_shared(self, req: TranslateRequest, level, answers: dict[tuple[str, ...], str],
                     modes: md.ModeConfig, ctx: ValidateContext, tally: _Tally) -> None:
        """Ask each branch the whole-string check flags as ``icu.exact_form_shared`` once more, naming the defect.

        Fix (owner-approved hardening): that check sees the whole block, so
        no unit check could flag it and the string parked on the first
        answer, then was asked again the same way on every run. Each
        flagged branch now gets one retry with the defect line (step 2
        wording, raised temperature); a passing answer replaces the old
        one in *answers*. Bounded: one call per flagged branch, and only
        when every hard finding is this check, in its number-outside case
        (``icu.outside_case``), on a branch of this request (any other
        failure parks as before). ``_whole`` re-checks the result.
        """
        findings = validate(req.english, units.assemble(level, answers), ctx)
        hard = [f for f in findings if f.severity == HARD]
        flagged = {f.branch for f in hard if f.branch in answers}
        # Anything else failing would park the string anyway: a retry here could not save it. Fix (review):
        # only the number-outside case, whose text a retry can correct; in the other case the form itself
        # must become its keyword, which the request already plans (prompts.units._selectors).
        if not hard or any(not outside_case(f) or f.branch not in answers for f in hard):
            return
        by_path = {u.path: u for u in level.units()}
        for path in sorted(flagged):
            unit = by_path[path]
            tally.step = max(tally.step, 2)
            defects = builder.defect_lines(enc.encode(unit.items, modes), None, [f for f in hard if f.branch == path])
            # A flagged unit is always a branch, so it is a part of the whole message (part=True).
            again = self._call(req, unit.items, unit.text, unit.hint, modes, ctx, tally, defects, retry=True,
                               part=True)
            # A retry that fails its own unit check keeps the first answer; _whole then parks the string.
            if again.passed:
                answers[path] = again.text

    def _whole(self, req: TranslateRequest, level, answers, ctx: ValidateContext, tally: _Tally,
               started: float) -> TranslateResult:
        """Assemble the units' answers and check the whole string (C2, English copy)."""
        value = units.assemble(level, answers)
        findings = validate(req.english, value, ctx)
        hard = [f for f in findings if f.severity == HARD]
        # The whole string must pass too: a branch can pass alone and the block still lack a category.
        if hard:
            # The rejected answer goes with the park (meta "answer"), so a held text can offer it as a starting
            # point for a hand edit (Audit > Problems, Write by Hand); it is never written as a translation.
            return self._result(None, findings, tally, PARKED, REASON_FINDINGS, started, 5, answer=value)
        # Fix: a text of placeholders and punctuation only is never sent to the model, so its value is the
        # English; it parked as an English copy and stayed missing on every run.
        copy = _english_copy(req.english, value)
        # A copy is parked unless allowed by the project, exempt by its shape (_echo_exempt) or accepted by
        # _echo_twice earlier in this request (tally.echo_accepted): the same rule the unit check applied.
        if (copy and not req.identical_ok and not tally.echo_accepted and not _echo_exempt(req.english, ctx)
                and has_words(req.english, ctx.profile)):
            return self._result(None, findings, tally, PARKED, builder.ENGLISH_COPY, started, 5)
        result = self._result(value, findings, tally, OK, None, started, tally.step)
        # Only an identical value accepted by the two-ask rule is remembered; the caller stores it.
        if copy and tally.echo_accepted:
            result = dataclasses.replace(result, meta={**result.meta, "echo_accepted": "1"})
        return result

    # -- batches ----------------------------------------------------------------
    def batchable(self, req: TranslateRequest) -> bool:
        """True when *req* can share a request: one unit, short, an adapter with batch wording."""
        # A second try has its own options and names its own defects; a shared request could carry neither.
        if req.adapter not in builder.BATCH_ADAPTERS or req.prior is not None:
            return False
        level = units.plan(req.parsed, req.locale, req.context.get("language"))
        unit_list = level.units()
        return len(unit_list) == 1 and unit_list[0].needs_model and len(unit_list[0].text) <= self.split_chars

    def translate_many(self, reqs: Sequence[TranslateRequest]) -> list[TranslateResult]:
        """Results in *reqs* order; batchable strings of one model and locale share one call (module doc)."""
        results: list[TranslateResult | None] = [None] * len(reqs)
        groups: dict[tuple, list[int]] = {}
        for i, req in enumerate(reqs):
            if self.batchable(req):
                groups.setdefault((req.model, req.locale, req.mode, tuple(sorted(req.kind_modes.items()))),
                                  []).append(i)
        for indexes in groups.values():
            # One string alone gains nothing from the batch wording.
            if len(indexes) < 2:
                continue
            batch = self._batch([reqs[i] for i in indexes])
            if batch is None:
                # Transient: every string of the request waits for a later try (not attempts).
                return [r if r is not None else self._transient(reqs[i]) for i, r in enumerate(results)]
            for i, result in zip(indexes, batch):
                results[i] = result
        for i, req in enumerate(reqs):
            if results[i] is None:
                results[i] = self.translate(req)
        return [r for r in results if r is not None]

    def _transient(self, req: TranslateRequest, reason: str | None = None) -> TranslateResult:
        """A transient result for a string a failed batch request carried."""
        return self._result(None, [], _Tally(), TRANSIENT, reason or self._batch_reason, time.perf_counter(), 1)

    def _batch(self, reqs: Sequence[TranslateRequest]) -> list[TranslateResult | None] | None:
        """One call for *reqs*; an ok result per string whose answer passed, None for the rest.

        Returns None when the call was transient (the caller marks every
        string transient). A stalled, runaway or unreadable batch answer
        gives None for every string, so each climbs the single ladder.
        """
        started = time.perf_counter()
        first = reqs[0]
        self._model = first.model
        modes = md.ModeConfig(first.mode, first.kind_modes)
        output = builder.STRUCTURED
        prepared = []
        for req in reqs:
            level = units.plan(req.parsed, req.locale, req.context.get("language"))
            unit = level.units()[0]
            encoded = enc.encode(unit.items, modes)
            prepared.append((req, level, unit, encoded))
        inputs = [builder.PromptInput(e, r.locale, r.context, u.hint, output, (), r.references)
                  for r, _lv, u, e in prepared]
        texts = "\n".join(u.text for _r, _lv, u, _e in prepared)
        messages = builder.batch_messages(inputs)
        # The nearby texts must never be what makes num_ctx grow: if they alone would, the batch goes without them.
        if any(p.references for p in inputs):
            bare = [dataclasses.replace(p, references=()) for p in inputs]
            bare_messages = builder.batch_messages(bare)
            if self._ctx_grows(first, messages, bare_messages, texts):
                inputs, messages = bare, bare_messages
        options = self._options(first, messages, texts, False)
        # The JSON frame adds about this many tokens per string.
        options["num_predict"] += 24 * len(prepared)
        limit = sum(RUNAWAY_FACTOR * max(len(e.text), RUNAWAY_FLOOR) + 40 for *_x, e in prepared)
        batch = tuple((e.text, _forms(e)) for *_x, e in prepared)
        call = ModelCall(first.model, tuple(messages), options, True, self.keep_alive, texts, (), batch, limit,
                         first.send_think)
        try:
            reply = self._complete(call)
        except Transient as exc:
            self._batch_reason = exc.reason
            # Kept for every string of the failed batch (``_transient``), so each says what failed.
            self._transient_detail = getattr(exc, "detail", "") or ""
            return None
        except Stalled:
            return [None] * len(prepared)
        if reply.done_reason in ("length", RUNAWAY_DONE):
            return [None] * len(prepared)
        # Echoed control tokens (/no_think, <|im_end|>) are cut from the raw reply before any answer is read.
        answers = builder.parse_batch(strip_control_tokens(reply.content, "\n".join(e.text for *_x, e in prepared)),
                                      len(prepared))
        share = {k: int(v) // len(prepared) for k, v in reply.timings.items()}
        out: list[TranslateResult | None] = []
        for (req, level, unit, encoded), raw, sent in zip(prepared, answers, inputs):
            out.append(self._batch_one(req, level, unit, encoded, raw, share, started, sent.references))
        return out

    def _batch_one(self, req: TranslateRequest, level, unit, encoded: enc.Encoded, raw: str | None,
                   share: Mapping[str, int], started: float,
                   references: Sequence[tuple[str, str]] = ()) -> TranslateResult | None:
        """The ok result of one batch answer, or None when it must climb the single ladder.

        *references* are the nearby texts the batch showed this string: an
        answer that copied one climbs the single ladder, whose retry names it.
        """
        if raw is None:
            return None
        text, problem = builder.parse_answer(raw, builder.PLAIN, encoded)
        if text is None or problem or len(text) > RUNAWAY_FACTOR * max(len(encoded.text), RUNAWAY_FLOOR):
            return None
        ctx = req.validate_context()
        decoded = enc.decode(text, encoded)
        outcome = self._check(unit.text, decoded.text, decoded.leftovers, ctx, req.identical_ok, [],
                              _masks(unit.items))
        # A copied reference is not this string's translation, however clean it is.
        if not outcome.passed or builder.reference_echo(decoded.text, unit.text, references):
            return None
        tally = _Tally(attempts=1)
        tally.add(share)
        tally.repairs += outcome.repairs
        result = self._whole(req, level, {unit.path: outcome.text}, ctx, tally, started)
        # A batch answer that fails as a whole string gets the full ladder too, never a park from the batch.
        if result.status != OK:
            return None
        return TranslateResult(result.value, result.findings, result.attempts, result.status, result.reason,
                               {**result.timings, "batch": 1}, result.step, result.meta)

    # -- one unit ---------------------------------------------------------------
    def _unit(self, req: TranslateRequest, unit: units.Unit, modes: md.ModeConfig, ctx: ValidateContext,
              tally: _Tally, *, allow_split: bool = True, part: bool = False,
              whole_text: str | None = None) -> _Outcome:
        """Steps 1-4 for one unit; returns the passing outcome or the last failing one.

        *part* marks a line or sentence of a split unit: like an ICU branch (a unit
        with a path), it is one part of the whole message, which its prompt
        then shows as reference (``TranslateRequest.show_whole``). *whole_text* is
        the text a line or sentence was cut from, for the echo word count.
        """
        # A unit that was not cut is its own whole.
        whole_text = unit.text if whole_text is None else whole_text
        # Nothing to translate (only spans and punctuation): code keeps it as it is.
        if not unit.needs_model:
            return _Outcome(unit.text)
        # A branch or a sentence part sees the whole message; the top level is the whole message already.
        part = part or bool(unit.path)
        first = self._call(req, unit.items, unit.text, unit.hint, modes, ctx, tally, _prior_lines(req, unit, modes),
                           retry=False, part=part)
        if first.passed:
            return first
        tally.step = max(tally.step, 2)
        defects = builder.defect_lines(first.encoded, first.raw, first.findings, first.problems,
                                       _lang(req.locale, req.context.get("language")))
        second = self._call(req, unit.items, unit.text, unit.hint, modes, ctx, tally, defects, retry=True, part=part)
        if second.passed:
            return second
        # Two separate asks (the second naming the defect) both returned the English: in a Latin-script language
        # that is the word's real translation, not a failure, so it is accepted instead of climbing further.
        # Fix: counted per piece, "Try again." of a longer string passed the short-text rule and stayed English.
        if req.echo_twice and _echo_twice(first, second, whole_text, ctx):
            tally.echo_accepted = True
            return _Outcome(second.text, second.findings, [], second.raw, second.encoded, second.repairs)
        last = second
        tried = [first, second]
        alt = modes.alternate_for(first.failing_kinds() | second.failing_kinds())
        # Step 3 only when an alternate exists for a failing kind.
        if alt is not None:
            tally.step = max(tally.step, 3)
            third = self._call(req, unit.items, unit.text, unit.hint, alt, ctx, tally, (), retry=False, part=part)
            if third.passed:
                return third
            last = third
            tried.append(third)
        # Relaxed masking (saropa.com brand-only retry): a unit with many stand-ins that failed twice is sent once
        # more with only product names masked. Skipped when the alternate step already sent that very form.
        stand_ins = [i.kind for i in unit.items if isinstance(i, Span) and modes.mode_for(i.kind) != md.RAW]
        relaxed = modes.relaxed_for(set(stand_ins)) if len(stand_ins) > md.RELAXED_SPAN_THRESHOLD else None
        if relaxed is not None and not (alt is not None and all(
                alt.mode_for(k) == relaxed.mode_for(k) for k in set(stand_ins))):
            tally.step = max(tally.step, 3)
            fourth = self._call(req, unit.items, unit.text, unit.hint, relaxed, ctx, tally, (), retry=False, part=part)
            if fourth.passed:
                return fourth
            last = fourth
            tried.append(fourth)
        if not allow_split:
            return last
        # Fix: paragraphs the model folded into one parked the text on every run, since the sentence split
        # keeps the breaks inside a part. Split at the breaks themselves, however short the text is.
        lost_breaks = any(f.check_id in _BREAK_CHECKS for o in tried for f in o.findings)
        split = units.split_lines(unit) if lost_breaks else None
        by_line = split is not None
        if split is None and len(unit.text) > self.split_chars:
            split = units.split_sentences(unit)
        # Nothing to cut: the last answer's failure stands.
        if split is None:
            return last
        tally.step = max(tally.step, 4)
        parts: list[str] = []
        for items in split.parts:
            part_unit = units.Unit(unit.path, items, "", "", unit.hint)
            # Each piece is a part of the whole message (part=True), so its prompt can show it. A long line
            # may still be split into sentences; a sentence is never split again.
            # The whole text goes down too, so a short sentence is not accepted in English on its own length.
            piece = self._unit(req, part_unit, modes, ctx, tally, allow_split=by_line, part=True,
                               whole_text=whole_text)
            if not piece.passed:
                return piece
            parts.append(piece.text)
        # Passing or not, the joined text's own check is what the caller reads.
        joined = self._check(unit.text, split.join(parts), None, ctx, req.identical_ok, [], _masks(unit.items))
        if joined.passed:
            tally.repairs += joined.repairs
        return joined

    def _call(self, req: TranslateRequest, items, unit_text: str, hint: str, modes: md.ModeConfig,
              ctx: ValidateContext, tally: _Tally, defects: Sequence[str], *, retry: bool,
              part: bool = False) -> _Outcome:
        """One model call for one unit, decoded and checked.

        *part* is True for an ICU branch or a sentence part: with
        ``req.show_whole`` its prompt shows the whole English message as
        reference. The request's nearby texts go with every call. An answer
        that copies either is refused (``builder.REFERENCE_ECHO``), so the
        retry names that defect.
        """
        encoded = enc.encode(items, modes)
        adapter = builder.get_adapter(req.adapter)
        output = builder.STRUCTURED if req.structured else builder.PLAIN
        # Only a part that is really smaller than the message gets the whole as reference.
        whole = req.english if part and req.show_whole and req.english.strip() != unit_text.strip() else ""
        prompt = builder.PromptInput(encoded, req.locale, req.context, hint, output, tuple(defects),
                                     tuple(req.references), whole)
        messages = adapter.messages(prompt)
        # The reference blocks must never be what makes num_ctx grow (plan 5.6): if they alone would, the
        # call goes without them, exactly as it went before they existed.
        if prompt.references or prompt.whole:
            bare = dataclasses.replace(prompt, references=(), whole="")
            bare_messages = adapter.messages(bare)
            if self._ctx_grows(req, messages, bare_messages, unit_text):
                prompt, messages = bare, bare_messages
        options = self._options(req, messages, unit_text, retry)
        limit = RUNAWAY_FACTOR * max(len(encoded.text), RUNAWAY_FLOOR) + 40
        call = ModelCall(req.model, tuple(messages), options, req.structured, self.keep_alive,
                         encoded.text, _forms(encoded), (), limit, req.send_think)
        reply = self._complete(call)
        # Counted only after an answer arrived: a Transient above is not an attempt.
        tally.attempts += 1
        tally.add(reply.timings)
        if reply.done_reason == RUNAWAY_DONE:
            # The streaming backend cut the answer at the limit: a runaway (plan 6.7).
            raise _Runaway()
        # Echoed control tokens (/no_think, <|im_end|>) are cut from the raw reply before the answer is judged,
        # so a model that appends one still gives a clean translation; think blocks are left for the checks.
        text, problem = builder.parse_answer(strip_control_tokens(reply.content, encoded.text), output, encoded)
        problems = [problem] if problem else []
        if reply.done_reason == "length":
            problems.append(builder.FORMAT_TRUNCATED)
        if text is None:
            return _Outcome(None, [], problems, reply.content, encoded)
        if len(text) > RUNAWAY_FACTOR * max(len(encoded.text), RUNAWAY_FLOOR):
            raise _Runaway()
        decoded = enc.decode(text, encoded)
        outcome = self._check(unit_text, decoded.text, decoded.leftovers, ctx, req.identical_ok, problems,
                              _masks(items))
        # Fix (issue 4): an answer that repeats a reference block or another text's translation is refused like an
        # English copy; checked against what this call showed, so a call without blocks is judged as before.
        if (prompt.references or prompt.whole) and builder.reference_echo(decoded.text, unit_text, prompt.references,
                                                                          prompt.whole):
            outcome.problems.append(builder.REFERENCE_ECHO)
        outcome.raw, outcome.encoded = text, encoded
        # Only a repaired answer that was then accepted counts: a repair on a rejected attempt changed nothing.
        if outcome.passed:
            tally.repairs += outcome.repairs
        return outcome

    def _complete(self, call: ModelCall) -> ModelReply:
        """The backend's reply to *call*, sending it again after a server error (W2).

        Fix (W2): one ``Transient("server_error")`` ended the request, and the runner stops the whole run
        at the first transient result, so a single 500 stopped a run of thousands of texts. A server error
        now sends the same call again after ``server_error_pause``; only ``SERVER_ERROR_LIMIT`` in a row
        end the request as transient (and so stop the run, as before). Other transient reasons (timeout,
        server down) still stop at once: sending into a server that is gone only delays the same stop.
        """
        errors = 0
        while True:
            try:
                return self.backend.complete(call)
            except Transient as exc:
                # Only a server error is sent again; any other transient reason ends the request now.
                if exc.reason != REASON_SERVER_ERROR:
                    raise
                errors += 1
                # The limit reached: the server keeps failing, so the run stops as it always did.
                if errors >= SERVER_ERROR_LIMIT:
                    raise
                # A zero pause (tests) skips the sleep call entirely.
                if self.server_error_pause > 0:
                    time.sleep(self.server_error_pause)

    @staticmethod
    def _check(unit_text: str, value: str, leftovers, ctx: ValidateContext, identical_ok: bool,
               problems: list[str], masks: Sequence[tuple[str, str]] = ()) -> _Outcome:
        """C2 findings of one unit's decoded answer, plus decode leftovers and the English copy rule.

        *masks* replace each ICU block of the unit, on both sides, with a
        plain brace token before validating: at this point the block is
        still the English block (its branches are separate units), so its
        CLDR categories must not be judged here. The count of the token
        still catches a dropped or doubled block; the whole string is
        validated with the real blocks afterwards.
        """
        # One shared post-processing step before judging (owner ruling): edge whitespace and line-break form are
        # restored from the source, so a model's added or dropped edge space or break never fails the string. The
        # validators below are unchanged and judge the repaired text like any other answer.
        fixed = repair_output(unit_text, value, ctx.profile)
        value = fixed.text
        checked_en, checked_value = unit_text, value
        for block_text, token in masks:
            checked_en = checked_en.replace(block_text, token)
            checked_value = checked_value.replace(block_text, token)
        findings = validate(checked_en, checked_value, ctx)
        # A stand-in left after decode is residue, reported even if the C2 patterns missed its shape.
        if leftovers and not any(f.check_id == "residue.mask" for f in findings):
            findings.append(finding("residue.mask", "stand-ins left after decode: " + ", ".join(leftovers),
                                    actual=len(leftovers)))
        problems = list(problems)
        # Fix: an identical answer was refused for every text the project did not list, including invariant
        # strings ("x{multiplier}") and brand names that are the same in every language, so they parked on
        # every run. _echo_exempt names those; the project's own allowance still wins first.
        if _english_copy(unit_text, value) and not identical_ok and not _echo_exempt(unit_text, ctx):
            problems.append(builder.ENGLISH_COPY)
        return _Outcome(value, findings, problems, repairs=fixed.kinds)

    def _options(self, req: TranslateRequest, messages: Sequence[dict], unit_text: str, retry: bool) -> dict:
        """Model options for one call: request options, num_predict, num_ctx sized to fit (plan 5.6)."""
        options = dict(req.options)
        num_predict = 4 * builder.estimate_tokens(unit_text) + 64
        options["num_ctx"] = _ctx_for(_need(messages, unit_text), options["num_ctx"])
        options["num_predict"] = num_predict
        if retry:
            # Plan 3.9 step 2: temperature raised for the retry.
            options["temperature"] = max(float(options.get("temperature", 0.0)), self.retry_temperature)
        return options

    @staticmethod
    def _ctx_grows(req: TranslateRequest, messages: Sequence[dict], bare: Sequence[dict], unit_text: str) -> bool:
        """True when *messages* need a larger num_ctx than the same call without reference blocks (*bare*).

        The nearby texts and the whole message are worth a little prompt
        room, never a bigger context (it costs graphics card memory and can
        reload the model), so a call where they alone would grow it drops them.
        """
        base = req.options["num_ctx"]
        return _ctx_for(_need(messages, unit_text), base) > _ctx_for(_need(bare, unit_text), base)

    def _result(self, value, findings, tally: _Tally, status, reason, started, step,
                answer: str | None = None, problems: Sequence[str] = ()) -> TranslateResult:
        """The C7 result with timings and provenance details.

        *answer* is the whole assembled answer of a string parked on its
        findings (meta ``answer``); the park keeps it only for a held text
        (``parking.ParkingLot.park``). *problems* are the format problems that
        failed the last unit (meta ``problems``), so a 'format' park says what
        failed instead of only the reason code.
        """
        timings = {"total_ms": int((time.perf_counter() - started) * 1000), "model_ms": tally.model_ms,
                   "prompt_tokens": tally.prompt_tokens, "output_tokens": tally.output_tokens,
                   "calls": tally.calls}
        # A profiled model's value carries its profile and revision in the stamp ("13+hy-mt3-7b.1"), so stored values
        # tell the profile prompt from the generic one without bumping PROMPT_VERSION (a bump would resend held texts).
        meta = {"prompt_version": profiles.stamp(PROMPT_VERSION, getattr(self, "_model", None))}
        digest = self._digest()
        if digest:
            meta["model_digest"] = digest
        # Only a park on findings carries the answer; every other result's meta stays as before.
        if answer is not None:
            meta["answer"] = answer
        # The failing problem codes of a park, so the park row and the job note can show them.
        if problems:
            meta["problems"] = ",".join(problems)
        # Whitespace or line-break repairs that rescued an answer, so a report can show them apart (never hidden).
        if tally.repairs:
            meta["repairs"] = ",".join(dict.fromkeys(tally.repairs))
        # A transient result carries the plain cause of its failure (empty when the backend gave none).
        if status == TRANSIENT and self._transient_detail:
            meta["detail"] = self._transient_detail
        return TranslateResult(value, list(findings), tally.attempts, status, reason, timings, step, meta)

    def _digest(self) -> str | None:
        """Model digest for provenance; a backend without one gives None."""
        getter = getattr(self.backend, "model_digest", None)
        model = getattr(self, "_model", None)
        return getter(model) if getter and model else None


def _prior_lines(req: TranslateRequest, unit, modes: md.ModeConfig) -> tuple[str, ...]:
    """The defect lines of a second try's first prompt: those about the whole text or this branch; () otherwise."""
    # The normal request: its first prompt names nothing, as before.
    if req.prior is None:
        return ()
    findings = [f for f in req.prior.findings if not f.branch or tuple(f.branch) == tuple(unit.path)]
    return builder.defect_lines(enc.encode(unit.items, modes), None, findings, req.prior.problems,
                                _lang(req.locale, req.context.get("language")))


def _need(messages: Sequence[dict], unit_text: str) -> int:
    """Estimated tokens one call needs: its prompt plus the room for the answer (plan 5.6)."""
    prompt_tokens = sum(builder.estimate_tokens(m["content"]) for m in messages) + 16 * len(messages)
    return prompt_tokens + 4 * builder.estimate_tokens(unit_text) + 64


def _ctx_for(need: int, num_ctx: int) -> int:
    """Plan 5.6: num_ctx always sent; raised in CTX_STEP steps when the prompt would not fit."""
    # A call that fits keeps the configured context.
    if need <= num_ctx:
        return num_ctx
    return -(-need // CTX_STEP) * CTX_STEP


def _forms(encoded: enc.Encoded) -> tuple[str, ...]:
    """The stand-in forms a fake keeps byte for byte: element heads and pair closes."""
    return tuple(e.form.split("...", 1)[0] for e in encoded.elements) + tuple(
        s for s, _o in encoded.mapping if s.startswith("</g"))


def _masks(items) -> list[tuple[str, str]]:
    """(ICU block text, brace token) for each ICU block among *items* (see ``_check``)."""
    return [(i.text, f"{{icu_block_{n}}}") for n, i in enumerate((i for i in items if isinstance(i, IcuBlock)), 1)]


def _english_copy(english: str, value: str) -> bool:
    """True when the value is the English text (plan 3.9: never written as a translation)."""
    return bool(value.strip()) and value.strip() == english.strip()


def _echo_exempt(text: str, ctx: ValidateContext) -> bool:
    """True when *text* is the same in every language, so an identical answer is right and never a copy.

    Four shapes: nothing but placeholders, numbers and punctuation ("x{multiplier}", "{0}%"); nothing but
    placeholders and unit symbols ("{n} GB", "{count} ms"); an acronym, code or measurement (``is_invariant_term``); and a listed do-not-translate term (a brand or a person's name the
    project keeps as written). A short real word ("Add", "Yes") is none of these: it goes through the
    two-ask rule (``_echo_twice``, Latin script only) and stays parked elsewhere. ``script.wrong`` and parity
    checks still judge the answer.
    """
    # Placeholder names are code, not words: "x{multiplier}" has nothing to translate. A run of two letters
    # is a word ("OK", "Add"); a lone letter ("x", "%") is a symbol.
    bare = _PLACEHOLDER_RE.sub(" ", text)
    if not _ANY_WORD_RE.search(bare):
        return True
    # Fix: a unit symbol is two letters, so the word test above parked "{count} ms"; units are not words.
    if only_units(bare):
        return True
    if is_invariant_term(text):
        return True
    wanted = text.strip().casefold()
    return any(term.strip().casefold() == wanted for term in ctx.dnt_terms)


def _echo_twice(first: _Outcome, second: _Outcome, whole_text: str, ctx: ValidateContext) -> bool:
    """True when two separate asks both returned the English and nothing else was wrong with the answer.

    Why: one identical answer may be a lazy model, but the same answer after a retry that named the defect is
    the model's settled view, and in a Latin-script language a word or two ("Standard", "Messenger", "Name")
    is often truly the same. Kept strict: Latin script only (a non-Latin language must write its own script),
    fewer than ``ECHO_MAX_WORDS`` words (a sentence kept in English is untranslated), counted on *whole_text*,
    the text before it was cut into lines or sentences, and ENGLISH_COPY must be
    the only problem with no hard finding, so parity, script, ICU and runaway failures still park.
    """
    for outcome in (first, second):
        if outcome.text is None or outcome.problems != [builder.ENGLISH_COPY]:
            return False
        if any(f.severity == HARD for f in outcome.findings):
            return False
    return is_latin_locale(ctx.locale) and len(whole_text.split()) < ECHO_MAX_WORDS


def _lang(locale: str, override: str | None = None) -> str:
    """Language name for retry lines: the project's own, else the table's; the tag when it lacks it."""
    from hub.prompts import (
        languages,  # noqa: PLC0415 - small table, keeps the import list short
    )
    try:
        return languages.name(locale, override=override)
    except languages.UnknownLanguage:
        return locale


def request_for(english: str, parsed: Parsed, locale: str, *, model: str, plan, options: Mapping,
                context: Mapping[str, str] | None = None, validate_ctx: ValidateContext | None = None,
                identical_ok: bool = False, references: Sequence[tuple[str, str]] = (),
                show_whole: bool = False, echo_twice: bool = False) -> TranslateRequest:
    """A C7 request from an engine-settings ``ModelPlan`` (adapter, modes, output form).

    *echo_twice* lets an identical answer returned by two separate asks be accepted (``TranslateRequest.echo_twice``).

    *references* and *show_whole* are the reference-only nearby texts and
    whole-message switch (``hub.translate.nearby``); their defaults send the
    string alone, as before.
    """
    # A model with a profile (hub.prompts.profiles) is sent the sampling its card gives, over the hub's own
    # temperature, and a context window of at least its floor; a plan without them leaves *options* as given.
    merged = {**dict(options), **dict(getattr(plan, "options", None) or {})}
    floor = int(getattr(plan, "min_num_ctx", 0) or 0)
    if floor:
        merged["num_ctx"] = max(int(merged["num_ctx"]), floor)
    return TranslateRequest(english=english, parsed=parsed, locale=locale, context=dict(context or {}),
                            send_think=bool(getattr(plan, "send_think", True)),
                            mode=plan.modes.base, structured=plan.structured, model=model, options=merged,
                            kind_modes=dict(plan.modes.per_kind), adapter=plan.adapter, validate=validate_ctx,
                            identical_ok=identical_ok, references=tuple(references), show_whole=show_whole,
                            echo_twice=echo_twice)

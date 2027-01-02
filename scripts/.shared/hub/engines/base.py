"""Contract C7: ``Engine``, ``TranslateRequest``, ``TranslateResult`` (WS10, hub plan 3.6, 3.9).

An engine translates one string and returns a validated value or a parked
or transient result; it never writes a catalog (that is C6, WS09). WS11's
daemon consumes this contract through ``hub.translate.jobs``.

Below the contract sits the model call: a ``Backend`` sends one prompt to
one model and returns the raw reply. The ladder (``hub.translate.ladder``)
is the ``Engine``; it builds prompts, calls a backend, validates, retries
and parks. Backends are the Ollama client (``ollama``) and the scripted
fake (``fake``) every ladder test uses.

Additions to the plan's C7 sketch, all with defaults so the sketch's fields
keep their meaning: ``kind_modes`` (per-kind placeholder modes, D8 as
configuration), ``adapter`` (prompt adapter name), ``validate`` (the C2
context: dnt terms, parity exception, known-bad values), ``identical_ok``
(the project allows this value to equal the English), ``references`` and
``show_whole`` (reference-only nearby texts and whole message), and on the result
``step`` (the ladder step that ended it) and ``meta`` (model digest and
prompt version for provenance).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal, Protocol

from hub.spans import Parsed
from hub.validate import Finding, ValidateContext

Mode = Literal["raw", "tag", "sentinel", "native"]
Status = Literal["ok", "parked", "transient"]
OK: Status = "ok"
PARKED: Status = "parked"
TRANSIENT: Status = "transient"

# Park and transient reasons, one place (shown in the review queue and logs).
REASON_FINDINGS = "findings"          # every ladder step ended with a hard finding
REASON_RUNAWAY = "runaway"            # output over 4x the source length (plan 6.7)
REASON_FORMAT = "format"              # the answers could not be read (bad JSON, empty)
REASON_UNSPLITTABLE = "no_sentence_split"
REASON_STALLED = "stalled"            # a streamed answer sent no token for stall_seconds (plan 6.7)
# Transient reason of a 5xx answer that is not a per-text refusal; the ladder sends the call again (W2).
REASON_SERVER_ERROR = "server_error"
# Plan 6.7: output over this many times the source length is a runaway answer.
RUNAWAY_FACTOR = 4


@dataclass(frozen=True)
class PriorAnswer:
    """What was wrong with the last refused answer of a text, named in the first prompt of a second try."""

    findings: tuple[Finding, ...] = ()
    problems: tuple[str, ...] = ()


@dataclass(frozen=True)
class TranslateRequest:
    """One string to translate into one locale (C7).

    Fields (plan sketch): *english* the source, *parsed* its C1 parse,
    *locale* the target, *context* the per-string context
    (``hub.prompts.builder.CONTEXT_KEYS``), *mode* the base placeholder
    mode, *structured* JSON output on or off, *model* the model tag,
    *options* model options; ``num_ctx`` is always set (plan 5.6), so a
    request without it is refused here.
    """

    english: str
    parsed: Parsed
    locale: str
    context: Mapping[str, str]
    mode: Mode
    structured: bool
    model: str
    options: Mapping[str, object]
    kind_modes: Mapping[str, str] = field(default_factory=dict)
    adapter: str = "default"
    validate: ValidateContext | None = None
    identical_ok: bool = False
    # True: an identical answer returned by two separate asks may be accepted (Latin-script language, fewer than
    # three words; ``ladder._echo_twice``). Off by default and set by the runner only when the file holds no
    # translation yet, so an upgrade pass can never replace a better text with the English.
    echo_twice: bool = False
    # Nearby texts of the same screen with their finished translations, (English, translation) pairs, shown
    # to the model as reference only (hub.translate.nearby). Empty: the string is sent alone, as before.
    references: tuple[tuple[str, str], ...] = ()
    # True: an ICU branch or a sentence part is shown the whole English message it belongs to, as
    # reference only. Off with the nearby texts setting, so turning it off gives the old prompts exactly.
    show_whole: bool = False
    # False for a model with no thinking mode (its profile, hub.prompts.profiles): the request leaves the
    # ``think`` field out, as the benchmark does. True keeps the backend's own setting.
    send_think: bool = True
    # Set on a second try only (hub.translate.second_tries): the first prompt already names the last answer's
    # defects, and the string is never put in a batch. None: the normal request, as before.
    prior: PriorAnswer | None = None

    def __post_init__(self) -> None:
        """Refuse a request without ``num_ctx`` or with a source that is not its parse."""
        num_ctx = self.options.get("num_ctx") if isinstance(self.options, Mapping) else None
        # Plan 5.6: never rely on the server's context default (it may be 256K).
        if not isinstance(num_ctx, int) or isinstance(num_ctx, bool) or num_ctx <= 0:
            raise ValueError("TranslateRequest.options must set num_ctx to a positive integer")
        # A parse of another string would validate the wrong spans.
        if self.parsed.source != self.english:
            raise ValueError("TranslateRequest.parsed is not the parse of english")

    def validate_context(self) -> ValidateContext:
        """The C2 context: the given one, else locale and profile alone."""
        return self.validate or ValidateContext(locale=self.locale, profile=self.parsed.profile)


@dataclass(frozen=True)
class TranslateResult:
    """What an engine returned for one request (C7).

    Fields: *value* the validated translation (``ok`` only), *findings* the
    C2 findings of the last answer (hard ones explain a park), *attempts*
    answers the model gave (transient failures are not attempts, plan 3.9),
    *status*, *reason* for a park or transient result, *timings* in
    milliseconds and token counts, *step* the ladder step that ended it
    (1-5), *meta* provenance details (``model_digest``, ``prompt_version``).
    """

    value: str | None
    findings: list[Finding]
    attempts: int
    status: Status
    reason: str | None
    timings: Mapping[str, int]
    step: int | None = None
    meta: Mapping[str, str] = field(default_factory=dict)


class Engine(Protocol):
    """C7: translate one request."""

    def translate(self, req: TranslateRequest) -> TranslateResult:
        """Return a validated value, or a parked or transient result; never write."""
        ...


@dataclass(frozen=True)
class ModelCall:
    """One prompt for one model, as a backend sends it.

    ``unit_text`` and ``forms`` describe the unit for fakes and logs; the
    Ollama backend does not send them. ``batch`` holds (unit text, forms)
    per string of a batch request (empty for one string), for the same
    purpose. ``max_chars`` is the runaway limit (plan 6.7): a streaming
    backend stops reading past it and answers with ``done_reason``
    ``RUNAWAY_DONE``, so a runaway answer does not hold the GPU.
    """

    model: str
    messages: tuple[dict, ...]
    options: Mapping[str, object]
    structured: bool
    keep_alive: str
    unit_text: str = ""
    forms: tuple[str, ...] = ()
    batch: tuple[tuple[str, tuple[str, ...]], ...] = ()
    max_chars: int | None = None
    # Copied from the request: False leaves the ``think`` field out of the request body.
    send_think: bool = True


@dataclass(frozen=True)
class ModelReply:
    """The raw reply: the content, why generation stopped, and counters."""

    content: str
    done_reason: str | None = None
    timings: Mapping[str, int] = field(default_factory=dict)


class Transient(Exception):
    """The model could not answer now (timeout, server down, yield); not an attempt (C7, plan 3.9)."""

    def __init__(self, reason: str, detail: str = "") -> None:
        """Keep the reason code for the result and *detail*, the plain cause, for the job's status and log.

        Fix: only the code ("timeout", "server_down") reached the job, so a failed run said nothing a
        person could act on. *detail* carries what was attempted, the exact cause and what to do.
        """
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


# done_reason of a reply the backend cut at ModelCall.max_chars.
RUNAWAY_DONE = "runaway"


class Stalled(Exception):
    """A streamed answer stopped sending tokens mid-answer (plan 6.7): park the string and go on."""


class Backend(Protocol):
    """Sends one prompt to one model."""

    def complete(self, call: ModelCall) -> ModelReply:
        """The reply; ``Transient`` when the model could not answer now, ``Stalled`` when it stopped mid-answer."""
        ...

    def model_digest(self, model: str) -> str | None:
        """The model's digest for provenance, when known."""
        ...

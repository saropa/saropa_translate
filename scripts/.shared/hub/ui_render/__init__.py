"""The live plural and placeholder preview (contract C-D render, WOW 5; ``docs/contracts/render.md``).

``answer(request)`` turns one request into one reply: the translation filled
in once per plural form its language needs, what happened to each
placeholder, and the validators' own findings. Pure: no model, no file read
or written, no state between requests, so ``render --serve`` can answer
while the user types.

Package name: ``ui_render`` rather than ``render`` because ``hub.spans``
already exports a ``render`` (the byte-exact span renderer), and the two
must not be confused in imports.
"""
from __future__ import annotations

from collections.abc import Mapping

from hub.l10n import t
from hub.spans import SpanParseError, parse
from hub.spans.profiles import PROFILES
from hub.validate import ValidateContext, validate

from . import forms, placeholders, samples

# The span profile when the request names none: Flutter ARB, the format
# whose plurals this preview exists for (ICU on, "{name}" and "$name" on).
DEFAULT_PROFILE = "arb"
# The one operation contract C-D defines.
OP_FORMS = "forms"
# Reason keys a reply can carry (render.json holds their words).
BAD_REQUEST = "render.error.bad_request"
ENGLISH_UNREADABLE = "render.error.english_unreadable"
FAILED = "render.error.failed"


class BadRequest(ValueError):
    """A request that does not have the contract's shape; carries the id when one was readable."""

    def __init__(self, request_id: object = None) -> None:
        """Keep the id so the reply can still be matched to its request."""
        super().__init__(BAD_REQUEST)
        self.request_id = request_id


def error_reply(request_id: object, reason_key: str) -> dict:
    """An ``ok: false`` reply with the reason key and its line in the interface language."""
    return {"id": request_id, "ok": False, "error": {"reason_key": reason_key, "line": t(reason_key)}}


def _valid_id(value: object) -> bool:
    """Contract: a string or an integer (a bool is an int in Python, but not in JSON)."""
    return isinstance(value, str) or (isinstance(value, int) and not isinstance(value, bool))


def _sample_text(value: object) -> str | None:
    """A request sample as text: strings as they are, numbers as written; anything else is refused."""
    if isinstance(value, str):
        return value
    # bool is an int subclass; true/false is not a sample number.
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return None


def _checked(request: object) -> tuple[object, str, str, str, dict[str, str], str]:
    """``(id, locale, english, value, samples, profile)`` from a request, or BadRequest."""
    if not isinstance(request, Mapping):
        raise BadRequest()
    request_id = request.get("id")
    # An id of the wrong type cannot be echoed as sent; the reply says null.
    if not _valid_id(request_id):
        raise BadRequest()
    locale, english, value = request.get("locale"), request.get("english"), request.get("value")
    # op, locale, english and value are required; locale must name something.
    if request.get("op") != OP_FORMS or not isinstance(locale, str) or not locale.strip():
        raise BadRequest(request_id)
    if not isinstance(english, str) or not isinstance(value, str):
        raise BadRequest(request_id)
    raw = request.get("samples", {})
    raw = {} if raw is None else raw
    if not isinstance(raw, Mapping):
        raise BadRequest(request_id)
    given: dict[str, str] = {}
    for name, sample in raw.items():
        text = _sample_text(sample)
        # One unreadable sample makes the request unreadable: never fill with a guess.
        if not isinstance(name, str) or text is None:
            raise BadRequest(request_id)
        given[name] = text
    profile = request.get("profile", DEFAULT_PROFILE)
    # Optional addition to the contract: a known span profile name only.
    if not isinstance(profile, str) or profile not in PROFILES:
        raise BadRequest(request_id)
    return request_id, locale.strip(), english, value, given, profile


def answer(request: object) -> dict:
    """One reply for one request (already decoded from JSON). Never raises."""
    try:
        request_id, locale, english, value, given, profile = _checked(request)
    except BadRequest as exc:
        return error_reply(exc.request_id, BAD_REQUEST)
    try:
        return _forms_reply(request_id, locale, english, value, given, profile)
    except SpanParseError:
        # English is the reference; without it nothing can be compared.
        return error_reply(request_id, ENGLISH_UNREADABLE)
    except Exception:  # noqa: BLE001 - a long-lived server must answer every line, even on its own defect
        return error_reply(request_id, FAILED)


def _forms_reply(request_id: object, locale: str, english: str, value: str, given: dict[str, str],
                 profile: str) -> dict:
    """The ``ok: true`` reply; raises SpanParseError when English does not parse."""
    en_parsed = parse(english, profile)
    english_names = placeholders.names(en_parsed)
    try:
        tr_parsed = parse(value, profile)
        value_names = placeholders.names(tr_parsed)
    except SpanParseError:
        # The value does not parse (a translated keyword, a lost brace): its
        # names are still read so the placeholder list says what survived.
        tr_parsed = None
        value_names = placeholders.names_of_text(value)
    found = validate(english, value, ValidateContext(locale=locale, profile=profile))
    # Request samples win over the tool's own (contract: "overriding the tool's samples").
    values = {n: s for n in english_names if (s := samples.value_for(n)) is not None}
    values.update(given)
    # An empty value has nothing to compare; the "empty" finding says it all.
    marks = [] if not value.strip() else placeholders.compare(english_names, value_names)
    return {
        "id": request_id,
        "ok": True,
        "forms": forms.build(value, tr_parsed, locale, english_names, values, found),
        "placeholders": marks,
        "findings": [{"check_id": f.check_id, "severity": f.severity, "detail": f.detail} for f in found],
    }

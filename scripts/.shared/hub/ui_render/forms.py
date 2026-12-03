"""One translation filled in once per plural form its language needs (contract C-D render, ``forms[]``).

The first ``plural`` or ``selectordinal`` block of the value drives the
forms: one form per exact ``=N`` selector, then one per category of the
language's own plural rules, in CLDR order. Each form fills the value with
that form's sample number, the request's sample values and the tool's own
samples. A form the language needs and the value lacks is ``missing`` and
shows what the app would show instead (the ``other`` branch). A form whose
branch fails a hard check is ``wrong``.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from hub.spans import IcuBlock, IcuBranch, Parsed, Run, Span
from hub.spans.profiles import FLUTTER_PROFILES
from hub.validate import HARD, Finding, cldr_plurals

from . import placeholders, samples

_PLURAL_TYPES = ("plural", "selectordinal")
# A hard finding at the top level that the forms already show as "missing".
_SHOWN_AS_MISSING = frozenset({"icu.categories"})


@dataclass(frozen=True)
class _Fill:
    """What filling one form needs.

    Fields:
        driver: the block whose branch is picked per form.
        selector: the branch to use for the driver ("" when there is no driver).
        number: the driver's sample number as text.
        english_names: names English has; only these are filled (a renamed
            placeholder stays as written, so the damage shows).
        values: request samples over the tool's samples, by name.
        locale: language of the value, for the numbers of other blocks.
    """

    driver: IcuBlock | None
    selector: str
    number: str
    english_names: frozenset[str]
    values: Mapping[str, str]
    locale: str


def driver_of(parsed: Parsed) -> IcuBlock | None:
    """The first plural or ordinal block at any depth, outermost first."""
    for item in parsed.items:
        if isinstance(item, IcuBlock):
            if item.icu_type in _PLURAL_TYPES:
                return item
            # A select's branches may hold the plural ("{gender, select, male{{count, plural...}}}").
            for branch in item.branches:
                found = driver_of(branch.body)
                if found is not None:
                    return found
    return None


def build(value: str, parsed: Parsed | None, locale: str, english_names: Sequence[str],
          values: Mapping[str, str], findings: Sequence[Finding]) -> list[dict]:
    """``forms[]`` for *value*; *parsed* is None when the value did not parse."""
    hard = [f for f in findings if f.severity == HARD]
    # A value that did not parse cannot be filled: one form, as written, wrong.
    if parsed is None:
        return [_form("", "", value, "wrong")]
    driver = driver_of(parsed)
    names = frozenset(english_names)
    # No plural: one form, filled, wrong when any hard finding stands.
    if driver is None:
        fill = _Fill(None, "", "", names, values, locale)
        return [_form("", "", _render(parsed, fill, None), "wrong" if hard else "ok")]
    ordinal = driver.icu_type == "selectordinal"
    branches = {b.selector: b for b in driver.branches}
    exact = sorted((s for s in branches if s.startswith("=")), key=_exact_sort)
    taken = frozenset(s[1:] for s in exact)
    explicit = frozenset(int(s[1:]) for s in exact if s[1:].isdigit())
    flutter = parsed.profile in FLUTTER_PROFILES
    needed = cldr_plurals.required(locale, explicit, ordinal, flutter) or frozenset()
    written = [s for s in branches if not s.startswith("=")]
    # Findings with no branch path judge the whole value, so every form shows them.
    whole_wrong = any(not f.branch and f.check_id not in _SHOWN_AS_MISSING for f in hard)
    out: list[dict] = []
    for selector in exact:
        number = selector[1:]
        status = "wrong" if whole_wrong or _branch_wrong(driver, selector, hard) else "ok"
        out.append(_form(selector, number, _render(parsed, _Fill(driver, selector, number, names, values, locale),
                                                   None), status))
    for category in samples.fallback_categories(locale, ordinal, written):
        number = samples.number_for(locale, category, taken, ordinal)
        # No whole number reaches this form past the exact selectors: it can never show.
        if number is None:
            continue
        used = category if category in branches else ("other" if "other" in branches else driver.branches[0].selector)
        # In ARB an unwritten "one" is the "=1" text (likewise 0 and 2), not "other".
        if flutter and not ordinal and category not in branches:
            used = next((e for e, name in cldr_plurals.FLUTTER_TWINS.items() if name == category and e in branches),
                        used)
        if category not in branches and category in needed:
            status = "missing"
        elif whole_wrong or _branch_wrong(driver, used, hard):
            status = "wrong"
        else:
            status = "ok"
        out.append(_form(category, number, _render(parsed, _Fill(driver, used, number, names, values, locale),
                                                     None), status))
    return out


def _exact_sort(selector: str) -> tuple[int, str]:
    """``=N`` selectors by number; a malformed one sorts last, by text."""
    tail = selector[1:]
    return (int(tail), "") if tail.isdigit() else (1 << 30, tail)


def _branch_wrong(driver: IcuBlock, selector: str, hard: Sequence[Finding]) -> bool:
    """True when a hard finding's branch path runs through *selector* of *driver*."""
    step = f"{driver.argument}:{selector}"
    return any(step in f.branch for f in hard)


def _form(category: str, sample: str, text: str, status: str) -> dict:
    """One ``forms[]`` entry."""
    return {"category": category, "sample": sample, "text": text, "status": status}


def _render(parsed: Parsed, fill: _Fill, pound: str | None, pound_in_text: bool = False) -> str:
    """*parsed* as the app would show it for this form; *pound* is the number ``#`` stands for here.

    *pound_in_text* is True inside a select nested in a plural branch: the
    parser leaves ``#`` in the text there (a select branch is not a plural
    branch), but ICU still shows the plural's number for it.
    """
    out: list[str] = []
    for item in parsed.items:
        if isinstance(item, Run):
            out.append(item.text.replace("#", pound) if pound_in_text and pound is not None else item.text)
        elif isinstance(item, IcuBlock):
            out.append(_render_block(item, fill, pound))
        elif isinstance(item, Span):
            out.append(_render_span(item, fill, pound))
    return "".join(out)


def _render_span(span: Span, fill: _Fill, pound: str | None) -> str:
    """A placeholder filled in, ``#`` as its number, any other protected span as written."""
    if span.kind == "icu_pound":
        # Outside a plural "#" is plain text the parser kept; show it as is.
        return pound if pound is not None else span.text
    if span.kind not in placeholders.FILLED_KINDS:
        return span.text
    name = placeholders.span_name(span)
    # Only names English has are filled: a misspelled one must stay visible.
    if name is None or name not in fill.english_names:
        return span.text
    # The driver's argument written as a plain placeholder ("{count} files") is the form's number.
    if fill.driver is not None and name == fill.driver.argument:
        return fill.number
    sample = fill.values.get(name)
    return sample if sample is not None else span.text


def _render_block(block: IcuBlock, fill: _Fill, pound: str | None) -> str:
    """The branch the app would pick for this form, filled in; *pound* is the enclosing plural's number."""
    branches = {b.selector: b for b in block.branches}
    # Empty block (parser kept a frame with no branch): nothing to show.
    if not branches:
        return ""
    if block is fill.driver:
        branch = branches.get(fill.selector) or branches.get("other") or block.branches[0]
        return _render(branch.body, fill, fill.number)
    if block.icu_type in _PLURAL_TYPES:
        branch, number = _other_plural(block, branches, fill)
        return _render(branch.body, fill, number)
    # select: the request's value for the argument when it names a branch, else "other".
    key = fill.values.get(block.argument)
    branch = branches.get(key) if key is not None else None
    branch = branch or branches.get("other") or block.branches[0]
    # A select inside a plural branch keeps that branch's "#" (ICU rule); the
    # parser left "#" in the runs there, so the number replaces it in the text.
    return _render(branch.body, fill, pound, pound_in_text=pound is not None)


def _other_plural(block: IcuBlock, branches: Mapping[str, IcuBranch], fill: _Fill) -> tuple[IcuBranch, str]:
    """Branch and number for a plural block that does not drive the forms."""
    # Same argument as the driver: the same count, so the same branch.
    if fill.driver is not None and block.argument == fill.driver.argument:
        branch = branches.get(fill.selector) or branches.get("other") or block.branches[0]
        return branch, fill.number
    ordinal = block.icu_type == "selectordinal"
    asked = fill.values.get(block.argument)
    # A request sample that matches an exact selector picks it, as ICU would.
    if asked is not None and f"={asked}" in branches:
        return branches[f"={asked}"], asked
    number = asked if asked is not None else (samples.number_for(fill.locale, "other", frozenset(), ordinal) or "7")
    return branches.get("other") or block.branches[0], number

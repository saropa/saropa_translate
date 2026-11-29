"""Renderer: ``Parsed`` back to a string, with ``render(parse(s)) == s`` byte for byte (plan 3.5).

ICU blocks are rebuilt from their frame bytes and their rendered branch
bodies rather than copied as one string, so the round-trip test also proves
that the branch offsets and nested parses are exact.
"""
from __future__ import annotations

from collections.abc import Iterator, Sequence

from .model import IcuBlock, Parsed, Run, Span


def render(parsed: Parsed) -> str:
    """The source string of *parsed*, rebuilt from its items."""
    return "".join(_render_item(item) for item in parsed.items)


def _render_item(item: Run | Span) -> str:
    """One item's text; an ICU block goes through its frame and branches."""
    if isinstance(item, IcuBlock):
        return render_icu(item, [render(b.body) for b in item.branches])
    return item.text


def render_icu(block: IcuBlock, bodies: Sequence[str]) -> str:
    """The block's frame with *bodies* placed into its branches, in branch order.

    With the rendered original bodies this returns ``block.text``; with
    translated bodies it is the translated block with the frame kept byte
    for byte (plan 3.7 item 2: code keeps the frame).
    """
    # One body per branch; a mismatch would silently drop or shift a branch.
    if len(bodies) != len(block.branches):
        raise ValueError(f"{len(block.branches)} branches but {len(bodies)} bodies")
    out: list[str] = []
    cursor = block.start
    for branch, body in zip(block.branches, bodies):
        # Frame bytes between the previous branch and this body: selector,
        # spacing and the opening brace.
        out.append(block.text[cursor - block.start:branch.start - block.start])
        out.append(body)
        cursor = branch.end
    out.append(block.text[cursor - block.start:])
    return "".join(out)


def iter_spans(parsed: Parsed, path: tuple[str, ...] = ()) -> Iterator[tuple[tuple[str, ...], Span]]:
    """Every span in source order with its ICU branch path.

    The path holds one ``argument:selector`` entry per enclosing ICU branch
    (``("days:other",)``, or ``("count:other", "gender:male")`` for a select
    nested in a plural). An ICU block is yielded at its own path before the
    spans inside its branches, so validators can compare per branch
    (plan 3.8: "outside ICU and per ICU branch").
    """
    for item in parsed.items:
        if not isinstance(item, Span):
            continue
        yield path, item
        if isinstance(item, IcuBlock):
            for branch in item.branches:
                yield from iter_spans(branch.body, (*path, f"{item.argument}:{branch.selector}"))

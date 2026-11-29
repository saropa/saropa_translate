"""Order ICU blocks so an English block meets its translated counterpart.

Shared by the hub validator (``hub/validate/icu.py``) and the benchmark
checker (``bench/checks.py``), whose node classes name their fields
differently, hence the ``key`` argument.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, TypeVar

_Block = TypeVar("_Block")


def by_argument(blocks: Iterable[_Block], key: Callable[[_Block], Any]) -> list[_Block]:
    """*blocks* sorted by *key*, which returns (argument name, block type).

    Fix: pairing by position compared ``contacts`` with ``groups`` when the
    translation moved one block before the other, which word order may require.
    Sorting both sides the same way pairs namesakes; a missing, duplicated,
    renamed or retyped block still leaves a pair whose frames differ. The sort
    is stable, so blocks sharing a name and type pair in source order.
    """
    return sorted(blocks, key=key)

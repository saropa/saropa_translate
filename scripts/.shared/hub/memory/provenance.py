"""Provenance of every committed value (contract C6, WS09 task 3, hub plan 11).

``Provenance`` says where a value came from; ``commit_value`` refuses a
write without one and appends one record per write to
``<project>/.saropa/translate/provenance/<locale>.jsonl``. A per-locale file
keeps the contacts project's history in shards (plan 11: "check the
contacts size before committing; shard if needed").

Tiers, highest first (plan 11): reviewed > manual > rule > adapted >
llm_api > local_model > legacy. ``rule`` (WS24 addition) is a value made by fixed
rules with no model, such as an en-GB respelling of the US English source;
it is a machine tier, so it is never protected and a person may replace it.
``adapted`` (WS27 task 10) is a regional variety value a model made by a
constrained edit of its base text (pt-PT from the pt-BR base): a machine
tier, never protected, between the rule layer and a free translation. Actors: ``owner`` (``set``, review import by the owner), ``engine``
(a translation job), ``import`` (an existing catalog value brought in),
``agent`` (a value an LLM agent wrote through the MCP server, WS25 ruling
D36: a machine value, so it never overwrites approved or protected strings
and never carries a human tier).
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from hub.project_folder import project_folder
from . import _jsonl
from ._common import StringId, new_id, utc_now, value_hash

Tier = Literal["reviewed", "manual", "rule", "adapted", "llm_api", "local_model", "legacy"]
# WS27 task 10: ``adapted`` sits between ``rule`` and ``llm_api`` (Design 5): a model edit bounded by
# its base text ranks above a free translation and below fixed rules.
TIERS: tuple[str, ...] = ("reviewed", "manual", "rule", "adapted", "llm_api", "local_model", "legacy")
ACTORS: tuple[str, ...] = ("owner", "engine", "import", "agent")
# Actors that are machines: they can never claim a human tier.
MACHINE_ACTORS: tuple[str, ...] = ("engine", "agent")
# Tiers a human wrote; values at these tiers go to protected.jsonl.
HUMAN_TIERS: tuple[str, ...] = ("reviewed", "manual")
FOLDER = "provenance"
SCHEMA = "provenance.v1"
# WS27: the variety stamp of a text whose variety no record can tell (a restored text with no
# matching record). Never equal to a base, so such a text is never a current base value.
VARIETY_UNKNOWN = "unknown"
# WS27 stamp keys a carried record passes on (Design 5 "Carried stamps").
CARRIED_KEYS: tuple[str, ...] = ("variety", "base_hash")
# Locale tags become file names; BCP 47 letters, digits and dashes only.
_LOCALE = re.compile(r"^[A-Za-z]{2,8}(?:[-_][A-Za-z0-9]{1,8})*$")


@dataclass(frozen=True)
class Provenance:
    """Where a value came from (C6). Frozen: a record cannot change after the write."""

    tier: Tier
    engine: str | None
    model: str | None
    model_digest: str | None
    prompt_version: str | None
    validator_version: str
    actor: str   # "owner", "engine", "import", "agent"

    def __post_init__(self) -> None:
        """Refuse an unknown tier or actor, and a machine tier claimed by the owner or vice versa."""
        # Unknown values would sort nowhere in the tier order.
        if self.tier not in TIERS:
            raise ValueError(f"unknown provenance tier {self.tier!r}; one of {TIERS}")
        if self.actor not in ACTORS:
            raise ValueError(f"unknown provenance actor {self.actor!r}; one of {ACTORS}")
        # An engine or an agent cannot make its output "manual" or "reviewed"
        # and so protect it from the next run.
        if self.actor in MACHINE_ACTORS and self.tier in HUMAN_TIERS:
            raise ValueError(f"an {self.actor} value cannot have tier {self.tier!r}")
        # The validator version is how a later rescan knows which rules passed it.
        if not self.validator_version:
            raise ValueError("provenance needs the validator version")

    @property
    def is_human(self) -> bool:
        """True for manual and reviewed values."""
        return self.tier in HUMAN_TIERS

    @property
    def is_machine(self) -> bool:
        """True when no person stands behind the value (engine or import of machine output)."""
        return self.actor != "owner" and not self.is_human


def locale_file(project_root: Path, locale: str) -> Path:
    """``<project>/.saropa/translate/provenance/<locale>.jsonl``; refuses an unsafe tag."""
    # The tag is a file name; a separator would write elsewhere.
    if not _LOCALE.match(locale):
        raise ValueError(f"locale {locale!r} is not a plain locale tag")
    return project_folder(project_root) / FOLDER / f"{locale}.jsonl"


def stamps_of(*, variety: str | None = None, base_hash: str | None = None,
              rule_rows: Sequence[str] | None = None, rule_set_hash: str | None = None) -> dict:
    """The WS27 per-value stamps that are set, as record keys (Design 5 "Provenance record fields").

    Each key is present only when given, so a record without WS27 data keeps
    exactly today's shape and older readers (and the golden records) see no
    change. ``rule_rows`` is kept only when non-empty: an empty list says
    nothing a missing key does not, and ``rule_set_hash`` already records that
    the rules ran.
    """
    out: dict = {}
    # Each WS27 key is written only when set (Design 5), never as an explicit null.
    if variety is not None:
        out["variety"] = variety
    if base_hash is not None:
        out["base_hash"] = base_hash
    if rule_rows:
        out["rule_rows"] = sorted(rule_rows)
    if rule_set_hash is not None:
        out["rule_set_hash"] = rule_set_hash
    return out


def record(project_root: Path, sid: StringId, provenance: Provenance, value: str | None,
           previous: str | None, run_id: str, *, source_hash: str | None = None,
           stamps: Mapping | None = None, revalidated: bool = False) -> dict:
    """Append the provenance record of one write and return it (value hashes, never keys).

    *source_hash* is the hash of the English the value was written against
    (plan 11: the memory row stores the source hash). *stamps* are the WS27
    per-value keys built by :func:`stamps_of` (``variety``, ``base_hash``,
    ``rule_rows``, ``rule_set_hash``); they sit beside ``source_hash`` because
    ``Provenance`` is one frozen object per run. *revalidated* marks a record
    that re-judged an unchanged text (Design 5 "Same-value revalidation"):
    no bytes changed, so ``previous_hash`` equals ``value_hash``.
    """
    rec = {"schema": SCHEMA, "id": new_id(), "time": utc_now(), "run_id": run_id,
           **sid.fields(), **asdict(provenance), "source_hash": source_hash,
           "value_hash": value_hash(value), "previous_hash": value_hash(previous),
           "removed": value is None}
    # WS27 keys only when set, so every other record keeps its old shape (Design 5).
    if stamps:
        rec.update(stamps)
    # Only a revalidation carries the flag; a normal write never has the key.
    if revalidated:
        rec["revalidated"] = True
    _jsonl.append_record(locale_file(project_root, sid.locale), rec)
    return rec


def history(project_root: Path, sid: StringId) -> list[dict]:
    """Provenance records of one string, in file order."""
    return [r for r in _jsonl.read_records(locale_file(project_root, sid.locale)) if StringId.of(r) == sid]


def latest(project_root: Path, sid: StringId) -> dict | None:
    """The newest provenance record of one string, or None when the hub never recorded it."""
    found = history(project_root, sid)
    return found[-1] if found else None


def record_of_text(project_root: Path, sid: StringId, text: str | None) -> dict | None:
    """The newest record of *sid* that wrote exactly *text*, or None (Design 5 "Carried stamps").

    Restore and redo restore put an earlier text back; its stamps must come
    from the record that first wrote it, not from the current base. None when
    no record holds the text (then the caller carries ``variety: unknown``).
    """
    want = value_hash(text)
    # No text (a removal put back) has nothing to carry.
    if want is None:
        return None
    for rec in reversed(history(project_root, sid)):
        # Removal records hash to None and never match a text.
        if rec.get("value_hash") == want:
            return rec
    return None


def carry_of_text(project_root: Path, sid: StringId, text: str | None) -> Mapping | None:
    """What a writer that puts *text* back passes as ``commit_value(carry=...)`` (Design 5 "Carried stamps").

    None for a removal (no text, nothing to stamp). The record that wrote
    the text when one exists; a pre-WS27 record without ``variety`` carries
    nothing, so the text is judged by ``written_in`` as before. With no
    record at all the variety cannot be known: ``variety: unknown``, which
    is never a current base.
    """
    # A removal put back writes no text.
    if text is None:
        return None
    found = record_of_text(project_root, sid, text)
    return found if found is not None else {"variety": VARIETY_UNKNOWN}


def latest_by_key(project_root: Path, locale: str) -> dict[tuple[str, str], dict]:
    """The newest record per ``(resource path, key)`` of one locale, reading the locale file once (Design 5).

    ``history()`` reads the whole file for each string; a plan over every
    key of a catalog would read it once per key. Records are in append
    order, so the last one seen for a key is the newest.
    """
    out: dict[tuple[str, str], dict] = {}
    for rec in _jsonl.iter_records(locale_file(project_root, locale)):
        # A record of another locale in this file would be a damaged shard; it is not this locale's history.
        if str(rec.get("locale", "")) != locale:
            continue
        out[(str(rec.get("resource", "")), str(rec.get("key", "")))] = rec
    return out

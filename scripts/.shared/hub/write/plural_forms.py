"""Remove the extra Flutter plural form (``icu.selector_overlap``) from language files.

``flutter gen-l10n`` treats ``=0`` and ``zero``, ``=1`` and ``one`` and ``=2``
and ``two`` as one branch, so a plural holding a pair has one text too many.
The fix removes one branch of each pair, at any depth (``pair_choice``):
the keyword (``zero``, ``one``, ``two``) where the language shows it for the
``=N`` count alone (``cldr_plurals.flutter_twin_is_exact``), and the ``=N``
branch where the keyword serves more counts and says the same words with the
count written in. In Russian ``one`` also serves 21 and 31, and in Bengali
and French ``one`` serves 0 too: keeping the ``=1`` text ("1 file") there
would show it for those counts, while the same words with ``{count}`` read
right for all of them. A rule cannot judge grammar, so a wide keyword worded
differently from ``=N`` (a plural "{count} files", or no number at all) has
no safe removal: ``=N`` may be the only correct singular text. Such a pair is
left for a person, listed by ``scan`` (``FileFix.left``) and stays on
Problems.

Why not ``commit_value``: it renders the whole value again, rewrites the file
once per value (hundreds of times for one press) and refuses a value that has
any other defect. This module cuts only the characters of the removed branch
out of the string literal in the file, so every other byte (escapes, key
order, indentation, line endings, BOM) stays as it was. It still keeps the
write path's rules: language files only, a backup before the first write, an
atomic write, and a provenance record per value the hub may record.

The caller checks the write approval (``hub.write.approval``); ``apply``
refuses a read-only project itself as well.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from hub.adapters import base as adapter_base
from hub.adapters import get as get_adapter
from hub.adapters._jsontext import JsonDoc
from hub.l10n import t
from hub.memory import provenance as prov
from hub.memory._common import StringId, value_hash
from hub.memory.protected import ProtectedStore
from hub.spans import IcuBlock, Parsed, SpanParseError, parse
from hub.validate import VALIDATOR_VERSION, cldr_plurals
from hub.validate.icu import exact_spread, overlapping, own_number_at, selector_overlaps

from .approval import is_read_only
from .atomic import atomic_write_bytes
from . import file_undo
from .backup import BackupError
from .commit import ProjectRef

# Only ARB catalogs are compiled by gen-l10n, so only they have the overlap.
ADAPTER = "arb"
# The engine name on the provenance record of a changed value.
ENGINE_NAME = "plural_forms"
# Called with (files done, files in all, file path) while the files are read or written.
Progress = Callable[[int, int, str], None]


class ScanError(RuntimeError):
    """A language file could not be read: stop instead of reporting a count that leaves it out."""


@dataclass(frozen=True)
class FileFix:
    """What one language file would get.

    Fields:
        ref: the language file.
        source: its English file (for the provenance hash).
        original: the file's bytes as read.
        updated: the bytes with the extra forms removed.
        values: ``(key, before, after)`` of every changed text.
        left: keys of texts with a doubled form the fix leaves for a hand
            edit (``left_for_hand``); a file may have only these.
    """

    ref: adapter_base.ResourceRef
    source: adapter_base.ResourceRef | None
    original: bytes
    updated: bytes
    values: tuple[tuple[str, str, str], ...]
    left: tuple[str, ...] = ()


def pair_choice(block: IcuBlock, pair: tuple[str, str], locale: str | None) -> str | None:
    """The selector of an overlapping pair to remove, or None when no removal is safe.

    * The keyword serves only counts the block names with ``=N`` (German
      ``one``, French ``one`` beside ``=0``): it goes and ``=N`` stays, as the
      English has it. Not when ``=N`` is worded like ``other`` and the keyword
      is not: the keyword then holds the only wording of its own for ``N``.
    * The keyword serves more counts (Russian ``one``: 21, 31; Bengali and
      French ``one``: 0) and says what ``=N`` says, with the count where
      ``=N`` has its number (or the very same text): ``=N`` goes. The keyword
      text then reads right for every count it is shown for.
    * The keyword serves more counts and is worded in any other way: it may be
      plural wording ("{count} files") or name no number, and ``=N`` may be
      the only correct singular, so nothing is removed (a hand edit). This
      holds even when the message writes the count outside the block, which
      ``icu.exact_form_shared`` exempts: there the two texts differ in words,
      and which of them a person meant cannot be told by rule.
    * Unknown language (no locale or not in the tables): nothing is assumed.
    """
    if not locale:
        return None
    exact = next(s for s in pair if s.startswith("="))
    name = next(s for s in pair if not s.startswith("="))
    bodies = {b.selector: b.body for b in block.branches}
    selectors = [b.selector for b in block.branches]
    explicit = frozenset(int(s[1:]) for s in selectors if s.startswith("=") and s[1:].isdigit())
    count, number = block.argument, int(exact[1:])
    # Fix (review): removing a keyword that serves more counts than "=N" (Russian one: 21, 31) changed what
    # the app shows for those counts to the "=N" text. Only an exact twin goes this way.
    if cldr_plurals.flutter_twin_is_exact(locale, name, explicit):
        other = bodies.get("other")
        # Fix: an "=1" that is a copy of "other" ("1 Dateien") was kept and the singular "one" deleted.
        if (other is not None and _same_words(bodies[exact], other, count, number)
                and not _same_words(bodies[exact], bodies[name], count, number)):
            return None
        return name
    # An unknown language never reaches here as "wide": flutter_twin_is_exact is False for it too.
    if cldr_plurals.flutter_category(locale, 0) is None:
        return None
    # Owner ruling, narrowed: where the keyword writes the number, removing "=N" is right only when the
    # keyword is worded like "=N". Fix: writing the number was the whole test, so a plural "one"
    # ("{count} tentatives restantes") passed and the only singular text ("=1") was deleted.
    return exact if _same_words(bodies[exact], bodies[name], count, number) else None


def _same_words(fixed: Parsed, other: Parsed, argument: str, number: int) -> bool:
    """True when *other* says what *fixed* says: the same text, or *argument* where *fixed* writes *number*.

    "1 file" and "{count} file" are the same words for ``number`` 1. Digits of
    any script count, and only one standalone number is replaced
    (``icu.own_number_at``): with none, or several, nothing is proven and the
    answer is False, so no text is removed on a guess.
    """
    text, wanted = _text(fixed), _text(other)
    # Both forms say the same thing: the app shows the same text whichever goes.
    if text == wanted:
        return True
    spans = own_number_at(fixed, number, standalone=True)
    # Zero or several numbers: which one stands for the count is not known.
    if len(spans) != 1:
        return False
    # Spans are offsets in the whole message; the body's own text starts at its first item.
    base = fixed.items[0].start
    start, end = (at - base for at in spans[0])
    return text[:start] + "{" + argument + "}" + text[end:] == wanted


def _text(body: Parsed) -> str:
    """A branch body as written (its items' own text, nested blocks included)."""
    return "".join(item.text for item in body.items)


def _drop_ranges(parsed: Parsed, text: str, locale: str | None) -> list[tuple[int, int]]:
    """``(start, end)`` of every branch of an overlapping pair that ``pair_choice`` removes, in *text*.

    A pair with no safe removal is left; the overlap check in
    ``extra_ranges`` then leaves the whole value alone.
    """
    out: list[tuple[int, int]] = []
    for item in parsed.items:
        if not isinstance(item, IcuBlock):
            continue
        drop: set[str] = set()
        # Same scope as the check: gen-l10n merges the pairs in "plural" only.
        if item.icu_type == "plural":
            for pair in overlapping([b.selector for b in item.branches]):
                chosen = pair_choice(item, pair, locale)
                if chosen is not None:
                    drop.add(chosen)
        for branch in item.branches:
            # A removed branch is cut whole, so blocks nested in it need no cut of their own.
            if branch.selector not in drop:
                out += _drop_ranges(branch.body, text, locale)
                continue
            # branch.start is just after "{"; walk back over the spacing to the selector.
            pos = branch.start - 1
            while text[pos - 1].isspace():
                pos -= 1
            pos -= len(branch.selector)
            # The spacing before the selector belongs to the removed branch, so no double space stays.
            while text[pos - 1].isspace():
                pos -= 1
            # branch.end is the branch's closing brace, which goes too.
            out.append((pos, branch.end + 1))
    return out


def extra_ranges(value: str, locale: str | None) -> list[tuple[int, int]]:
    """The ranges to cut from *value* in language *locale*, or ``[]`` when it has no overlap or cannot be fixed safely."""
    # Cheap test first: most texts have no plural at all.
    if "plural" not in value:
        return []
    try:
        parsed = parse(value, ADAPTER)
    except SpanParseError:
        # A message that does not parse is a different defect; nothing is guessed about it.
        return []
    ranges = sorted(_drop_ranges(parsed, value, locale))
    if not ranges:
        return []
    try:
        after = parse(cut(value, ranges), ADAPTER)
        # The result must still parse and be clean, or the value is left for a person.
        if selector_overlaps(after):
            return []
        # Nor may the cut leave an "=N" text shown for other counts that was not so before (a safety net:
        # pair_choice keeps "=N" only where its keyword served nothing more).
        # Only "=N" findings count here: a keyword left with a literal number after an identical "=N" was cut
        # shows the same text as before, and the check then flags that keyword on its own row.
        if locale and not _exact_details(after, locale) <= _exact_details(parsed, locale):
            return []
    except SpanParseError:
        return []
    return ranges


def _exact_details(parsed: Parsed, locale: str) -> set[str]:
    """Details of the shared-form findings about "=N" branches (not those about keyword forms)."""
    return {f.detail for f in exact_spread(parsed, locale) if f.branch[-1].rsplit(":", 1)[1].startswith("=")}


def left_for_hand(value: str, locale: str | None, ranges: list[tuple[int, int]] | None = None) -> bool:
    """True when *value* holds an overlapping pair the fix leaves alone (no safe removal): a hand edit.

    *ranges* is ``extra_ranges(value, locale)`` when the caller already has it, so a file scan works
    out each value's cut once instead of again here.
    """
    # Cheap test first: most texts have no plural at all.
    if "plural" not in value:
        return False
    # Worked out here only when the caller did not pass it.
    if ranges is None:
        ranges = extra_ranges(value, locale)
    # A value the fix cuts is not left for a hand edit.
    if ranges:
        return False
    try:
        parsed = parse(value, ADAPTER)
    except SpanParseError:
        # A message that does not parse is reported by its own check.
        return False
    return bool(selector_overlaps(parsed))


def cut(text: str, ranges: list[tuple[int, int]]) -> str:
    """*text* without the characters of *ranges* (sorted, not overlapping)."""
    # From the end, so earlier offsets stay valid.
    for start, end in reversed(ranges):
        text = text[:start] + text[end:]
    return text


def _raw_offsets(literal: str) -> list[int]:
    """Where each decoded character of a JSON string *literal* starts in it, plus the closing quote.

    Needed because the ranges are found in the decoded text while the cut is
    made in the file's own spelling, so escapes elsewhere stay as written.
    """
    out: list[int] = []
    pos, last = 1, len(literal) - 1
    while pos < last:
        out.append(pos)
        # A plain character is itself.
        if literal[pos] != "\\":
            pos += 1
            continue
        # A short escape such as \n or \" is two characters.
        if literal[pos + 1] != "u":
            pos += 2
            continue
        code = int(literal[pos + 2:pos + 6], 16)
        pos += 6
        # A surrogate pair is two \u escapes that decode to one character.
        if 0xD800 <= code < 0xDC00 and literal[pos:pos + 2] == "\\u" and 0xDC00 <= int(literal[pos + 2:pos + 6], 16) < 0xE000:
            pos += 6
    out.append(last)
    return out


def cut_literal(literal: str, ranges: list[tuple[int, int]]) -> str:
    """The JSON string *literal* with the decoded *ranges* removed; ValueError if the result differs."""
    value = json.loads(literal)
    at = _raw_offsets(literal)
    # One offset per decoded character, or the mapping cannot be trusted.
    if len(at) != len(value) + 1:
        raise ValueError("string literal offsets do not match its text")
    new = cut(literal, [(at[start], at[end]) for start, end in ranges])
    # Proof that the cut in the file's spelling equals the cut in the text.
    if json.loads(new) != cut(value, ranges):
        raise ValueError("cut string does not read back as expected")
    return new


def _targets(project: ProjectRef) -> list[tuple[adapter_base.ResourceRef, adapter_base.ResourceRef | None]]:
    """``(language file, English file)`` for every ARB language file; the English template is never listed."""
    found: dict[str, tuple[adapter_base.ResourceRef, adapter_base.ResourceRef | None]] = {}
    english: set[str] = set()
    for res in project.config.resources:
        if res.adapter != ADAPTER:
            continue
        try:
            refs = get_adapter(ADAPTER).discover(project.root, res.cfg)
        except adapter_base.AdapterError as exc:
            raise ScanError(f"{project.name}/{res.name}: {exc}") from exc
        source = next((r for r in refs if r.is_source), None)
        for ref in refs:
            if ref.is_source:
                english.add(ref.path)
            else:
                # A file two resources list is read and written once.
                found.setdefault(ref.path, (ref, source))
    # A file any resource names as English is the template, however else it is listed.
    return [pair for path, pair in found.items() if path not in english]


def _file_fix(project: ProjectRef, ref, source) -> FileFix | None:
    """The fix of one language file, or None when it has nothing to remove and nothing left for a hand edit."""
    path = Path(project.root) / ref.path
    # A language that has no file yet has nothing to fix.
    if not path.is_file():
        return None
    try:
        original = path.read_bytes()
        # Fast pass with the C JSON reader: most files need no position-aware parse at all.
        plain = json.loads(original.decode("utf-8-sig"))
        if not isinstance(plain, dict):
            return None
        texts = [(k, v) for k, v in plain.items() if isinstance(v, str) and not k.startswith("@")]
        # Each value's cut is worked out once (each costs up to three parses and a spread check) and reused by
        # the left list, the fast pass and the position-aware pass below. Fix (review): it was computed up to
        # five times per text.
        ranges_of = {v: extra_ranges(v, ref.locale) for _k, v in texts}
        # Listed so the card can say how many stay for a hand edit, and the Problems rows stay theirs.
        left = tuple(k for k, v in texts if left_for_hand(v, ref.locale, ranges_of[v]))
        if not any(ranges_of.values()):
            # Nothing to write; the file is still listed when it has texts left for a hand edit.
            return FileFix(ref, source, original, original, (), left) if left else None
        # The adapter's own load also refuses duplicate keys and a wrong @@locale.
        doc: JsonDoc = get_adapter(ADAPTER).ADAPTER.load(project.root, ref)
    except (OSError, ValueError, adapter_base.AdapterError) as exc:
        raise ScanError(f"{ref.path}: {exc}") from exc
    text = doc.text
    values: list[tuple[str, str, str]] = []
    edits: list[tuple[int, int, str]] = []
    for member in doc.root.members:
        node = member.node
        # "@key" members are metadata, not texts.
        if member.key.startswith("@") or node.kind != "string":
            continue
        # The fast pass already worked out every value; the adapter decodes the same text, so this is a lookup.
        ranges = ranges_of.get(node.value)
        if ranges is None:
            ranges = extra_ranges(node.value, ref.locale)
        if not ranges:
            continue
        try:
            literal = cut_literal(text[node.start:node.end], ranges)
        except ValueError as exc:
            raise ScanError(f"{ref.path}: {member.key}: {exc}") from exc
        edits.append((node.start, node.end, literal))
        values.append((member.key, node.value, cut(node.value, ranges)))
    if not edits:
        return FileFix(ref, source, original, original, (), left) if left else None
    # From the end, so the offsets of earlier values stay valid.
    for start, end, literal in reversed(edits):
        text = text[:start] + literal + text[end:]
    return FileFix(ref, source, original, (doc.bom + text).encode("utf-8"), tuple(values), left)


def scan(project: ProjectRef, progress: Progress | None = None) -> list[FileFix]:
    """Every language file with texts to fix or left for a hand edit, in path order; writes nothing.

    A file with only texts left (``values`` empty) is never written by ``apply``.
    """
    targets = sorted(_targets(project), key=lambda pair: pair[0].path)
    out = []
    for done, (ref, source) in enumerate(targets):
        if progress:
            progress(done, len(targets), ref.path)
        found = _file_fix(project, ref, source)
        if found:
            out.append(found)
    return out


# The prefix of an apply's run id (the backup folder's name, made by file_undo), so the backup list says what wrote it.
RUN_PREFIX = "plural-forms"



def _record(project: ProjectRef, fix: FileFix, run_id: str) -> None:
    """Provenance of each changed value (tier ``rule``: fixed rules, no model).

    A protected (human) value keeps its own record: a rule record on top would
    claim a machine made the person's text.
    """
    protected = ProtectedStore.for_project(project.root)
    english: dict[str, str] = {}
    if fix.source is not None:
        try:
            english = {e.key: e.english for e in get_adapter(ADAPTER).read(project.root, fix.source, fix.source)}
        except adapter_base.AdapterError:
            # Without English the record is still written, only without the source hash.
            english = {}
    who = prov.Provenance(tier="rule", engine=ENGINE_NAME, model=None, model_digest=None, prompt_version=None,
                          validator_version=VALIDATOR_VERSION, actor="engine")
    for key, before, after in fix.values:
        sid = StringId(fix.ref.path, key, fix.ref.locale)
        if protected.protection(sid) is not None:
            continue
        source_hash = value_hash(english[key]) if key in english else None
        prov.record(project.root, sid, who, after, before, run_id, source_hash=source_hash)


@dataclass(frozen=True)
class Result:
    """What ``apply`` did: the files written, the ones that failed and the backup folder."""

    written: tuple[FileFix, ...]
    failed: tuple[tuple[str, str], ...]   # (file path, reason)
    backup: str | None
    # The whole-file run Undo restores (``restore --run``); None when nothing was written or the record of what
    # the apply left could not be kept (then no Undo is offered: it could not tell a later change apart).
    backup_run: str | None = None


def apply(project: ProjectRef, backup_root: Path, progress: Progress | None = None) -> Result:
    """Remove the extra forms from every language file, each backed up first and written in one step.

    The files are read again here, so nothing is written from an older
    preview. Raises ScanError before any write when a file cannot be read.
    """
    # Never into a read-only project, whatever the caller checked.
    if is_read_only(project.root):
        raise PermissionError(f"{project.name} is read only (protected)")
    fixes = scan(project, progress)
    # A file listed only for its hand edits has nothing to write.
    todo = [fix for fix in fixes if fix.values]
    if not todo:
        return Result((), (), None)
    # Fix (plan 9.8, undo not confirm): the files were backed up one by one with no record of what the apply
    # left, so restore refused the run and the screen had to ask first. A whole-file run (file_undo) backs up
    # every file before the first write and records what each one holds after, so Undo puts the files back and
    # refuses when a later save changed one.
    try:
        run = file_undo.start(Path(backup_root), project.name, Path(project.root), [f.ref.path for f in todo], RUN_PREFIX)
    except BackupError as exc:
        # Invariant 4: no backup, no write. Every file says why.
        return Result((), tuple((f.ref.path, str(exc)) for f in todo), None)
    run_id = run.run_id
    written: list[FileFix] = []
    failed: list[tuple[str, str]] = []
    for fix in todo:
        path = Path(project.root) / fix.ref.path
        try:
            # Someone saved the file since it was read: writing would undo their change.
            if path.read_bytes() != fix.original:
                # Fix (review): this reason reaches the screen's notice, so it is a catalog line, not fixed English.
                failed.append((fix.ref.path, t("plural_forms.reason.changed")))
                continue
            atomic_write_bytes(path, fix.updated)
        except (BackupError, OSError) as exc:
            failed.append((fix.ref.path, str(exc)))
            continue
        try:
            _record(project, fix, run_id)
        except (OSError, ValueError, RuntimeError) as exc:
            # RuntimeError: a damaged history store (StoreReadError). Disk and history must agree: put the file back and say why.
            atomic_write_bytes(path, fix.original)
            failed.append((fix.ref.path, str(exc)))
            continue
        written.append(fix)
    if not written:
        return Result((), tuple(failed), None)
    backup_run: str | None = run_id
    try:
        # Only the written files are recorded: a file that failed was not changed, and Undo leaves it alone.
        file_undo.finish(replace(run, paths=tuple(f.ref.path for f in written)))
    except BackupError:
        # The files are written and backed up, but without the record Undo could overwrite a later save.
        backup_run = None
    return Result(tuple(written), tuple(failed), str(run.backup.folder.resolve()), backup_run)

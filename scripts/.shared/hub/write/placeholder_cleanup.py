"""Placeholder cleanup of the ARB language files, at the start and the end of every translation run (owner ruling D5).

Why: Flutter's ``gen-l10n`` (run by ``flutter pub get``) stops with a placeholder
error when a language file disagrees with the English template about a
placeholder: a text that still says ``{releaseName}`` after the English dropped
it, or an ``@key`` entry that still declares it. Contacts hit this when a run
was stopped before its cleanup ran (old ``setup_arb_translate.py``,
``_normalize_placeholders_guarded``, which called ``strip_unknown_placeholders``
and ``sync_arb_placeholders`` before and after every run).

This is the run-end FIX of the hub, built on the same machinery as every other
fix (``duplicate_keys``): a whole-file backup (``file_undo``), one Undo
(``restore --run``), and a notice the screens show with that Undo. Validators
never repair; this module is the repair, and it only runs from a writing run.

What it does, per language file of every ``arb`` resource (never the English
file, never a file it cannot read):

* a text whose placeholder (``{name}`` or an ICU ``{name, plural, ...}``) is
  named neither by the English text of the same key nor in the English
  ``@key.placeholders`` loses that placeholder. The rest of the translation
  stays, as contacts' strip step did;
* an ``@key.placeholders`` entry of the language file that the English text no
  longer uses, and that the cleaned text does not use either, is removed.

One pass writes every changed file under ONE backup set, so one Undo takes
the whole pass back while no file changed since. Nothing is written when
nothing is stale, so a clean project gets no backup and no notice.

Texts the span parser cannot read (a translated placeholder name in another
script, an unmatched brace) are left alone: the validators report them and the
repair of that text is a person's or a re-translation. Keys the English file
does not have are left alone too.
"""
from __future__ import annotations

import shutil
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from hub import adapters
from hub.adapters import base as adapter_base
from hub.adapters._jsontext import JsonDoc
from hub.locale_tags import fold
from hub.memory import provenance as prov
from hub.memory._common import StringId
from hub.memory.provenance import Provenance
from hub.spans import IcuBlock, Span, SpanParseError, iter_spans, parse
from hub.validate import VALIDATOR_VERSION

from . import file_undo
from .atomic import atomic_write_bytes
from .backup import BackupError, default_root
from .commit import ProjectRef, machine_write_refusal
from .duplicate_keys import Policy
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Engine name written in the provenance record of a cleaned text.
ENGINE_NAME = "placeholder_cleanup"
# Prefix of the backup run id, so a person can tell this run apart in the backup folder.
RUN_PREFIX = "placeholder-cleanup"
# The adapter whose files this cleanup knows (ARB: ``@key.placeholders`` metadata and ICU text).
ARB_ADAPTER = "arb"
# The span profile ARB texts are parsed with (same as the adapter's).
PROFILE = "arb"
# When in a run the cleanup ran; the notice and the result line say which.
START = "start"
END = "end"
# ARB marks metadata with this prefix ("@greeting" describes "greeting").
META_PREFIX = "@"


@dataclass(frozen=True)
class FileFix:
    """What the cleanup changes in one language file.

    *texts*: keys whose text lost a placeholder the English no longer uses.
    *meta*: keys whose ``@key.placeholders`` lost a stale entry.
    *held*: keys left as they are because the machine may not rewrite them (approved, protected human, blocked).
    *by_hand*: keys left as they are because removing the placeholder would also drop translated words;
    a person edits them.
    *changes*: (key, old text, new text) of every text written, for the provenance records.
    *updated*: the new bytes of the file (not shown in reprs: it is the whole file); empty when the file
    has nothing to write and is listed only for its *held* and *by_hand* keys.
    """

    file: str
    locale: str
    texts: tuple[str, ...] = ()
    meta: tuple[str, ...] = ()
    held: tuple[str, ...] = ()
    by_hand: tuple[str, ...] = ()
    changes: tuple[tuple[str, str, str], ...] = ()
    updated: bytes = field(default=b"", repr=False)
    # The bytes the fix was planned from: apply checks the file still holds them before it writes.
    original: bytes = field(default=b"", repr=False)

    @property
    def keys(self) -> tuple[str, ...]:
        """Every key this file's fix touches, once, in order."""
        return tuple(dict.fromkeys(self.texts + self.meta))

    @property
    def writes(self) -> bool:
        """True when the file has bytes to write (it may be listed only for held or by-hand keys)."""
        return bool(self.updated)


@dataclass(frozen=True)
class Cleanup:
    """One cleanup pass: the files it changed and the ONE backup run Undo restores.

    *backup_run*: None when the pass kept no Undo record (``notes`` says why).
    *left*: files with texts the pass did not touch (held by a guard, or needing a hand edit), written or not.
    """

    phase: str
    files: tuple[FileFix, ...]
    backup: str | None = None
    backup_run: str | None = None
    notes: tuple[str, ...] = ()
    left: tuple[FileFix, ...] = ()

    @property
    def texts(self) -> int:
        """How many texts (keys) the pass touched in all files."""
        return sum(len(f.keys) for f in self.files)


def _names(text: str) -> set[str] | None:
    """The placeholder names an ARB text uses at any depth (``{name}``, ICU arguments), or None when it cannot be parsed.

    One parser for the whole hub (``hub.spans``): no placeholder pattern of its own. None, not an empty set, so a
    text the parser refuses is never mistaken for one with no placeholders.
    """
    try:
        found: set[str] = set()
        for _path, span in iter_spans(parse(text, PROFILE)):
            name = _name_of(span)
            if name:
                found.add(name)
        return found
    except SpanParseError:
        return None


def _name_of(span) -> str | None:
    """The name a span refers to: an ICU block's argument, or the ASCII identifier of a plain ``{name}``; else None."""
    if isinstance(span, IcuBlock):
        return span.argument
    if span.kind != "brace":
        return None
    inner = span.text[1:-1].strip()
    # "{0}", "{}" and the like are not names gen-l10n takes; they stay as they are.
    return inner if inner.isascii() and inner.isidentifier() else None


def _icu_words(block: IcuBlock) -> bool:
    """True when the branches of *block* hold translated words (letters or digits outside any placeholder).

    Cutting such a block loses that wording, not just a placeholder. A placeholder nested in a branch counts too:
    cutting the block would drop it with the rest.
    """
    for branch in block.branches:
        for item in branch.body.items:
            if isinstance(item, Span):
                return True
            if any(c.isalnum() for c in item.text):
                return True
    return False


def _strip(value: str, allowed: set[str]) -> tuple[str | None, bool]:
    """(*value* without the placeholders named outside *allowed*, or None; True when it needs a hand edit).

    The text is None when nothing is removed or it cannot be done. A plain ``{name}`` goes alone, and the double
    space it leaves between two words is collapsed. An ICU block whose argument is unknown would take its
    translated branch words with it: that is not cut (the second value is True), so the wording is never deleted
    silently and a person decides. A block inside another removed range is not cut twice. A result with no text
    left is refused (None): an empty translation is worse than a stale placeholder, and the validators name it.
    """
    try:
        spans = [span for _path, span in iter_spans(parse(value, PROFILE))]
    except SpanParseError:
        return None, False
    stale = [s for s in spans if (_name_of(s) or "") and _name_of(s) not in allowed]
    # Fix: a block with words in its branches was cut whole, deleting translated text without a trace.
    if any(isinstance(s, IcuBlock) and _icu_words(s) for s in stale):
        return None, True
    cuts = sorted((s.start, s.end) for s in stale)
    kept: list[tuple[int, int]] = []
    for start, end in cuts:
        # Inside a range already cut (a plain name within a removed ICU block): the outer cut covers it.
        if kept and start < kept[-1][1]:
            continue
        kept.append((start, end))
    if not kept:
        return None, False
    out, at = [], 0
    for start, end in kept:
        piece = value[at:start]
        # Fix: removing a placeholder between two spaces left a double space; one of them goes.
        if out and out[-1][-1:] in (" ", "\t") and piece[:1] in (" ", "\t"):
            piece = piece.lstrip(" \t")
        out.append(piece)
        at = end
    tail = value[at:]
    if out and out[-1][-1:] in (" ", "\t") and tail[:1] in (" ", "\t"):
        tail = tail.lstrip(" \t")
    out.append(tail)
    cleaned = "".join(out)
    return (cleaned if cleaned.strip() else None), False


def _english(data: bytes) -> dict[str, tuple[set[str] | None, set[str]]]:
    """Per key of the English file: (names its text uses or None when unreadable, names its ``@key`` declares)."""
    import json  # noqa: PLC0415 - one use, after the file was already parsed by JsonDoc

    # JsonDoc refuses duplicates and bad JSON first, so a plain load below is a faithful read.
    JsonDoc.parse(data, "english")
    root = safe_read.loads(data.decode("utf-8-sig"), "placeholder_cleanup._english")
    out: dict[str, tuple[set[str] | None, set[str]]] = {}
    for key, value in root.items():
        if key.startswith(META_PREFIX) or not isinstance(value, str):
            continue
        meta = root.get(META_PREFIX + key)
        declared = set(meta["placeholders"]) if isinstance(meta, dict) and isinstance(meta.get("placeholders"), dict) else set()
        out[key] = (_names(value), declared)
    return out


def plan_file(original: bytes, english: Mapping[str, tuple[set[str] | None, set[str]]], label: str,
              locale: str, guard: Callable[[str], str | None] | None = None) -> FileFix | None:
    """The cleanup of one language file's *original* bytes against the English *english*; None when it is clean.

    *guard* answers, per key, why a machine may not rewrite that text (None: it may); such a text is
    left as it is and listed in ``held``. Without a guard every text may be rewritten (unit tests).
    A text whose cleanup would drop translated words is left and listed in ``by_hand``.

    Raises ``adapter_base.AdapterReadError`` for a file that cannot be read (the caller leaves it alone).
    """
    import json  # noqa: PLC0415

    doc = JsonDoc.parse(original, label)
    root = safe_read.loads(original.decode("utf-8-sig"), "placeholder_cleanup.plan_file")
    sets: dict[tuple, str] = {}
    removes: list[tuple] = []
    texts: list[str] = []
    meta_keys: list[str] = []
    held: list[str] = []
    by_hand: list[str] = []
    changes: list[tuple[str, str, str]] = []
    for key, value in root.items():
        # Only texts the English file also has: a key of its own is not this cleanup's to judge.
        if key.startswith(META_PREFIX) or not isinstance(value, str) or key not in english:
            continue
        used, declared = english[key]
        # An English text the parser cannot read gives no truth to compare against.
        if used is None:
            continue
        cleaned, needs_hand = _strip(value, used | declared)
        if needs_hand:
            by_hand.append(key)
        # Fix: the cleanup wrote approved and protected human texts; the machine guards of the write path apply.
        if cleaned is not None and guard is not None and guard(key) is not None:
            held.append(key)
            cleaned = None
        if cleaned is not None:
            sets[(key,)] = cleaned
            texts.append(key)
            changes.append((key, value, cleaned))
        # The text as it will stand decides which declarations are stale.
        now = _names(cleaned if cleaned is not None else value)
        meta = root.get(META_PREFIX + key)
        if now is None or not isinstance(meta, dict) or not isinstance(meta.get("placeholders"), dict):
            continue
        # Stale: declared in this file, used by neither the English text nor this text.
        stale = [name for name in meta["placeholders"] if name not in used and name not in now]
        if not stale:
            continue
        meta_keys.append(key)
        # Every entry stale: the empty block goes, instead of leaving "placeholders": {}.
        if len(stale) == len(meta["placeholders"]):
            removes.append((META_PREFIX + key, "placeholders"))
        else:
            removes += [(META_PREFIX + key, "placeholders", name) for name in stale]
    if not sets and not removes:
        # Nothing to write; still listed when texts were left for a person or held by a guard.
        if held or by_hand:
            return FileFix(label, locale, held=tuple(held), by_hand=tuple(by_hand), original=original)
        return None
    updated = doc.render(sets, removes)
    # The result must read as every reader reads it; a fix that damages the file is not written.
    JsonDoc.parse(updated, label)
    return FileFix(label, locale, tuple(texts), tuple(meta_keys), tuple(held), tuple(by_hand), tuple(changes),
                   updated, original)


def plan(project: ProjectRef, locales: Collection[str] | None = None) -> list[FileFix]:
    """The fixes of every ARB language file of *project*; reads only. Files that cannot be read are left out.

    *locales* limits the pass to the languages of the run (None: every language file). Fix: the pass touched
    every language file of the project, including languages the run was not asked to change.
    """
    wanted = None if locales is None else {fold(tag) for tag in locales}
    fixes: list[FileFix] = []
    for resource in project.config.resources:
        if resource.adapter != ARB_ADAPTER:
            continue
        try:
            refs = adapters.get(resource.adapter).discover(project.root, resource.cfg)
        except adapter_base.AdapterError:
            # A resource that cannot be listed has no files to clean; the run reports it in its own way.
            continue
        source = next((r for r in refs if r.is_source), None)
        if source is None:
            continue
        try:
            english = _english((Path(project.root) / source.path).read_bytes())
        except (OSError, adapter_base.AdapterError):
            # Without a readable English file there is nothing to compare with: nothing is touched.
            continue
        for ref in refs:
            path = Path(project.root) / ref.path
            if ref.is_source or not path.is_file():
                continue
            # Not a language of this run: left as it is.
            if wanted is not None and fold(ref.locale) not in wanted:
                continue
            try:
                fix = plan_file(path.read_bytes(), english, ref.path, ref.locale,
                                lambda key, _p=ref.path, _l=ref.locale: machine_write_refusal(project, _p, key, _l))
            except (OSError, adapter_base.AdapterError):
                # A damaged or locked language file: left as it is (the run names it on its own).
                continue
            if fix is not None:
                fixes.append(fix)
    return fixes


def _provenance() -> Provenance:
    """Provenance of a cleaned text: tier ``rule`` (fixed rule, no model), a machine value, never protected."""
    return Provenance(tier="rule", engine=ENGINE_NAME, model=None, model_digest=None, prompt_version=None,
                      validator_version=VALIDATOR_VERSION, actor="engine")


def apply(project: ProjectRef, backup_root: Path, phase: str, locales: Collection[str] | None = None) -> Cleanup | None:
    """Clean every stale placeholder: ONE backup of all files first, then the writes, then the Undo record.

    Returns None when nothing is stale. BackupError / OSError when it cannot be done; nothing is then
    written (the backup of every file is made before the first write: no backup, no write). Texts the guards
    hold, or that need a hand edit, are left as they are and reported in ``left``.
    """
    every = plan(project, locales)
    left = tuple(f for f in every if f.held or f.by_hand)
    fixes = [f for f in every if f.writes]
    if not fixes:
        return Cleanup(phase, (), notes=(), left=left) if left else None
    root = Path(project.root)
    # Someone saved a file between the plan and the backup: writing over it would throw that save away. Compared
    # with the bytes the plan was made from, before the backup and again after it (a save can land in between);
    # the backup run is then removed, not left behind.
    if any(safe_read.read_bytes(root / f.file, "placeholder_cleanup.apply") != f.original for f in fixes):
        raise BackupError("a translation file changed while the cleanup ran; nothing was changed")
    run = file_undo.start(Path(backup_root), project.name, root, [f.file for f in fixes], RUN_PREFIX)
    if any(safe_read.read_bytes(root / f.file, "placeholder_cleanup.apply") != f.original for f in fixes):
        shutil.rmtree(run.backup.folder, ignore_errors=True)
        raise BackupError("a translation file changed while the cleanup ran; nothing was changed")
    for fix in fixes:
        atomic_write_bytes(root / fix.file, fix.updated)
    backup_run: str | None = run.run_id
    notes: tuple[str, ...] = ()
    # Fix: the cleanup left no provenance record. One per rewritten text, under the pass's run id, as every
    # other machine write records itself. A record that cannot be saved never undoes the cleanup: said instead.
    try:
        for fix in fixes:
            for key, old, new in fix.changes:
                prov.record(root, StringId(fix.file, key, fix.locale), _provenance(), new, old, run.run_id)
    except OSError as exc:
        notes += (f"the provenance records could not be saved: {exc}",)
    try:
        file_undo.finish(run)
    except BackupError as exc:
        # Written and backed up, but without the record Undo could overwrite a later save: no Undo is offered.
        backup_run = None
        notes += (str(exc),)
    return Cleanup(phase, tuple(fixes), str(run.backup.folder.resolve()), backup_run, notes, left)


def settle(project: ProjectRef, policy: Policy, phase: str, locales: Collection[str] | None = None) -> Cleanup | None:
    """The run-start or run-end cleanup under *policy*; None when nothing was written or left for a person.

    *locales*: the languages of the run; other language files are not touched.

    *policy.allowed* False (changes not allowed) or *policy.write* False (a count or a preview) writes nothing and
    reads nothing: a preview must change nothing. Errors propagate (BackupError, OSError, PermissionError);
    the caller says them in words and goes on, since a failed cleanup never fails the run.
    """
    if not policy.allowed or not policy.write:
        return None
    root = Path(policy.backup_root) if policy.backup_root is not None else default_root()
    return apply(project, root, phase, locales)


def row(cleanup: Cleanup) -> dict:
    """The pass as one JSON row: phase, files (with their counts), texts, and the backup run Undo restores."""
    return {"phase": cleanup.phase, "files": [{"file": f.file, "locale": f.locale, "texts": list(f.texts),
                                               "meta": list(f.meta)} for f in cleanup.files],
            "texts": cleanup.texts, "backup_run": cleanup.backup_run,
            # Texts left as they are: held by a guard, or needing a hand edit (additive).
            "left": [{"file": f.file, "locale": f.locale, "held": list(f.held), "by_hand": list(f.by_hand)}
                     for f in cleanup.left]}

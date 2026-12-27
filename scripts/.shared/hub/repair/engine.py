"""Find broken translations, work out safe repairs, and write the chosen ones.

Read side (``plan``): every target-language value of the project is
checked with the hub validators, exactly as the write path checks it
(``commit.validate_context``, known-bad values included). Each broken row
(one text, language and problem kind) becomes either a repair or a skipped
row with its text, language and reason (key and sentence), so a screen can
say why on the row itself. A repair is offered only when the repaired value has
no hard finding left and is not the English text: re-validated here, by the
same rules ``commit_value`` applies, so a preview never offers a repair the
write would refuse.

Write side (``apply``): the repairs are worked out again from the files as
they are now; a selected id that no longer matches is refused, never
written from an old preview. Every write goes through ``commit_value``
(backup before the first write, atomic write, history records) as a
``rule`` value: made by fixed rules with no model, so it is a machine value
that never overwrites a person's or an approved one, and a reviewer may
replace it.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from hub.adapters import base as adapter_base
from hub.adapters import get as get_adapter
from hub.l10n import t
from hub.memory._common import StringId
from hub.memory._jsonl import StoreReadError
from hub.memory.known_bad import KnownBadStore
from hub.memory.protected import ProtectedStore
from hub.memory.provenance import Provenance
from hub.memory.provenance import latest as prov_latest
from hub.project_config import Resource
from hub.spans import brand_list
from hub.validate import HARD, HARD_IDS, VALIDATOR_VERSION, Finding, ValidateContext, validate
from hub.validate.format import has_words
from hub.write import commit as commit_mod
from hub.write.backup import BackupError, RunBackup
from hub.write.commit import ProjectRef, RefusedWrite, commit_value, end_run

from . import (brand_fix, code_token_fix, fixes, fullwidth_fix, gloss_fix, kinds, label_tail_fix, label_verb_fix, overlap_fix,
               placeholder_extra_fix, span_guard)

SCHEMA = "repair.v1"
APPLY_SCHEMA = "repair-apply.v1"

# repair-apply.v1 refusal reasons (catalog keys).
REFUSED_STALE = "repair.refused.stale"
REFUSED_NOT_APPROVED = "repair.refused.not_approved"
REFUSED_PROTECTED = "repair.refused.protected"
REFUSED_WRITE = "repair.refused.write_refused"
REFUSED_UNKNOWN = "repair.refused.unknown_id"

# Write-path reasons that mean "a person's or an approved value is there".
_PROTECTED_REASONS = frozenset({commit_mod.PROTECTED, commit_mod.APPROVED, commit_mod.BLOCKED})
# A well-formed problem or repair id; anything else was never an id.
_ID = re.compile(r"^[pr]-[0-9a-f]{16}$")
# The engine name on provenance and history records of repaired values.
ENGINE_NAME = "repair"
# The check whose "It's Fine" the plural repair must honor (it rewrites the flagged forms).
_SHARED = "icu.exact_form_shared"


class ScanError(RuntimeError):
    """A catalog file could not be read: the command stops instead of guessing (exit 1)."""


@dataclass(frozen=True)
class Row:
    """One broken problem row: a text in one language with one problem kind.

    Fields:
        problem_id: the project-check ``p-`` id.
        kind: the project-check kind.
        checks: the hard and soft check ids of this row.
        ref: the language's catalog file.
        entry: the text as the adapter reads it (English and value).
        resource: the project config resource the file belongs to.
        ctx: the validator context the write path would use.
        identical_ok: the config allows this text to equal English here.
        keep_shared: the owner accepted ``icu.exact_form_shared`` for this exact value.
    """

    problem_id: str
    kind: str
    checks: frozenset[str]
    ref: adapter_base.ResourceRef
    entry: adapter_base.Entry
    resource: Resource
    ctx: ValidateContext
    identical_ok: bool = False
    keep_shared: bool = False

    @property
    def order(self) -> tuple[str, str, str, str]:
        """Sort key of the contract: locale, resource, key (then the id, for a stable tie)."""
        return (self.ref.locale, self.ref.path, self.entry.key, self.problem_id)


@dataclass(frozen=True)
class Repair:
    """One offered repair (a ``repairs[]`` row of repair.v1) and the row it fixes."""

    id: str
    row: Row
    fix: fixes.Fix

    def as_dict(self) -> dict:
        """The repair.v1 JSON row; marks are turned into UTF-16 offsets for the screen."""
        before, after = self.row.entry.value or "", self.fix.after
        return {"id": self.id, "problem_id": self.row.problem_id, "kind": self.fix.kind,
                "resource": self.row.ref.path, "key": self.row.entry.key, "locale": self.row.ref.locale,
                "before": before, "after": after,
                "highlight": {"before": [utf16_range(before, r) for r in self.fix.before_marks],
                              "after": [utf16_range(after, r) for r in self.fix.after_marks]},
                "needs_review": self.fix.needs_review, "revalidated": True,
                # repair.v1 (additive): present for the rule repairs, so a screen can name the rule and say whether
                # its wording came from a per-language table. Absent for the older repair kinds.
                **({"rule": rule_info(self.fix.kind)} if self.fix.kind in RULE_TARGETS else {})}


def rule_info(kind: str) -> dict:
    """The ``rule`` object of a repair.v1 row: the rule id, its plain sentence and whether it is table-based."""
    return {"id": kind, "summary": t(f"repair.rule.{kind}"), "table_based": kind in TABLE_RULES}


@dataclass
class Plan:
    """What ``plan`` found: the repairs and the skipped rows, in contract order."""

    repairs: list[Repair] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        """The repair.v1 document."""
        return {"schema": SCHEMA, "repairs": [r.as_dict() for r in self.repairs], "skipped": list(self.skipped)}


def utf16_range(text: str, span: tuple[int, int]) -> list[int]:
    """A Python ``(start, end)`` range as UTF-16 code-unit offsets (JavaScript string positions)."""
    start, end = span
    # Characters outside the Basic Multilingual Plane (emoji) take two units in JavaScript.
    return [len(text[:start].encode("utf-16-le")) // 2, len(text[:end].encode("utf-16-le")) // 2]


def _progress(label_key: str, done: int, total: int, item: str | None) -> None:
    """One progress line (contract C-A), imported late so the engine has no CLI import at load."""
    from hub.cli import _common  # noqa: PLC0415 - the helper lives with the CLI
    _common.progress(t(label_key, file=item or ""), done, total, item, step="repair_read")


def _targets(project: ProjectRef, locales: set[str] | None):
    """(config resource, adapter, English refs, language refs) for every resource; ScanError on read failure."""
    out = []
    for res in project.config.resources:
        adapter = get_adapter(res.adapter)
        try:
            refs = adapter.discover(project.root, res.cfg)
        except adapter_base.AdapterError as exc:
            # No English file, or a glob that matches nothing readable: cannot compare.
            raise ScanError(f"{project.name}/{res.name}: {exc}") from exc
        sources = [r for r in refs if r.is_source]
        targets = [r for r in refs if not r.is_source and (locales is None or r.locale in locales)]
        out.append((res, adapter, sources, targets))
    return out


def scan(project: ProjectRef, locales: Iterable[str] | None = None, hub: Path | None = None,
         unreadable: list[adapter_base.UnreadableFile] | None = None) -> list[Row]:
    """Every broken problem row of the project (optionally only some languages).

    *unreadable*: a list to collect language files that cannot be read in,
    instead of raising ScanError. Fix (owner bug report, contacts): one Arabic
    file with a duplicate key stopped Repair for every language. A caller that
    passes a list repairs the others and must report each skipped file (the
    CLI puts them in ``unreadable`` and sends ``languages_skipped``).

    Values the project keeps as English on purpose, and values allowed to
    equal English, are not checked (as the audit counts them). A language
    file that does not exist yet has only missing texts, which no repair
    fixes, so it is passed over. *hub* is the hub data folder, where a
    read-only project's accepted findings are kept (None: the default one).
    """
    wanted = set(locales) if locales else None
    plan = _targets(project, wanted)
    total = sum(len(targets) * len(sources) for _, _, sources, targets in plan)
    known_bad = KnownBadStore.for_project(project.root)
    accepted = acceptances(project.root, hub)
    rows: list[Row] = []
    seen: set[tuple[str, str]] = set()
    done = 0
    for res, adapter, sources, targets in plan:
        for ref in targets:
            for source in sources:
                _progress("repair.progress.read", done, total, ref.path)
                done += 1
                try:
                    entries = adapter.read(project.root, ref, source)
                except adapter_base.MissingResourceError:
                    # Not translated yet: every text is missing, nothing is broken.
                    continue
                except adapter_base.AdapterError as exc:
                    # The caller asked to go on without this language: kept with its error, no rows from it.
                    if unreadable is not None:
                        # One record per file, though a file read against two English sources fails twice.
                        if not any(u.path == ref.path for u in unreadable):
                            unreadable.append(adapter_base.UnreadableFile(res.name, ref.path, ref.locale, exc))
                        continue
                    raise ScanError(f"{project.name}/{res.name}: {exc}") from exc
                for entry in entries:
                    # One English text read through two sources is one text.
                    if (ref.path, entry.key) in seen:
                        continue
                    seen.add((ref.path, entry.key))
                    rows += _rows(project, res, ref, entry, known_bad, accepted)
    _progress("repair.progress.done", done, total, None)
    return rows


def acceptances(root: Path, hub: Path | None = None) -> ProtectedStore:
    """The store holding the project's "It's Fine" records (``labels.dismissal_store``)."""
    # Lazy: hub.health imports the repair engine (health.fixes), so a top-level import would be circular.
    from hub.health import labels  # noqa: PLC0415
    from hub.settings import paths  # noqa: PLC0415

    return labels.dismissal_store(Path(root), paths.hub_root(hub))


def _rows(project: ProjectRef, res: Resource, ref: adapter_base.ResourceRef, entry: adapter_base.Entry,
          known_bad: KnownBadStore, accepted: ProtectedStore) -> list[Row]:
    """The broken rows of one value: its findings grouped by project-check kind."""
    # No value: missing, which only a translation fixes.
    if entry.value is None:
        return []
    # English allowed here, or English the project left in place on purpose: not checked.
    if entry.value == entry.english and (project.config.identical_ok(res.name, entry.key, ref.locale, entry.english)
                                         or entry.meta.get(adapter_base.ENGLISH_FALLBACK)):
        return []
    sid = StringId(ref.path, entry.key, ref.locale)
    ctx = commit_mod.validate_context(project, res, entry, ref.locale, known_bad.values_for(sid))
    judged = validate(entry.english, entry.value, ctx)
    keep_shared = False
    # The store is read only for a text with the one finding an acceptance changes here.
    if any(f.check_id == _SHARED for f in judged):
        try:
            keep_shared = _SHARED in accepted.accepted_findings(sid, entry.value)
        except StoreReadError as exc:
            # Unreadable acceptances stop the scan: guessing "not accepted" would rewrite a text kept on purpose.
            raise ScanError(f"{project.name}/{res.name}: {exc}") from exc
    # Fix: an accepted finding still made a row and a rewrite of the very forms the owner called fine.
    if keep_shared:
        judged = [f for f in judged if f.check_id != _SHARED]
    grouped: dict[str, list[Finding]] = {}
    for item in judged:
        grouped.setdefault(kinds.kind_of(item), []).append(item)
    identical_ok = project.config.identical_ok(res.name, entry.key, ref.locale, entry.english)
    rows = []
    for kind, found in grouped.items():
        # Warnings only: the text is not broken, so there is nothing to repair. The one exception is a soft check
        # a rule repair acts on (RULE_SOFT_CHECKS): that row is kept so the rule can be tried; when no rule fits,
        # ``plan`` drops it silently, so the lists of skipped rows keep holding only broken texts.
        if not any(f.severity == HARD for f in found) and not any(f.check_id in RULE_SOFT_CHECKS for f in found):
            continue
        rows.append(Row(kinds.problem_id(ref.path, entry.key, ref.locale, kind), kind,
                        frozenset(f.check_id for f in found), ref, entry, res, ctx, identical_ok, keep_shared))
    return rows


# Checks each repair kind can fix. A row with any other check has more
# wrong with it than a mechanical repair can put right.
_PLACEHOLDER_CHECKS = frozenset({"parity.count"})
_PLURAL_CHECKS = frozenset({"icu.categories", "icu.categories_extra", _SHARED})
# The plural checks plural_fix acts on; a row with only icu.categories_extra has nothing it adds or swaps.
_PLURAL_FIXED = frozenset({"icu.categories", _SHARED})
# The markup check line_break_fix acts on: a typed backslash-n where English has a real break.
_LINE_BREAK_CHECKS = frozenset({"newline.escaped"})
# The checks edge_space_fix acts on: a lost or added space (or line break) at either end of the text.
_EDGE_CHECKS = frozenset({"parity.whitespace_edge", "parity.newline_count"})
# The one hard check control_token_fix acts on: an echoed model token (/no_think, <|im_end|>) in the value.
_CONTROL_TOKEN_CHECKS = frozenset({"leak.think_token"})
# Every hard check id as a set, to tell a row's hard checks from the soft notes beside them.
_HARD_CHECKS = frozenset(HARD_IDS)
# The checks markup_fix acts on: a [[x]] token lost, spaced or out of order. Edge whitespace or newline
# findings in the same row mean more is wrong than tokens, so such a row is left to a person.
_MARKUP_TOKEN_CHECKS = frozenset({"parity.count", "parity.pair_order", "markup.spacing"})
# The checks of a repeated-word or runaway answer: a garbage row with only these has nothing else wrong, so it is
# either collapsed (repeat_fix) or reverted to English (revert.revertable_repeats), never left listed only.
# Soft checks the rule repairs of the fixability analysis act on: a French label with no infinitive, English kept in
# brackets, English words kept (a damaged file name) and a wrong-script share (a translated subcommand).
RULE_SOFT_CHECKS = frozenset({"label.infinitive", "english.bracketed", "english.leftover", "script.wrong",
                              "script.fullwidth_punct"})
# The checks a row may carry for each soft rule: any other check there means more is wrong than the rule fixes.
_LABEL_CHECKS = frozenset({"label.infinitive", "length.ratio"})
_ENGLISH_CHECKS = frozenset({"english.bracketed", "english.leftover", "english.word_kept"})
_SCRIPT_CHECKS = frozenset({"script.wrong"})
# The one check the fullwidth-punctuation rule acts on; any other check on the row means more is wrong.
_FULLWIDTH_CHECKS = frozenset({"script.fullwidth_punct"})
_BRAND_CHECKS = frozenset({"dnt.count"})
# The checks a row may carry for the plural-overlap rule: the overlap itself (a keyword removed or turned "=0" leaves
# a categories note at most); any other check there means more is wrong than the rule fixes.
_OVERLAP_CHECKS = frozenset({"icu.selector_overlap", "icu.categories_extra"})
# The check each rule repair exists to clear (None: the rule fixes damage the check does not measure, so only
# "no new finding" is required). A repair whose target is still reported afterwards is refused.
RULE_TARGETS: dict[str, str | None] = {
    placeholder_extra_fix.EXTRA_PLACEHOLDER: "parity.count",
    label_tail_fix.LABEL_TAIL: "parity.count",
    brand_fix.BRAND_RESTORE: "dnt.count",
    brand_fix.BRAND_REMOVE: "dnt.count",
    label_verb_fix.LABEL_INFINITIVE: "label.infinitive",
    gloss_fix.REMOVE_GLOSS: "english.bracketed",
    fullwidth_fix.NORMALIZE_FULLWIDTH: "script.fullwidth_punct",
    code_token_fix.CODE_NAME: None,
    code_token_fix.COMMAND_WORDS: None,
    overlap_fix.REMOVE_OVERLAP: "icu.selector_overlap",
}
# The rule repairs whose wording comes from the data file (rule_tables.json): reported so a screen can say so.
TABLE_RULES = frozenset({brand_fix.BRAND_RESTORE, label_verb_fix.LABEL_INFINITIVE, label_tail_fix.LABEL_TAIL,
                         placeholder_extra_fix.EXTRA_PLACEHOLDER})
LOOP_CHECKS = frozenset({"loop.echo", "loop.run", "loop.adjacent", "loop.repeat", "loop.doubled", "length.blowup", "length.ratio"})


def candidate(row: Row) -> fixes.Fix:
    """The repair of *row*, re-validated; raises fixes.NoFix with the skip reason."""
    english, value = row.entry.english, row.entry.value or ""
    if row.kind == kinds.PLACEHOLDER and row.checks <= _PLACEHOLDER_CHECKS:
        try:
            fix = fixes.placeholder_fix(english, value, row.ctx)
        except fixes.NoFix as why:
            # The general repair left it: a stale extra placeholder or a short label's lost one has a rule of its own.
            fix = _placeholder_rule(english, value, row.ctx, why)
    elif row.kind == kinds.PLURAL and row.checks & _PLURAL_FIXED and row.checks <= _PLURAL_CHECKS:
        # Accepted forms are left as they are; revalidate still refuses a new value that needs a new "It's Fine".
        fix = fixes.plural_fix(english, value, row.ctx, keep_shared=row.keep_shared)
    # An "=1"/"one" pair gen-l10n overrides (icu.selector_overlap): the earlier branch is cut, so a run clears the
    # warning without the button. Placed after the plural branch, which owns rows that also lack a form.
    elif row.kind == kinds.PLURAL and "icu.selector_overlap" in row.checks and row.checks <= _OVERLAP_CHECKS:
        fix = overlap_fix.overlap_fix(english, value, row.ctx)
    # Only the typed line break wrong in this row's markup: anything else there needs a person.
    elif row.kind == kinds.MARKUP and row.checks <= _LINE_BREAK_CHECKS:
        fix = fixes.line_break_fix(english, value)
    # Only the space at the ends is wrong (soft notes aside): it is copied from the English. Before markup_fix,
    # whose checks include this one but which only handles [[x]] tokens.
    elif (row.kind == kinds.MARKUP and "parity.whitespace_edge" in row.checks
          and row.checks & _HARD_CHECKS <= _EDGE_CHECKS):
        fix = fixes.edge_space_fix(english, value, row.ctx.locale)
    # Only the echoed control token wrong among the hard checks (a soft note beside it does not matter): cut it out.
    elif row.checks & _HARD_CHECKS and row.checks & _HARD_CHECKS <= _CONTROL_TOKEN_CHECKS:
        fix = fixes.control_token_fix(english, value)
    # Only the count or order of paired tokens wrong (html_tm [[x]] tokens): spacing and a swapped pair are
    # mechanical; markup_fix says why any other case has no safe fix (repair.skip.markup_tokens).
    elif row.kind == kinds.MARKUP and row.checks <= _MARKUP_TOKEN_CHECKS:
        fix = fixes.markup_fix(english, value, row.ctx)
    # Only repeated or runaway text wrong in this row: the repeat is said once when a whole translation is left;
    # otherwise repeat_fix says why (repair.skip.repeat_incomplete) and the row offers Revert This Text to English.
    elif row.kind == kinds.GARBAGE and row.checks <= LOOP_CHECKS:
        fix = fixes.repeat_fix(english, value, row.ctx)
    # A brand swapped for the generic "the tool" noun, or a brand English never had (dnt.count alone on the row).
    elif row.kind == kinds.BRAND and row.checks <= _BRAND_CHECKS:
        fix = brand_fix.brand_fix(english, value, row.ctx)
    # A French button label with no infinitive; a length note beside it does not matter, a hard finding does.
    elif "label.infinitive" in row.checks and row.checks <= _LABEL_CHECKS:
        fix = label_verb_fix.infinitive_fix(english, value, row.ctx)
    # English words kept: a bracketed gloss after a non-Latin phrase, else a code name written with extra letters.
    elif row.kind == kinds.ENGLISH_LEFT and row.checks & RULE_SOFT_CHECKS and row.checks <= _ENGLISH_CHECKS:
        fix = _english_rule(english, value, row)
    # Fullwidth CJK punctuation in a language that does not write it: swapped for the ordinary marks, no word touched.
    elif row.kind == kinds.SCRIPT and row.checks <= _FULLWIDTH_CHECKS:
        fix = fullwidth_fix.fullwidth_fix(english, value, row.ctx)
    # Wrong-script share caused by a translated command word: the English command words go back.
    elif row.kind == kinds.SCRIPT and row.checks <= _SCRIPT_CHECKS:
        fix = code_token_fix.command_words_fix(english, value, row.ctx)
    else:
        # short_label ("suspicious short label", check label.suspicious) is deliberately left here: its three reasons
        # (translation over 3x the English length, sentence punctuation, more than 3 words) only say the text is
        # probably not a label. No mechanical edit fixes that: cutting words or a closing mark would change the
        # meaning of a text a person may have written on purpose ("Done.", "Really?"), and the rule cannot tell a
        # wrong sentence from a correct short one. So the only bulk action is "keep as is" (findings accept --kind
        # short_label, Undo-able); the same holds for english_left/garbage rows no rule above fixes.
        raise fixes.NoFix(fixes.NO_SAFE_FIX)
    if not revalidate(row, fix.after):
        raise fixes.NoFix(fixes.STILL_BROKEN)
    # A rule repair is held to a stricter test than a hard-finding-free value: it may not leave its own problem
    # behind and may not create a finding the text did not have before (a soft one included).
    if fix.kind in RULE_TARGETS and not _rule_result_clean(row, fix):
        raise fixes.NoFix(fixes.STILL_BROKEN)
    # And it may change only the span its rule states (no wider rewrite, no new stray space, punctuation, script or
    # word): the guard compares old and new value alone, so a defect inside one rule cannot slip a rewrite through.
    if fix.kind in RULE_TARGETS and span_guard.violation(
            fix.kind, english, value, fix.after, row.ctx.locale,
            brands=(*brand_list.effective(brand_list.SCOPE_PARSER, project=row.ctx.project), *row.ctx.dnt_terms)):
        raise fixes.NoFix(fixes.SPAN_EXCEEDED)
    return fix


def _placeholder_rule(english: str, value: str, ctx: ValidateContext, original: fixes.NoFix) -> fixes.Fix:
    """The rule repair of a placeholder row the general repair refused; the original refusal when no rule fits."""
    for rule in (placeholder_extra_fix.extra_fix, label_tail_fix.tail_fix):
        try:
            return rule(english, value, ctx)
        except fixes.NoFix:
            # This rule's shape does not fit; the next one may.
            continue
    # Nothing fits: the row keeps the reason the general repair gave (ambiguous position, no safe fix).
    raise original


def _english_rule(english: str, value: str, row: Row) -> fixes.Fix:
    """The repair of an English-words-kept row: the gloss rule when brackets are flagged, else the code-name rule."""
    if "english.bracketed" in row.checks:
        return gloss_fix.gloss_fix(english, value, row.ctx)
    return code_token_fix.code_name_fix(english, value, row.ctx)


def _rule_result_clean(row: Row, fix: fixes.Fix) -> bool:
    """True when a rule repair left no finding it did not start with and cleared the check it targets.

    Why: ``revalidate`` only refuses hard findings and a copy of English. A rule that writes new text (a noun for a
    brand, an infinitive, an appended token) must also not introduce a soft finding, and must remove the very
    finding it was written for, so a row never ends up changed and still listed for the same reason.
    """
    before = {f.check_id for f in validate(row.entry.english, row.entry.value or "", row.ctx)}
    after = {f.check_id for f in validate(row.entry.english, fix.after, row.ctx)}
    target = RULE_TARGETS[fix.kind]
    return after <= before and (target is None or target not in after)


def revalidate(row: Row, after: str) -> bool:
    """True when ``commit_value`` would take *after*: no hard finding and not a copy of the English.

    The same two rules as ``commit._check_value``. Findings the owner once
    accepted belong to the old value, so they do not carry over.
    """
    if any(f.severity == HARD for f in validate(row.entry.english, after, row.ctx)):
        return False
    # English is not a translation, unless the config allows this key to equal it.
    if after.strip() and after.strip() == row.entry.english.strip():
        # Fix: a text with nothing to translate ("{meaning}") is rightly the same in every language, and the write
        # path (commit._check_value) lets it through; this check refused it, so a repair the write would take was
        # never offered.
        return row.identical_ok or not has_words(row.entry.english, row.ctx.profile)
    return True


def skipped_row(problem_id: str, reason_key: str, row: Row | None = None) -> dict:
    """One ``skipped[]`` row: the problem, why it has no repair (key and sentence) and, when known, its text.

    The sentence travels with the key so a screen shows the tool's own words
    without a second copy of them. *row* is None for a selected id that
    matches nothing now: there is no text or language left to name.
    """
    out = {"problem_id": problem_id, "reason_key": reason_key, "reason": t(reason_key)}
    if row is not None:
        # The file too: two files may hold the same text ID, and a screen counting broken texts must tell them apart.
        out.update(resource=row.ref.path, key=row.entry.key, locale=row.ref.locale)
    return out


def plan(rows: Sequence[Row], select: Sequence[str] | None = None) -> Plan:
    """Repairs and skipped rows for *rows*; with *select*, only those ids (repair.v1 ``--select``)."""
    result = Plan()
    chosen = list(dict.fromkeys(select)) if select is not None else None
    matched: set[str] = set()
    for row in sorted(rows, key=lambda r: r.order):
        try:
            fix = candidate(row)
        except fixes.NoFix as why:
            # A row kept only for a rule that did not fit (soft findings, no broken text) is not "a problem without a
            # safe repair": it is left out, unless the selection names it.
            if not row.checks & _HARD_CHECKS and (chosen is None or row.problem_id not in chosen):
                continue
            # Only rows the selection names, when there is one.
            if chosen is None or row.problem_id in chosen:
                matched.add(row.problem_id)
                result.skipped.append(skipped_row(row.problem_id, why.reason_key, row))
            continue
        repair = Repair(kinds.repair_id(row.problem_id, fix.kind, fix.after), row, fix)
        if chosen is None or row.problem_id in chosen or repair.id in chosen:
            matched.update((row.problem_id, repair.id))
            result.repairs.append(repair)
    # A selected id nothing matches any more: the problem is gone or the text changed.
    for sel in chosen or ():
        if sel not in matched:
            result.skipped.append(skipped_row(sel, fixes.NOT_FOUND))
    return result


def write_refusal(target, hub_root: Path) -> str | None:
    """The repair-apply refusal for the whole project, or None when writing is allowed (D30).

    A folder given by path has no recorded approval, so it is never
    written; a protected folder (saropa_lints) is never written either.
    """
    from hub.write import approval  # noqa: PLC0415 - loaded on use, like the rest of the write layer here

    # The one write gate every command shares (hub.write.approval); repair keeps its own reason keys,
    # and a folder named by path is reported as "not approved", as it always was here.
    reason = approval.write_refusal(target, hub_root)
    if reason is None:
        return None
    return REFUSED_PROTECTED if reason == approval.PROTECTED_FOLDER else REFUSED_NOT_APPROVED


def provenance() -> Provenance:
    """Provenance of a repaired value: tier ``rule`` (fixed rules, no model), a machine value."""
    return Provenance(tier="rule", engine=ENGINE_NAME, model=None, model_digest=None, prompt_version=None,
                      validator_version=VALIDATOR_VERSION, actor="engine")


def new_run_id() -> str:
    """A run id for one apply: time plus a short random part (a safe backup folder name)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"repair-{stamp}-{uuid.uuid4().hex[:8]}"


def refusal(sel_id: str, reason_key: str) -> dict:
    """One ``refused[]`` row: the selected id, the reason key and its text."""
    return {"id": sel_id, "reason_key": reason_key, "reason": t(reason_key)}


def refuse_all(select: Sequence[str], reason_key: str) -> dict:
    """The repair-apply.v1 document when the whole project may not be written."""
    return {"schema": APPLY_SCHEMA, "written": [],
            "refused": [refusal(s, reason_key) for s in dict.fromkeys(select)], "backup": None}


def apply(project: ProjectRef, rows: Sequence[Row], select: Sequence[str], backup_root: Path) -> dict:
    """Write the selected repairs through ``commit_value``; return the repair-apply.v1 document.

    *rows* must come from a fresh ``scan``: the repairs are worked out again
    here, so an id from an older preview whose text has changed matches
    nothing and is refused as stale.
    """
    current = plan(rows)
    by_id: dict[str, Repair] = {}
    for repair in current.repairs:
        by_id[repair.id] = repair
        by_id[repair.row.problem_id] = repair
    problems = {s["problem_id"] for s in current.skipped}
    run_id = new_run_id()
    written: list[Repair] = []
    refused: list[dict] = []
    touched: set[tuple[str, str]] = set()
    for sel in dict.fromkeys(select):
        repair = by_id.get(sel)
        if repair is None:
            refused.append(refusal(sel, _unmatched_reason(sel, problems)))
            continue
        # Selected twice (by problem id and by repair id): written once.
        if repair in written:
            continue
        where = (repair.row.ref.path, repair.row.entry.key)
        # A second repair of a text already changed in this run was worked out on the old text.
        if where in touched:
            refused.append(refusal(sel, REFUSED_STALE))
            continue
        try:
            # WS27 carried stamps: a repair fixes form, not variety, so the repaired text keeps the
            # stamps of the text it repairs (none recorded: it stays unstamped, as it was).
            sid = StringId(repair.row.ref.path, repair.row.entry.key, repair.row.ref.locale)
            commit_value(project, repair.row.ref, repair.row.entry.key, repair.row.ref.locale, repair.fix.after,
                         provenance(), run_id=run_id, reason=_history_reason(repair),
                         carry=prov_latest(project.root, sid) or {})
        except RefusedWrite as exc:
            protected = any(r in _PROTECTED_REASONS for r in exc.reasons)
            refused.append(refusal(sel, REFUSED_PROTECTED if protected else REFUSED_WRITE))
            continue
        except BackupError:
            # No backup, no write (invariant 4). Before the first write the
            # whole command stops (exit 2, nothing written); after it, the
            # earlier writes stand and this one is refused.
            if not written:
                end_run(run_id)
                raise
            refused.append(refusal(sel, REFUSED_WRITE))
            continue
        touched.add(where)
        written.append(repair)
    report = end_run(run_id)
    # The run-end re-read put a value back: that repair is not on disk, so it is not written.
    if not report.ok:
        written, undone = _still_on_disk(project, written)
        refused += [refusal(r.id, REFUSED_WRITE) for r in undone]
    backup = str(RunBackup(backup_root, project.name, run_id).folder.resolve()) if written else None
    # repair-apply.v1 (additive): the kind of each written rule repair, so a screen can say which rule changed a text.
    rules = {r.id: r.fix.kind for r in written if r.fix.kind in RULE_TARGETS}
    return {"schema": APPLY_SCHEMA, "written": [r.id for r in written], "refused": refused, "backup": backup,
            **({"rules": rules} if rules else {})}


def _unmatched_reason(sel: str, skipped_problems: set[str]) -> str:
    """Why a selected id matches no repair now: no repair for that problem, stale, or not an id."""
    # Not an id at all: no repair ever had it.
    if not _ID.match(sel):
        return REFUSED_UNKNOWN
    # The problem is still there but has no safe repair.
    if sel in skipped_problems:
        return REFUSED_UNKNOWN
    # A well-formed id that matches nothing: the text changed since the preview.
    return REFUSED_STALE


def _history_reason(repair: Repair) -> str:
    """The level-history reason of a repaired value; a copied plural form says it needs review."""
    # Stored history text in English (like the other history reasons), not screen text.
    return f"repair {repair.fix.kind}{' (needs review)' if repair.fix.needs_review else ''}"


def _still_on_disk(project: ProjectRef, written: list[Repair]) -> tuple[list[Repair], list[Repair]]:
    """Split *written* into repairs whose value is on disk and repairs the run end put back."""
    kept, undone = [], []
    for repair in written:
        adapter = get_adapter(repair.row.ref.adapter)
        try:
            entries = adapter.read(project.root, repair.row.ref, _source_of(project, repair))
            now = next((e.value for e in entries if e.key == repair.row.entry.key), None)
        except adapter_base.AdapterError:
            now = None
        (kept if now == repair.fix.after else undone).append(repair)
    return kept, undone


def _source_of(project: ProjectRef, repair: Repair) -> adapter_base.ResourceRef:
    """The English file whose keys include the repaired text (as ``scan`` read it)."""
    adapter = get_adapter(repair.row.ref.adapter)
    sources = [r for r in adapter.discover(project.root, repair.row.resource.cfg) if r.is_source]
    for source in sources:
        # The first English file holding the key is the one scan paired it with.
        if any(e.key == repair.row.entry.key for e in adapter.read(project.root, source, source)):
            return source
    return sources[0]

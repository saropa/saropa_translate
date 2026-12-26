"""Resolve git merge-conflict markers in one JSON language file (``resolve_conflict`` command; owner bug report, contacts).

A language file left half-merged (``<<<<<<<``, ``=======``, ``>>>>>>>``; contacts' ``app_bn.arb`` after a
``git stash pop``) is not JSON, so no reader can read it. ``hub.audit``, the project check and the run now report
it as one broken file instead of stopping; this module is its fix. It only edits the file: staging it and
finishing or aborting the git merge stay with the person (the card says so).

For each conflict block the texts of both sides are compared by key (a text and its ``@key`` metadata move
together as one group). A group only one side has is kept. A group both sides have with the same content is kept
once. A group the two sides differ in is decided by rule:

1. the side whose value is non-empty and passes the tool's validators (placeholders match English, no loop or
   script finding, not a copy of English) wins when the other does not;
2. when both pass and only one is a copy of English, the other wins;
3. otherwise (both pass and differ, or neither passes) the first side wins, the side of the file's own branch
   ("ours"), and the key is listed in ``needs_person`` with both versions, so nothing is hidden.

Only the character range of each conflict block is rewritten; every other byte stays. The result must read as
every reader reads it (``JsonDoc.parse``); when it does not, nothing is written and the reason is said. The write
keeps a whole-file backup (``file_undo``), so Undo (``restore --run``) puts the file back while nobody changed it
since. No model runs.
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from hub import adapters
from hub.adapters import base as adapter_base
from hub.adapters._jsontext import BOM, JsonDoc, _Parser
from hub.validate import HARD, ValidateContext, cldr_plurals, validate

from . import file_undo
from .approval import is_read_only
from .atomic import atomic_write_bytes
from .backup import BackupError
from .commit import ProjectRef, RefusedWrite, one_writer
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Prefix of the backup run's id, so a person can tell this run apart in the backup folder.
RUN_PREFIX = "resolve-conflict"
# ARB metadata of a text sits under its key with this prefix ("@greeting" describes "greeting"); "@@" is file-level.
META_PREFIX = "@"
FILE_PREFIX = "@@"
# Only JSON catalogs can hold JSON conflict markers.
JSON_SUFFIXES = (".arb", ".json")
# One marker line (without its line break): seven of "<", "=", ">" or "|", then a space and a label or nothing.
_MARKER = re.compile(r"^(<{7}|={7}|>{7}|\|{7})(?: .*)?$")

# Why a key was left for a person (the ``reason`` of a needs-a-person row; the screen words each one).
REASON_TIE = "tie"                  # both versions pass and differ: the first side was kept
REASON_NEITHER = "neither"          # neither version passes the checks: the first side was kept
REASON_NOTES = "notes"              # the texts agree and only their "@" notes differ: the first side was kept


class ConflictFixError(RuntimeError):
    """The fix cannot run on this file; the message says why in plain words, and nothing was written."""


@dataclass(frozen=True)
class Choice:
    """One text group a block decided.

    *key*: the text's ID. *chosen*: "ours" or "theirs" (the side kept). *reason*: "" when a rule picked a clear winner,
    else REASON_*. *ours* and *theirs*: both versions as written (the value, or the raw note when no text exists).
    *english*: the English text, "" when unknown. *line*: the line of the block's first marker.
    """

    key: str
    chosen: str
    reason: str
    ours: str
    theirs: str
    english: str
    line: int


@dataclass(frozen=True)
class Plan:
    """What the fix does to one file's text.

    *blocks*: conflict blocks found. *choices*: every group both sides had that differed, in file order.
    *only_ours*, *only_theirs*: texts kept because only that side had them. *same*: texts both sides had alike.
    *updated*: the new bytes, or None when the file has no conflict.
    """

    blocks: int = 0
    choices: tuple[Choice, ...] = ()
    only_ours: int = 0
    only_theirs: int = 0
    same: int = 0
    updated: bytes | None = None

    @property
    def needs_person(self) -> tuple[Choice, ...]:
        """The choices a rule could not make with confidence (tie, or neither version passes), both versions kept."""
        return tuple(c for c in self.choices if c.reason)


@dataclass(frozen=True)
class Result:
    """One fix: the file, its language, the plan, and the backup run Undo restores (None: nothing written)."""

    file: str
    locale: str
    plan: Plan
    written: bool = False
    backup: str | None = None
    backup_run: str | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)


# ----- reading the markers -------------------------------------------------------------------------------------


@dataclass
class _Block:
    """One conflict block: the character range of its marker lines and the text of each side."""

    start: int
    end: int
    line: int
    ours: str
    theirs: str


def _blocks(text: str, label: str) -> list[_Block]:
    """The conflict blocks of *text*, in order; ConflictFixError when the markers are not whole blocks.

    A git conflict is ``<<<<<<<`` ours (``|||||||`` base) ``=======`` theirs ``>>>>>>>``. A marker out of that order
    means a merge somebody started editing by hand, so no rule can say what was meant.
    """
    blocks: list[_Block] = []
    state = "outside"
    offset = 0
    start = line_no = 0
    ours: list[str] = []
    theirs: list[str] = []
    for number, raw in enumerate(text.splitlines(keepends=True), start=1):
        marker = _MARKER.match(raw.rstrip("\r\n"))
        kind = marker.group(1)[0] if marker else ""
        if kind == "<":
            if state != "outside":
                raise ConflictFixError(f"{label}: a conflict starts inside another one at line {number}")
            state, start, line_no, ours, theirs = "ours", offset, number, [], []
        elif kind == "|":
            # The common-ancestor section of a diff3 conflict: not a side of the choice, dropped.
            if state != "ours":
                raise ConflictFixError(f"{label}: unexpected marker at line {number}")
            state = "base"
        elif kind == "=":
            if state not in ("ours", "base"):
                raise ConflictFixError(f"{label}: unexpected marker at line {number}")
            state = "theirs"
        elif kind == ">":
            if state != "theirs":
                raise ConflictFixError(f"{label}: unexpected marker at line {number}")
            blocks.append(_Block(start, offset + len(raw), line_no, "".join(ours), "".join(theirs)))
            state = "outside"
        elif state == "ours":
            ours.append(raw)
        elif state == "theirs":
            theirs.append(raw)
        offset += len(raw)
    if state != "outside":
        raise ConflictFixError(f"{label}: the conflict that starts at line {line_no} never ends")
    return blocks


@dataclass
class _Group:
    """A text and its "@" notes as one unit of a side: members keep their raw file text and their decoded value."""

    key: str
    # member key -> (raw text as written in the file, canonical JSON of the value).
    members: dict[str, tuple[str, str]] = field(default_factory=dict)

    def value(self) -> str | None:
        """The text's decoded string value, or None when this group has no text or it is not a string."""
        member = self.members.get(self.key)
        if member is None:
            return None
        decoded = safe_read.loads(member[1], "conflict_markers.value")
        return decoded if isinstance(decoded, str) else None

    def canonical(self) -> dict[str, str]:
        """Member key -> canonical value: two groups with the same canonical content are the same."""
        return {k: v[1] for k, v in self.members.items()}

    def raw(self) -> list[str]:
        """The members' raw file text, in the order they were written."""
        return [v[0] for v in self.members.values()]


def _group_key(member_key: str) -> str:
    """The text a member belongs to: "@greeting" belongs to "greeting"; "@@locale" and plain keys to themselves."""
    if member_key.startswith(META_PREFIX) and not member_key.startswith(FILE_PREFIX):
        return member_key[1:]
    return member_key


def _side_groups(side: str, label: str, line: int) -> tuple[list[_Group], str]:
    """The groups of one side's text in file order, and the indentation of its first member.

    The side is a run of ``"key": value,`` members without the surrounding braces; it is wrapped in braces
    (its last member loses its comma) so the position-aware parser reads each member's exact text.
    """
    body = side.rstrip()
    if body.endswith(","):
        body = body[:-1]
    if not body.strip():
        return [], ""
    first = next(ln for ln in side.splitlines() if ln.strip())
    indent = first[: len(first) - len(first.lstrip())]
    wrapped = "{" + body + "}"
    try:
        json.loads(wrapped)
        root = _Parser(wrapped).value()
    except ValueError as exc:
        raise ConflictFixError(f"{label}: the conflict at line {line} is not made of whole texts ({exc})") from exc
    groups: dict[str, _Group] = {}
    for member in root.members:
        group = groups.setdefault(_group_key(member.key), _Group(_group_key(member.key)))
        raw = wrapped[member.key_start:member.node.end]
        canonical = json.dumps(safe_read.loads(wrapped[member.node.start:member.node.end], "conflict_markers._side_groups"), sort_keys=True,
                               ensure_ascii=False)
        group.members[member.key] = (raw, canonical)
    return list(groups.values()), indent


# ----- deciding -------------------------------------------------------------------------------------------------


@dataclass
class _Judge:
    """Decides which version of a text is good, with the tool's own validators."""

    english: dict[str, str]
    # Span profile per key (the resource's own, else the entry's), as the audit judges the same text.
    profiles: dict[str, str]
    locale: str
    dnt_terms: object
    identical_ok: object
    # Registered project name: selects its stored brand layers (accepted / switched-off terms) for the parser.
    project: str | None = None

    def passes(self, key: str, value: str | None) -> bool:
        """True when *value* is a non-empty translation that the validators accept (and is not English left in place)."""
        if not value or not value.strip():
            return False
        english = self.english.get(key)
        # Without English there is nothing to compare: a non-empty value is all that can be asked of it.
        if english is None:
            return True
        # A copy of English is a fallback, not a translation, unless the project keeps this text in English.
        if value == english and not self.identical_ok(key):
            return False
        ctx = ValidateContext(locale=self.locale, profile=self.profiles.get(key, ""), dnt_terms=self.dnt_terms,
                           project=self.project)
        return not any(f.severity == HARD for f in validate(english, value, ctx))

    def same_as_english(self, key: str, value: str | None) -> bool:
        """True when *value* is exactly the English text."""
        return value is not None and key in self.english and value == self.english[key]


def _decide(key: str, ours: _Group, theirs: _Group, judge: _Judge, line: int) -> tuple[str, str]:
    """``(side, reason)`` for one group the two sides differ in; see the module doc for the rules."""
    o_val, t_val = ours.value(), theirs.value()
    # Same text, different notes: no text is at stake; the first side is kept and the difference is listed.
    if o_val == t_val and (ours.members.get(key) == theirs.members.get(key)):
        return "ours", REASON_NOTES
    # Versions that differ only in edge whitespace (bug: narrativeListJoiner ", " lost its space and "ours" was kept):
    # the side whose edge whitespace matches the English text wins, since a joiner's spacing is part of its meaning.
    english = judge.english.get(key)
    if (o_val is not None and t_val is not None and english is not None and o_val != t_val
            and o_val.strip() == t_val.strip()):
        o_fits, t_fits = _edge_ws(o_val) == _edge_ws(english), _edge_ws(t_val) == _edge_ws(english)
        if o_fits != t_fits:
            return ("ours", "") if o_fits else ("theirs", "")
    o_ok, t_ok = judge.passes(key, o_val), judge.passes(key, t_val)
    if o_ok and not t_ok:
        return "ours", ""
    if t_ok and not o_ok:
        return "theirs", ""
    if o_ok and t_ok:
        o_copy, t_copy = judge.same_as_english(key, o_val), judge.same_as_english(key, t_val)
        if o_copy != t_copy:
            return ("theirs", "") if o_copy else ("ours", "")
        return "ours", REASON_TIE
    return "ours", REASON_NEITHER


# ----- plural branches -------------------------------------------------------------------------------------------

# The opening of an ICU plural/ordinal block: "{count, plural, " (with an optional "offset:N").
_PLURAL_HEAD = re.compile(r"\{\s*(\w+)\s*,\s*(plural|selectordinal)\s*,\s*(?:offset:\s*\d+\s*)?")


def _split_plural(value: str) -> tuple[str, str, list[tuple[str, str]], str] | None:
    """``(prefix, head, branches, suffix)`` of a value holding one ICU plural block, else None.

    *branches* is ``[(selector, body)]`` in written order. Brace matching only (no apostrophe quoting): a value this
    cannot read whole returns None and is left to the whole-value rules.
    """
    match = _PLURAL_HEAD.search(value)
    if match is None:
        return None
    pos = match.end()
    branches: list[tuple[str, str]] = []
    while True:
        while pos < len(value) and value[pos].isspace():
            pos += 1
        if pos >= len(value):
            return None
        if value[pos] == "}":
            break
        sel = re.compile(r"[^\s{}]+").match(value, pos)
        if sel is None:
            return None
        pos = sel.end()
        while pos < len(value) and value[pos].isspace():
            pos += 1
        if pos >= len(value) or value[pos] != "{":
            return None
        depth, start = 0, pos
        while pos < len(value):
            if value[pos] == "{":
                depth += 1
            elif value[pos] == "}":
                depth -= 1
                if depth == 0:
                    break
            pos += 1
        if depth != 0:
            return None
        branches.append((sel.group(0), value[start + 1:pos]))
        pos += 1
    return value[:match.start()], match.group(0), branches, value[pos + 1:]


def _merge_plural(key: str, chosen: _Group, other: _Group, judge: _Judge) -> _Group:
    """*chosen* with the plural branches only *other* has added (bug: contacts' app_bn.arb lost the "=1" branch).

    Choosing one whole value dropped a branch the kept side never had, e.g. the singular "=1" of the other side. Each
    selector now comes from the side that has it (the chosen side's text wins when both have it). The merged text is
    used only when the validators accept it, or when the chosen text already failed them, so a merge never turns a
    passing value into a failing one.
    """
    c_val, o_val = chosen.value(), other.value()
    if c_val is None or o_val is None:
        return chosen
    c_split, o_split = _split_plural(c_val), _split_plural(o_val)
    # Both must be one plural block of the same argument and kind, or the branches are not comparable.
    if c_split is None or o_split is None or c_split[1].split(",")[:2] != o_split[1].split(",")[:2]:
        return chosen
    c_sel = {s for s, _ in c_split[2]}
    # Flutter gen-l10n reads "=1" and "one" (likewise "=0"/"zero", "=2"/"two") as ONE form, and the validator fails a
    # block holding both (icu.selector_overlap). Bug (contacts app_bn.arb, 13 keys): the kept side had "one" only,
    # the other side "=1" + "one"; adding "=1" beside "one" was rejected and the singular was dropped. A selector
    # whose twin the kept side already has is therefore not an extra when it is the keyword (the kept "=N" stands),
    # and an "=N" extra replaces the kept side's keyword twin (the explicit singular is the text Flutter must show).
    twin_of = {**cldr_plurals.FLUTTER_TWINS, **{v: k for k, v in cldr_plurals.FLUTTER_TWINS.items()}}
    extras = [(s, b) for s, b in o_split[2]
              if s not in c_sel and not (s in cldr_plurals.FLUTTER_TWINS.values() and twin_of[s] in c_sel)]
    if not extras:
        return chosen
    # Keyword twins the incoming "=N" branches take over.
    replaced = {twin_of[s] for s, _ in extras if s in cldr_plurals.FLUTTER_TWINS and twin_of[s] in c_sel}
    merged = [(s, b) for s, b in c_split[2] if s not in replaced]
    o_order = [s for s, _ in o_split[2]]
    for sel, body in extras:
        # Keep the other side's order: insert before the first kept branch that follows it there, else append.
        later = set(o_order[o_order.index(sel) + 1:])
        at = next((i for i, (s, _) in enumerate(merged) if s in later), len(merged))
        merged.insert(at, (sel, body))
    # Bug (contacts app_bn.arb, 13 keys): in Bengali and French the kept "one" also serves 0, so once the explicit
    # "=1" took its place Flutter showed the "=1" text (a fixed "one hour") for 0 and the validator hard-failed it
    # (icu.exact_form_shared). Rule: when an incoming "=1" replaced the kept "one" and the merged block would show
    # that "=1" text for other counts, the replaced "one" text becomes "=0" just before it. The kept text stays
    # (lossless), 0 reads as before, and "=1" is then shown for 1 alone. "=0" and "one" are not twins, so there is no
    # overlap. Only done when "=0"/"zero" is absent and the spread is real for this locale (flutter_exact_spread).
    one_text = dict(c_split[2]).get("one")
    selectors = tuple(s for s, _ in merged)
    if ("one" in replaced and one_text is not None and "=0" not in selectors and "zero" not in selectors
            and 0 in cldr_plurals.flutter_exact_spread(judge.locale, selectors).get("=1", ())):
        at = next(i for i, (s, _) in enumerate(merged) if s == "=1")
        merged.insert(at, ("=0", one_text))
    text = c_split[0] + c_split[1] + " ".join(f"{s}{{{b}}}" for s, b in merged) + "}" + c_split[3]
    if judge.passes(key, c_val) and not judge.passes(key, text):
        return chosen
    member_key = chosen.key
    raw = f"{json.dumps(member_key, ensure_ascii=False)}: {json.dumps(text, ensure_ascii=False)}"
    members = dict(chosen.members)
    members[member_key] = (raw, json.dumps(text, ensure_ascii=False))
    return _Group(chosen.key, members)


def _edge_ws(text: str) -> tuple[str, str]:
    """The leading and trailing whitespace of *text* (a joiner like ", " is only whitespace and punctuation)."""
    return text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]


def _shown(group: _Group) -> str:
    """The version of a group as a person reads it: the text, else its notes as written."""
    value = group.value()
    return value if value is not None else " ".join(group.raw())


def _merge_block(block: _Block, text: str, label: str, judge: _Judge, eol: str) -> tuple[str, list[Choice], int, int, int]:
    """``(replacement text, choices, only_ours, only_theirs, same)`` for one block."""
    o_groups, o_indent = _side_groups(block.ours, label, block.line)
    t_groups, t_indent = _side_groups(block.theirs, label, block.line)
    indent = o_indent or t_indent
    theirs_by_key = {g.key: g for g in t_groups}
    ours_keys = {g.key for g in o_groups}
    out: list[_Group] = []
    choices: list[Choice] = []
    same = only_ours = 0
    for group in o_groups:
        other = theirs_by_key.get(group.key)
        if other is None:
            only_ours += 1
            out.append(group)
        elif group.canonical() == other.canonical():
            same += 1
            out.append(group)
        else:
            side, reason = _decide(group.key, group, other, judge, block.line)
            # Keep the winner but add the plural branches only the loser has (e.g. the singular "=1").
            out.append(_merge_plural(group.key, group, other, judge) if side == "ours"
                       else _merge_plural(group.key, other, group, judge))
            choices.append(Choice(group.key, side, reason, _shown(group), _shown(other),
                                  judge.english.get(group.key, ""), block.line))
    only_theirs_groups = [g for g in t_groups if g.key not in ours_keys]
    out.extend(only_theirs_groups)
    members = [raw for g in out for raw in g.raw()]
    if not members:
        return "", choices, only_ours, len(only_theirs_groups), same
    # The member after the block decides the last comma: another member needs one, the closing brace does not.
    after = text[block.end:].lstrip()
    tail = "" if after.startswith("}") else ","
    body = ("," + eol + indent).join(members)
    return indent + body + tail + eol, choices, only_ours, len(only_theirs_groups), same


def plan_bytes(data: bytes, label: str, judge: _Judge) -> Plan:
    """The fix for one file's *data*; ConflictFixError when the file cannot be fixed this way (nothing is written)."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ConflictFixError(f"{label}: not valid UTF-8: {exc}") from exc
    bom = ""
    # A BOM is set aside and written back unchanged, as every other write does.
    if text.startswith(BOM):
        bom, text = BOM, text[1:]
    blocks = _blocks(text, label)
    # No marker: nothing to resolve, the file stays exactly as it is.
    if not blocks:
        return Plan()
    eol = "\r\n" if "\r\n" in text else "\n"
    pieces: list[str] = []
    cursor = 0
    choices: list[Choice] = []
    only_ours = only_theirs = same = 0
    for block in blocks:
        merged, picked, o, t, s = _merge_block(block, text, label, judge, eol)
        pieces.append(text[cursor:block.start])
        pieces.append(merged)
        cursor = block.end
        choices += picked
        only_ours, only_theirs, same = only_ours + o, only_theirs + t, same + s
    pieces.append(text[cursor:])
    updated = (bom + "".join(pieces)).encode("utf-8")
    # The result must read as every reader reads it. A file that does not (a comma the merge cannot repair, a text
    # that also stands outside the block) is refused whole: a half-fixed file is worse than the marked one.
    try:
        JsonDoc.parse(updated, label)
    except adapter_base.DuplicateKeysError as exc:
        raise ConflictFixError(f"{label}: after keeping one side, a text would be listed twice ({exc}); "
                               "nothing was changed. Resolve the conflict by hand") from exc
    except adapter_base.AdapterReadError as exc:
        raise ConflictFixError(f"{label}: the merged file would still not be valid JSON ({exc}); "
                               "nothing was changed. Resolve the conflict by hand") from exc
    return Plan(len(blocks), tuple(choices), only_ours, only_theirs, same, updated)


# ----- finding the file, the project and the English text --------------------------------------------------------


def _norm(path: str) -> str:
    """A project-relative path in the settings' form (forward slashes, no "./")."""
    return PurePosixPath(path.replace("\\", "/")).as_posix().lstrip("/")


def _locate(project: ProjectRef, file: str):
    """``(resource, adapter, ref, sources)`` of the language file *file*; ConflictFixError for English or an unknown file.

    Only a file the settings list is written: the fix never touches an arbitrary path, and the English file is
    refused (its conflict is a person's to settle: a wrong English text would reach every language).
    """
    wanted = _norm(file)
    for resource in project.config.resources:
        adapter = adapters.get(resource.adapter)
        try:
            refs = adapter.discover(project.root, resource.cfg)
        except adapter_base.AdapterError:
            # A resource that cannot be listed cannot hold this file; the others are still looked at.
            continue
        for ref in refs:
            if _norm(ref.path) != wanted:
                continue
            if ref.is_source:
                raise ConflictFixError(f"{file} is the English file; resolve its conflict by hand")
            return resource, adapter, ref, [r for r in refs if r.is_source]
    raise ConflictFixError(f"{file} is not a language file of {project.name}")


def _judge_for(project: ProjectRef, resource, adapter, ref, sources) -> _Judge:
    """The validators' view of one language file: English by key, the language, the profile, the project's rules."""
    english: dict[str, str] = {}
    profiles: dict[str, str] = {}
    for source in sources:
        try:
            for entry in adapter.read(project.root, source, source):
                english.setdefault(adapter_base.file_key(entry), entry.english)
                profiles.setdefault(adapter_base.file_key(entry), resource.profile or entry.profile)
        except adapter_base.AdapterError:
            # English that cannot be read leaves its texts without a comparison: the rules then fall to "ours".
            continue
    config = project.config
    return _Judge(english, profiles, ref.locale, config.dnt_terms,
                  lambda key: config.identical_ok(resource.name, key, ref.locale, english.get(key)),
                  config.name)


def _read(project: ProjectRef, ref: adapter_base.ResourceRef) -> bytes:
    """The file's bytes; ConflictFixError when it is not a JSON catalog or is missing."""
    if not ref.path.lower().endswith(JSON_SUFFIXES):
        raise ConflictFixError(f"{ref.path} is not a JSON translation file")
    try:
        return (Path(project.root) / ref.path).read_bytes()
    except OSError as exc:
        raise ConflictFixError(f"{ref.path} cannot be read: {exc}") from exc


def preview(project: ProjectRef, file: str) -> Result:
    """What ``apply`` would do to *file*; writes nothing."""
    resource, adapter, ref, sources = _locate(project, file)
    data = _read(project, ref)
    return Result(ref.path, ref.locale, plan_bytes(data, ref.path, _judge_for(project, resource, adapter, ref, sources)))


def apply(project: ProjectRef, file: str, backup_root: Path) -> Result:
    """``_apply`` under the project's write lock: the whole file is rewritten, so no other writer may be in it.

    A lock that stays busy is this fix's own refusal (ConflictFixError), which every caller already shows.
    """
    try:
        with one_writer(project.root):
            return _apply_locked(project, file, backup_root)
    except RefusedWrite as exc:
        raise ConflictFixError(str(exc)) from exc


def _apply_locked(project: ProjectRef, file: str, backup_root: Path) -> Result:
    """Resolve the conflicts of *file*: backup first, one atomic write, then the record Undo needs.

    ConflictFixError (nothing written) for a file this fix does not take or a result that would be invalid;
    BackupError when no backup can be made (invariant 4: no backup, no write).
    """
    # Never into a read-only project, whatever the caller checked.
    if is_read_only(project.root):
        raise PermissionError(f"{project.name} is read only (protected)")
    resource, adapter, ref, sources = _locate(project, file)
    original = _read(project, ref)
    plan = plan_bytes(original, ref.path, _judge_for(project, resource, adapter, ref, sources))
    # No conflict marker: nothing to write and nothing to undo.
    if plan.updated is None:
        return Result(ref.path, ref.locale, plan)
    path = Path(project.root) / ref.path
    # Someone saved the file since it was read: writing would throw their change away. Checked before the backup too,
    # so a mismatch never leaves an orphan backup run that Undo could not use.
    if safe_read.read_bytes(path, "conflict_markers.apply") != original:
        raise ConflictFixError(f"{ref.path} changed while the fix ran; nothing was changed")
    run = file_undo.start(Path(backup_root), project.name, Path(project.root), [ref.path], RUN_PREFIX)
    # Checked again after the backup (the save can land in between); the backup run is then removed, not left behind.
    if safe_read.read_bytes(path, "conflict_markers.apply") != original:
        shutil.rmtree(run.backup.folder, ignore_errors=True)
        raise ConflictFixError(f"{ref.path} changed while the fix ran; nothing was changed")
    atomic_write_bytes(path, plan.updated)
    backup_run: str | None = run.run_id
    notes: tuple[str, ...] = ()
    try:
        file_undo.finish(run)
    except BackupError as exc:
        # The file is written and backed up, but without the record Undo could overwrite a later save.
        backup_run = None
        notes = (str(exc),)
    return Result(ref.path, ref.locale, plan, True, str(run.backup.folder.resolve()), backup_run, notes)



# The texts a preview row lists at most; the count beside them stays exact (a 27,000-line file can have hundreds).
PREVIEW_ROWS = 200


def preview_row(project: ProjectRef, file: str) -> dict:
    """The preview of *file* as the project check carries it (``broken_files[].resolve``), never raising.

    ``{blocks, decided, needs_person_count, needs_person, truncated, refused}``: what Resolve Conflict would do, so
    the Problems card shows the conflicts and every text a person must choose (both versions) before the click.
    *refused* is the plain sentence when the fix cannot run (the card then says why and offers no button).
    """
    try:
        plan = preview(project, file).plan
    except ConflictFixError as exc:
        return {"blocks": 0, "decided": 0, "needs_person_count": 0, "needs_person": [], "truncated": False,
                "refused": str(exc)}
    except OSError as exc:
        return {"blocks": 0, "decided": 0, "needs_person_count": 0, "needs_person": [], "truncated": False,
                "refused": f"{file} cannot be read: {exc}"}
    person = plan.needs_person
    rows = [{"key": c.key, "reason": c.reason, "chosen": c.chosen, "ours": c.ours, "theirs": c.theirs,
             "english": c.english, "line": c.line} for c in person[:PREVIEW_ROWS]]
    return {"blocks": plan.blocks, "decided": len(plan.choices), "needs_person_count": len(person),
            "needs_person": rows, "truncated": len(person) > PREVIEW_ROWS, "refused": None}

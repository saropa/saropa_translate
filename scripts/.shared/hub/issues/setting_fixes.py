"""The fixes the tool can make itself for settings issues (``issues fix``).

Only a change that is mechanical and cannot alter what a program does is listed here:

* ``packaging.l10n_tmp_not_ignored``: add the temp-file line to the ignore files that lack it.
* ``requirements.translation_package_undeclared``: list the imported packages in ``requirements.txt``.
* ``locales.pt_without_variant``: reword the label "Portuguese" to the variant the person picks.
* ``arb.crlf_line_endings``: rewrite the CRLF ARB files the finding names with LF line endings (nothing else).

Every other settings rule needs a decision inside someone's code, so its card explains the edit instead
of offering a button that would guess.

:func:`plan` only reads. It asks the rule again and works from the files as they are now (never from
the places stored with the issue), so it touches only what the rule reports today. :func:`apply`
writes the planned files with a backup. Whether the project may be written at all is the caller's
question (``hub.write.approval``), asked before :func:`apply`.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from hub.adapters.arb import to_lf
from hub.configcheck import files, rules_catalogs, rules_code, rules_locales, rules_qa_code
from hub.l10n import t
from hub.write import file_undo
from hub.write.atomic import atomic_write_bytes
from hub.write.backup import BackupError, RunBackup, default_root

TMP_IGNORED = "packaging.l10n_tmp_not_ignored"
UNDECLARED = "requirements.translation_package_undeclared"
PT_VARIANT = "locales.pt_without_variant"
ARB_CRLF = "arb.crlf_line_endings"

# The fixes that rewrite translation (ARB) files: the single source of truth. The extension declares every
# language written for a run of one of these; its list (translationFileFixes.generated.ts) is generated from
# this set by hub.issues.ts_fix_list, and the generated_ts_fixes guard of build.py check fails when stale.
TRANSLATION_FILE_FIXES: frozenset[str] = frozenset({ARB_CRLF})

# The choices of each rule that needs one; a rule with a single fix has the one id "apply".
CHOICES: dict[str, tuple[str, ...]] = {TMP_IGNORED: ("apply",), UNDECLARED: ("apply",), PT_VARIANT: ("br", "pt"),
                                       ARB_CRLF: ("apply",)}
# What each Portuguese choice writes in place of the bare name.
_PT_NAMES = {"br": "Brazilian Portuguese", "pt": "European Portuguese"}
# The requirements file written when the project needs a package listed.
_REQUIREMENTS = "requirements.txt"
# A sample file name that stands for "any leftover temp file" when asking the ignore files.
_TMP_PROBE = "bundle.l10n.de.tmp"


class FixError(ValueError):
    """The fix cannot be made; ``key`` is the catalog line that says why (``issues.fix_error.*``).

    ``files`` names the project files a person has to edit instead, when the refusal is about them.
    """

    def __init__(self, key: str, detail: str = "", files: tuple[str, ...] = ()):
        super().__init__(detail or key)
        self.key = key
        self.files = files


class WriteFailed(OSError):
    """A planned file could not be written; ``folder`` holds the earlier copies."""

    def __init__(self, folder: Path, detail: str):
        super().__init__(detail)
        self.folder = folder


@dataclass
class Plan:
    """What a fix would write: whole new file contents, and the changed lines for the preview."""

    writes: dict[str, bytes] = field(default_factory=dict)
    changes: list[dict] = field(default_factory=list)
    # A catalog key naming a step the write leaves to a person (in ``left_files``), or None.
    left: str | None = None
    left_files: tuple[str, ...] = ()
    # Contents planned by earlier fixes of the same batch: read instead of the disk, so two fixes
    # of one file add up instead of the second one undoing the first.
    over: dict[str, bytes] = field(default_factory=dict)
    # What the card says once the write is done (count and next step), and the files it changed so the
    # card can link each one; None / empty for the fixes whose generic "change made" line is enough.
    done: str | None = None
    done_files: tuple[str, ...] = ()

    def text(self, root: Path, rel: str) -> str:
        """The content *rel* has before this plan's next edit: planned here, planned earlier or on disk."""
        held = self.writes.get(rel, self.over.get(rel))
        return held.decode("utf-8") if held is not None else _read(root, rel)

    def digest(self) -> str:
        """A fingerprint of every file name and new content, so an apply can insist on the previewed plan."""
        total = hashlib.sha256()
        for rel in sorted(self.writes):
            # The length keeps one file's name and content from running into the next.
            total.update(f"{rel}\0{len(self.writes[rel])}\0".encode("utf-8"))
            total.update(self.writes[rel])
        return total.hexdigest()


def choices(rule: str) -> list[str]:
    """The fix buttons of *rule*, in screen order; empty when the tool cannot make the change."""
    return list(CHOICES.get(rule, ()))


def _read(root: Path, rel: str) -> str:
    """The file's text with its line endings and byte order mark kept; "" when it does not exist."""
    path = root / rel
    if not path.exists():
        return ""
    try:
        # Bytes then decode: text mode would silently turn CRLF into LF and rewrite every line.
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        # A file that cannot be read exactly cannot be rewritten safely.
        raise FixError("issues.fix_error.unreadable", f"{rel}: {exc}") from exc


def _append(plan: Plan, root: Path, rel: str, lines: list[str]) -> None:
    """Add *lines* at the end of the file *rel* (created when missing), keeping its newline style."""
    text = plan.text(root, rel)
    newline = "\r\n" if "\r\n" in text else "\n"
    # A file without a final newline would otherwise glue the first new line onto its last one.
    if text and not text.endswith("\n"):
        text += newline
    first = len(text.splitlines()) + 1
    text += "".join(line + newline for line in lines)
    plan.writes[rel] = text.encode("utf-8")
    plan.changes += [{"file": rel, "line": first + i, "before": None, "after": line} for i, line in enumerate(lines)]


def _found(root: Path, rule) -> list[str]:
    """Where *rule* reports a finding right now (its evidence lines)."""
    with files.session():
        # A rule that no longer applies has nothing to report, and so nothing to change.
        return [f.evidence for f in rule.check(root)] if rule.applies(root) else []


def _plan_tmp(root: Path, evidence: list[str], plan: Plan) -> Plan:
    """The ignore lines each named bundle folder still lacks, in .gitignore and the package's .vscodeignore."""
    # The package.json files whose "files" list a person has to edit.
    by_hand: list[str] = []
    for place in evidence:
        bundles = root / place
        # The folder named by an old check may be gone by now: nothing to protect there.
        if not bundles.is_dir():
            continue
        extension = bundles.parent
        probe = files.rel(root, bundles / _TMP_PROBE)
        if not files.git_ignored(root, probe):
            _append(plan, root, ".gitignore", [f"{files.rel(root, bundles)}/*.tmp"])
        ignore = extension / ".vscodeignore"
        local = files.rel(extension, bundles / _TMP_PROBE)
        # vsce refuses to package an extension that has both a .vscodeignore and a "files" list,
        # so the file is never created beside such a list.
        manifest = None if ignore.is_file() else _manifest(root, extension)
        if manifest is not None and "files" in manifest:
            # A list that already leaves temp files out needs no edit.
            if rules_code.files_list_packs(manifest, local):
                by_hand.append(files.rel(root, extension / "package.json"))
        elif not ignore.is_file() or not files.is_ignored(files.ignore_patterns(ignore), local):
            _append(plan, root, files.rel(root, ignore), [f"{files.rel(extension, bundles)}/*.tmp"])
    # Nothing left that may be written: say why, never "the files need no change".
    if by_hand and not plan.writes:
        raise FixError("issues.fix_error.files_list", files=tuple(dict.fromkeys(by_hand)))
    # Something is written and something is not: the caller must not call the issue fixed.
    if by_hand:
        plan.left, plan.left_files = "issues.fix_error.files_left", tuple(dict.fromkeys(by_hand))
    return plan


def _manifest(root: Path, extension: Path) -> dict:
    """The extension's package.json as read now."""
    rel = files.rel(root, extension / "package.json")
    text = _read(root, rel)
    try:
        data = json.loads(text.lstrip("\ufeff"))
    except ValueError as exc:
        # An unreadable manifest cannot say which packing method it uses: nothing is guessed.
        raise FixError("issues.fix_error.unreadable", f"{rel}: {exc}") from exc
    return data if isinstance(data, dict) else {}


def _plan_requirements(root: Path, evidence: list[str], plan: Plan) -> Plan:
    """The packages the rule finds imported and undeclared now, added to requirements.txt."""
    # The rule's own import pattern and package table name the package of each reported line.
    wanted: list[str] = []
    for place in evidence:
        rel, _sep, number = place.rpartition(":")
        lines = plan.text(root, rel).splitlines()
        index = int(number) - 1
        match = rules_qa_code._IMPORT.search(lines[index]) if 0 <= index < len(lines) else None
        if match:
            wanted.append(rules_qa_code._PACKAGES[match.group(1)])
    if wanted:
        _append(plan, root, _REQUIREMENTS, sorted(set(wanted)))
    return plan


def _plan_pt(root: Path, evidence: list[str], choice: str, plan: Plan) -> Plan:
    """The bare "Portuguese" label of ``pt`` on each reported line, reworded to the chosen variant."""
    name = _PT_NAMES[choice]
    # Only reported lines change: the rule skips comment lines, so a matching pair quoted there stays.
    reported: dict[str, set[int]] = {}
    for place in evidence:
        rel, _sep, number = place.rpartition(":")
        reported.setdefault(rel, set()).add(int(number))
    for rel in sorted(reported):
        text = plan.text(root, rel)
        changed: list[dict] = []
        out: list[str] = []
        for number, line in enumerate(text.splitlines(keepends=True), start=1):
            # Only the name inside the matched "pt -> Portuguese" pair changes, never other uses of the word.
            new = rules_locales._PT_PLAIN.sub(lambda m: m.group(0).replace("Portuguese", name).replace(
                "PORTUGUESE", name.upper()).replace("portuguese", name.lower()), line) \
                if number in reported[rel] else line
            if new != line:
                changed.append({"file": rel, "line": number, "before": line.strip(), "after": new.strip()})
            out.append(new)
        if changed:
            plan.writes[rel] = "".join(out).encode("utf-8")
            plan.changes += changed
    return plan


def _plan_arb_crlf(root: Path, evidence: list[str], plan: Plan) -> Plan:
    """Every CRLF ARB file the rule reports now, rewritten with LF line endings and nothing else changed."""
    # *evidence* only tells that the rule still reports something; the files come from the rule's own scan
    # (the finding names one file per folder, the fix must cover every file the finding counts).
    if not evidence:
        return plan
    with files.session():
        bad = [p for paths in rules_catalogs.crlf_arb_by_folder(root).values() for p in paths]
    for path in sorted(bad):
        rel = files.rel(root, path)
        try:
            raw = path.read_bytes()
        except OSError as exc:
            # A file that cannot be read exactly cannot be rewritten safely.
            raise FixError("issues.fix_error.unreadable", f"{rel}: {exc}") from exc
        # to_lf is the ARB renderer's own normalization: only CR LF pairs change, the BOM and every other
        # byte stay, so the diff of each file is its line endings alone.
        fixed = to_lf(raw)
        if fixed == raw:
            continue
        plan.writes[rel] = fixed
        # A line-ending change touches every line, so it has no single line to name: line None makes the preview
        # show the file alone instead of a misleading "file:1" (the screens and the CLI omit the number).
        plan.changes.append({"file": rel, "line": None, "before": None, "after": t("issues.fix.arb_crlf_after")})
    if plan.writes:
        plan.done = t("issues.done.arb_crlf", count=len(plan.writes))
        plan.done_files = tuple(plan.writes)
    return plan


def blocked(root: Path, rule: str) -> FixError | None:
    """The refusal a fix button of *rule* could only answer with, or None while the button can work.

    Asked when the list is read, so such a card shows what to edit instead of a button that only
    refuses. Only the temp-file rule has a standing refusal (a package.json ``files`` list); the
    other rules are not planned here, which would scan the whole project on every list read.
    """
    if rule != TMP_IGNORED:
        return None
    try:
        plan(root, rule, CHOICES[rule][0])
    except FixError as exc:
        # "Nothing to change" passes with the next check; only the files list stays refused.
        return exc if exc.key == "issues.fix_error.files_list" else None
    except OSError:
        # A folder that cannot be read now: the click says why.
        return None
    return None


def plan(root: Path, rule: str, choice: str, over: dict[str, bytes] | None = None) -> Plan:
    """What fixing the settings issue of *rule* would write; FixError when it cannot or need not be fixed.

    *over* holds the contents earlier fixes of the same batch planned (``Plan.over``).
    """
    # An unknown choice must never fall through to a default edit.
    if choice not in CHOICES.get(rule, ()):
        raise FixError("issues.fix_error.no_fix")
    start = Plan(over=dict(over or {}))
    if rule == TMP_IGNORED:
        made = _plan_tmp(root, _found(root, rules_code.TMP_IGNORED), start)
    elif rule == UNDECLARED:
        made = _plan_requirements(root, _found(root, rules_qa_code.UNDECLARED), start)
    elif rule == ARB_CRLF:
        made = _plan_arb_crlf(root, _found(root, rules_catalogs.ARB_CRLF), start)
    else:
        made = _plan_pt(root, _found(root, rules_locales.PT_NO_VARIANT), choice, start)
    # Already fixed by hand since the check: said plainly instead of an empty write.
    if not made.writes:
        raise FixError("issues.fix_error.nothing")
    return made


def apply(root: Path, made: Plan, project: str, run_id: str, backup_root: Path | None = None) -> Path:
    """Write the planned files, each backed up first; returns the backup folder.

    Raises BackupError (nothing written) or WriteFailed (earlier files may be written; their copies are kept).
    """
    backup = _backed_up(root, made.writes, project, run_id, backup_root)
    for rel, data in made.writes.items():
        try:
            atomic_write_bytes(root / rel, data)
        except OSError as exc:
            # The caller names the backup folder, so the earlier copies can be found.
            raise WriteFailed(backup.folder, f"{rel}: {exc}") from exc
    _record_undo(root, backup, made.writes)
    return backup.folder


def undo_recorded(folder: Path) -> bool:
    """True when the backup *folder* of :func:`apply` holds the record Undo needs (``restore --run``)."""
    return (Path(folder) / file_undo.WRITTEN).is_file()


def _record_undo(root: Path, backup: RunBackup, writes: dict[str, bytes]) -> None:
    """Record what the fix left, so ``restore --run`` can undo it as a whole-file run (plan 6b and 9.8).

    Fix: a fix kept a backup, but restore treated its run as catalog values and found nothing to put back, so
    a screen could not offer Undo. With ``written.json`` beside the copies, restore undoes the run file by file
    and refuses when a file changed since. A record that cannot be written leaves the fix done without an Undo
    (undo_recorded is false then, and the caller names no backup run), never a failed fix.
    """
    try:
        file_undo.finish(file_undo.FileRun(backup, Path(root), tuple(writes)))
    except (BackupError, OSError):
        # OSError too: a written file that cannot be read back for its hash must not fail a fix already done.
        return


def apply_each(root: Path, writes: dict[str, bytes], project: str, run_id: str,
               backup_root: Path | None = None) -> tuple[Path, set[str]]:
    """Write a batch's files, each atomically; ``(backup folder, files that could not be written)``.

    Unlike :func:`apply` a failed file does not stop the others, so each issue of the batch gets
    its own result. Raises BackupError (nothing written).
    """
    backup = _backed_up(root, writes, project, run_id, backup_root)
    return backup.folder, write_each(root, writes)


def write_each(root: Path, writes: dict[str, bytes]) -> set[str]:
    """Write each planned file atomically, after its backup was made; returns the files that could not be written.

    A failed file does not stop the others. Shared by :func:`apply_each` and Fix All's whole-file run, so both
    write the same way.
    """
    failed: set[str] = set()
    for rel, data in writes.items():
        try:
            atomic_write_bytes(root / rel, data)
        except OSError:
            # The atomic write left the old file in place; the issues using it are reported as failed.
            failed.add(rel)
    return failed


def _backed_up(root: Path, writes: dict[str, bytes], project: str, run_id: str,
               backup_root: Path | None) -> RunBackup:
    """A backup run already holding every file about to be written."""
    backup = RunBackup(backup_root or default_root(), project, run_id)
    # Every backup is made before the first write, so a failing backup leaves the project untouched.
    for rel in writes:
        backup.ensure(root, rel)
    return backup


# The tmp rule is named here so a renamed rule id fails at import instead of silently losing its button.
assert rules_code.TMP_IGNORED.rule_id == TMP_IGNORED
assert rules_qa_code.UNDECLARED.rule_id == UNDECLARED
assert rules_locales.PT_NO_VARIANT.rule_id == PT_VARIANT
assert rules_catalogs.ARB_CRLF.rule_id == ARB_CRLF

"""The fixes the tool can make itself for settings issues (``issues fix``).

Only a change that is mechanical and cannot alter what a program does is listed here:

* ``packaging.l10n_tmp_not_ignored``: add the temp-file line to the ignore files that lack it.
* ``requirements.translation_package_undeclared``: list the imported packages in ``requirements.txt``.
* ``locales.pt_without_variant``: reword the label "Portuguese" to the variant the person picks.

Every other settings rule needs a decision inside someone's code, so its card explains the edit instead
of offering a button that would guess.

:func:`plan` only reads. It asks the rule again and works from the files as they are now (never from
the places stored with the issue), so it touches only what the rule reports today. :func:`apply`
writes the planned files with a backup. Whether the project may be written at all is the caller's
question (``hub.write.approval``), asked before :func:`apply`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from hub.configcheck import files, rules_code, rules_locales, rules_qa_code
from hub.write.atomic import atomic_write_bytes
from hub.write.backup import RunBackup, default_root

TMP_IGNORED = "packaging.l10n_tmp_not_ignored"
UNDECLARED = "requirements.translation_package_undeclared"
PT_VARIANT = "locales.pt_without_variant"

# The choices of each rule that needs one; a rule with a single fix has the one id "apply".
CHOICES: dict[str, tuple[str, ...]] = {TMP_IGNORED: ("apply",), UNDECLARED: ("apply",), PT_VARIANT: ("br", "pt")}
# What each Portuguese choice writes in place of the bare name.
_PT_NAMES = {"br": "Brazilian Portuguese", "pt": "European Portuguese"}
# The requirements file written when the project needs a package listed.
_REQUIREMENTS = "requirements.txt"
# A sample file name that stands for "any leftover temp file" when asking the ignore files.
_TMP_PROBE = "bundle.l10n.de.tmp"


class FixError(ValueError):
    """The fix cannot be made; ``key`` is the catalog line that says why (``issues.fix_error.*``)."""

    def __init__(self, key: str, detail: str = ""):
        super().__init__(detail or key)
        self.key = key


@dataclass
class Plan:
    """What a fix would write: whole new file contents, and the changed lines for the preview."""

    writes: dict[str, bytes] = field(default_factory=dict)
    changes: list[dict] = field(default_factory=list)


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
    text = plan.writes[rel].decode("utf-8") if rel in plan.writes else _read(root, rel)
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


def _plan_tmp(root: Path, evidence: list[str]) -> Plan:
    """The ignore lines each named bundle folder still lacks, in .gitignore and the package's .vscodeignore."""
    plan = Plan()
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
        if not ignore.is_file() or not files.is_ignored(files.ignore_patterns(ignore), local):
            _append(plan, root, files.rel(root, ignore), [f"{files.rel(extension, bundles)}/*.tmp"])
    return plan


def _plan_requirements(root: Path, evidence: list[str]) -> Plan:
    """The packages the rule finds imported and undeclared now, added to requirements.txt."""
    plan = Plan()
    # The rule's own import pattern and package table name the package of each reported line.
    wanted: list[str] = []
    for place in evidence:
        rel, _sep, number = place.rpartition(":")
        lines = _read(root, rel).splitlines()
        index = int(number) - 1
        match = rules_qa_code._IMPORT.search(lines[index]) if 0 <= index < len(lines) else None
        if match:
            wanted.append(rules_qa_code._PACKAGES[match.group(1)])
    if wanted:
        _append(plan, root, _REQUIREMENTS, sorted(set(wanted)))
    return plan


def _plan_pt(root: Path, evidence: list[str], choice: str) -> Plan:
    """Every bare "Portuguese" label of ``pt`` in the named files, reworded to the chosen variant."""
    plan = Plan()
    name = _PT_NAMES[choice]
    for rel in sorted({place.rpartition(":")[0] or place for place in evidence}):
        text = _read(root, rel)
        changed: list[dict] = []
        out: list[str] = []
        for number, line in enumerate(text.splitlines(keepends=True), start=1):
            # Only the name inside the matched "pt -> Portuguese" pair changes, never other uses of the word.
            new = rules_locales._PT_PLAIN.sub(lambda m: m.group(0).replace("Portuguese", name).replace(
                "PORTUGUESE", name.upper()).replace("portuguese", name.lower()), line)
            if new != line:
                changed.append({"file": rel, "line": number, "before": line.strip(), "after": new.strip()})
            out.append(new)
        if changed:
            plan.writes[rel] = "".join(out).encode("utf-8")
            plan.changes += changed
    return plan


def plan(root: Path, rule: str, choice: str) -> Plan:
    """What fixing the settings issue of *rule* would write; FixError when it cannot or need not be fixed."""
    # An unknown choice must never fall through to a default edit.
    if choice not in CHOICES.get(rule, ()):
        raise FixError("issues.fix_error.no_fix")
    if rule == TMP_IGNORED:
        made = _plan_tmp(root, _found(root, rules_code.TMP_IGNORED))
    elif rule == UNDECLARED:
        made = _plan_requirements(root, _found(root, rules_qa_code.UNDECLARED))
    else:
        made = _plan_pt(root, _found(root, rules_locales.PT_NO_VARIANT), choice)
    # Already fixed by hand since the check: said plainly instead of an empty write.
    if not made.writes:
        raise FixError("issues.fix_error.nothing")
    return made


def apply(root: Path, made: Plan, project: str, run_id: str, backup_root: Path | None = None) -> Path:
    """Write the planned files, each backed up first; returns the backup folder. Raises OSError."""
    backup = RunBackup(backup_root or default_root(), project, run_id)
    # Every backup is made before the first write, so a failing backup leaves the project untouched.
    for rel in made.writes:
        backup.ensure(root, rel)
    for rel, data in made.writes.items():
        atomic_write_bytes(root / rel, data)
    return backup.folder


# The tmp rule is named here so a renamed rule id fails at import instead of silently losing its button.
assert rules_code.TMP_IGNORED.rule_id == TMP_IGNORED
assert rules_qa_code.UNDECLARED.rule_id == UNDECLARED
assert rules_locales.PT_NO_VARIANT.rule_id == PT_VARIANT

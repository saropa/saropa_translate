"""QA queue intake: the reports in ``bugs/qa_queue/`` as tracked QA items (WS07, R16).

Owner ruling (OWNER_REQUIREMENTS R16, WS07 "Requirement: QA queue intake"):
the reports in ``bugs/qa_queue/`` are input to the tool's QA engine and are
resolved by the tool, not by hand. This module is the intake half of that:

* :func:`load` reads every ``*.md`` report and parses it into a
  :class:`QaItem` (project, category, report status, severity and the
  2026-11-29 config-audit identifiers the report covers).
* :func:`link_checks` ties an item to the WS06 configuration rules
  (``hub.configcheck``) whose ``audit_refs`` name the same project and audit
  identifier, so a hub check that already detects the reported problem is
  known for that item. An item with no such rule is "no check yet".
* :func:`assess` reads the newest audit block of each project (``audit
  --doctor`` joins the WS06 findings under ``config_findings`` and lists
  the rules that ran under ``config_checks``) and gives each item a tool
  status from that evidence: detected, resolved, checks clear (some
  covered findings still have no check), unverified (a linked rule did not
  run), not audited, or no check yet.

Read only, by construction: reports are opened with ``read_text`` and never
written, moved or closed here; no file outside the queue folder and the
given audit files is opened, and no other project is touched. Closing a
report is :mod:`hub.audit.qa_ledger`, which keeps the QA status in its own
file and never edits a report.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import data_paths
from hub.configcheck import runner as _rules
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Schema id of the JSON form (``findings qa --format json``), so a UI can
# check what it reads, like ``audit.v1`` for C5.
SCHEMA = "qa-queue.v1"

# The folder report paths are shown relative to, and the queue under it. data_paths gives the
# checkout, or the data folder for a bundled copy (an update would delete reports kept inside it).
REPO_ROOT = data_paths.writable_root()
DEFAULT_QUEUE = data_paths.qa_queue_dir()

# Kind tokens used in report file names (``<project>_<kind>_<slug>.md``).
# They mark where the project part of the name ends; a few early reports
# omit the kind, and those are matched against known project names instead.
KIND_TOKENS = ("infra", "engine", "mt", "validator")

# Tool statuses, in the order reports and counts list them. Ids are stable
# (JSON, CSV and the UI key on them); the printed labels are catalog texts.
NO_CHECK = "no_check"
NOT_AUDITED = "not_audited"
# The project was audited but a linked rule did not run there (an audit
# without --doctor, or the rule does not apply to the project): silence of
# a rule that never ran is no evidence, so the item cannot be resolved.
UNVERIFIED = "unverified"
DETECTED = "detected"
CHECKS_CLEAR = "checks_clear"
RESOLVED = "resolved"
TOOL_STATUSES = (DETECTED, NOT_AUDITED, UNVERIFIED, CHECKS_CLEAR, RESOLVED, NO_CHECK)

# Lifecycle statuses of a report (hub.audit.qa_ledger keeps them): "open"
# until the tool closes it, "closed" once its linked checks passed, and
# "reopened" when a closed report's check fires again or its links change.
QA_OPEN = "open"
QA_CLOSED = "closed"
QA_REOPENED = "reopened"
QA_STATUSES = (QA_OPEN, QA_REOPENED, QA_CLOSED)

# Placeholder project when a file name cannot be split; listed, never guessed.
UNKNOWN_PROJECT = "unknown"

# Header fields of the bug template (bugs/ISSUE_REPORT_GUIDE.md).
_TITLE = re.compile(r"^#\s+(?:BUG:\s*)?(?P<v>.+?)\s*$", re.M)
_STATUS = re.compile(r"^\*\*Status:\s*(?P<v>[^*]+?)\s*\*\*", re.M)
_AREA = re.compile(r"^Area:\s*(?P<v>.+?)\s*$", re.M)
_SEVERITY = re.compile(r"^Severity:\s*(?P<v>.+?)\s*$", re.M)
_LOCALES = re.compile(r"^Locales:\s*(?P<v>.+?)\s*$", re.M)
# Everything after this heading is evidence quoted from the project, where
# numbers and "#N" are file content, not audit identifiers.
_EVIDENCE_HEADING = re.compile(r"^##\s+Attribution Evidence", re.M)
# "Audit findings covered: contacts #2, #3" and
# "Audit identifiers covered (`reports/...`): J17, J18" lines.
_COVERED = re.compile(r"^\s*Audit (?:findings|identifiers) covered[^:]*:(?P<v>.*)$", re.M | re.I)
# "Source: `reports/...` section 4 (project), finding #4, #19, #20."
_SOURCE_FINDING = re.compile(r"^\s*Source:.*?\bfindings?\b(?P<v>[^.]*)", re.M | re.I)
# "- Audit #5 (medium): ..." bullets in multi-finding reports.
_AUDIT_BULLET = re.compile(r"^\s*-\s*Audit\s+#(?P<v>\d+)\b", re.M)
# "- J17: ..." or "- E1 (Medium): ..." bullets naming a lettered identifier.
_LETTER_BULLET = re.compile(r"^\s*-\s*(?P<v>[A-Z]\d+)\s*[(:]", re.M)
# One identifier inside a covered list ("#12", "12", "J17", "K3", "S0-L1"),
# with the word in front of it when there is one ("lints 9", "contacts #2"),
# which may name the project the identifier belongs to.
_QUALIFIED_TOKEN = re.compile(r"(?:(?P<p>[A-Za-z][\w.-]*)\s+)?(?<![\w.-])#?(?P<v>[A-Z]?\d+(?:-[A-Z]\d+)*)\b")
# A rule's audit_refs value: "<project> #14", "<project> J17" or "<project>
# S0-L1" (the section 0 identifiers); values such as "saropa.com (cache and
# model)" carry no identifier and do not match.
_RULE_REF = re.compile(r"^.+?\s+#?(?P<v>[A-Z]?\d+(?:-[A-Z]\d+)*)$")


def norm_project(name: str) -> str:
    """One spelling for a project name: ``saropa-log-capture``, ``saropa.com`` -> ``saropa_log_capture``, ``saropa_com``.

    Report file names, rule ``audit_refs`` keys and registry names spell the
    same project with ``-``, ``.`` or ``_``; comparing normalized names lets
    all three meet.
    """
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


@dataclass(frozen=True)
class QaItem:
    """One report of the QA queue, parsed (read only; the file is never changed)."""

    id: str  # file stem, stable while the file keeps its name
    file: str  # repo-relative path with forward slashes (no drive letters, as in C5)
    project: str  # normalized project name, or UNKNOWN_PROJECT
    category: str  # first word of the report's Area field, lower case ("gate", "engine")
    kind: str  # kind token from the file name ("infra", "mt"), "" when the name has none
    report_status: str  # the report's own Status field, lower case ("open")
    severity: str  # the report's Severity field, lower case
    title: str
    locales: str
    refs: tuple[str, ...]  # config-audit identifiers the report covers ("4", "J17")
    problems: tuple[str, ...] = ()  # header fields that could not be read
    checks: tuple[str, ...] = ()  # linked WS06 rule ids (filled by link_checks)
    unchecked_refs: tuple[str, ...] = ()  # refs no rule covers (filled by link_checks)

    @property
    def parsed(self) -> bool:
        """True when every header field the intake needs was read."""
        return not self.problems


@dataclass(frozen=True)
class ProjectEvidence:
    """The newest audit block of one project and the audit file it came from."""

    block: dict  # the C5 projects[] block
    audit: str  # audit file name (never a path), or "" for an in-memory document
    generated_at: str  # the audit's generated_at stamp; orders evidence in time


@dataclass
class Assessed:
    """A QA item with its tool status from audit evidence (one row of ``findings qa``)."""

    item: QaItem
    tool_status: str
    evidence: list[str] = field(default_factory=list)  # "rule_id: path:line" of each firing finding
    audit: str = ""  # audit file the status was read from ("" when none)
    generated_at: str = ""  # that audit's generated_at
    unrun: list[str] = field(default_factory=list)  # linked rules the audit did not run (UNVERIFIED)
    qa_status: str = QA_OPEN  # lifecycle status from the ledger (hub.audit.qa_ledger)

    def as_row(self) -> dict:
        """Flat dict for JSON and CSV (lists stay lists in JSON; CSV joins them)."""
        row = asdict(self.item)
        row.update(parsed=self.item.parsed, tool_status=self.tool_status, evidence=list(self.evidence),
                   audit=self.audit, unrun=list(self.unrun), qa_status=self.qa_status)
        # Tuples become lists so json.dumps output is plain arrays.
        for key in ("refs", "problems", "checks", "unchecked_refs"):
            row[key] = list(row[key])
        return row


def _field(pattern: re.Pattern, text: str) -> str | None:
    """The first match of a header *pattern*, or None when the report lacks it."""
    match = pattern.search(text)
    return match.group("v").strip() if match else None


def _alias(word: str, known: Iterable[str]) -> str | None:
    """The project a word in a covered list names ("lints" -> saropa_lints), or None.

    The audit abbreviates its own section names ("lints 9", "workspace 2"),
    so a word is tried as a name and as ``saropa_<word>``.
    """
    name = norm_project(word)
    known = set(known)
    for candidate in (name, f"saropa_{name}"):
        if candidate in known:
            return candidate
    return None


def ref_key(ref: str, project: str) -> tuple[str, str]:
    """``(project, identifier)`` of a stored ref: "9" is the report's own, "saropa_lints 9" another section's."""
    owner, _, token = ref.rpartition(" ")
    return (owner or project, token)


def _refs(head: str, project: str = "", known: Iterable[str] = ()) -> tuple[str, ...]:
    """Config-audit identifiers named in the report's header and summary, in first-seen order.

    An identifier of the report's own project is stored bare ("9"); one the
    report quotes from another project's section ("lints 9 (applies to
    workspace)") is stored as "saropa_lints 9", so it links to the rule
    written for that section and is not mistaken for this project's #9.
    """
    found: list[str] = []
    for match in _COVERED.finditer(head):
        # Cut at "Source:" (paths with digits follow) and at ";" (the
        # cross-project notes after it, such as "top finding 10", are not
        # identifiers of this project's section).
        text = re.split(r"\bSource:", match.group("v"), maxsplit=1)[0]
        # Parenthetical notes ("(plan section 0, standing rule 3)") explain an
        # identifier; their numbers are not identifiers. Removed before the
        # ";" cut so a note holding ";" cannot leave half of itself behind.
        text = re.sub(r"\([^)]*\)", " ", text).split(";", 1)[0]
        # "contacts #2, #3": a named project carries on to the following
        # identifiers until another project word appears.
        current = project
        for m in _QUALIFIED_TOKEN.finditer(text):
            owner = _alias(m.group("p"), known) if m.group("p") else None
            if owner:
                current = owner
            found.append(m.group("v") if current == project else f"{current} {m.group('v')}")
    for match in _SOURCE_FINDING.finditer(head):
        # Only "#N" after the word "finding" counts here: the section number
        # and the dated file name earlier on the line are not identifiers.
        found += re.findall(r"#(\d+)", match.group("v"))
    found += [m.group("v") for m in _AUDIT_BULLET.finditer(head)]
    found += [m.group("v") for m in _LETTER_BULLET.finditer(head)]
    # Keep the first occurrence of each, so the order follows the report.
    return tuple(dict.fromkeys(found))


def _split_name(stem: str, known: Iterable[str], title: str = "") -> tuple[str, str]:
    """``(project, kind)`` from a report file stem.

    ``contacts_infra_cdn...`` -> ``(contacts, infra)``; a leading kind
    (``infra_claude_chat_explorer_...``) names the project after it, matched
    against *known* names and the title's ``<project>:`` prefix; a name
    with no kind token (``saropa_log_capture_brand...``) is matched against
    *known* project names, longest first, so ``saropa_lints`` never claims a
    ``saropa_lints_x`` project's report.
    """
    parts = stem.split("_")
    # A leading kind token: the project follows it, up to the longest known
    # name or the project the title names ("claude-chat-explorer: ...").
    if parts and parts[0] in KIND_TOKENS:
        rest = "_".join(parts[1:])
        candidates = set(known)
        # The title prefix counts only when the file name agrees with it.
        if ":" in title:
            candidates.add(norm_project(title.split(":", 1)[0]))
        for name in sorted(candidates, key=len, reverse=True):
            if rest == name or rest.startswith(name + "_"):
                return name, parts[0]
        return UNKNOWN_PROJECT, parts[0]
    for i, part in enumerate(parts[1:], start=1):
        # The first kind token after the project part ends the project name.
        if part in KIND_TOKENS:
            return "_".join(parts[:i]), part
    for name in sorted(known, key=len, reverse=True):
        if stem.startswith(name + "_"):
            return name, ""
    return UNKNOWN_PROJECT, ""


def _known_from_names(stems: Iterable[str]) -> set[str]:
    """Project names the file names themselves spell before a kind token."""
    names: set[str] = set()
    for stem in stems:
        parts = stem.split("_")
        for i, part in enumerate(parts[1:], start=1):
            # Only a project part in front of a kind token is trusted here.
            if part in KIND_TOKENS:
                names.add("_".join(parts[:i]))
                break
    return names


def rule_index(rules: Iterable[_rules.Rule] | None = None) -> dict[tuple[str, str], list[str]]:
    """``(normalized project, audit identifier) -> [rule_id, ...]`` from the rules' ``audit_refs``.

    The WS06 rules were written from the same 2026-11-29 config audit the
    reports cite, and each names the audit finding it detects per project;
    that shared identifier is the link, so no hand-kept mapping is needed.
    """
    index: dict[tuple[str, str], list[str]] = {}
    for rule in _rules.all_rules() if rules is None else rules:
        for project, ref in rule.audit_refs.items():
            match = _RULE_REF.match(ref.strip())
            # A descriptive ref with no identifier cannot be matched to a report.
            if not match:
                continue
            index.setdefault((norm_project(project), match.group("v")), []).append(rule.rule_id)
    return index


def parse(path: Path, *, known: Iterable[str] = (), repo_root: Path = REPO_ROOT) -> QaItem:
    """One report as a :class:`QaItem`; missing header fields are listed in ``problems``, never guessed."""
    text = safe_read.read_text(path, "qa_queue.parse", encoding="utf-8", errors="replace").replace("\r\n", "\n")
    # Identifiers are read from the header and summary only (see _EVIDENCE_HEADING).
    cut = _EVIDENCE_HEADING.search(text)
    head = text[: cut.start()] if cut else text
    problems = []
    values = {}
    for name, pattern in (("title", _TITLE), ("status", _STATUS), ("area", _AREA), ("severity", _SEVERITY)):
        values[name] = _field(pattern, head)
        # A report without a field is still listed, flagged for the owner.
        if values[name] is None:
            problems.append(name)
    project, kind = _split_name(path.stem, known, values["title"] or "")
    if project == UNKNOWN_PROJECT:
        problems.append("project")
    try:
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        # A queue outside the repo (tests, --queue): the file name alone, never an absolute path.
        rel = path.name
    area = values["area"] or ""
    return QaItem(
        id=path.stem, file=rel, project=project, kind=kind,
        category=area.split()[0].lower() if area else "",
        report_status=(values["status"] or "").lower(),
        severity=(values["severity"] or "").lower(),
        title=values["title"] or "", locales=_field(_LOCALES, head) or "",
        refs=_refs(head, project, known), problems=tuple(problems))


def load(queue: Path = DEFAULT_QUEUE, *, rules: Iterable[_rules.Rule] | None = None,
         repo_root: Path = REPO_ROOT) -> list[QaItem]:
    """Every ``*.md`` report in *queue*, parsed and linked to checks, sorted by project then id.

    ``README.md`` and template files are not reports. A missing folder raises
    ``FileNotFoundError``: "no items" must mean "the queue is empty", never
    "could not look" (same rule as ``configcheck.run``).
    """
    queue = Path(queue)
    if not queue.is_dir():
        raise FileNotFoundError(f"QA queue folder not found: {queue}")
    rules = list(_rules.all_rules() if rules is None else rules)
    files = sorted(p for p in queue.glob("*.md") if p.name.lower() not in {"readme.md", "template.md"})
    # Project names: those the file names spell, plus those the rules know,
    # so reports without a kind token still resolve.
    known = _known_from_names(p.stem for p in files) | {norm_project(n) for r in rules for n in r.audit_refs}
    index = rule_index(rules)
    items = [link_checks(parse(p, known=known, repo_root=repo_root), index) for p in files]
    items.sort(key=lambda i: (i.project, i.id))
    return items


def link_checks(item: QaItem, index: dict[tuple[str, str], list[str]]) -> QaItem:
    """*item* with the rule ids that detect its covered findings, and the refs no rule covers."""
    checks: list[str] = []
    unchecked: list[str] = []
    for ref in item.refs:
        # A ref quoted from another project's section links to that section's
        # rule; the evidence is still read for this item's own project.
        found = index.get(ref_key(ref, item.project))
        # A covered finding with no rule keeps the item from counting as resolved.
        if not found:
            unchecked.append(ref)
            continue
        checks += found
    # Two refs may name the same rule; keep each rule id once, in ref order.
    return replace(item, checks=tuple(dict.fromkeys(checks)), unchecked_refs=tuple(unchecked))


def latest_evidence(docs: Iterable[tuple[str, dict]]) -> dict[str, ProjectEvidence]:
    """Normalized project name -> its newest audit block, over ``(file name, C5 doc)`` pairs.

    ``audit <project>`` writes one file per run and per project, so the
    newest file alone covers one project; each project's own newest block is
    the evidence for its reports. Newest is by ``generated_at`` (then file
    name), never by the order the files were given.
    """
    best: dict[str, ProjectEvidence] = {}
    for name, doc in docs:
        stamp = doc.get("generated_at", "")
        for block in doc.get("projects", []):
            key = norm_project(block["name"])
            current = best.get(key)
            # A later stamp wins; equal stamps fall back to the file name, so
            # the choice is the same on every run.
            if current is None or (stamp, name) > (current.generated_at, current.audit):
                best[key] = ProjectEvidence(block=block, audit=name, generated_at=stamp)
    return best


def assess(items: Iterable[QaItem], doc: dict | None = None, *,
           evidence: dict[str, ProjectEvidence] | None = None) -> list[Assessed]:
    """Each item with a tool status from audit evidence.

    Evidence is *evidence* (from :func:`latest_evidence`) or, when that is
    None, the projects of the single C5 *doc* (None: no audit yet).

    * no linked check: ``no_check`` (the engine cannot judge it yet).
    * project absent from the audit, or no audit: ``not_audited``.
    * a linked rule has a finding for the project: ``detected`` (a finding is
      evidence even from an audit that does not list the rules it ran).
    * a linked rule is not in the block's ``config_checks``: ``unverified``
      (the rule did not run, so its silence proves nothing).
    * no linked rule fires, all ran, every covered finding has a rule: ``resolved``.
    * no linked rule fires, all ran, but some covered findings have no rule:
      ``checks_clear`` (the checked part is gone; the rest still needs a check).
    """
    # One document stands in for a folder of audits (tests, --audit FILE).
    if evidence is None:
        evidence = latest_evidence([("", doc)] if doc else [])
    out: list[Assessed] = []
    for item in items:
        if not item.checks:
            out.append(Assessed(item, NO_CHECK))
            continue
        found = evidence.get(item.project)
        if found is None:
            out.append(Assessed(item, NOT_AUDITED))
            continue
        # rule_id -> evidence lines of this project's config findings.
        by_rule: dict[str, list[str]] = {}
        for finding in found.block.get("config_findings", []):
            by_rule.setdefault(finding["rule_id"], []).append(f"{finding['rule_id']}: {finding['evidence']}")
        where = {"audit": found.audit, "generated_at": found.generated_at}
        lines = [line for rule in item.checks for line in by_rule.get(rule, [])]
        # An audit written before config_checks existed, or without --doctor,
        # lists no rules: every linked rule then counts as not run.
        ran = set(found.block.get("config_checks", []))
        unrun = [rule for rule in item.checks if rule not in ran]
        if lines:
            out.append(Assessed(item, DETECTED, lines, **where))
        elif unrun:
            out.append(Assessed(item, UNVERIFIED, unrun=unrun, **where))
        elif item.unchecked_refs:
            out.append(Assessed(item, CHECKS_CLEAR, **where))
        else:
            out.append(Assessed(item, RESOLVED, **where))
    return out


def counts(rows: Iterable[Assessed]) -> dict:
    """Totals for the summary line and the UI: overall, linked, parsed, per tool status and per project."""
    rows = list(rows)
    by_status = {s: 0 for s in TOOL_STATUSES}
    # Lifecycle totals (open, reopened, closed), so a UI shows how much of
    # the queue the tool has closed next to the evidence counts.
    by_qa_status = {s: 0 for s in QA_STATUSES}
    by_project: dict[str, int] = {}
    for row in rows:
        by_status[row.tool_status] += 1
        by_qa_status[row.qa_status] = by_qa_status.get(row.qa_status, 0) + 1
        by_project[row.item.project] = by_project.get(row.item.project, 0) + 1
    return {"total": len(rows), "parsed": sum(r.item.parsed for r in rows),
            "linked": sum(bool(r.item.checks) for r in rows), "by_status": by_status,
            "by_qa_status": by_qa_status, "by_project": dict(sorted(by_project.items()))}


def select(rows: Iterable[Assessed], *, projects=(), statuses=(), categories=(),
           qa_statuses=()) -> list[Assessed]:
    """Rows that pass every filter (an empty filter passes everything); projects compare normalized."""
    wanted = {norm_project(p) for p in projects}
    return [r for r in rows
            if (not wanted or r.item.project in wanted)
            and (not statuses or r.tool_status in statuses)
            and (not categories or r.item.category in categories)
            and (not qa_statuses or r.qa_status in qa_statuses)]

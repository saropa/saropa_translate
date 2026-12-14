"""Fixtures for the legacy-import tests: a small old project and the target project, in temporary folders.

The old project's files hold a few REAL lines copied from the contacts project (known-bad ledger, manual
overrides, allowed-identical lists, cognate patterns, English variant lists, glossary, brand table), plus a few
lines made to reach each outcome (a text the target has, an unreadable line, a withdrawn value ...). Nothing here
points at the real contacts folder or at the real data folder.

``LegacyCase`` is the shared test base: it builds both projects, registers and approves the target in a temporary
data folder, runs ``legacy_import`` through the real dispatcher, and compares the old project's files byte for byte
(and by time) before and after, because the old project must never change.
"""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import write_project as wp  # the shared synthetic-project builder (fixtures/write)

from hub import cli
from hub.l10n import configure

# The target project: the three real contacts keys the ledger lines name, and two plain ones.
ENGLISH = {"a": "Open {0}", "b": "Save", "entityAgeGroup": "Age Group",
           "organizationPanelCreateTitle": "Create Organization", "activityPanelViewAll": "{count}"}
ARABIC = {"a": "فتح {0}", "b": "حفظ", "entityAgeGroup": "الفئة العمرية", "organizationPanelCreateTitle": "إنشاء منظمة",
          "activityPanelViewAll": "{count}"}
GERMAN = {"a": "Offnen {0}", "b": "Speichern", "entityAgeGroup": "Altersgruppe",
          "organizationPanelCreateTitle": "Organisation erstellen", "activityPanelViewAll": "{count}"}

# ---- the old project's files (real lines copied from contacts, then a few made for each outcome) ----
LEDGER = [
    # real: an audit seed, a gate "bad" with a mangled-placeholder check
    {"by": "audit", "checks": [{"id": "AUDIT", "reason": "audit signals b/d heuristic, not confirmed"}],
     "en": "Age Group", "engine": "translation_memory", "event": "seed", "key": "entityAgeGroup", "locale": "ar",
     "run": "migration_929a387f07", "ts": "2026-10-01T21:58:12Z", "value": "الفئة العمرية Age Group فئة العمر"},
    {"by": "audit", "checks": [{"id": "AUDIT", "reason": "audit signals b/d heuristic, not confirmed"}],
     "en": "Create Organization", "engine": "nllb", "event": "seed", "key": "organizationPanelCreateTitle",
     "locale": "ar", "run": "migration_929a387f07", "ts": "2026-10-01T21:58:12Z",
     "value": "إنشاء منظمة خلق المنظمة."},
    {"by": "gate", "checks": [{"id": "V1", "reason": "mangled __PH__ mask sentinel"}], "en": "{count}",
     "engine": "nllb", "event": "bad", "key": "activityPanelViewAll", "locale": "ar", "run": "migration_929a387f07",
     "ts": "2026-10-01T21:58:12Z", "value": "{count} _ PH0__ الوسيط الموقع الرسمي"},
    # made: a hit on the German file with two checks; the same bad value twice (a duplicate); a language and a key
    # the target does not have; a withdrawn value; an event this tool does not know
    {"by": "gate", "checks": [{"id": "LEDGER", "reason": "known bad value, marked by gate on another key"},
                              {"id": "V7", "reason": "short name became a sentence ending in a period"}],
     "en": "Save", "engine": "translation_memory", "event": "hit", "key": "b", "locale": "de",
     "run": "20261124_034412_30160", "ts": "2026-11-24T03:44:12Z", "value": "Speichern."},
    {"by": "gate", "checks": [{"id": "V7", "reason": "short name"}], "en": "Save", "engine": "", "event": "bad",
     "key": "b", "locale": "de", "run": "r2", "ts": "2026-11-25T03:44:12Z", "value": "Speichern."},
    {"by": "gate", "checks": [{"id": "V7", "reason": "x"}], "en": "Save", "engine": "nllb", "event": "bad",
     "key": "b", "locale": "ja", "run": "r2", "ts": "2026-11-25T03:44:12Z", "value": "保存。"},
    {"by": "gate", "checks": [{"id": "V7", "reason": "x"}], "en": "Gone", "engine": "nllb", "event": "bad",
     "key": "removedKey", "locale": "de", "run": "r2", "ts": "2026-11-25T03:44:12Z", "value": "Weg."},
    {"by": "gate", "checks": [{"id": "V7", "reason": "x"}], "en": "Open", "engine": "nllb", "event": "bad",
     "key": "a", "locale": "de", "run": "r2", "ts": "2026-11-25T03:44:12Z", "value": "Offne {0}!"},
    {"by": "human", "checks": [], "en": "Open", "engine": "", "event": "withdraw", "key": "a", "locale": "de",
     "run": "r3", "ts": "2026-11-26T03:44:12Z", "value": "Offne {0}!"},
    {"by": "gate", "checks": [], "en": "Open", "engine": "", "event": "mystery", "key": "a", "locale": "de",
     "run": "r3", "ts": "2026-11-26T03:44:12Z", "value": "Etwas"},
]
# One line that is not JSON, in the middle of the file.
LEDGER_BROKEN_LINE = "{this line is not json"

OVERRIDES = {
    "version": 1,
    "description": "Manual decisions for ARB keys flagged by the NLLB audit's low-quality export.",
    "overrides": [
        # real rows (their keys are not in the target: orphans)
        {"locale": "hi", "key": "countryBankRowEstablishedSuffix", "from_value": " (स्थापित {year})",
         "new_value": " (est. {year})", "reason": "Revisited for consistency."},
        {"locale": "tr", "key": "wikimediaBirthYearAbbrev", "from_value": "B. {year}", "new_value": "d. {year}",
         "reason": "Turkish convention abbreviates 'doğum' (birth) as 'd.'."},
        # made for the target: applied, already there, text changed since, unreadable row
        {"locale": "de", "key": "a", "from_value": "Offnen {0}", "new_value": "{0} öffnen", "reason": "word order"},
        {"locale": "de", "key": "b", "from_value": "Sichern", "new_value": "Speichern", "reason": "same value"},
        {"locale": "de", "key": "entityAgeGroup", "from_value": "Alter", "new_value": "Altersklasse",
         "reason": "text changed since"},
        {"locale": "de", "key": "organizationPanelCreateTitle", "from_value": None},
    ],
}

IDENTICAL = {
    "_comment": "universal = values legitimately identical in EVERY locale.",
    "universal": ["(DiceBear)", "+12h", "BCC", "BRICS", " Padded ", "BCC", 7],
    "by_locale": {"ar": ["JSON"], "de": ["Adverb", "Alias", "Matcher v{version}"], "not a tag!": ["x"]},
}

COGNATE = {
    "_comment": "Per-locale-family suffix patterns for auto-cognate detection.",
    "latin_script_locales": ["de", "es", "fil", "fr", "id", "it", "pl", "pt", "sw", "tr", "vi"],
    "proper_name_key_patterns": ["^capitalCity[A-Z]{2}$", "^airportCode[A-Z]{3}$", "^(broken$"],
    "landmark_echo_key_patterns": ["^capitalCityLandmark[A-Z]{2}\\d+$"],
    "suffix_patterns": {"romance": {"locales": ["es", "fr", "it", "pt"], "suffixes": ["tion", "sion", "ment"]}},
    "false_friends": {"de": ["gift", "art", "rat"]},
    "min_word_length": 4,
}

KEEP_US = {"keys": ["capitalCityLandmarkAZ2", "capitalCityLandmarkBH1", "countryAssociationNATOTitle",
                    "publicHolidayDescUSLaborDay", "bad\u0007key"]}
PHRASES = {"phrases": ["Democratic–Farmer–Labor Party", "Disaster Recovery Center", "Israel Defense Forces",
                       "Ship's Counselor", "Ship’s Counselor", "Disaster Recovery Center"]}

GLOSSARY = {
    "_readme": ["Per-locale resonant-term glossary for the local-MT (Qwen) prompt."],
    "concepts": [
        {"id": "first-responders", "match": ["first responder"],
         "concept": "professional emergency personnel - police, fire and ambulance crews - collectively",
         "terms": {"ar": "المستجيبون الأوائل", "de": "Rettungskräfte", "fr": "Premiers intervenants",
                   "ja": "初動対応者", "zh": "应急救援人员", "bad tag!": "x"}},
        {"id": "no-phrase", "match": [], "concept": "nothing to look for", "terms": {"de": "Nichts"}},
    ],
}

BRANDS_PY = '''"""The one do-not-translate brand list."""

from __future__ import annotations

import re

# Canonical spelling -> known damaged forms.
BRANDS: dict[str, list[str]] = {
    "DiceBear": ["dice bear", "Dice Bear", "dicebear"],
    "Avataaars": ["avataaars"],
    "TikTok": ["tik tok", "Tik Tok", "tiktok"],
    "GitHub": ["git hub", "Git Hub", "github"],
}

URL_RE = re.compile(r"https?://|www\\.")
'''

# Where each file sits in the old project (the importers' own constants are asserted equal in the tests).
FILES = {
    "ledger": "scripts/l10n/l10n_known_bad_translations.jsonl",
    "overrides": "scripts/.shared/l10n/manual_translation_overrides.json",
    "identical": "assets/l10n/identical_allowed_values.json",
    "cognate": "assets/l10n/cognate_patterns.json",
    "keep_us": "scripts/l10n/english_variants/keep_us_keys.json",
    "phrases": "scripts/l10n/english_variants/protected_phrases.json",
    "glossary": "scripts/.shared/arb_translate/translation_glossary.json",
    "brands": "scripts/.shared/l10n/l10n_brands.py",
}


def put(root: Path, rel: str, text: str) -> Path:
    """Write one file of the old project (UTF-8, LF)."""
    path = Path(root).joinpath(*rel.split("/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def make_old_project(root: Path, skip: tuple[str, ...] = ()) -> Path:
    """The old project at *root*; names in *skip* (keys of ``FILES``) are left out."""
    lines = [json.dumps(r, ensure_ascii=False, sort_keys=True) for r in LEDGER]
    # The broken line sits between records, so the rest must still be read.
    lines.insert(3, LEDGER_BROKEN_LINE)
    texts = {
        "ledger": "\n".join(lines) + "\n",
        "overrides": json.dumps(OVERRIDES, ensure_ascii=False, indent=2) + "\n",
        "identical": json.dumps(IDENTICAL, ensure_ascii=False, indent=2) + "\n",
        "cognate": json.dumps(COGNATE, ensure_ascii=False, indent=2) + "\n",
        "keep_us": json.dumps(KEEP_US, ensure_ascii=False, indent=2) + "\n",
        "phrases": json.dumps(PHRASES, ensure_ascii=False, indent=2) + "\n",
        "glossary": json.dumps(GLOSSARY, ensure_ascii=False, indent=2) + "\n",
        "brands": BRANDS_PY,
    }
    Path(root).mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        if name not in skip:
            put(root, FILES[name], text)
    return Path(root)


def snapshot(root: Path) -> dict[str, tuple[bytes, int]]:
    """Every file under *root* with its bytes and modification time (ns): the proof nothing was changed."""
    return {str(p.relative_to(root)): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in sorted(Path(root).rglob("*")) if p.is_file()}


class LegacyCase(unittest.TestCase):
    """A target project (registered, approved) and an old project, in a temporary folder."""

    def setUp(self):
        """Build both projects and the temporary data folder; English UI text."""
        configure(locale="en")
        self._tmp = tempfile.TemporaryDirectory(prefix="legacy import ", ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.hub = self.tmp / "hub"
        self.backups = self.tmp / "backups"
        self.project = wp.make_project(self.tmp / "target", ENGLISH, {"ar": ARABIC, "de": GERMAN}, name="app")
        self.name = wp.approve(self.hub, self.project)
        self.old = make_old_project(self.tmp / "old")
        self.before = snapshot(self.old)

    def tearDown(self):
        """The old project is never changed by any command."""
        self.assertEqual(snapshot(self.old), self.before, "the old project's files changed")

    def run_cli(self, action: str, *args: str, source: Path | None = None, project: str | None = None,
                as_json: bool = True) -> tuple[int, dict | None, str, str]:
        """``(exit code, document, stdout, stderr)`` of ``legacy_import <project> <source> <action> ...``."""
        out, err = io.StringIO(), io.StringIO()
        argv = ["--settings-dir", str(self.hub), "--ui-locale", "en", "legacy_import", project or self.name,
                str(source if source is not None else self.old), action, *args]
        if as_json:
            argv.append("--json")
        argv += ["--backup-root", str(self.backups)] if action == "apply" else []
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
        text = out.getvalue()
        return code, json.loads(text) if as_json and text.strip() else None, text, err.getvalue()

    def kind(self, doc: dict, kind_id: str) -> dict:
        """The row of one kind in a document."""
        return next(k for k in doc["kinds"] if k["id"] == kind_id)

    def only(self, action: str, kind_id: str) -> tuple[int, dict, dict]:
        """Run *action* for one kind: ``(exit code, document, that kind's row)``."""
        code, doc, _out, _err = self.run_cli(action, "--kind", kind_id)
        assert doc is not None
        return code, doc, self.kind(doc, kind_id)

    def settings_copy(self) -> dict | None:
        """The tool's copy of the target's settings (what the settings kinds write), or None when there is none."""
        path = self.hub / "project_configs" / f"{self.name}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def project_state(self) -> dict[str, bytes]:
        """Every file of the target project with its bytes (a settings import must not change any)."""
        root = Path(self.project.root)
        return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


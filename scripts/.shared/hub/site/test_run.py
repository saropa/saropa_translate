"""The German test run: the plan for it, the command that does it, and the check of its result. It never runs anything.

Why this exists: saropa.com's own machine translation stays until the owner's German test run in the hub passes
(site CHANGELOG, retire condition). A test run is a real translation, so it needs the owner's explicit go-ahead for
that one run (repo rule). This module therefore only:

* ``plan``    picks the few texts the test covers and builds the exact ``run`` command for them, with absolute paths,
              for the owner to run or to start from a button that asks first;
* ``verify``  reads the translation memory afterward and says, per text, whether it passes.

Nothing here starts a model, sets the owner go-ahead or writes a file. The command it hands over carries the go-ahead
only as a line the owner types, never as something the tool sets.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from hub.site import catalogs, coverage
from hub.site.config import SiteConfig
from hub.site.keys import make_key

# Texts in one test run when the person picks no number: small, so the run is short and its result readable.
DEFAULT_COUNT = 10
# The most texts a test run may cover; a larger run is a real run, not a test.
MAX_COUNT = 50
# The page the sample is taken from when none is named: the home page is the one every visitor sees.
DEFAULT_STEM = "index"
# The language of the test the owner asked for.
DEFAULT_LOCALE = "de"


class TestRunError(Exception):
    """The plan cannot be made. Carries a message key and arguments; the sentence says what to do."""

    # pytest-style collectors must not take this exception for a test class.
    __test__ = False

    def __init__(self, key: str, **params: object) -> None:
        """Keep the key and its arguments; the screen builds the sentence in the active language."""
        super().__init__(key)
        self.key = key
        self.params = params


@dataclass(frozen=True)
class Sample:
    """One text of the test: its key and its English."""

    key: str
    english: str


@dataclass(frozen=True)
class Plan:
    """What the test covers and the command that runs it."""

    __test__ = False

    project: str
    locale: str
    stem: str
    samples: tuple[Sample, ...]
    # Texts of the page the language still lacks, in all (the sample is the first few of them).
    missing_total: int
    # ``run`` arguments after the program, for a button that asks first and then starts the run.
    run_args: tuple[str, ...]
    # The whole line for the owner's PowerShell, absolute paths, with the go-ahead typed by the owner.
    command: str

    @property
    def keys(self) -> tuple[str, ...]:
        """The keys the run is limited to."""
        return tuple(s.key for s in self.samples)


def _python() -> str:
    """The Python that runs translation work: the running interpreter's standard (not free-threaded) build."""
    # Imported here so this module has no import-time dependency on the after-run presets.
    from hub.after_run import presets

    return presets._translation_python()  # noqa: SLF001 - the one place that knows the standard build rule


def _entry_script() -> Path:
    """The tool's entry script, found from this file (scripts/.shared/hub/site -> scripts/translate.py)."""
    return Path(__file__).resolve().parents[3] / "translate.py"


def plan(root: Path, cfg: SiteConfig, project: str, *, locale: str = DEFAULT_LOCALE, stem: str = DEFAULT_STEM,
         count: int = DEFAULT_COUNT) -> Plan:
    """The test of *locale* on the first *count* untranslated texts of the catalog *stem*; read only.

    Raises ``TestRunError`` when the catalog does not exist (the page texts were never extracted), when the count is
    out of range, or when the language has nothing left to translate on that page.
    """
    if not 1 <= count <= MAX_COUNT:
        raise TestRunError("site_test.bad_count", count=count, maximum=MAX_COUNT)
    if stem not in cfg.all_stems:
        raise TestRunError("site_test.unknown_stem", stem=stem, valid=", ".join(sorted(cfg.all_stems)))
    catalog = catalogs.read_catalog(root, cfg, stem)
    if not catalog:
        raise TestRunError("site_test.no_catalog", stem=stem, path=str(catalogs.catalog_path(root, cfg, stem)))
    tm = coverage.load_tm(root, cfg, locale)
    # A text kept in English by the old tool counts as missing, as everywhere else in the tool.
    kept = coverage.english_keys(root, cfg, locale)
    lacking = [k for k in sorted(catalog) if k not in tm or k in kept]
    if not lacking:
        raise TestRunError("site_test.nothing_missing", locale=locale, stem=stem)
    chosen = lacking[:count]
    samples = tuple(Sample(k, catalog[k]) for k in chosen)
    args = ("run", project, "--locale", locale, *(a for k in chosen for a in ("--key", k)), "--limit", str(len(chosen)))
    # PowerShell: the owner types the go-ahead on this line; the tool never sets it (repo rule).
    command = (f"$env:SAROPA_TRANSLATE_OWNER_GO='run-it'; & '{_python()}' '{_entry_script()}' "
               + " ".join(args))
    return Plan(project, locale, stem, samples, len(lacking), args, command)


@dataclass(frozen=True)
class Check:
    """The verdict on one text after the run."""

    key: str
    english: str
    value: str | None
    passed: bool
    # Message key of the reason when it did not pass; its sentence says what to do.
    reason: str | None = None


@dataclass(frozen=True)
class Verdict:
    """The verdict on the whole test: it passes only when every sampled text passes."""

    locale: str
    checks: tuple[Check, ...]

    @property
    def passed(self) -> bool:
        """True when every text passes and there is at least one."""
        return bool(self.checks) and all(c.passed for c in self.checks)


def verify(root: Path, cfg: SiteConfig, keys: list[str], *, locale: str = DEFAULT_LOCALE, stem: str = DEFAULT_STEM) -> Verdict:
    """Judge the translations of *keys* in the language's memory; read only.

    A text passes when it has a value, the value is not the English text itself (a brand-only text excepted by the
    gate's own rule), its ``{name}`` fields and ``[[x]]`` tokens match the English, and the made-by record does not
    say the text was kept in English. Anything else fails with the reason a person can act on.
    """
    from hub.site import build, page_config

    catalog = catalogs.read_catalog(root, cfg, stem)
    if catalog is None:
        raise TestRunError("site_test.no_catalog", stem=stem, path=str(catalogs.catalog_path(root, cfg, stem)))
    pb = page_config.parse(cfg)
    tm = coverage.load_tm(root, cfg, locale)
    kept = coverage.english_keys(root, cfg, locale)
    checks: list[Check] = []
    for key in keys:
        english = catalog.get(key)
        # A key the catalog no longer holds cannot be judged; naming it tells the person the page text changed.
        if english is None:
            checks.append(Check(key, "", None, False, "site_test.reason_unknown_key"))
            continue
        # make_key is the single key source: a key that does not hash from its own English is a stale catalog.
        if make_key(english) != key:
            checks.append(Check(key, english, None, False, "site_test.reason_stale_key"))
            continue
        value = tm.get(key)
        if value is None:
            checks.append(Check(key, english, None, False, "site_test.reason_missing"))
        elif key in kept:
            checks.append(Check(key, english, value, False, "site_test.reason_kept_english"))
        elif build.usable_translation(english, {key: value}) is None:
            checks.append(Check(key, english, value, False, "site_test.reason_fields"))
        elif not build.same_tokens(english, value):
            checks.append(Check(key, english, value, False, "site_test.reason_tokens"))
        elif value == english and not coverage.is_brand_only(english, pb.brand_terms):
            checks.append(Check(key, english, value, False, "site_test.reason_identical"))
        else:
            checks.append(Check(key, english, value, True))
    return Verdict(locale, tuple(checks))

"""Parser profiles: which span kinds are on for each catalog format (contract C1).

A profile only switches span kinds on and off; it never changes how a kind
is matched (WS02 plan). That keeps one matching rule per kind, so the same
string parses the same way in every format where the kind is on.

Also holds the default do-not-translate list, because the parser adds it
to every profile that has ``dnt`` on.
"""
from __future__ import annotations

from dataclasses import dataclass

from .model import SPAN_KINDS

# Shared brand and do-not-translate list. Source: the benchmark's ``BRANDS``
# (scripts/.shared/bench/spans.py), copied, not imported, because the
# benchmark is re-scored later with the hub code (WS15). Project additions
# come in through ``parse(dnt_terms=...)``. Case-sensitive on purpose:
# "dart analyze" in a code span is a command, not the brand.
DEFAULT_DNT: tuple[str, ...] = (
    "Saropa Lints", "Saropa Contacts", "Saropa Log Capture", "Saropa Drift Advisor",
    "Saropa Workspace", "Saropa", "Visual Studio Code", "VS Code", "pub.dev",
    "GitHub", "Flutter", "Dart", "Drift", "SQLite", "Ollama", "Google",
    # Android tool name that was being translated (saropa-log-capture). Ordinary words
    # that are also store names ("Marketplace") are left to a project's dnt_terms,
    # because listing them here forces English in every project.
    "Logcat",
)

# Kinds that only mean something inside ICU MessageFormat.
_ICU_KINDS = frozenset({"icu", "icu_pound", "icu_quote"})
# Base set for every profile: all kinds except the ICU ones and the
# saropa.com markup pair, which are on only where the format has them.
_BASE = frozenset(SPAN_KINDS) - _ICU_KINDS - {"markup_open", "markup_close"}
# ICU with apostrophe quoting off: contacts generates its ARB code with
# use-escaping off (plan 3.2, last row), so an apostrophe is plain text.
_ARB = _BASE | {"icu", "icu_pound"}
# Profiles whose plurals Flutter gen-l10n compiles, where "=1" and "one" (and the
# 0 and 2 pairs) are one branch. Other ICU formats keep them apart.
FLUTTER_PROFILES = frozenset({"arb", "arb_escaped"})


@dataclass(frozen=True)
class Profile:
    """A named set of enabled span kinds.

    Fields:
        name: the profile name passed to ``parse``.
        kinds: the span kinds this profile matches; any other kind is text.
    """

    name: str
    kinds: frozenset[str]

    @property
    def icu(self) -> bool:
        """True when the format is ICU MessageFormat (brace structure is checked)."""
        return "icu" in self.kinds


# Every profile by name. The comment on each says what is special about it.
PROFILES: dict[str, Profile] = {p.name: p for p in (
    # Unknown format: every non-ICU kind, no saropa.com markup.
    Profile("generic", _BASE),
    # Flutter ARB: ICU on, ``$_x`` dollar variables (dollar is in the base set).
    Profile("arb", _ARB),
    # ARB with use-escaping on: ICU apostrophe quoting is interpreted. Not in
    # the plan's list; added so the quoting rule (WS02 task 3) is reachable.
    Profile("arb_escaped", _ARB | {"icu_quote"}),
    # vscode.l10n bundles: ``{0}`` positional braces (brace kind), codicons.
    Profile("vscode_l10n", _BASE),
    # VS Code package.nls / JSON manifests.
    Profile("vscode_json", _BASE),
    Profile("nls", _BASE),
    # Web JSON bundles (drift advisor web, log-capture web).
    Profile("web_json", _BASE),
    # saropa.com translation memory: ``[[x]]...[[/x]]`` pairs on.
    Profile("html_tm", _BASE | {"markup_open", "markup_close"}),
    # Static JSON data bundles (contacts static data).
    Profile("static_json", _BASE),
)}


def get_profile(name: str) -> Profile:
    """The profile called *name*; ValueError for an unknown name (never fall back silently)."""
    try:
        return PROFILES[name]
    except KeyError:
        raise ValueError(f"unknown span profile {name!r}; choose from {sorted(PROFILES)}") from None

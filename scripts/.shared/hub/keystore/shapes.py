"""Key-shaped text detection, shared by the pre-commit secret scan and ``translate.py keys``.

Three kinds of finding (WS20 task 5):

* ``provider``: a known provider prefix (OpenAI, Anthropic, AWS, GitHub,
  Slack, Google, Hugging Face, GitLab, Stripe, DeepL) or a PEM private key.
* ``assignment``: a name such as ``api_key`` or ``token`` assigned a long
  quoted literal that is not an obvious placeholder.
* ``entropy``: a long token that mixes character classes and has the
  Shannon entropy of random data.

A finding never carries the matched text, only its kind, line and column,
so a report of a leak does not repeat the leak. A line holding the marker
``secret-guard: allow`` is skipped (for a documented false positive).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

# Kind names, one literal each.
PROVIDER = "provider"
ASSIGNMENT = "assignment"
ENTROPY = "entropy"

# Marker that exempts one line from the scan.
ALLOW_MARKER = "secret-guard: allow"

# Known provider key shapes. Each pattern is specific enough that ordinary
# code and prose never match it; the names are for the report only.
PROVIDER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("anthropic", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("openai", re.compile(r"sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}")),
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b")),
    ("github-fine-grained", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}\b")),
    ("slack", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("google", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("huggingface", re.compile(r"\bhf_[A-Za-z0-9]{30,}\b")),
    ("gitlab", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}")),
    ("stripe", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}")),
    ("deepl", re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:fx\b")),
    ("private-key", re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")),
)

# A secret-sounding name assigned a quoted literal of 16+ characters
# (Python, JSON, YAML, TOML and shell forms).
ASSIGNMENT_PATTERN = re.compile(
    r"""(?ix)
    (?:api[_-]?key|apikey|secret|token|password|passwd|auth[_-]?key|access[_-]?key)
    ["']?\s*[:=]\s*
    ["']([^"'\s]{16,})["']
    """
)
# Values that are placeholders, not keys: a reviewer can read these as safe.
PLACEHOLDER_HINTS = ("example", "placeholder", "your", "xxxx", "<", "${", "{{", "dummy", "fake", "redacted",
                     "changeme", "test")

# Tokens scanned for entropy: runs of key alphabet characters.
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9+/_=-]{32,}")
# Random base64 or base62 text of this length scores about 4.5 to 5.5 bits per
# character; English identifiers and hex digests (at most 4.0) stay below.
ENTROPY_THRESHOLD = 4.3
# Shorter tokens are not scanned for entropy: too many ordinary identifiers.
MIN_TOKEN = 32
_HEX = re.compile(r"[0-9a-fA-F]+")


@dataclass(frozen=True)
class Finding:
    """One key-shaped string: where it is and what kind, never the text itself."""

    line: int
    column: int
    kind: str
    detail: str


def shannon_entropy(text: str) -> float:
    """Bits per character of *text* (0.0 for an empty string)."""
    if not text:
        return 0.0
    counts: dict[str, int] = {}
    for ch in text:
        counts[ch] = counts.get(ch, 0) + 1
    total = len(text)
    return -sum(n / total * math.log2(n / total) for n in counts.values())


def _is_random_token(token: str) -> bool:
    """True when *token* reads as random data rather than an identifier, path or digest."""
    # Strip padding and separators that do not add randomness.
    core = token.strip("=-_/+")
    if len(core) < MIN_TOKEN:
        return False
    # Hex digests (git SHAs, sha256 sums) are common in this repo and are not keys.
    if _HEX.fullmatch(core):
        return False
    # Paths and URL tails (plans/deferred/NAME, co/org/Model/blob/main/LICENSE) mix
    # classes too; two or more plain lowercase words between slashes mark a path.
    # Random base64 text almost never has two all-lowercase segments.
    segments = core.split("/")
    if len(segments) >= 3 and sum(seg.isalpha() and seg.islower() for seg in segments) >= 2:
        return False
    classes = sum((any(c.islower() for c in core), any(c.isupper() for c in core), any(c.isdigit() for c in core)))
    # Random keys mix at least lower, upper and digits; snake_case or CONSTANT names do not.
    if classes < 3:
        return False
    return shannon_entropy(core) >= ENTROPY_THRESHOLD


def looks_like_key(text: str) -> bool:
    """True when *text* as a whole has a key's shape (used to refuse a key typed as an engine id)."""
    return bool(scan_line(text, 1))


def _placeholder(value: str) -> bool:
    """True when an assigned value is an obvious placeholder."""
    low = value.lower()
    return any(hint in low for hint in PLACEHOLDER_HINTS)


def scan_line(line: str, number: int) -> list[Finding]:
    """Findings in one line; a line with the allow marker gives none."""
    if ALLOW_MARKER in line:
        return []
    found: list[Finding] = []
    taken: list[tuple[int, int]] = []
    # Provider shapes first: they are the most specific and name the provider.
    for name, pattern in PROVIDER_PATTERNS:
        for m in pattern.finditer(line):
            # Skip a span another provider already claimed (an Anthropic key also matches "sk-").
            if any(s <= m.start() < e for s, e in taken):
                continue
            taken.append(m.span())
            found.append(Finding(number, m.start() + 1, PROVIDER, name))
    for m in ASSIGNMENT_PATTERN.finditer(line):
        value = m.group(1)
        # A provider match inside the value already reported it; placeholders are fine.
        if any(s <= m.start(1) < e for s, e in taken) or _placeholder(value):
            continue
        taken.append(m.span(1))
        found.append(Finding(number, m.start(1) + 1, ASSIGNMENT, "secret-named value"))
    for m in TOKEN_PATTERN.finditer(line):
        # Tokens inside an earlier finding are the same leak; report it once.
        if any(s <= m.start() < e for s, e in taken):
            continue
        if _is_random_token(m.group(0)):
            found.append(Finding(number, m.start() + 1, ENTROPY, "high-entropy token"))
    return found


def scan_text(text: str) -> list[Finding]:
    """Findings in a whole file's text, in line order."""
    out: list[Finding] = []
    for number, line in enumerate(text.splitlines(), start=1):
        out.extend(scan_line(line, number))
    return out

"""Tests for scripts/.shared/hooks/secret_guard.py and hub/keystore/shapes (WS20 task 5).

Why: R23 makes the repository public, so a committed key is a leaked key.
The acceptance: fixture strings are caught, normal files pass. Fixture keys
are assembled at run time from pieces, so this file itself passes the scan
it tests. Files are written to a temp folder; the staged mode (which runs
git) is not exercised because hub tests block subprocesses.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import random
import string
import sys
import tempfile
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402
from hub.keystore import shapes  # noqa: E402

# The alphabet of secrets.token_urlsafe (base64 for URLs).
URLSAFE = string.ascii_letters + string.digits + "-_"

# Load the hook script by path: scripts/.shared/hooks is not a package. It
# moved there from scripts/hooks with the other hook helpers.
_SPEC = importlib.util.spec_from_file_location(
    "secret_guard", _hub_env.REPO / "scripts" / ".shared" / "hooks" / "secret_guard.py")
secret_guard = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(secret_guard)

# Body characters for fake provider keys: fixed, mixed, never a real key.
BODY = "Ab3dE6gH9jK2mN5p" + "Q8sT1vW4yZ7cF0hJ"


def fixtures() -> dict[str, str]:
    """Provider-shaped fake keys, one per provider pattern, assembled at run time."""
    j = "".join
    return {
        "anthropic": j(["sk", "-ant-", "api03-", BODY]),
        "openai": j(["sk", "-proj-", BODY]),
        "aws-access-key": j(["AK", "IA", "ABCDEFGHIJKLMNOP"]),
        "github": j(["gh", "p_", BODY, "abcd"]),
        "github-fine-grained": j(["github", "_pat_", BODY, "_", BODY[:10]]),
        "slack": j(["xo", "xb-", "1234567890-", BODY]),
        "google": j(["AI", "za", BODY, "abc"]),
        "huggingface": j(["h", "f_", BODY]),
        "gitlab": j(["gl", "pat-", BODY[:20]]),
        "stripe": j(["sk", "_live_", BODY[:24]]),
        "deepl": j(["12345678-abcd-", "1234-abcd-", "1234567890ab", ":fx"]),
        "private-key": j(["-----BEGIN ", "RSA PRIVATE", " KEY-----"]),
    }


class ShapeTests(unittest.TestCase):
    """Each detector catches its fixture and leaves ordinary text alone."""

    def test_every_provider_fixture_caught(self):
        """Each provider fixture gives exactly one provider finding with the provider's name."""
        for name, key in fixtures().items():
            found = shapes.scan_line(f'value = "{key}"', 1)
            kinds = [(f.kind, f.detail) for f in found]
            self.assertIn((shapes.PROVIDER, name), kinds, name)
            self.assertEqual(len(found), 1, (name, kinds))

    def test_assignment_caught_placeholder_not(self):
        """A secret-named long literal is caught; placeholders are not."""
        value = "".join(["q7Lw", "Mx2P", "zr9T", "kd4V"])
        self.assertEqual([f.kind for f in shapes.scan_line(f'api_key = "{value}"', 1)], [shapes.ASSIGNMENT])
        self.assertEqual([f.kind for f in shapes.scan_line(f'"token": "{value}"', 1)], [shapes.ASSIGNMENT])
        for safe in ("your-api-key-goes-here", "EXAMPLE_KEY_1234567890", "${DEEPL_API_KEY_VALUE}"):
            self.assertEqual(shapes.scan_line(f'api_key = "{safe}"', 1), [], safe)

    def test_random_token_caught(self):
        """Random 40-character urlsafe tokens are caught as entropy.

        Fix (flaky test): tokens came from ``secrets.token_urlsafe`` and every
        one had to be caught, but about 1 in 3,000 random 40-character tokens
        scores under the 4.3-bit threshold (for example 4.24 bits), so the test
        failed now and then. Now a seeded generator over the same alphabet
        draws the same 200 tokens on every run, and the test allows the
        measured miss rate (5 to 7 in 20,000 draws) with margin: at most 2.
        """
        rng = random.Random(20261129)
        hits = misses = 0
        for _ in range(200):
            token = "".join(rng.choice(URLSAFE) for _ in range(40))
            # A draw without all three character classes is outside the rule; skip it.
            if not (any(c.isupper() for c in token) and any(c.islower() for c in token)
                    and any(c.isdigit() for c in token)):
                continue
            hits += 1
            kinds = [f.kind for f in shapes.scan_line("x " + token, 1)]
            # Anything other than one entropy finding is a miss.
            if kinds != [shapes.ENTROPY]:
                misses += 1
        self.assertGreater(hits, 190)
        self.assertLessEqual(misses, 2)

    def test_ordinary_text_passes(self):
        """Identifiers, paths, URLs, hex digests and prose are not findings."""
        lines = [
            "def test_keystore_redaction_in_every_output_path(self):",
            "PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/test.py tooling bench hub models",
            "see plans/deferred/ADD_15_PROGRAMMER_LOCALES.md and docs/deferred/l10n/PLAN_MT_GAP_FILL",
            "https://huggingface.co/tencent/Hy-MT2-7B/blob/main/LICENSE",
            "commit " + "0123456789abcdef" * 4,
            "password = input()",
            "token = get_key(engine_id)",
            "The skeleton key opened the door.",
        ]
        for line in lines:
            self.assertEqual(shapes.scan_line(line, 1), [], line)

    def test_allow_marker(self):
        """A line with the allow marker is skipped."""
        key = fixtures()["openai"]
        self.assertEqual(shapes.scan_line(f'"{key}"  # {shapes.ALLOW_MARKER}', 1), [])

    def test_looks_like_key(self):
        """looks_like_key flags keys and passes engine names."""
        self.assertTrue(shapes.looks_like_key(fixtures()["anthropic"]))
        for name in ("deepl", "openai", "anthropic", "hy-mt2-7b", "index-translate-9b"):
            self.assertFalse(shapes.looks_like_key(name), name)


class GuardTests(unittest.TestCase):
    """The hook script blocks a fixture key, passes a normal file, and never prints the key."""

    def setUp(self):
        """A temp folder with one leaking file and one clean file."""
        self._tmp = tempfile.TemporaryDirectory(prefix="hub_secret_guard_")
        root = Path(self._tmp.name)
        self.key = fixtures()["anthropic"]
        self.leak = root / "config.py"
        self.leak.write_text(f'ENGINE = "anthropic"\nAPI = "{self.key}"\n', encoding="utf-8")
        self.clean = root / "notes.md"
        self.clean.write_text("# Notes\n\nRun `scripts/translate.py keys set deepl` to store a key.\n", encoding="utf-8")
        self.binary = root / "blob.bin"
        self.binary.write_bytes(b"\0" + self.key.encode())

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def run_guard(self, paths):
        """Run main() on *paths*; return (exit code, stderr text)."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = secret_guard.main([str(p) for p in paths])
        return code, err.getvalue()

    def test_leak_blocked_without_echo(self):
        """A staged fixture key exits 2 and the report names line and kind, not the key."""
        code, err = self.run_guard([self.leak, self.clean])
        self.assertEqual(code, 2)
        self.assertIn("config.py:2:8: provider (anthropic)", err)
        self.assertNotIn(self.key, err)
        self.assertNotIn(self.key[:12], err)

    def test_clean_and_binary_pass(self):
        """A normal file and a binary file pass; a missing path is skipped."""
        code, err = self.run_guard([self.clean, self.binary, Path(self._tmp.name) / "gone.txt"])
        self.assertEqual((code, err), (0, ""))

    def test_lock_file_integrity_lines_exempt_and_nothing_else(self):
        """WS13: npm integrity hashes in package-lock.json pass; a key in the same file, or the same line elsewhere, is caught."""
        root = Path(self._tmp.name)
        # A real lock-file line (a public package hash): the shape the scanner flagged before the exemption.
        real = (_hub_env.REPO / "extension" / "package-lock.json").read_text(encoding="utf-8").splitlines()
        line = next(x for x in real if '"integrity": "sha512-' in x) + "\n"
        lock = root / "package-lock.json"
        lock.write_text('{\n  "packages": {\n' + line + "  }\n}\n", encoding="utf-8")
        self.assertEqual(self.run_guard([lock]), (0, ""))
        other = root / "notes.json"
        other.write_text(line, encoding="utf-8")
        self.assertEqual(self.run_guard([other])[0], 2)
        leaky = root / "sub" / "package-lock.json"
        leaky.parent.mkdir()
        leaky.write_text(line + f'      "token": "{self.key}",\n', encoding="utf-8")
        code, err = self.run_guard([leaky])
        self.assertEqual(code, 2)
        self.assertIn("package-lock.json:2:", err)
        self.assertNotIn("package-lock.json:1:", err)

    def test_tracked_lock_file_passes(self):
        """The tracked extension lock file passes the scan (the exemption covers all its hashes)."""
        lock = _hub_env.REPO / "extension" / "package-lock.json"
        self.assertTrue(lock.is_file(), lock)
        self.assertEqual(self.run_guard([lock]), (0, ""))

    def test_tracked_hub_files_pass(self):
        """The keystore package, its tests, the keys command and this hook pass their own scan."""
        repo = _hub_env.REPO
        paths = sorted((repo / "scripts" / ".shared" / "hub" / "keystore").glob("*.py"))
        paths += sorted((repo / "scripts" / ".shared" / "hub" / "tests").glob("test_keystore_*.py"))
        # Both files moved under scripts/.shared when scripts/ was reduced to
        # translate.py and build.py.
        named = [repo / "scripts" / ".shared" / "commands" / "cmd_keys.py",
                 repo / "scripts" / ".shared" / "hooks" / "secret_guard.py"]
        # The guard skips a missing path, so a stale path would pass silently:
        # check each named file exists before trusting the clean result.
        for path in named:
            self.assertTrue(path.is_file(), path)
        paths += named
        code, err = self.run_guard(paths)
        self.assertEqual(code, 0, err)


if __name__ == "__main__":
    unittest.main()

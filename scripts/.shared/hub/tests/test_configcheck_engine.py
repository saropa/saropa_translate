"""Engine-setting rules (WS06 task 2): Ollama URL, OLLAMA_HOST scheme, num_ctx, ungated serve or pull.

Why these tests: the audit found every pipeline sets up Ollama differently
(literal URLs, a scheme-less OLLAMA_HOST, num_ctx from unset to 1024) and
three start the daemon or pull a model with no confirmation. Each rule gets
one fixture that triggers it and one that passes.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.configcheck import rules_engine, run  # noqa: E402

FIXTURES = _hub_env.fixture_dir("configcheck") / "engine"


def evidence(rule, case):
    """Evidence strings of *rule* on fixture *case* ("fail" or "pass")."""
    return [f.evidence for f in run(FIXTURES / case, "fixture", rules=[rule])]


class EngineRuleTests(unittest.TestCase):
    """One triggering and one passing fixture per engine rule."""

    def test_hardcoded_url(self):
        """A literal localhost:11434 counts only in a file that never reads OLLAMA_HOST."""
        self.assertEqual(evidence(rules_engine.HARDCODED_URL, "fail"), ["scripts/qwen_engine.py:5"])
        self.assertEqual(evidence(rules_engine.HARDCODED_URL, "pass"), [])

    def test_host_without_scheme(self):
        """OLLAMA_HOST read with no scheme check; the passing file adds http:// when missing."""
        self.assertEqual(evidence(rules_engine.HOST_NO_SCHEME, "fail"), ["scripts/host_engine.py:4"])
        self.assertEqual(evidence(rules_engine.HOST_NO_SCHEME, "pass"), [])

    def test_num_ctx_missing(self):
        """A model request in a file with no num_ctx; host_engine.py sets it and is not reported."""
        self.assertEqual(evidence(rules_engine.NUM_CTX, "fail"), ["scripts/qwen_engine.py:5"])
        self.assertEqual(evidence(rules_engine.NUM_CTX, "pass"), [])

    def test_serve_or_pull_without_gate(self):
        """ollama serve with no prompt is reported; the same call behind input() is not."""
        findings = run(FIXTURES / "fail", "fixture", rules=[rules_engine.SERVE_PULL])
        self.assertEqual([f.evidence for f in findings], ["scripts/qwen_engine.py:9"])
        self.assertIn("ollama serve", findings[0].detail)
        self.assertEqual(evidence(rules_engine.SERVE_PULL, "pass"), [])

    def test_audit_reference_by_project(self):
        """A project named in the audit gets the matching reference; others get None."""
        rule = rules_engine.SERVE_PULL
        named = run(FIXTURES / "fail", "saropa.com", rules=[rule])
        self.assertEqual(named[0].audit_ref, "saropa.com #6")
        self.assertIsNone(run(FIXTURES / "fail", "elsewhere", rules=[rule])[0].audit_ref)


def project(test, tree):
    """Temporary project holding *tree* ({relative path: text}); removed after the test."""
    tmp = tempfile.TemporaryDirectory(prefix="ws06_engine_")
    test.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    for rel_path, text in tree.items():
        (root / rel_path).parent.mkdir(parents=True, exist_ok=True)
        (root / rel_path).write_text(text, encoding="utf-8")
    return root


def serve_pull(root):
    """Evidence of the serve/pull rule on *root*."""
    return [f.evidence for f in run(root, "fixture", rules=[rules_engine.SERVE_PULL])]


class ServePullMatcherTests(unittest.TestCase):
    """Matcher defects of engine.ollama_serve_pull_ungated seen on real projects."""

    def test_docstring_instruction_not_reported(self):
        """contacts semantic_check.py: a docstring telling the owner to run 'ollama pull' is not a run."""
        root = project(self, {"tools/semantic_check.py":
                              '"""Rank pairs.\n\nOwner command (needs `ollama pull bge-m3`):\n  python x.py\n"""\n'
                              'import json\n'})
        self.assertEqual(serve_pull(root), [])

    def test_message_text_not_reported(self):
        """drift and log-capture: an error or hint message naming 'ollama serve' is not a run."""
        root = project(self, {"engine.py": 'def f(exc):\n    return False, f"`ollama serve` failed: {exc}"\n'})
        self.assertEqual(serve_pull(root), [])

    def test_variable_program_reported(self):
        """drift: [ollama_bin, "serve"] starts the daemon and is reported (was missed)."""
        root = project(self, {"engine.py": 'import subprocess\n\n\ndef start(ollama_bin):\n'
                              '    subprocess.Popen([ollama_bin, "serve"])\n'})
        self.assertEqual(serve_pull(root), ["engine.py:5"])

    def test_confirm_word_elsewhere_does_not_excuse(self):
        """saropa.com: a helper named _parent_confirmed_gone in the file no longer skips an ungated pull."""
        root = project(self, {"engine.py":
                              'import subprocess\n\n\ndef _parent_confirmed_gone(pid):\n    return True\n\n\n'
                              'def update(ollama):\n    subprocess.run([ollama, "pull", "qwen"], check=False)\n'})
        self.assertEqual(serve_pull(root), ["engine.py:9"])

    def test_gate_in_same_function_passes(self):
        """A prompt before the call, in the same function, still makes it deliberate."""
        root = project(self, {"engine.py":
                              'import subprocess, sys\n\n\ndef update(ollama):\n'
                              '    if sys.stdin.isatty() and sys.stdin.readline().strip() == "u":\n'
                              '        subprocess.run([ollama, "pull", "qwen"], check=False)\n'})
        self.assertEqual(serve_pull(root), [])

    def test_shell_script_still_reported(self):
        """A bare 'ollama serve' in a shell script runs and is reported; the comment line is not."""
        root = project(self, {"start.sh": "#!/bin/sh\n# then run ollama serve\nollama serve &\n"})
        self.assertEqual(serve_pull(root), ["start.sh:3"])


def num_ctx(root):
    """Evidence of the num_ctx rule on *root*."""
    return [f.evidence for f in run(root, "fixture", rules=[rules_engine.NUM_CTX])]


class NumCtxMatcherTests(unittest.TestCase):
    """Matcher defects of engine.num_ctx_missing seen on real projects."""

    def test_openai_style_url_not_reported(self):
        """drift nl-sql: a setting defaulting to api.openai.com/v1/chat/completions is not an Ollama request."""
        root = project(self, {"src/nl-sql.ts": "const apiUrl = config.get('apiUrl',\n"
                              "  'https://api.openai.com/v1/chat/completions');\n"})
        self.assertEqual(num_ctx(root), [])

    def test_ollama_openai_endpoint_still_reported(self):
        """The same endpoint on the Ollama host, with no num_ctx, still fires."""
        root = project(self, {"scripts/qwen.py": 'import os\nBASE = os.environ.get("OLLAMA_HOST", "")\n'
                              'URL = f"{BASE}/v1/chat/completions"\n'})
        self.assertEqual(num_ctx(root), ["scripts/qwen.py:3"])


class HardcodedUrlScopeTests(unittest.TestCase):
    """Findings of the hub audited on itself: shown text and git-ignored scratch are not connections."""

    def found(self, tree):
        """Evidence of the hard-coded URL rule on a temporary project holding *tree*."""
        tmp = tempfile.TemporaryDirectory(prefix="ws06_engine_")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for rel_path, text in tree.items():
            (root / rel_path).parent.mkdir(parents=True, exist_ok=True)
            (root / rel_path).write_text(text, encoding="utf-8")
        return [f.evidence for f in run(root, "fixture", rules=[rules_engine.HARDCODED_URL])]

    def test_address_only_shown_passes(self):
        """An address placed in an instruction, in a file that never connects."""
        self.assertEqual(self.found({"scripts/steps.py": 'LOCAL_HOST = "127.0.0.1:11434"\n'}), [])

    def test_scheme_less_address_that_connects_is_reported(self):
        """The same constant in a file that sends a request."""
        text = 'H = "127.0.0.1:11434"\nurllib.request.urlopen(base(H))\n'
        self.assertEqual(self.found({"scripts/send.py": text}), ["scripts/send.py:1"])

    def test_client_with_no_scheme_is_reported(self):
        """Dart Uri.http and a Client(...) call connect with "host:port" and no http://."""
        dart = "final u = Uri.http('localhost:11434', '/api/tags');\n"
        self.assertEqual(self.found({"lib/send.dart": dart}), ["lib/send.dart:1"])
        text = 'c = ollama.Client(host="127.0.0.1:11434")\n'
        self.assertEqual(self.found({"scripts/chat.py": text}), ["scripts/chat.py:1"])

    def test_other_client_shapes_are_reported(self):
        """The Ollama library, a host argument and a literal address handed to any client connect."""
        for rel, text in (("scripts/a.py", 'from ollama import Client\nH = "127.0.0.1:11434"\nc = Client(H)\n'),
                          ("lib/b.dart", "final c = OllamaClient(baseUrl: 'localhost:11434');\n"),
                          ("src/c.js", 'const o = new Ollama({ host: "127.0.0.1:11434" });\n'),
                          ("scripts/d.py", 'from ollama import (\n    Client)\n'
                                           'c = Client(timeout=30, host="127.0.0.1:11434")\n')):
            with self.subTest(file=rel):
                self.assertEqual(len(self.found({rel: text})), 1)

    def test_unrelated_client_beside_a_shown_address_passes(self):
        """A language or MCP client in a file that only shows the address does not make it a connection."""
        for text in ('const c = new LanguageClient("id", "Name", server, options);\n'
                     'const hint = "Ollama listens on 127.0.0.1:11434";\n',
                     'const m = new McpClient();\nconst hint = "localhost:11434";\n'):
            with self.subTest(text=text):
                self.assertEqual(self.found({"src/steps.ts": text}), [])

    def test_git_ignored_scratch_passes(self):
        """A research one-off the project ignores is not its pipeline; a tracked path still reports."""
        url = 'U = "http://localhost:11434/api/chat"\n'
        self.assertEqual(self.found({".gitignore": "research/\n", "research/try.py": url, "scripts/e.py": url}),
                         ["scripts/e.py:1"])


if __name__ == "__main__":
    unittest.main()

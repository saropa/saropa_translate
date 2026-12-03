"""Tests for semantic_check pure logic (no Ollama server needed)."""
from __future__ import annotations

import errno
import http.client
import os
import sys
import unittest
import urllib.error
from unittest import mock

# Process-wide cache isolation; must precede every pipeline import
# (see _isolation.py). The tests folder is on sys.path under unittest,
# pytest (conftest.py) and direct script runs.
import _isolation  # noqa: E402,F401
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import semantic_check as sc  # noqa: E402


class TestCosine(unittest.TestCase):
    def test_identical_is_one(self) -> None:
        self.assertAlmostEqual(sc.cosine([1.0, 2.0], [1.0, 2.0]), 1.0)

    def test_orthogonal_is_zero(self) -> None:
        self.assertAlmostEqual(sc.cosine([1.0, 0.0], [0.0, 1.0]), 0.0)

    def test_zero_vector_does_not_raise(self) -> None:
        self.assertEqual(sc.cosine([0.0, 0.0], [1.0, 1.0]), 0.0)


class TestRank(unittest.TestCase):
    def test_lowest_similarity_first(self) -> None:
        pairs = [("a", "good", "gut"), ("b", "bad", "schlecht")]
        # English vectors, then locale vectors: pair a aligned, pair b orthogonal.
        vecs = iter([[[1.0, 0.0], [1.0, 0.0]], [[1.0, 0.0], [0.0, 1.0]]])
        with mock.patch.object(sc, "embed", side_effect=lambda t, m: next(vecs)):
            rows = sc.rank(pairs, "m", 10)
        self.assertEqual([r["key"] for r in rows], ["b", "a"])

    def test_empty_pairs(self) -> None:
        self.assertEqual(sc.rank([], "m", 10), [])



class TestServerDownCause(unittest.TestCase):
    """A stopped Ollama is named for the screens; a busy or erroring server is not. No socket is opened."""

    def reported(self, exc: Exception, answers: bool | None) -> tuple[bool, int]:
        """Whether *exc* is named as a stopped server when a follow-up question gives *answers*, and the asks made."""
        from hub import causes

        ping = mock.Mock(return_value=answers)
        with mock.patch.object(causes, "report") as report, mock.patch.object(causes, "ollama_installed", lambda: True), \
                mock.patch.object(sc, "_server_answers", ping):
            sc._report_server_down(exc)
        if report.called:
            report.assert_called_once_with("ollama_not_running")
        return report.called, ping.call_count

    def test_a_refused_connection_needs_no_second_question(self) -> None:
        self.assertEqual(self.reported(urllib.error.URLError(ConnectionRefusedError()), True), (True, 0))

    def test_other_transport_failures_count_when_nothing_answers(self) -> None:
        for exc in (urllib.error.URLError(ConnectionResetError()), ConnectionResetError(), ConnectionAbortedError(),
                    http.client.RemoteDisconnected("closed"), http.client.IncompleteRead(b""),
                    urllib.error.URLError(OSError(errno.EHOSTUNREACH, "unreachable")),
                    urllib.error.URLError(TimeoutError()), TimeoutError()):
            self.assertEqual(self.reported(exc, False), (True, 1), exc)
            # The same failure from a server that answers, or is only slow, is not a stopped server.
            self.assertEqual(self.reported(exc, True)[0], False, exc)
            self.assertEqual(self.reported(exc, None)[0], False, exc)

    def test_server_errors_and_other_errors_are_never_a_stopped_server(self) -> None:
        for exc in (urllib.error.HTTPError("u", 500, "boom", None, None), ValueError("bad"), RuntimeError("shape"),
                    FileNotFoundError("catalog"), PermissionError("catalog"), urllib.error.URLError("unknown url type")):
            self.assertEqual(self.reported(exc, False), (False, 0), exc)

    def test_the_follow_up_question(self) -> None:
        for raised, expected in ((urllib.error.URLError(ConnectionRefusedError()), False),
                                 (http.client.RemoteDisconnected("closed"), False),
                                 (urllib.error.URLError(TimeoutError()), None), (TimeoutError(), None),
                                 (urllib.error.HTTPError("u", 404, "no", None, None), True),
                                 (http.client.BadStatusLine("x"), True)):
            opener = mock.Mock()
            opener.open.side_effect = raised
            with mock.patch.object(sc.urllib.request, "build_opener", return_value=opener):
                self.assertIs(sc._server_answers(), expected, raised)


if __name__ == "__main__":
    unittest.main()

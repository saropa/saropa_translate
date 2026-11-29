"""Translation memory client, API version 1, against the in-memory fake service (WS12 task 1).

Why these tests: every pipeline and the daemon will reach the translation
memory through ``TmClient``, so its rules are pinned here before the Dart
service exists: exact hits are reused only with a reusable status (plan 7.4
rule 1); a value marked bad is never a hit and is recognized as bad (rule
5); sharing ``off`` keeps hits to the asking project (rule 6, D21); a put is
idempotent by value hash; bad requests fail before anything is sent; and an
answer that breaks the rules raises instead of being used (invariant 3).
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402

from _tmclient_fake import FakeTmService, fail, ok, sha  # noqa: E402

from hub.memory import tm_client as tc  # noqa: E402
from hub.memory import tm_settings  # noqa: E402

SOURCE = "{count} selected"


def put_request(value: str = "{count} ausgewählt", *, status: str = "validated", project: str = "app_a",
                key: str = "selected", locale: str = "de") -> tc.PutRequest:
    """A valid put for the fixed source string."""
    return tc.PutRequest(source_text=SOURCE, context_key="default", locale=locale, value=value, status=status,
                         project=project, resource="lib/l10n/app_en.arb", key=key, validator_version="3",
                         actor="pipeline", engine="fake-engine", model="fake-model", prompt_version="p1")


class _Client(unittest.TestCase):
    """A client over a fresh fake service."""

    def setUp(self):
        """New memory for every test."""
        self.service = FakeTmService()
        self.client = tc.TmClient(self.service)

    def lookup(self, *, project: str = "app_a", share: str = "exact", locale: str = "de") -> tc.Lookup:
        """Look up the fixed source string."""
        return self.client.lookup(tc.source_hash(SOURCE), "default", locale, project=project, share=share)


class RoundTripTests(_Client):
    """put then lookup, as the pipeline will use them."""

    def test_miss_then_hit(self):
        """No row: no hit. After a validated put: the same value comes back."""
        self.assertIsNone(self.lookup().hit)
        result = self.client.put(put_request())
        self.assertTrue(result.created)
        hit = self.lookup().hit
        self.assertEqual(hit.value, "{count} ausgewählt")
        self.assertEqual(hit.id, result.id)
        self.assertEqual(hit.status, "validated")

    def test_put_sends_both_hashes(self):
        """The service gets the source and value hashes to re-check (plan 7.2 schema guard)."""
        self.client.put(put_request())
        name, payload = self.service.calls[-1]
        self.assertEqual(name, "put")
        self.assertEqual(payload["source_sha256"], sha(SOURCE))
        self.assertEqual(payload["value_sha256"], sha("{count} ausgewählt"))

    def test_same_value_twice_creates_nothing(self):
        """Idempotent by value hash (plan 7.6 import rule), so repeated runs add no rows."""
        first = self.client.put(put_request())
        second = self.client.put(put_request())
        self.assertFalse(second.created)
        self.assertEqual(first.id, second.id)
        self.assertEqual(len(self.service.rows), 1)

    def test_new_value_supersedes(self):
        """A corrected value replaces the current row and names it."""
        first = self.client.put(put_request())
        second = self.client.put(put_request("{count} gewählt"))
        self.assertEqual(second.supersedes_id, first.id)
        self.assertEqual(self.lookup().hit.value, "{count} gewählt")

    def test_machine_status_is_not_a_hit(self):
        """Plan 7.4 rule 1: only validated, reviewed and manual rows are reused."""
        self.client.put(put_request(status="machine"))
        self.assertIsNone(self.lookup().hit)

    def test_protected_row_refused_with_code(self):
        """A reviewed row is never replaced by a machine value; the refusal carries its code."""
        self.client.put(put_request(status="reviewed"))
        with self.assertRaises(tc.TmRefused) as caught:
            self.client.put(put_request("{count} anders", status="machine"))
        self.assertEqual(caught.exception.code, "protected")


class SharingTests(_Client):
    """Cross-project reuse (D21 default: share exact hits)."""

    def test_exact_shares_across_projects(self):
        """Default mode: another project's validated row is a hit."""
        self.client.put(put_request(project="app_a"))
        self.assertIsNotNone(self.lookup(project="app_b").hit)

    def test_off_keeps_to_own_rows(self):
        """Mode off: no hit from another project, still a hit from its own."""
        self.client.put(put_request(project="app_a"))
        self.assertIsNone(self.lookup(project="app_b", share="off").hit)
        self.assertIsNotNone(self.lookup(project="app_a", share="off").hit)

    def test_mode_comes_from_settings(self):
        """The caller passes tm_settings.reuse_mode for the project and locale."""
        project_tm = {"share": "exact", "locales": {"ja": "off"}}
        self.assertEqual(tm_settings.reuse_mode(project_tm, "ja"), "off")
        self.assertEqual(tm_settings.reuse_mode(project_tm, "de"), "exact")
        self.client.put(put_request(project="app_a", locale="ja", value="{count} 件選択"))
        hit = self.client.lookup(tc.source_hash(SOURCE), "default", "ja", project="app_b",
                                 share=tm_settings.reuse_mode(project_tm, "ja")).hit
        self.assertIsNone(hit)

    def test_hit_from_other_project_while_off_is_refused(self):
        """Defense in depth: a service that ignores ``off`` is caught by the client."""
        self.client.put(put_request(project="app_a"))
        row = dict(self.service.rows[0])
        self.service.override["lookup"] = ok({"hit": row, "bad_value_hashes": []})
        with self.assertRaises(tc.TmProtocolError):
            self.lookup(project="app_b", share="off")


class BadTests(_Client):
    """Negative memory (plan 7.4 rule 5, plan 7.5)."""

    def test_bad_row_is_never_a_hit_and_is_recognized(self):
        """After mark_bad: no hit, and the same model output is known as bad."""
        put = self.client.put(put_request())
        marked = self.client.mark_bad(put.id, "wrong plural", actor="reviewer")
        self.assertEqual(marked.affected_usages, 1)
        found = self.lookup()
        self.assertIsNone(found.hit)
        self.assertTrue(found.is_bad("{count} ausgewählt"))
        self.assertFalse(found.is_bad("{count} gewählt"))

    def test_bad_value_cannot_come_back(self):
        """The service refuses to store a value that is marked bad."""
        put = self.client.put(put_request())
        self.client.mark_bad(put.id, "wrong", actor="reviewer")
        with self.assertRaises(tc.TmRefused) as caught:
            self.client.put(put_request())
        self.assertEqual(caught.exception.code, "value_marked_bad")

    def test_affected_usages_counts_every_project(self):
        """Fix propagation needs every usage that holds the value (plan 7.5)."""
        put = self.client.put(put_request(project="app_a"))
        self.client.put(put_request(project="app_b"))
        self.client.put(put_request(project="app_c", key="other_key"))
        self.assertEqual(self.client.mark_bad(put.id, "wrong", actor="reviewer").affected_usages, 3)

    def test_usages_list(self):
        """usages returns project, file and key for each user of a source."""
        self.client.put(put_request(project="app_a"))
        self.client.put(put_request(project="app_b"))
        source_id = self.service.sources[sha(SOURCE)]
        rows = self.client.usages(source_id)
        self.assertEqual(sorted(u.project for u in rows), ["app_a", "app_b"])
        self.assertTrue(all(u.active and u.locale_values == {"de": sha("{count} ausgewählt")} for u in rows))


class RequestCheckTests(_Client):
    """Bad input fails before anything reaches the service."""

    def assert_refused_before_sending(self, call):
        """*call* raises TmBadRequest and the service saw nothing."""
        with self.assertRaises(tc.TmBadRequest):
            call()
        self.assertEqual(self.service.calls, [])

    def test_lookup_checks(self):
        """Hash form, locale tag, US English source, empty context, unknown mode."""
        good = tc.source_hash(SOURCE)
        self.assert_refused_before_sending(lambda: self.client.lookup("abc", "default", "de", project="a"))
        self.assert_refused_before_sending(lambda: self.client.lookup(good, "default", "de!", project="a"))
        self.assert_refused_before_sending(lambda: self.client.lookup(good, "default", "en", project="a"))
        self.assert_refused_before_sending(lambda: self.client.lookup(good, " ", "de", project="a"))
        self.assert_refused_before_sending(lambda: self.client.lookup(good, "default", "de", project="a",
                                                                      share="fuzzy"))

    def test_put_checks(self):
        """bad and parked never go through put; empty values and missing validator version are refused."""
        for status in ("bad", "parked", "approved"):
            self.assert_refused_before_sending(lambda s=status: self.client.put(put_request(status=s)))
        self.assert_refused_before_sending(lambda: self.client.put(put_request(value="")))
        request = put_request()
        broken = tc.PutRequest(**{**request.__dict__, "validator_version": ""})
        self.assert_refused_before_sending(lambda: self.client.put(broken))
        self.assert_refused_before_sending(lambda: self.client.put({"value": "x"}))

    def test_mark_bad_and_usages_checks(self):
        """Ids are short tokens; a reason and an actor are required."""
        self.assert_refused_before_sending(lambda: self.client.mark_bad("../x", "r", actor="reviewer"))
        self.assert_refused_before_sending(lambda: self.client.mark_bad("t1", "", actor="reviewer"))
        self.assert_refused_before_sending(lambda: self.client.mark_bad("t1", "r", actor=""))
        self.assert_refused_before_sending(lambda: self.client.usages("a b"))

    def test_export_folder_checks(self):
        """The export goes to an absolute folder outside the hub repository (plan 7.6)."""
        self.assert_refused_before_sending(lambda: self.client.export("relative/folder"))
        self.assert_refused_before_sending(lambda: self.client.export(tm_settings.HUB_REPO / "export"))

    def test_export_ok(self):
        """A folder outside the repository is passed through; the answer lists relative files."""
        self.client.put(put_request())
        out = tm_settings.HUB_REPO.parent / "saropa_translate_data"
        result = self.client.export(out)
        self.assertEqual(result.files, ("de.jsonl",))
        self.assertEqual(result.rows, 1)
        self.assertEqual(self.service.calls[-1], ("export", {"out_dir": str(out)}))


class AnswerCheckTests(_Client):
    """Answers that break API version 1 or the reuse rules raise; nothing is used."""

    def hit_row(self, **changes) -> dict:
        """A stored row, changed."""
        self.client.put(put_request())
        return {**self.service._public(self.service.rows[0]), **changes}

    def assert_protocol_error(self, call, answer):
        """With *answer* for the call, *call* raises TmProtocolError."""
        self.service.override[call[0]] = answer
        with self.assertRaises(tc.TmProtocolError):
            call[1]()

    def test_hit_with_unreusable_status(self):
        """A machine row returned as a hit is refused."""
        self.assert_protocol_error(("lookup", self.lookup),
                                   ok({"hit": self.hit_row(status="machine"), "bad_value_hashes": []}))

    def test_hit_whose_value_does_not_match_its_hash(self):
        """Altered text in transit is caught by the hash."""
        self.assert_protocol_error(("lookup", self.lookup),
                                   ok({"hit": self.hit_row(value="changed"), "bad_value_hashes": []}))

    def test_hit_for_another_locale(self):
        """A hit must answer the locale and context asked for."""
        self.assert_protocol_error(("lookup", self.lookup), ok({"hit": self.hit_row(locale="fr"),
                                                                "bad_value_hashes": []}))

    def test_hit_that_is_marked_bad(self):
        """A hit whose value is in the bad list breaks rule 5."""
        row = self.hit_row()
        self.assert_protocol_error(("lookup", self.lookup),
                                   ok({"hit": row, "bad_value_hashes": [row["value_sha256"]]}))

    def test_malformed_envelopes(self):
        """Not JSON, no ok flag, an error without a code, success with an error status."""
        for answer in ((200, b"not json"), (200, b"{}"), (500, b'{"ok": false, "error": {}}'),
                       (500, b'{"ok": true, "result": {}}')):
            self.assert_protocol_error(("lookup", self.lookup), answer)

    def test_negative_count(self):
        """Counts are whole numbers of at least 0."""
        self.assert_protocol_error(("mark_bad", lambda: self.client.mark_bad("t1", "r", actor="reviewer")),
                                   ok({"id": "t1", "affected_usages": -1}))

    def test_export_file_outside_folder(self):
        """An export answer naming a path outside the folder is refused."""
        out = tm_settings.HUB_REPO.parent / "data"
        self.assert_protocol_error(("export", lambda: self.client.export(out)),
                                   ok({"files": ["../evil.jsonl"], "rows": 1}))

    def test_refusal_keeps_code(self):
        """An error envelope becomes TmRefused with the service's code."""
        self.service.override["usages"] = fail(503, "database_refused", "quick_check failed")
        with self.assertRaises(tc.TmRefused) as caught:
            self.client.usages("s1")
        self.assertEqual(caught.exception.code, "database_refused")


class HealthTests(_Client):
    """health and API version agreement."""

    def test_health(self):
        """The fake answers version 1 with a ready database."""
        health = self.client.health()
        self.assertEqual(health.api, 1)
        self.assertEqual(health.schema_version, 1)
        self.assertTrue(health.writes_allowed)

    def test_other_api_version_is_unavailable(self):
        """A service speaking another API version is not used."""
        self.service.override["health"] = ok({"api": 2, "service_version": "x", "schema_version": 1,
                                              "database_state": "ready", "writes_allowed": True})
        with self.assertRaises(tc.TmUnavailable):
            self.client.health()


if __name__ == "__main__":
    unittest.main()

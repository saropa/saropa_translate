"""The rating metric in the quality store: formula, minimum-sample rule, null value and note lines.

Records are validated in memory; no store file is touched.
"""
import _isolation  # noqa: F401  (must be first: temp settings, no network, hub env)

import unittest

from hub.models import model_quality


def record(**overrides) -> dict:
    """One valid rating record (47 of 50 passed, 9.4); tests override the field under test."""
    base = {"schema": "quality.v1", "test_id": "t-rating", "test_date": "2026-12-20", "domain": "fixture strings",
            "model_id": "qwen3.5", "locale": "de", "metric": "rating_out_of_10", "judge": "automatic checks",
            "source": "measured", "numerator": 47, "denominator": 50, "value": 9.4}
    base.update(overrides)
    return base


class RatingRecordTests(unittest.TestCase):
    """validate_record on rating records."""

    def test_valid_record(self):
        """A rating equal to the formula is accepted."""
        self.assertEqual(model_quality.validate_record(record()), [])

    def test_value_must_follow_the_formula(self):
        """A value the counts do not give is refused."""
        self.assertTrue(model_quality.validate_record(record(value=9.9)))

    def test_under_minimum_value_must_be_null(self):
        """Below 40 tested strings the value is null: a number is refused, null is accepted."""
        self.assertEqual(model_quality.validate_record(record(numerator=9, denominator=10, value=None)), [])
        self.assertTrue(model_quality.validate_record(record(numerator=9, denominator=10, value=9.0)))

    def test_value_required_from_the_minimum(self):
        """At 40 tested strings a null value is refused."""
        self.assertTrue(model_quality.validate_record(record(numerator=40, denominator=40, value=None)))

    def test_no_sample_is_refused(self):
        """A measured rating without a sample size is not a measured record."""
        self.assertTrue(model_quality.validate_record(record(denominator=0, numerator=0, value=None)))

    def test_passed_cannot_exceed_tested(self):
        """Numerator above denominator is refused."""
        self.assertTrue(model_quality.validate_record(record(numerator=51)))

    def test_note_lines_shape(self):
        """note_lines is a list of {key, params, text}; anything else is refused."""
        good = [{"key": "bench.rating.scope", "params": {}, "text": "The score measures structure."}]
        self.assertEqual(model_quality.validate_record(record(note_lines=good)), [])
        self.assertTrue(model_quality.validate_record(record(note_lines=["text"])))
        self.assertTrue(model_quality.validate_record(record(note_lines=[{"key": "k", "text": "t"}])))

    def test_vendor_record_cannot_carry_the_rating(self):
        """A vendor figure never counts as measured: vendor records have no counts, so a counted rating is refused."""
        problems = model_quality.validate_record(record(source="vendor", source_ref="card", value=9.4))
        self.assertTrue(problems)


if __name__ == "__main__":
    unittest.main()

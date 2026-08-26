#!/usr/bin/env python3
"""Unit tests for :mod:`normalize`.

Run with::

    uv run python -m unittest test_normalize -v
"""

from __future__ import annotations

import unittest

from convert import parse_vertical, vertical_to_horizontal
from normalize import REVIEW_TAG, normalize_cell


class TestFormattingFixes(unittest.TestCase):
    """Formatting defects are repaired without changing labels."""

    def test_literal_newline_expanded(self) -> None:
        raw = "a\\tO\\nb\\tB-PER"  # literal \t and \n escapes
        clean, counts = normalize_cell(raw)
        self.assertEqual(counts["literal_newline"], 1)
        self.assertEqual(parse_vertical(clean), [[("a", "O"), ("b", "B-PER")]])

    def test_space_separated_line(self) -> None:
        raw = "Barack B-PER Obama I-PER visited O"
        clean, _ = normalize_cell(raw)
        self.assertEqual(
            parse_vertical(clean),
            [[("Barack", "B-PER"), ("Obama", "I-PER"), ("visited", "O")]],
        )

    def test_multiword_token_split_keeps_iob(self) -> None:
        # An O token split by a space becomes two O tokens.
        clean, counts = normalize_cell("کلی دی\tO")
        self.assertEqual(counts["multiword_split"], 1)
        self.assertEqual(parse_vertical(clean), [[("کلی", "O"), ("دی", "O")]])

    def test_multiword_entity_split_continues_span(self) -> None:
        # A B-PER token split by a space becomes B-PER + I-PER.
        clean, _ = normalize_cell("New York\tB-LOC")
        self.assertEqual(parse_vertical(clean), [[("New", "B-LOC"), ("York", "I-LOC")]])


class TestLabelGapsAreFlaggedNotGuessed(unittest.TestCase):
    """Tokens with no tag are flagged with the sentinel, never set to O."""

    def test_bare_token_gets_sentinel(self) -> None:
        clean, counts = normalize_cell("the\tO\nقیلماق\ncat\tO")
        self.assertEqual(counts["tagless_token"], 1)
        parsed = parse_vertical(clean)
        self.assertEqual(parsed, [[("the", "O"), ("قیلماق", REVIEW_TAG), ("cat", "O")]])
        # Crucially: not silently 'O'.
        self.assertNotEqual(parsed[0][1][1], "O")

    def test_sentinel_survives_to_horizontal(self) -> None:
        clean, _ = normalize_cell("قیلماق")
        horizontal = vertical_to_horizontal(clean)
        self.assertIn(f"/{REVIEW_TAG}", horizontal)


class TestSentenceBoundaries(unittest.TestCase):
    """Blank-line sentence boundaries are preserved through normalization."""

    def test_two_sentences(self) -> None:
        clean, _ = normalize_cell("a\tO\nb\tO\n\nc\tO\nd\tB-PER")
        self.assertEqual(
            parse_vertical(clean),
            [[("a", "O"), ("b", "O")], [("c", "O"), ("d", "B-PER")]],
        )


class TestProducesStrictValidOutput(unittest.TestCase):
    """Normalized output always converts cleanly with the strict converter."""

    def test_messy_input_becomes_convertible(self) -> None:
        raw = "Ali B-PER ve O Veli\nstray\tO\n\nمقدمة\tO"
        clean, _ = normalize_cell(raw)
        # Must not raise:
        horizontal = vertical_to_horizontal(clean)
        self.assertTrue(horizontal.endswith("\n"))


if __name__ == "__main__":
    unittest.main(verbosity=2)

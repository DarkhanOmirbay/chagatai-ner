#!/usr/bin/env python3
"""Unit tests for :mod:`convert`.

Run with::

    uv run python -m unittest test_convert -v
    uv run python test_convert.py
"""

from __future__ import annotations

import unittest

import convert
from convert import (
    FormatError,
    horizontal_to_vertical,
    parse_horizontal,
    parse_vertical,
    to_horizontal,
    to_vertical,
    vertical_to_horizontal,
)


class TestSimpleSentence(unittest.TestCase):
    """A single sentence converts both ways."""

    VERTICAL = "the\tO\ncat\tO\nsat\tO\n"
    HORIZONTAL = "the/O cat/O sat/O\n"

    def test_vertical_to_horizontal(self) -> None:
        self.assertEqual(vertical_to_horizontal(self.VERTICAL), self.HORIZONTAL)

    def test_horizontal_to_vertical(self) -> None:
        self.assertEqual(horizontal_to_vertical(self.HORIZONTAL), self.VERTICAL)


class TestMultipleSentences(unittest.TestCase):
    """Sentence boundaries are preserved across the round trip."""

    VERTICAL = "the\tO\ncat\tO\n\nthe\tO\ndog\tO\n"
    HORIZONTAL = "the/O cat/O\nthe/O dog/O\n"

    def test_vertical_to_horizontal(self) -> None:
        self.assertEqual(vertical_to_horizontal(self.VERTICAL), self.HORIZONTAL)

    def test_horizontal_to_vertical(self) -> None:
        self.assertEqual(horizontal_to_vertical(self.HORIZONTAL), self.VERTICAL)

    def test_sentence_count(self) -> None:
        self.assertEqual(len(parse_vertical(self.VERTICAL)), 2)
        self.assertEqual(len(parse_horizontal(self.HORIZONTAL)), 2)


class TestArabicText(unittest.TestCase):
    """UTF-8 Arabic (right-to-left) text is handled correctly."""

    VERTICAL = (
        "هذه\tO\nمقدمة\tO\nالكتاب\tO\n\n"
        "بسم\tO\nالله\tB-PER\nالرحمن\tI-PER\nالرحيم\tI-PER\n"
    )
    HORIZONTAL = "هذه/O مقدمة/O الكتاب/O\nبسم/O الله/B-PER الرحمن/I-PER الرحيم/I-PER\n"

    def test_vertical_to_horizontal(self) -> None:
        self.assertEqual(vertical_to_horizontal(self.VERTICAL), self.HORIZONTAL)

    def test_horizontal_to_vertical(self) -> None:
        self.assertEqual(horizontal_to_vertical(self.HORIZONTAL), self.VERTICAL)


class TestNerTags(unittest.TestCase):
    """B-, I-, and O tags survive conversion."""

    VERTICAL = (
        "Barack\tB-PER\nObama\tI-PER\nvisited\tO\nAlmaty\tB-LOC\n"
    )

    def test_tags_preserved(self) -> None:
        sentences = parse_vertical(self.VERTICAL)
        tags = [tag for token, tag in sentences[0]]
        self.assertEqual(tags, ["B-PER", "I-PER", "O", "B-LOC"])

    def test_round_trip(self) -> None:
        self.assertEqual(
            horizontal_to_vertical(vertical_to_horizontal(self.VERTICAL)),
            self.VERTICAL,
        )


class TestPunctuationTokens(unittest.TestCase):
    """Tokens may contain punctuation, including a slash."""

    def test_slash_in_token(self) -> None:
        # The tag is taken after the LAST slash.
        sentence = parse_horizontal("and/or/O\n")[0]
        self.assertEqual(sentence, [("and/or", "O")])

    def test_slash_token_round_trip(self) -> None:
        vertical = "and/or\tO\n.\tO\n"
        self.assertEqual(
            horizontal_to_vertical(vertical_to_horizontal(vertical)),
            vertical,
        )

    def test_common_punctuation(self) -> None:
        vertical = ".\tO\n,\tO\n«\tO\n»\tO\n(۱)\tO\n"
        self.assertEqual(
            horizontal_to_vertical(vertical_to_horizontal(vertical)),
            vertical,
        )


class TestRoundTrip(unittest.TestCase):
    """Round-trip conversion reproduces the canonical original exactly."""

    CANONICAL_VERTICAL = (
        "هذه\tO\nمقدمة\tO\nالكتاب\tO\n\n"
        "Barack\tB-PER\nObama\tI-PER\nкелді\tO\n\n"
        "Ali\tB-PER\nve\tO\nVeli\tB-PER\n"
    )

    def test_vertical_horizontal_vertical(self) -> None:
        once = vertical_to_horizontal(self.CANONICAL_VERTICAL)
        back = horizontal_to_vertical(once)
        self.assertEqual(back, self.CANONICAL_VERTICAL)

    def test_horizontal_vertical_horizontal(self) -> None:
        horizontal = "هذه/O مقدمة/O\nBarack/B-PER Obama/I-PER\n"
        once = horizontal_to_vertical(horizontal)
        back = vertical_to_horizontal(once)
        self.assertEqual(back, horizontal)

    def test_idempotent_renderers(self) -> None:
        sentences = parse_vertical(self.CANONICAL_VERTICAL)
        self.assertEqual(to_vertical(sentences), self.CANONICAL_VERTICAL)
        self.assertEqual(
            parse_horizontal(to_horizontal(sentences)), sentences
        )


class TestValidationErrors(unittest.TestCase):
    """Malformed input raises FormatError with the correct line number."""

    def test_vertical_missing_tab(self) -> None:
        text = "ok\tO\nbadline\nmore\tO\n"
        with self.assertRaises(FormatError) as ctx:
            parse_vertical(text)
        self.assertIn("Line 2", str(ctx.exception))

    def test_vertical_extra_column(self) -> None:
        text = "tok\tB-PER\textra\n"
        with self.assertRaises(FormatError) as ctx:
            parse_vertical(text)
        self.assertIn("Line 1", str(ctx.exception))

    def test_vertical_empty_tag(self) -> None:
        text = "tok\t\n"
        with self.assertRaises(FormatError) as ctx:
            parse_vertical(text)
        self.assertIn("Line 1", str(ctx.exception))

    def test_horizontal_missing_slash(self) -> None:
        text = "good/O bad here/O\n"
        with self.assertRaises(FormatError) as ctx:
            parse_horizontal(text)
        self.assertIn("Line 1", str(ctx.exception))

    def test_horizontal_missing_slash_line_number(self) -> None:
        text = "good/O\nstill/O fine/O\nbroken\n"
        with self.assertRaises(FormatError) as ctx:
            parse_horizontal(text)
        self.assertIn("Line 3", str(ctx.exception))

    def test_horizontal_empty_token(self) -> None:
        text = "/O\n"
        with self.assertRaises(FormatError) as ctx:
            parse_horizontal(text)
        self.assertIn("Line 1", str(ctx.exception))

    def test_token_with_space_cannot_go_horizontal(self) -> None:
        # A space inside a token is legal in vertical form but cannot be
        # represented in the space-delimited horizontal form.
        vertical = "two words\tO\n"
        with self.assertRaises(FormatError):
            vertical_to_horizontal(vertical)


class TestCli(unittest.TestCase):
    """End-to-end CLI behaviour via the in-process main()."""

    def _write(self, name: str, text: str) -> str:
        import os
        import tempfile

        path = os.path.join(self._dir.name, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def setUp(self) -> None:
        import tempfile

        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)

    def test_round_trip_via_cli(self) -> None:
        import os

        original = "هذه\tO\nمقدمة\tO\n\nbsm\tB-PER\nAllah\tI-PER\n"
        src = self._write("in.txt", original)
        mid = os.path.join(self._dir.name, "mid.txt")
        out = os.path.join(self._dir.name, "out.txt")

        self.assertEqual(
            convert.main(["vertical_to_horizontal", src, mid]), 0
        )
        self.assertEqual(
            convert.main(["horizontal_to_vertical", mid, out]), 0
        )
        with open(out, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), original)

    def test_cli_format_error_returns_1(self) -> None:
        import os

        src = self._write("bad.txt", "ok\tO\nbroken\n")
        out = os.path.join(self._dir.name, "out.txt")
        self.assertEqual(
            convert.main(["vertical_to_horizontal", src, out]), 1
        )

    def test_cli_missing_input_returns_2(self) -> None:
        import os

        missing = os.path.join(self._dir.name, "nope.txt")
        out = os.path.join(self._dir.name, "out.txt")
        self.assertEqual(
            convert.main(["vertical_to_horizontal", missing, out]), 2
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

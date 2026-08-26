#!/usr/bin/env python3
"""Unit tests for the Arabic Presentation Forms normalization utilities.

Run with::

    uv run python -m unittest test_normalization -v
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import openpyxl

import analyze_presentation_forms as analyzer
import normalize_dataset as nd


class TestSpecExamples(unittest.TestCase):
    """The exact before/after pairs given in the task description."""

    def test_single_character_mappings(self):
        # U+FEEB HEH INITIAL FORM -> U+0647 HEH, etc.
        self.assertEqual(nd.normalize_text("ﻫ"), "ه")  # ﻫ -> ه
        self.assertEqual(nd.normalize_text("ﻳ"), "ي")  # ﻳ -> ي
        self.assertEqual(nd.normalize_text("ﺪ"), "د")  # ﺪ -> د

    def test_word_maps_to_base_letters_with_no_residual(self):
        # ﻳﻮرﺗﺪه written with presentation forms -> base Arabic letters.
        word = "ﻳﻮرﺗﺪﻪ"
        normalized = nd.normalize_text(word)
        self.assertEqual(normalized, "يورتده")
        self.assertEqual(nd.verify_no_presentation_forms(normalized), [])

    def test_real_dataset_gloss(self):
        # The actual gloss found in processed_results.xlsx (row Num=92).
        before = "(ﻪﺑﺮﺎﺣﻣ)"
        after = nd.normalize_text(before)
        self.assertEqual(after, "(هبراحم)")
        self.assertEqual(nd.find_presentation_forms(after), {})


class TestIsPresentationForm(unittest.TestCase):
    """Range boundary behaviour of the detector predicate."""

    def test_in_range(self):
        for cp in (0xFB50, 0xFDFF, 0xFE70, 0xFEFF, 0xFEEA, 0xFEF3):
            self.assertTrue(nd.is_presentation_form(chr(cp)), hex(cp))

    def test_out_of_range(self):
        for cp in (0x0647, 0x064A, 0xFB4F, 0xFE00, 0xFE6F, 0xFF00, ord("a")):
            self.assertFalse(nd.is_presentation_form(chr(cp)), hex(cp))


class TestDetection(unittest.TestCase):
    """find_presentation_forms / analyze_text frequency and examples."""

    def test_find_counts(self):
        text = "ab ﻪ cd ﻪ ﻳ"
        counts = nd.find_presentation_forms(text)
        self.assertEqual(counts["ﻪ"], 2)
        self.assertEqual(counts["ﻳ"], 1)
        self.assertEqual(sum(counts.values()), 3)

    def test_analyze_text_examples(self):
        text = "clean (ﻪx) more (ﻪy)"
        stats = nd.analyze_text(text, max_examples=5)
        self.assertEqual(len(stats), 1)
        stat = stats[0]
        self.assertEqual(stat.codepoint, "U+FEEA")
        self.assertEqual(stat.name, "ARABIC LETTER HEH FINAL FORM")
        self.assertEqual(stat.count, 2)
        self.assertCountEqual(stat.examples, ["(ﻪx)", "(ﻪy)"])

    def test_no_presentation_forms(self):
        self.assertEqual(nd.find_presentation_forms("plain ascii"), {})
        self.assertEqual(nd.analyze_text("plain ascii"), [])


class TestInvariants(unittest.TestCase):
    """NFKC idempotency and the post-normalization clean invariant."""

    def setUp(self):
        self.samples = [
            "ﻳﻮرﺗﺪﻪ",
            "Кириллица mixed (ﻪﺑ)",
            "no forms here",
        ]

    def test_idempotent(self):
        for s in self.samples:
            once = nd.normalize_text(s)
            self.assertEqual(nd.normalize_text(once), once)

    def test_post_normalization_clean(self):
        for s in self.samples:
            self.assertEqual(
                nd.verify_no_presentation_forms(nd.normalize_text(s)), []
            )


class TestTokenCounting(unittest.TestCase):
    """Whitespace token diff helpers."""

    def test_count_modified_tokens(self):
        before = "alpha ﻪbeta gamma"
        after = nd.normalize_text(before)
        self.assertEqual(nd.count_modified_tokens(before, after), 1)

    def test_changed_tokens_pairs(self):
        before = "x ﻪy z"
        after = nd.normalize_text(before)
        pairs = nd.changed_tokens(before, after)
        self.assertEqual(pairs, [("ﻪy", "هy")])

    def test_unchanged_text_has_no_modified_tokens(self):
        text = "already clean"
        self.assertEqual(nd.count_modified_tokens(text, text), 0)
        self.assertEqual(nd.changed_tokens(text, text), [])


class TestWorkbookNormalization(unittest.TestCase):
    """End-to-end xlsx normalization on a temporary workbook."""

    def _make_workbook(self, path: Path) -> None:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Sheet1"
        ws.append(["Num", "Transcript", "Note"])
        ws.append([1, "clean text", "ascii note"])
        # Presentation forms embedded in an otherwise-Cyrillic cell.
        ws.append([2, "Кириллица (ﻪﺑﺮ)", "Привет"])
        wb.save(path)

    def test_normalize_workbook(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.xlsx"
            dst = Path(tmp) / "out.xlsx"
            self._make_workbook(src)

            result = nd.normalize_workbook(src, dst)

            self.assertEqual(result.units_modified, 1)
            self.assertTrue(result.is_clean)
            self.assertEqual(result.detector.total, 3)

            wb = openpyxl.load_workbook(dst)
            ws = wb.active
            # Arabic cell normalized, no residual forms.
            self.assertEqual(ws.cell(row=3, column=2).value, "Кириллица (هبر)")
            self.assertEqual(
                nd.verify_no_presentation_forms(ws.cell(row=3, column=2).value), []
            )
            # Untouched cells are byte-identical.
            self.assertEqual(ws.cell(row=2, column=2).value, "clean text")
            self.assertEqual(ws.cell(row=3, column=3).value, "Привет")

    def test_columns_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.xlsx"
            dst = Path(tmp) / "out.xlsx"
            self._make_workbook(src)
            # Restrict to a column that does NOT contain the forms.
            result = nd.normalize_workbook(src, dst, columns=["Note"])
            self.assertEqual(result.units_modified, 0)
            wb = openpyxl.load_workbook(dst)
            # The Transcript form survives because it was out of scope.
            self.assertIn("ﻪ", wb.active.cell(row=3, column=2).value)


class TestTextFileAndDirectory(unittest.TestCase):
    """Single text file and directory normalization."""

    def test_text_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "a.txt"
            dst = Path(tmp) / "a_out.txt"
            src.write_text("line one\n(ﻪﺑ) line two\n", encoding="utf-8")
            result = nd.normalize_text_file(src, dst)
            self.assertEqual(result.units_modified, 1)
            self.assertTrue(result.is_clean)
            content = dst.read_text(encoding="utf-8")
            self.assertEqual(content, "line one\n(هب) line two\n")

    def test_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in"
            out = Path(tmp) / "out"
            (src / "sub").mkdir(parents=True)
            (src / "a.txt").write_text("(ﻪ)\n", encoding="utf-8")
            (src / "sub" / "b.txt").write_text("clean\n", encoding="utf-8")
            result = nd.normalize_directory(src, out)
            self.assertTrue(result.is_clean)
            self.assertEqual((out / "a.txt").read_text(encoding="utf-8"), "(ه)\n")
            self.assertEqual(
                (out / "sub" / "b.txt").read_text(encoding="utf-8"), "clean\n"
            )


class TestCli(unittest.TestCase):
    """Smoke tests driving the argparse entry points directly."""

    def test_normalize_cli_writes_reports_and_returns_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "a.txt"
            dst = Path(tmp) / "a_out.txt"
            det = Path(tmp) / "detection.txt"
            ver = Path(tmp) / "verification.txt"
            src.write_text("(ﻪﺑ)\n", encoding="utf-8")

            rc = nd.main(
                [
                    str(src),
                    str(dst),
                    "--detection-report",
                    str(det),
                    "--verification-report",
                    str(ver),
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue(dst.exists())
            self.assertIn("Total occurrences:", det.read_text(encoding="utf-8"))
            verification = ver.read_text(encoding="utf-8")
            self.assertIn("PASS", verification)
            self.assertEqual(
                nd.verify_no_presentation_forms(dst.read_text(encoding="utf-8")), []
            )

    def test_analyzer_cli_returns_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "a.txt"
            src.write_text("(ﻪ)\n", encoding="utf-8")
            self.assertEqual(analyzer.main([str(src)]), 0)


if __name__ == "__main__":
    unittest.main()

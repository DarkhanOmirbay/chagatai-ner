#!/usr/bin/env python3
"""Detect and NFKC-normalize Arabic Presentation Forms in a dataset.

Arabic-script text (here, Kazakh written in Arabic script) is sometimes stored
using *Arabic Presentation Forms* — positional display glyphs from the Unicode
blocks Presentation Forms-A (U+FB50–U+FDFF) and Presentation Forms-B
(U+FE70–U+FEFF) — instead of canonical Arabic letters. These glyphs are meant
for rendering, not storage: the same letter gets a different code point depending
on its position in the word (isolated / initial / medial / final), which breaks
display, search, deduplication and subword tokenization.

This module both **detects** those characters (with a per-character report) and
**normalizes** them away using ``unicodedata.normalize("NFKC", text)``, which
folds every compatibility (presentation) form back to its canonical base letter.
It then **verifies** that no code point in the two ranges survives.

It works on three kinds of input, auto-detected from the path:

* an ``.xlsx`` workbook — every string cell is normalized; a *new* workbook is
  written and the input is never modified (same philosophy as :mod:`xlsx_ner`);
* a directory — every matching text file (``--glob``, default ``*.txt``) is
  normalized into an output directory;
* a single text file.

Usage
-----
::

    # normalize a workbook -> new workbook + reports
    uv run python normalize_dataset.py processed_results.xlsx processed_results_normalized.xlsx \\
        --detection-report pf_detection_report.txt \\
        --verification-report pf_verification_report.txt

    # normalize a directory of .txt files
    uv run python normalize_dataset.py corpus/ corpus_normalized/

    # normalize a single file
    uv run python normalize_dataset.py notes.txt notes_normalized.txt

    # restrict an xlsx to certain columns / one sheet
    uv run python normalize_dataset.py in.xlsx out.xlsx --columns Transcript,OCR_TEXT_ARABIC --sheet Sheet1
"""

from __future__ import annotations

import argparse
import logging
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

import openpyxl

logger = logging.getLogger("normalize_dataset")

# The two Unicode blocks that hold Arabic Presentation Forms, inclusive.
PF_RANGES: Tuple[Tuple[int, int], ...] = (
    (0xFB50, 0xFDFF),  # Arabic Presentation Forms-A
    (0xFE70, 0xFEFF),  # Arabic Presentation Forms-B
)

# The normalization form mandated by the task. Kept as a constant so the same
# choice is used everywhere and is trivial to audit.
NORMALIZATION_FORM = "NFKC"


# --------------------------------------------------------------------------- #
# Core, text-only helpers (importable and unit-tested in isolation)
# --------------------------------------------------------------------------- #
def is_presentation_form(ch: str) -> bool:
    """Return True if ``ch`` is an Arabic Presentation Form character.

    Args:
        ch: A single character (1-length string).

    Returns:
        True iff ``ch``'s code point lies in :data:`PF_RANGES`.
    """
    code = ord(ch)
    return any(low <= code <= high for low, high in PF_RANGES)


def normalize_text(text: str) -> str:
    """Return ``text`` normalized with NFKC.

    NFKC applies compatibility decomposition followed by canonical composition,
    which maps every Arabic presentation form to its canonical base letter. The
    operation is idempotent.
    """
    return unicodedata.normalize(NORMALIZATION_FORM, text)


def find_presentation_forms(text: str) -> "Counter[str]":
    """Count every Arabic Presentation Form character in ``text``.

    Returns:
        A ``Counter`` mapping each problematic character to its frequency.
    """
    return Counter(ch for ch in text if is_presentation_form(ch))


def verify_no_presentation_forms(text: str) -> List[Tuple[int, str]]:
    """Return ``(index, char)`` for every residual Presentation Form in ``text``.

    An empty list means the text is clean. Used as the post-normalization
    invariant check.
    """
    return [(i, ch) for i, ch in enumerate(text) if is_presentation_form(ch)]


def count_modified_tokens(before: str, after: str) -> int:
    """Count how many whitespace tokens changed between ``before`` and ``after``.

    NFKC never introduces whitespace, so the token counts almost always match
    and we compare position by position. If a compatibility expansion *did*
    alter whitespace (e.g. NBSP -> space), the length difference is included so
    the figure is never silently zero.
    """
    b = before.split()
    a = after.split()
    differing = sum(1 for x, y in zip(b, a) if x != y)
    return differing + abs(len(b) - len(a))


def changed_tokens(before: str, after: str) -> List[Tuple[str, str]]:
    """Return ``(before_token, after_token)`` pairs for tokens that changed.

    When whitespace tokenization is stable (the common case) only the differing
    tokens are returned, which keeps before/after examples short even for long
    cells. If the token counts differ, the whole strings are returned as a
    single pair.
    """
    b = before.split()
    a = after.split()
    if len(b) != len(a):
        return [(before, after)]
    return [(x, y) for x, y in zip(b, a) if x != y]


def char_name(ch: str) -> str:
    """Return the Unicode name of ``ch`` (or a placeholder if unnamed)."""
    try:
        return unicodedata.name(ch)
    except ValueError:
        return "<unnamed>"


def codepoint(ch: str) -> str:
    """Return ``ch`` formatted as a ``U+XXXX`` code point string."""
    return f"U+{ord(ch):04X}"


@dataclass
class CharStat:
    """Per-character detection record for a Presentation Form character."""

    char: str
    codepoint: str
    name: str
    count: int
    normalized: str
    examples: List[str]


def char_stats(
    counts: "Counter[str]", examples: Dict[str, List[str]]
) -> List[CharStat]:
    """Build sorted :class:`CharStat` records from counts and example words."""
    return [
        CharStat(
            char=ch,
            codepoint=codepoint(ch),
            name=char_name(ch),
            count=n,
            normalized=normalize_text(ch),
            examples=examples.get(ch, []),
        )
        for ch, n in counts.most_common()
    ]


# --------------------------------------------------------------------------- #
# Detection accumulator
# --------------------------------------------------------------------------- #
@dataclass
class Detector:
    """Accumulates Presentation Form statistics across many text units."""

    max_examples: int = 5
    counts: "Counter[str]" = field(default_factory=Counter)
    examples: Dict[str, List[str]] = field(default_factory=dict)

    def add(self, text: str) -> "Counter[str]":
        """Scan one text unit, updating totals; return that unit's char counts."""
        unit_counts = find_presentation_forms(text)
        self.counts.update(unit_counts)
        if unit_counts:
            for word in text.split():
                for ch in set(word):
                    if is_presentation_form(ch):
                        ex = self.examples.setdefault(ch, [])
                        if word not in ex and len(ex) < self.max_examples:
                            ex.append(word)
        return unit_counts

    @property
    def total(self) -> int:
        """Total number of Presentation Form occurrences seen."""
        return sum(self.counts.values())

    def stats(self) -> List[CharStat]:
        """Return sorted per-character records."""
        return char_stats(self.counts, self.examples)


def analyze_text(text: str, max_examples: int = 5) -> List[CharStat]:
    """Convenience: return sorted :class:`CharStat` records for one string."""
    det = Detector(max_examples=max_examples)
    det.add(text)
    return det.stats()


# --------------------------------------------------------------------------- #
# Normalization results
# --------------------------------------------------------------------------- #
@dataclass
class UnitChange:
    """A single text unit (xlsx cell or file line) whose text was modified."""

    location: str
    before: str
    after: str
    tokens_modified: int


@dataclass
class NormalizeResult:
    """Outcome of a normalization run, used to render both reports."""

    output_path: str
    scope_label: str
    units_total: int = 0
    units_modified: int = 0
    tokens_modified: int = 0
    changes: List[UnitChange] = field(default_factory=list)
    detector: Detector = field(default_factory=Detector)
    residual: List[Tuple[str, str]] = field(default_factory=list)  # (location, char)

    def record(self, location: str, before: str, after: str) -> None:
        """Account for one normalized unit (modified or not) and its residuals."""
        self.units_total += 1
        if before != after:
            n_tokens = count_modified_tokens(before, after)
            self.units_modified += 1
            self.tokens_modified += n_tokens
            self.changes.append(UnitChange(location, before, after, n_tokens))
        for _, ch in verify_no_presentation_forms(after):
            self.residual.append((location, ch))

    @property
    def is_clean(self) -> bool:
        """True iff no Presentation Forms remain after normalization."""
        return not self.residual


# --------------------------------------------------------------------------- #
# Input iteration (used by the analyzer for read-only scanning)
# --------------------------------------------------------------------------- #
def _iter_text_files(directory: Path, glob: str) -> Iterator[Path]:
    """Yield matching files under ``directory`` in sorted order."""
    yield from sorted(p for p in directory.rglob(glob) if p.is_file())


def iter_units(
    path: Path, *, glob: str = "*.txt", encoding: str = "utf-8"
) -> Iterator[Tuple[str, str]]:
    """Yield ``(location, text)`` units for any supported input.

    * ``.xlsx`` -> one unit per non-empty string cell (``Sheet!A1``);
    * directory -> one unit per line across matching text files;
    * text file -> one unit per line (``file:line 12``).
    """
    if path.is_dir():
        for file in _iter_text_files(path, glob):
            yield from _iter_file_lines(file, encoding)
    elif path.suffix.lower() == ".xlsx":
        yield from _iter_xlsx_cells(path)
    else:
        yield from _iter_file_lines(path, encoding)


def _iter_file_lines(file: Path, encoding: str) -> Iterator[Tuple[str, str]]:
    """Yield ``(location, line)`` for each line of a text file."""
    with file.open("r", encoding=encoding) as fh:
        for lineno, line in enumerate(fh, start=1):
            yield f"{file.name}:line {lineno}", line.rstrip("\n")


def _iter_xlsx_cells(path: Path) -> Iterator[Tuple[str, str]]:
    """Yield ``(location, value)`` for every non-empty string cell."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str) and cell.value:
                        yield f"{ws.title}!{cell.coordinate}", cell.value
    finally:
        wb.close()


# --------------------------------------------------------------------------- #
# Normalization drivers
# --------------------------------------------------------------------------- #
def normalize_workbook(
    in_path: Path,
    out_path: Path,
    columns: Optional[Sequence[str]] = None,
    sheet: Optional[str] = None,
) -> NormalizeResult:
    """Normalize string cells of a workbook and save a new workbook.

    Args:
        in_path: Source ``.xlsx`` (never modified).
        out_path: Destination ``.xlsx``.
        columns: If given, only cells under these header names are normalized.
        sheet: If given, only this worksheet is processed.

    Returns:
        A :class:`NormalizeResult` describing every change.
    """
    wb = openpyxl.load_workbook(in_path)
    sheets = [wb[sheet]] if sheet else list(wb.worksheets)
    result = NormalizeResult(output_path=str(out_path), scope_label=str(in_path))

    for ws in sheets:
        allowed_cols = _resolve_columns(ws, columns)
        for row in ws.iter_rows():
            for cell in row:
                if not isinstance(cell.value, str) or not cell.value:
                    continue
                if allowed_cols is not None and cell.column not in allowed_cols:
                    continue
                before = cell.value
                after = normalize_text(before)
                location = f"{ws.title}!{cell.coordinate}"
                result.detector.add(before)
                result.record(location, before, after)
                if before != after:
                    cell.value = after

    wb.save(out_path)
    return result


def _resolve_columns(ws, columns: Optional[Sequence[str]]) -> Optional[set]:
    """Map header names to 1-based column indices, or None for 'all columns'."""
    if not columns:
        return None
    header = [cell.value for cell in ws[1]]
    wanted = set(columns)
    indices = {i + 1 for i, name in enumerate(header) if name in wanted}
    missing = wanted - {name for name in header if name in wanted}
    if missing:
        logger.warning(
            "Sheet %r: columns not found and skipped: %s", ws.title, sorted(missing)
        )
    return indices


def normalize_text_file(
    in_path: Path, out_path: Path, encoding: str = "utf-8"
) -> NormalizeResult:
    """Normalize a single text file line by line into a new file."""
    result = NormalizeResult(output_path=str(out_path), scope_label=str(in_path))
    with in_path.open("r", encoding=encoding) as fh:
        lines = fh.readlines()

    normalized: List[str] = []
    for lineno, raw in enumerate(lines, start=1):
        body = raw.rstrip("\n")
        after = normalize_text(body)
        result.detector.add(body)
        result.record(f"{in_path.name}:line {lineno}", body, after)
        # preserve the original line terminator (or lack thereof)
        normalized.append(after + ("\n" if raw.endswith("\n") else ""))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding=encoding) as fh:
        fh.writelines(normalized)
    return result


def normalize_directory(
    in_dir: Path, out_dir: Path, glob: str = "*.txt", encoding: str = "utf-8"
) -> NormalizeResult:
    """Normalize every matching text file under ``in_dir`` into ``out_dir``.

    The source tree's relative structure is preserved under ``out_dir``.
    """
    combined = NormalizeResult(output_path=str(out_dir), scope_label=str(in_dir))
    for file in _iter_text_files(in_dir, glob):
        rel = file.relative_to(in_dir)
        dest = out_dir / rel
        one = normalize_text_file(file, dest, encoding=encoding)
        _merge_results(combined, one)
    return combined


def _merge_results(into: NormalizeResult, other: NormalizeResult) -> None:
    """Fold ``other`` into the aggregate ``into`` result."""
    into.units_total += other.units_total
    into.units_modified += other.units_modified
    into.tokens_modified += other.tokens_modified
    into.changes.extend(other.changes)
    into.detector.counts.update(other.detector.counts)
    for ch, words in other.detector.examples.items():
        ex = into.detector.examples.setdefault(ch, [])
        for w in words:
            if w not in ex and len(ex) < into.detector.max_examples:
                ex.append(w)
    into.residual.extend(other.residual)


# --------------------------------------------------------------------------- #
# Report rendering
# --------------------------------------------------------------------------- #
def render_detection_report(detector: Detector, scope_label: str) -> str:
    """Render the human-readable Presentation Forms detection report."""
    lines = [
        "Arabic Presentation Forms — detection report",
        "=" * 44,
        f"Scope: {scope_label}",
        "Ranges: U+FB50–U+FDFF (Forms-A), U+FE70–U+FEFF (Forms-B)",
        "",
        f"Total occurrences:             {detector.total}",
        f"Unique problematic characters: {len(detector.counts)}",
        "",
    ]
    stats = detector.stats()
    if not stats:
        lines.append("No Arabic Presentation Forms found.")
        return "\n".join(lines) + "\n"

    lines.append(
        f"{'Char':<5} {'Codepoint':<9} {'NFKC':<5} {'Count':>6}  "
        f"{'Name':<38} Examples"
    )
    lines.append("-" * 100)
    for s in stats:
        examples = ", ".join(s.examples)
        lines.append(
            f"{s.char:<5} {s.codepoint:<9} {s.normalized:<5} {s.count:>6}  "
            f"{s.name:<38} {examples}"
        )
    return "\n".join(lines) + "\n"


def render_verification_report(result: NormalizeResult, max_examples: int = 20) -> str:
    """Render the verification report: changes plus the residual-PF assertion."""
    status = "PASS ✓" if result.is_clean else f"FAIL ✗ ({len(result.residual)})"
    lines = [
        "Arabic Presentation Forms — verification report",
        "=" * 46,
        f"Input scope:    {result.scope_label}",
        f"Output:         {result.output_path}",
        "",
        f"Units scanned:  {result.units_total}",
        f"Units modified: {result.units_modified}",
        f"Tokens modified:{result.tokens_modified:>4}",
        f"Residual Presentation Forms after {NORMALIZATION_FORM}: "
        f"{len(result.residual)}  [{status}]",
        "",
    ]
    if result.changes:
        lines.append("Before / after (changed tokens):")
        for change in result.changes[:max_examples]:
            lines.append(f"  [{change.location}]")
            for before_tok, after_tok in changed_tokens(change.before, change.after):
                lines.append(f"      - {before_tok}")
                lines.append(f"      + {after_tok}")
        remaining = len(result.changes) - max_examples
        if remaining > 0:
            lines.append(f"  … and {remaining} more modified unit(s).")
    else:
        lines.append("No units required modification.")

    if not result.is_clean:
        lines.append("")
        lines.append("RESIDUAL Presentation Forms (should be empty):")
        for location, ch in result.residual[:max_examples]:
            lines.append(f"  {location}: {codepoint(ch)} {char_name(ch)}")
    return "\n".join(lines) + "\n"


def _write(path: Optional[str], content: str) -> None:
    """Write ``content`` to ``path`` (UTF-8) when a path is given."""
    if path:
        Path(path).write_text(content, encoding="utf-8")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _default_output(input_path: Path) -> Path:
    """Derive a default output path that never collides with the input."""
    if input_path.is_dir():
        return input_path.parent / f"{input_path.name}_normalized"
    return input_path.with_name(f"{input_path.stem}_normalized{input_path.suffix}")


def _run(args: argparse.Namespace) -> NormalizeResult:
    """Dispatch to the right normalization driver based on the input type."""
    in_path = Path(args.input)
    out_path = Path(args.output) if args.output else _default_output(in_path)

    if in_path.is_dir():
        logger.info("Directory mode: %s -> %s (glob %s)", in_path, out_path, args.glob)
        result = normalize_directory(
            in_path, out_path, glob=args.glob, encoding=args.encoding
        )
    elif in_path.suffix.lower() == ".xlsx":
        cols = (
            [c.strip() for c in args.columns.split(",") if c.strip()]
            if args.columns
            else None
        )
        logger.info("Workbook mode: %s -> %s", in_path, out_path)
        result = normalize_workbook(in_path, out_path, columns=cols, sheet=args.sheet)
    else:
        logger.info("File mode: %s -> %s", in_path, out_path)
        result = normalize_text_file(in_path, out_path, encoding=args.encoding)

    result.detector.max_examples = args.max_examples
    return result


def _build_parser() -> argparse.ArgumentParser:
    """Construct the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="normalize_dataset.py",
        description="Detect and NFKC-normalize Arabic Presentation Forms in an "
        ".xlsx workbook, a directory of text files, or a single text file.",
    )
    parser.add_argument("input", help="input .xlsx, directory, or text file")
    parser.add_argument(
        "output",
        nargs="?",
        default=None,
        help="output path (default: '<input>_normalized')",
    )
    parser.add_argument(
        "--columns",
        default=None,
        help="xlsx only: comma-separated column headers to normalize "
        "(default: all string cells)",
    )
    parser.add_argument(
        "--sheet", default=None, help="xlsx only: worksheet name (default: all sheets)"
    )
    parser.add_argument(
        "--glob",
        default="*.txt",
        help="directory mode: file glob to normalize (default: *.txt)",
    )
    parser.add_argument(
        "--detection-report",
        default=None,
        help="path to write the detection report (also printed to the log)",
    )
    parser.add_argument(
        "--verification-report",
        default=None,
        help="path to write the verification report (also printed to the log)",
    )
    parser.add_argument(
        "--max-examples",
        type=int,
        default=5,
        help="max example words per character in the detection report (default: 5)",
    )
    parser.add_argument(
        "--encoding", default="utf-8", help="text encoding (default: utf-8)"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="enable debug logging"
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point. Returns 0 on success, 1 if any Presentation Form remains."""
    args = _build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    result = _run(args)

    detection = render_detection_report(result.detector, result.scope_label)
    verification = render_verification_report(result)
    _write(args.detection_report, detection)
    _write(args.verification_report, verification)

    logger.info(
        "Scanned %d unit(s); modified %d unit(s), %d token(s); %d Presentation "
        "Form occurrence(s) detected.",
        result.units_total,
        result.units_modified,
        result.tokens_modified,
        result.detector.total,
    )
    logger.info("Wrote %s", result.output_path)
    if args.detection_report:
        logger.info("Detection report -> %s", args.detection_report)
    if args.verification_report:
        logger.info("Verification report -> %s", args.verification_report)

    if not result.is_clean:
        logger.error(
            "%d Presentation Form character(s) remain after normalization!",
            len(result.residual),
        )
        return 1
    logger.info("Verified: no Arabic Presentation Forms remain after %s.", NORMALIZATION_FORM)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

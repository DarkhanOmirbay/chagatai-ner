#!/usr/bin/env python3
"""Diagnostic: list every Arabic Presentation Form character in a file.

This is the read-only companion to :mod:`normalize_dataset`. It scans a single
input (an ``.xlsx`` workbook, a directory of text files, or a single text file),
finds every character in the Arabic Presentation Forms blocks
(U+FB50–U+FDFF and U+FE70–U+FEFF), and prints, for each distinct character, its
glyph, code point, Unicode name and count — most frequent first.

Usage
-----
::

    uv run python analyze_presentation_forms.py processed_results.xlsx
    uv run python analyze_presentation_forms.py corpus/ --glob '*.conll'
    uv run python analyze_presentation_forms.py notes.txt --examples 3

Example output
--------------
::

    Character: ﻪ
    Codepoint: U+FEEA
    Name: ARABIC LETTER HEH FINAL FORM
    Count: 2
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Optional, Sequence

from normalize_dataset import Detector, iter_units

logger = logging.getLogger("analyze_presentation_forms")


def scan(path: Path, *, glob: str = "*.txt", encoding: str = "utf-8",
         max_examples: int = 5) -> Detector:
    """Scan ``path`` and return a populated :class:`Detector`."""
    detector = Detector(max_examples=max_examples)
    for _, text in iter_units(path, glob=glob, encoding=encoding):
        detector.add(text)
    return detector


def format_report(detector: Detector, *, show_examples: bool) -> str:
    """Render the per-character diagnostic in the requested block format."""
    stats = detector.stats()
    if not stats:
        return "No Arabic Presentation Forms found."

    blocks = []
    for s in stats:
        block = [
            f"Character: {s.char}",
            f"Codepoint: {s.codepoint}",
            f"Name: {s.name}",
            f"Count: {s.count}",
            f"NFKC: {s.normalized}",
        ]
        if show_examples and s.examples:
            block.append(f"Examples: {', '.join(s.examples)}")
        blocks.append("\n".join(block))

    summary = (
        f"Total occurrences: {detector.total}\n"
        f"Unique characters: {len(detector.counts)}\n"
    )
    return summary + "\n" + "\n\n".join(blocks)


def _build_parser() -> argparse.ArgumentParser:
    """Construct the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="analyze_presentation_forms.py",
        description="List Arabic Presentation Form characters (glyph, code "
        "point, name, count) in an .xlsx, directory, or text file.",
    )
    parser.add_argument("input", help="input .xlsx, directory, or text file")
    parser.add_argument(
        "--glob",
        default="*.txt",
        help="directory mode: file glob to scan (default: *.txt)",
    )
    parser.add_argument(
        "--examples",
        type=int,
        default=5,
        dest="max_examples",
        help="max example words to keep per character (default: 5)",
    )
    parser.add_argument(
        "--no-examples",
        action="store_true",
        help="do not print example words",
    )
    parser.add_argument(
        "--encoding", default="utf-8", help="text encoding (default: utf-8)"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="enable debug logging"
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point. Returns 0 always (diagnostics never fail the build)."""
    args = _build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    path = Path(args.input)
    if not path.exists():
        logger.error("Input not found: %s", path)
        return 2

    detector = scan(
        path,
        glob=args.glob,
        encoding=args.encoding,
        max_examples=args.max_examples,
    )
    print(format_report(detector, show_examples=not args.no_examples))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

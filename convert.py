#!/usr/bin/env python3
"""Convert NER datasets between vertical (CoNLL) and horizontal review formats.

The tool supports two formats:

**Vertical (CoNLL / IOB2)** — one token per line, ``TOKEN<TAB>TAG``, with a
single blank line separating sentences and a trailing newline at end of file::

    هذه	O
    مقدمة	O
    الكتاب	O

    بسم	O
    الله	B-PER
    الرحمن	I-PER
    الرحيم	I-PER

**Horizontal (review)** — one sentence per line, space-separated ``token/tag``
items. Consecutive lines are consecutive sentences (no blank line between)::

    هذه/O مقدمة/O الكتاب/O
    بسم/O الله/B-PER الرحمن/I-PER الرحيم/I-PER

Format contract
---------------
* Tokens may contain arbitrary punctuation, **including** ``/`` — the tag is
  taken after the *last* ``/`` (``rsplit('/', 1)``). Tokens must **not** contain
  a space, tab, or newline; such tokens cannot be represented losslessly in the
  horizontal format and raise :class:`FormatError`.
* Tags are non-empty and contain no spaces (e.g. ``O``, ``B-PER``, ``I-LOC``).
* For any well-formed canonical vertical input, ``vertical_to_horizontal``
  followed by ``horizontal_to_vertical`` reproduces it byte-for-byte.
* All I/O is UTF-8 (Arabic, Kazakh, Turkish, Cyrillic, Latin, ...).

Usage
-----
::

    python convert.py vertical_to_horizontal input.txt output.txt
    python convert.py horizontal_to_vertical input.txt output.txt
"""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional, Sequence, Tuple

# A single token/tag pair and a sentence (ordered list of pairs).
TokenTag = Tuple[str, str]
Sentence = List[TokenTag]

TAG_SEP = "/"        # token from tag in horizontal format
COLUMN_SEP = "\t"    # token from tag in vertical format
TOKEN_SEP = " "      # between tokens within a horizontal line


class FormatError(ValueError):
    """Raised when input does not conform to the expected format.

    The message includes a 1-based line number to help locate the problem.
    """


def parse_vertical(text: str) -> List[Sentence]:
    """Parse vertical CoNLL text into a list of sentences.

    Each non-blank line must be ``TOKEN<TAB>TAG`` with a non-empty token and a
    non-empty tag. Blank lines delimit sentences.

    Args:
        text: The full vertical-format document.

    Returns:
        A list of sentences, each a list of ``(token, tag)`` pairs.

    Raises:
        FormatError: If a non-blank line is not exactly token + tab + tag.
    """
    sentences: List[Sentence] = []
    current: Sentence = []
    for lineno, raw in enumerate(text.split("\n"), start=1):
        line = raw.rstrip("\r")  # tolerate CRLF line endings
        if line.strip() == "":
            if current:
                sentences.append(current)
                current = []
            continue
        parts = line.split(COLUMN_SEP)
        if len(parts) != 2 or parts[0] == "" or parts[1] == "":
            raise FormatError(
                f"Line {lineno}: expected 'TOKEN<TAB>TAG', got {raw!r}"
            )
        token, tag = parts
        current.append((token, tag))
    if current:
        sentences.append(current)
    return sentences


def parse_horizontal(text: str) -> List[Sentence]:
    """Parse horizontal text into a list of sentences.

    Each non-blank line is one sentence of space-separated ``token/tag`` items.
    The tag is taken after the last ``/`` so tokens may themselves contain
    ``/``. Blank lines are ignored.

    Args:
        text: The full horizontal-format document.

    Returns:
        A list of sentences, each a list of ``(token, tag)`` pairs.

    Raises:
        FormatError: If an item lacks ``/`` or has an empty token or tag.
    """
    sentences: List[Sentence] = []
    for lineno, raw in enumerate(text.split("\n"), start=1):
        line = raw.rstrip("\r")
        if line.strip() == "":
            continue
        sentence: Sentence = []
        for item in line.split(TOKEN_SEP):
            if item == "":
                continue  # defensively collapse runs of spaces
            if TAG_SEP not in item:
                raise FormatError(
                    f"Line {lineno}: item {item!r} is missing "
                    f"'{TAG_SEP}tag'"
                )
            token, tag = item.rsplit(TAG_SEP, 1)
            if token == "" or tag == "":
                raise FormatError(
                    f"Line {lineno}: malformed item {item!r} "
                    f"(empty token or tag)"
                )
            sentence.append((token, tag))
        if sentence:
            sentences.append(sentence)
    return sentences


def to_horizontal(sentences: Sequence[Sentence]) -> str:
    """Render sentences as horizontal text (one sentence per line).

    Args:
        sentences: Sentences as lists of ``(token, tag)`` pairs.

    Returns:
        The horizontal-format document, terminated by a trailing newline.

    Raises:
        FormatError: If a token contains a space or newline, which cannot be
            represented in the space-delimited horizontal format.
    """
    lines: List[str] = []
    for sentence in sentences:
        items: List[str] = []
        for token, tag in sentence:
            if TOKEN_SEP in token or "\n" in token:
                raise FormatError(
                    f"Token {token!r} contains a space or newline and cannot "
                    f"be represented in horizontal format"
                )
            items.append(f"{token}{TAG_SEP}{tag}")
        lines.append(TOKEN_SEP.join(items))
    return "\n".join(lines) + "\n"


def to_vertical(sentences: Sequence[Sentence]) -> str:
    """Render sentences as vertical CoNLL text.

    Sentences are separated by a single blank line; the document ends with a
    trailing newline.

    Args:
        sentences: Sentences as lists of ``(token, tag)`` pairs.

    Returns:
        The vertical-format document.
    """
    blocks: List[str] = []
    for sentence in sentences:
        blocks.append(
            "\n".join(f"{token}{COLUMN_SEP}{tag}" for token, tag in sentence)
        )
    return "\n\n".join(blocks) + "\n"


def vertical_to_horizontal(text: str) -> str:
    """Convert a vertical-format document to horizontal format."""
    return to_horizontal(parse_vertical(text))


def horizontal_to_vertical(text: str) -> str:
    """Convert a horizontal-format document to vertical format."""
    return to_vertical(parse_horizontal(text))


def _build_parser() -> argparse.ArgumentParser:
    """Construct the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="convert.py",
        description="Convert NER datasets between vertical (CoNLL) and "
        "horizontal review formats.",
    )
    sub = parser.add_subparsers(dest="mode", required=True)
    for name, help_text in (
        ("vertical_to_horizontal", "vertical (CoNLL) -> horizontal"),
        ("horizontal_to_vertical", "horizontal -> vertical (CoNLL)"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("input", help="path to the input text file")
        p.add_argument("output", help="path to the output text file")
        p.add_argument(
            "--encoding",
            default="utf-8",
            help="text encoding for input and output (default: utf-8)",
        )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point.

    Args:
        argv: Argument list (defaults to ``sys.argv[1:]``).

    Returns:
        Process exit code: 0 on success, 1 on a format error, 2 on I/O error.
    """
    args = _build_parser().parse_args(argv)
    convert = (
        vertical_to_horizontal
        if args.mode == "vertical_to_horizontal"
        else horizontal_to_vertical
    )
    try:
        with open(args.input, encoding=args.encoding) as fh:
            text = fh.read()
    except OSError as exc:
        print(f"Error: cannot read {args.input!r}: {exc}", file=sys.stderr)
        return 2
    try:
        result = convert(text)
    except FormatError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    try:
        with open(args.output, "w", encoding=args.encoding) as fh:
            fh.write(result)
    except OSError as exc:
        print(f"Error: cannot write {args.output!r}: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

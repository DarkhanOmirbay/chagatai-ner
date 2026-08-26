#!/usr/bin/env python3
"""Apply the IOB2 vertical<->horizontal converter to a column of an .xlsx file.

This is a bridge over :mod:`convert` (and, in lenient mode, :mod:`normalize`).
It reads a workbook, converts every cell of a chosen column (default
``NER_IOB2``) between vertical CoNLL and horizontal review formats, and writes a
*new* workbook (the input is never modified). All other columns and cells are
copied through unchanged.

Two modes for handling the real, messy data:

* **strict** (default) — a cell that is not exactly ``TOKEN<TAB>TAG`` per line is
  reported (row + line number) and left untouched; the rest still convert.
* **--lenient** — each cell is first normalized by :mod:`normalize`: formatting
  defects (literal ``\\n``, space separators, space-split tokens) are fixed and
  tokens with no tag are flagged with the sentinel ``O?`` for human review
  (never silently set to ``O``). An audit report of every fix/flag is written.

Usage
-----
::

    # strict (clean data only)
    uv run python xlsx_ner.py to_horizontal processed_results.xlsx out.xlsx

    # research workflow: normalize + flag, with an audit report
    uv run python xlsx_ner.py to_horizontal processed_results.xlsx out.xlsx \\
        --lenient --report normalization_report.txt

    # convert the reviewed file back to standard vertical IOB2
    uv run python xlsx_ner.py to_vertical out.xlsx back.xlsx

    # options: --column NER_IOB2  --sheet Sheet1  --fail-fast
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from typing import List, Optional, Sequence, Tuple

import openpyxl

from convert import FormatError, horizontal_to_vertical, vertical_to_horizontal
from normalize import REVIEW_TAG, normalize_cell

# (row_number, message) for a cell that could not be converted.
Failure = Tuple[int, str]
# (row_number, Counter) of fixes/flags applied to a cell in lenient mode.
RowAudit = Tuple[int, Counter]


def convert_column(
    in_path: str,
    out_path: str,
    mode: str,
    column_name: str = "NER_IOB2",
    sheet: Optional[str] = None,
    fail_fast: bool = False,
    lenient: bool = False,
) -> Tuple[int, int, List[Failure], List[RowAudit]]:
    """Convert one column of a workbook and save the result to a new file.

    Args:
        in_path: Path to the source ``.xlsx``.
        out_path: Path for the converted ``.xlsx`` (overwritten if present).
        mode: ``"to_horizontal"`` or ``"to_vertical"``.
        column_name: Header name of the column to convert.
        sheet: Worksheet name (defaults to the active sheet).
        fail_fast: If True, raise on the first malformed cell instead of
            skipping it (ignored when ``lenient`` is True).
        lenient: If True, normalize each cell (see :mod:`normalize`) before a
            ``to_horizontal`` conversion, flagging tagless tokens with ``O?``.

    Returns:
        ``(converted, skipped, failures, audits)``.
    """
    convert = (
        vertical_to_horizontal if mode == "to_horizontal" else horizontal_to_vertical
    )
    wb = openpyxl.load_workbook(in_path)
    ws = wb[sheet] if sheet else wb.active

    header = [cell.value for cell in ws[1]]
    if column_name not in header:
        raise SystemExit(
            f"Column {column_name!r} not found. Available columns: {header}"
        )
    col_idx = header.index(column_name) + 1  # openpyxl columns are 1-based

    converted = 0
    failures: List[Failure] = []
    audits: List[RowAudit] = []
    for row in range(2, ws.max_row + 1):
        cell = ws.cell(row=row, column=col_idx)
        value = cell.value
        if value is None or str(value).strip() == "":
            continue
        text = str(value)
        try:
            if lenient and mode == "to_horizontal":
                text, counts = normalize_cell(text)
                if counts:
                    audits.append((row, counts))
            # Cells carry no trailing newline; keep it that way.
            cell.value = convert(text).rstrip("\n")
            converted += 1
        except FormatError as exc:
            if fail_fast and not lenient:
                raise SystemExit(f"Row {row}: {exc}")
            failures.append((row, str(exc)))

    wb.save(out_path)
    return converted, len(failures), failures, audits


def _write_report(path: str, audits: List[RowAudit]) -> Counter:
    """Write a per-row audit report and return aggregate totals."""
    totals: Counter = Counter()
    for _, counts in audits:
        totals.update(counts)
    lines = ["IOB2 normalization audit report", "=" * 32, ""]
    lines.append("Totals across all cells:")
    for key, num in sorted(totals.items()):
        lines.append(f"  {key}: {num}")
    lines.append("")
    lines.append(f"Tokens flagged for review (tag {REVIEW_TAG!r}): "
                 f"{totals.get('tagless_token', 0)}")
    lines.append("")
    lines.append("Per-row detail:")
    for row, counts in audits:
        detail = ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
        lines.append(f"  row {row}: {detail}")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return totals


def _build_parser() -> argparse.ArgumentParser:
    """Construct the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="xlsx_ner.py",
        description="Convert a NER column of an .xlsx between vertical (CoNLL) "
        "and horizontal review formats.",
    )
    parser.add_argument(
        "mode", choices=["to_horizontal", "to_vertical"], help="conversion direction"
    )
    parser.add_argument("input", help="path to the input .xlsx")
    parser.add_argument("output", help="path to the output .xlsx")
    parser.add_argument(
        "--column", default="NER_IOB2", help="column header to convert "
        "(default: NER_IOB2)"
    )
    parser.add_argument(
        "--sheet", default=None, help="worksheet name (default: active sheet)"
    )
    parser.add_argument(
        "--lenient",
        action="store_true",
        help="normalize messy cells and flag tagless tokens with 'O?' "
        "instead of skipping them",
    )
    parser.add_argument(
        "--report",
        default=None,
        help="path to write the normalization audit report (lenient mode)",
    )
    parser.add_argument(
        "--fail-fast",
        action="store_true",
        help="abort on the first malformed cell instead of skipping it",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point. Returns 0 on success, 1 if any cell needs attention."""
    args = _build_parser().parse_args(argv)
    converted, skipped, failures, audits = convert_column(
        args.input,
        args.output,
        args.mode,
        column_name=args.column,
        sheet=args.sheet,
        fail_fast=args.fail_fast,
        lenient=args.lenient,
    )
    print(f"Converted {converted} cell(s); skipped {skipped}.")
    print(f"Wrote {args.output!r}.")

    if args.lenient and audits:
        totals = (
            _write_report(args.report, audits)
            if args.report
            else sum((c for _, c in audits), Counter())
        )
        flagged = totals.get("tagless_token", 0)
        print(
            f"Normalized {len(audits)} cell(s); flagged {flagged} tagless "
            f"token(s) with {REVIEW_TAG!r} for review."
        )
        if args.report:
            print(f"Audit report written to {args.report!r}.")
        else:
            print("(pass --report PATH to save a per-row audit report)")

    if failures:
        print("\nCells left unconverted (need cleanup):", file=sys.stderr)
        for row, msg in failures:
            print(f"  row {row}: {msg}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

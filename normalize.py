#!/usr/bin/env python3
"""Auditable normalization of messy IOB2 cells into strict canonical form.

This is a *transparent data-cleaning layer* that sits in front of the strict
converter in :mod:`convert`. It fixes **formatting** defects (which never change
a label) and **flags** genuine annotation gaps (which must not be guessed):

Auto-fixed (formatting only — labels preserved):
    * literal ``\\n`` / ``\\t`` escape sequences -> real newline / tab
    * space-separated ``token TAG`` lines (and single-line blobs) -> one
      token/tag pair per token
    * a token wrongly split by an internal space (e.g. ``کلی دی``) -> two IOB2
      tokens, with B-/I- tag continuation applied correctly

Flagged, never guessed (annotation gap):
    * a token with no tag receives the sentinel tag :data:`REVIEW_TAG` (``O?``)
      so a human reviewer can confirm it. It is **not** silently set to ``O``.

Every change is counted and returned so the caller can emit an audit report.
The output is guaranteed to be strict-valid input for
:func:`convert.vertical_to_horizontal`.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import List, Tuple

from convert import Sentence, to_vertical

#: Sentinel tag for a token whose label is missing and must be reviewed.
#: It is intentionally *not* a valid IOB2 tag so it is easy to find and so a
#: QC gate can refuse to ship it into training data.
REVIEW_TAG = "O?"

#: Matches a well-formed IOB2 tag: ``O`` or ``B-XXX`` / ``I-XXX``.
_TAG_RE = re.compile(r"^(O|[BI]-[A-Za-z]+)$")


def _is_tag(word: str) -> bool:
    """Return True if *word* is a valid IOB2 tag."""
    return bool(_TAG_RE.match(word))


def _split_multiword(token: str, tag: str) -> List[Tuple[str, str]]:
    """Split a token containing internal whitespace into IOB2 sub-tokens.

    The tag is propagated with correct B-/I- continuation so entity spans stay
    valid (``B-PER`` -> ``B-PER`` + ``I-PER``; ``O`` -> ``O`` + ``O``).
    """
    parts = token.split()
    if len(parts) <= 1:
        return [(token, tag)]
    out: List[Tuple[str, str]] = []
    for i, part in enumerate(parts):
        if tag.startswith("B-") and i > 0:
            out.append((part, "I-" + tag[2:]))
        else:
            out.append((part, tag))
    return out


def _scan_space_line(line: str, counts: Counter) -> List[Tuple[str, str]]:
    """Parse a tab-less line of space-separated ``token TAG`` items.

    Each non-tag word is paired with the next tag word; words left without a
    following tag are flagged with :data:`REVIEW_TAG`.
    """
    pairs: List[Tuple[str, str]] = []
    buffer: List[str] = []
    for word in line.split():
        if _is_tag(word):
            if buffer:
                for stray in buffer[:-1]:  # extra words before the tag = gaps
                    pairs.append((stray, REVIEW_TAG))
                    counts["tagless_token"] += 1
                pairs.append((buffer[-1], word))
                buffer = []
            else:
                pairs.append((word, REVIEW_TAG))  # tag with no token
                counts["stray_tag"] += 1
        else:
            buffer.append(word)
    for word in buffer:  # trailing untagged words
        pairs.append((word, REVIEW_TAG))
        counts["tagless_token"] += 1
    return pairs


def normalize_cell(text: str) -> Tuple[str, Counter]:
    """Normalize one raw IOB2 cell into strict canonical vertical text.

    Args:
        text: Raw cell content, possibly malformed.

    Returns:
        ``(clean_vertical_text, counts)`` where *clean_vertical_text* is valid
        input for :func:`convert.vertical_to_horizontal` and *counts* records
        every fix/flag applied (keys: ``literal_newline``, ``literal_tab``,
        ``tagless_token``, ``multiword_split``, ``stray_tag``,
        ``unexpected_tag``).
    """
    counts: Counter = Counter()

    if "\\n" in text:
        text = text.replace("\\n", "\n")
        counts["literal_newline"] += 1
    if "\\t" in text:
        text = text.replace("\\t", "\t")
        counts["literal_tab"] += 1

    sentences: List[Sentence] = []
    current: Sentence = []
    for raw in text.split("\n"):
        line = raw.rstrip("\r")
        if line.strip() == "":
            if current:
                sentences.append(current)
                current = []
            continue

        if "\t" in line:
            parts = [p for p in line.split("\t") if p != ""]
            if len(parts) == 2 and _is_tag(parts[1].strip()):
                pairs = [(parts[0].strip(), parts[1].strip())]
            elif len(parts) == 1:
                pairs = [(parts[0].strip(), REVIEW_TAG)]
                counts["tagless_token"] += 1
            else:
                # Unexpected column layout: keep the text, flag the tag.
                pairs = [(" ".join(parts[:-1]).strip(), REVIEW_TAG)]
                counts["unexpected_tag"] += 1
        else:
            pairs = _scan_space_line(line, counts)

        for token, tag in pairs:
            if not token:
                continue
            split = _split_multiword(token, tag)
            if len(split) > 1:
                counts["multiword_split"] += 1
            current.extend(split)

    if current:
        sentences.append(current)

    return to_vertical(sentences), counts

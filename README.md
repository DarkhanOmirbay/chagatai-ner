# Arabic Presentation Forms — detect & NFKC-normalize

Utilities to find and fix **Arabic Presentation Form** characters in this Chagatai
NER dataset (Kazakh written in Arabic script). Presentation Forms are positional
*display* glyphs stored where canonical Arabic letters belong; they cause words to
visually change when a linguist enters cell-edit mode in Excel / Google Sheets, and
they break search, deduplication and tokenization.

The fix is `unicodedata.normalize("NFKC", text)`, which folds every presentation
form back to its canonical base letter. The tools then **verify** that no code point
in `U+FB50–U+FDFF` (Forms-A) or `U+FE70–U+FEFF` (Forms-B) survives.

## Files

| File | Purpose |
| --- | --- |
| [normalize_dataset.py](normalize_dataset.py) | Detect + NFKC-normalize an `.xlsx`, a directory of text files, or a single file. Writes a **new** output (input is never modified) plus detection & verification reports. Also holds the shared, importable helpers. |
| [analyze_presentation_forms.py](analyze_presentation_forms.py) | Read-only diagnostic: lists each Presentation Form character (glyph, code point, Unicode name, count). |
| [test_normalization.py](test_normalization.py) | `unittest` suite (19 tests). |

## Requirements

Python ≥ 3.14 with `openpyxl` (already in [pyproject.toml](pyproject.toml)). Everything
else is standard library (`unicodedata`, `argparse`, `logging`, `pathlib`, `unittest`).
Run via `uv` like the rest of the repo.

## Usage

### Diagnose

```bash
uv run python analyze_presentation_forms.py processed_results.xlsx
```

```
Total occurrences: 19
Unique characters: 17

Character: ﻪ
Codepoint: U+FEEA
Name: ARABIC LETTER HEH FINAL FORM
Count: 2
NFKC: ه
Examples: (ﻪﺑﺮﺎﺣﻣ), (ﻪﺒﻃﺧ)
...
```

Works on a directory (`--glob '*.conll'`) or a single text file too.

### Normalize

```bash
uv run python normalize_dataset.py processed_results.xlsx processed_results_normalized.xlsx \
    --detection-report pf_detection_report.txt \
    --verification-report pf_verification_report.txt
```

Input auto-detected:

* **`.xlsx`** — every string cell is normalized (`--columns Transcript,OCR_TEXT_ARABIC`
  to restrict, `--sheet Sheet1` for one sheet); a new workbook is written.
* **directory** — every `--glob` match (default `*.txt`) is normalized into the output
  directory, preserving structure.
* **single text file** — normalized into the output file.

If you omit the output path it defaults to `<input>_normalized`.

### Run the tests

```bash
uv run python -m unittest test_normalization -v
```

## Result on `processed_results.xlsx`

* **19** Presentation Form occurrences (**17** unique chars) in **2** `Transcript`
  cells — short parenthetical Arabic glosses, e.g. `(ﻪﺑﺮﺎﺣﻣ)` → `(هبراحم)`.
* **3** further cells (`E5/F5/G5`, the token `اُوَّلکی` in `OCR_TEXT_ARABIC`, `NER_XML`,
  `NER_IOB2`) had their combining diacritics put into canonical order
  (`waw + SHADDA + FATHA` → `waw + FATHA + SHADDA`) — no Presentation Forms, no visible
  change; this is the canonical-ordering side of NFKC (NFC does it too).
* **0** Presentation Forms remain after normalization — verified.

> The illustrative counts in the task brief (1842 / 9201) are *not* from this file; its
> actual Presentation-Form footprint is small, but the tools are general.

### Known limitation — visual order is not repaired

The affected glosses were captured in **visual (reversed) order**. NFKC fixes code
points but does **not** reorder characters, so e.g. `(هبراحم)` stays in visual order
(logical Arabic would be `محاربه`). Reordering RTL runs is a separate problem and is
deliberately out of scope.

---

## Discussion

### 1. Why Presentation Forms are problematic in NLP datasets

Arabic Presentation Forms (Forms-A `U+FB50–U+FDFF`, Forms-B `U+FE70–U+FEFF`) are
**rendering glyphs**, not text. A shaping engine normally chooses the isolated /
initial / medial / final glyph for a letter from its *position*; these blocks expose
those glyphs as standalone code points. Storing them means:

* **One letter ↔ many code points.** HEH alone appears as `U+0647` plus
  `U+FEE9/FEEA/FEEB/FEEC`. Visually identical strings are no longer equal, so exact
  match, `GROUP BY`, set-deduplication and join keys silently fail.
* **Tokenizer breakage.** Subword vocabularies for mBERT / XLM-R / Turkish-BERT are
  built over canonical Arabic. Presentation Forms are rare or absent there, so they
  fragment into many subwords or fall back to `[UNK]`, starving the model of signal —
  directly relevant to this dataset's NER F1.
* **Annotation drift.** The same word entered two ways gets two surface forms, so
  identical entities receive inconsistent token boundaries during labeling.
* **Editor instability.** Cells visually mutate on entering edit mode (the bug that
  started this), eroding linguist trust in the data.

### 2. Why NFKC is appropriate

NFKC = **compatibility decomposition (KD)** then **canonical composition (C)**.
Presentation Forms carry a *compatibility decomposition mapping* to their base letter
(e.g. `U+FEEA → U+0647`), so the KD step rewrites every one of them to canonical
Arabic. It is the standard, well-specified, dependency-free way to collapse positional
glyphs, and it is **idempotent** — re-running it changes nothing — so it is safe to
apply repeatedly across a pipeline.

### 3. Risks of NFKC for Arabic-script corpora

NFKC is *lossy for compatibility distinctions*, so know what it does beyond the forms:

* **Ligature expansion shifts offsets.** The LAM-ALEF ligature `U+FEFB` decomposes to
  **two** code points (`U+0644 U+0627`). Any 1→many expansion lengthens the string and
  moves every later character offset.
* **Tatweel is not removed.** Kashida `U+0640` is a normal character; NFKC keeps it. If
  you want it stripped, do that as a separate step.
* **Combining marks are reordered.** NFKC (like NFC) puts diacritics into canonical
  order — observed here on `E5/F5/G5`, where `SHADDA + FATHA` became `FATHA + SHADDA`.
  Beneficial, but it *is* a byte-level change to "untouched-looking" cells.
* **Non-Arabic content is also rewritten.** Full-width forms, `ﬁ`-style Latin ligatures,
  superscripts/subscripts, etc. all fold. Usually desirable; occasionally surprising.
* **It does not unify semantic letter variants.** Letters that are *not* compatibility-
  equivalent are left alone — e.g. Arabic yeh `U+064A` vs Farsi yeh `U+06CC`, kaf
  `U+0643` vs keheh `U+06A9` (both used in Kazakh Arabic script and present in this
  data). Unifying those, if ever wanted, is a separate orthographic decision, not NFKC.
* **Visual order is not repaired** (see limitation above).

### 4. Do token counts change after normalization?

* **Whitespace / word tokens: generally no.** NFKC introduces no spaces, so the
  whitespace token structure — and therefore IOB2 token↔tag alignment — is preserved.
  (The one caveat: NFKC maps NBSP `U+00A0` → space, which *could* split a token; none
  occur here. The tools count this case rather than silently report zero.)
* **Character counts: usually unchanged**, except 1→many expansions like LAM-ALEF.
* **Subword counts: yes, they change** — and that is the point: base letters tokenize
  into fewer, in-vocabulary subwords than Presentation Forms (fewer `[UNK]`).
* **In this file:** 17 simple 1:1 substitutions and one diacritic reorder, no ligature
  expansions ⇒ no whitespace- or character-count change.

### 5. Can NER labels and offsets be affected?

* **Labels (entity types): no.** Normalization rewrites *surface* code points, never the
  tag column.
* **Character offsets: only where a 1→many expansion happens** (e.g. LAM-ALEF). If your
  annotations use character spans, re-align them after normalization, or normalize
  *before* annotating.
* **Token-level IOB2 (this dataset): safe.** Whitespace structure is preserved, so each
  token keeps its tag. And here the changed cells are parenthetical glosses / OCR text,
  not annotated entity spans, so the practical NER impact is nil.

**Best practice:** normalize the corpus **once, up front**, before tokenization and
annotation, so every downstream stage sees a single canonical surface form.

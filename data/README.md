# Dataset versions

Three versions of `processed_results.xlsx`, each derived from the previous one.
Sheet `Sheet1`, 181 rows × 7 columns (`Num, ImageFile, Transcript, Translation,
OCR_TEXT_ARABIC, NER_XML, NER_IOB2`).

| # | Folder | What it is |
| --- | --- | --- |
| 1 | [1_original/](1_original/) | The **original** file, byte-for-byte. No changes. |
| 2 | [2_normalized/](2_normalized/) | **NFKC-normalized.** Arabic Presentation Forms folded to canonical Arabic letters; combining diacritics put in canonical order. 0 Presentation Forms remain. |
| 3 | [3_normalized_horizontal/](3_normalized_horizontal/) | Version 2 **+ horizontal NER view.** The `NER_IOB2` column is converted from vertical CoNLL (`TOKEN<TAB>TAG` per line) to the reviewer-friendly horizontal form (`TOKEN/TAG` separated by spaces, one line per sentence). |

## How each was produced

```bash
# 1) original
cp processed_results.xlsx data/1_original/processed_results.xlsx

# 2) NFKC normalization (Unicode)
uv run python normalize_dataset.py processed_results.xlsx \
    data/2_normalized/processed_results.xlsx \
    --detection-report data/2_normalized/pf_detection_report.txt \
    --verification-report data/2_normalized/pf_verification_report.txt

# 3) normalized + horizontal NER view
uv run python xlsx_ner.py to_horizontal \
    data/2_normalized/processed_results.xlsx \
    data/3_normalized_horizontal/processed_results.xlsx \
    --lenient --report data/3_normalized_horizontal/iob2_normalization_report.txt
```

## Notes

* **Two distinct normalizations.** Version 2 is *Unicode* normalization (NFKC) — see the
  project [../README.md](../README.md). Version 3 additionally applies *IOB2 formatting*
  normalization (lenient mode of [../xlsx_ner.py](../xlsx_ner.py)): it repairs structural
  defects (literal newlines/tabs, space-separated cells) and flags tokens that have **no
  tag** with the sentinel `O?` for human review — it never silently guesses `O`.
  See `3_normalized_horizontal/iob2_normalization_report.txt` (142 cells normalized,
  565 tagless tokens flagged).
* All 181 NER cells converted to horizontal (0 skipped).
* Versions 2 and 3 contain **0** Arabic Presentation Forms (verified).
* To convert version 3 back to vertical CoNLL:
  `uv run python xlsx_ner.py to_vertical data/3_normalized_horizontal/processed_results.xlsx out.xlsx`.

## Why Arabic Presentation Forms are normalized (NFKC)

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
* **Editor instability.** Cells visually mutate on entering edit mode, eroding
  linguist trust in the data.

NFKC = **compatibility decomposition (KD)** then **canonical composition (C)**.
Presentation Forms carry a *compatibility decomposition mapping* to their base letter
(e.g. `U+FEEA → U+0647`), so the KD step rewrites every one of them to canonical
Arabic. It is the standard, well-specified, dependency-free way to collapse positional
glyphs, and it is **idempotent** — re-running it changes nothing.

### Risks of NFKC for Arabic-script corpora

NFKC is *lossy for compatibility distinctions*, so know what it does beyond the forms:

* **Ligature expansion shifts offsets.** The LAM-ALEF ligature `U+FEFB` decomposes to
  **two** code points (`U+0644 U+0627`). Any 1→many expansion lengthens the string and
  moves every later character offset.
* **Tatweel is not removed.** Kashida `U+0640` is a normal character; NFKC keeps it.
* **Combining marks are reordered.** NFKC (like NFC) puts diacritics into canonical
  order — e.g. `SHADDA + FATHA` becomes `FATHA + SHADDA`. Beneficial, but it *is* a
  byte-level change to "untouched-looking" cells.
* **Non-Arabic content is also rewritten.** Full-width forms, `ﬁ`-style Latin ligatures,
  superscripts/subscripts, etc. all fold.
* **It does not unify semantic letter variants.** Letters that are *not* compatibility-
  equivalent are left alone — e.g. Arabic yeh `U+064A` vs Farsi yeh `U+06CC`, kaf
  `U+0643` vs keheh `U+06A9` (both used in Kazakh Arabic script and present in this
  data). Unifying those, if ever wanted, is a separate orthographic decision, not NFKC.
* **Visual order is not repaired.** Some glosses were captured in visual (reversed)
  order; NFKC fixes code points but does not reorder characters. Reordering RTL runs
  is a separate problem and is deliberately out of scope.

### Effect on tokens, offsets, and NER labels

* **Whitespace / word tokens: unaffected**, so IOB2 token↔tag alignment is preserved.
  (NFKC maps NBSP `U+00A0` → space, which *could* split a token — the tools count this
  case rather than silently report zero.)
* **Character counts: usually unchanged**, except 1→many expansions like LAM-ALEF.
* **Subword counts: change on purpose** — base letters tokenize into fewer,
  in-vocabulary subwords than Presentation Forms (fewer `[UNK]`).
* **Labels (entity types): never changed** — normalization rewrites surface code
  points only, never the tag column.
* **Character offsets: only shift on a 1→many expansion.** If your annotations use
  character spans, re-align them after normalization, or normalize before annotating.

**Best practice:** normalize the corpus **once, up front**, before tokenization and
annotation, so every downstream stage sees a single canonical surface form.

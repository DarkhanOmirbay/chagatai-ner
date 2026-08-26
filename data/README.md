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

# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

Chagatai NER — the first named-entity recognition system for Chagatai, a historical
Turkic language (13th–20th c.) written in Arabic script. The source text is the
*Shajarei Türki* by Abu al-Ghazi Bahadur Khan, transcribed and annotated into a
181-row `.xlsx` dataset (`Num, ImageFile, Transcript, Translation,
OCR_TEXT_ARABIC, NER_XML, NER_IOB2`). Entity types: `PER, LOC, ORG, DATE, MISC,
EVENT, WORK`.

The repo has two halves:
1. **Data-cleaning CLI tools** (`normalize_dataset.py`, `xlsx_ner.py`, `convert.py`,
   `normalize.py`, `analyze_presentation_forms.py`) — pure stdlib + openpyxl,
   fully unit-tested, used to take the raw annotated spreadsheet through a
   pipeline of fixes into clean IOB2 training data.
2. **Model training/serving** (`chagatai_ner_v3.ipynb`, `chagatai_ner_v4.ipynb`,
   `app.py`) — fine-tunes multilingual transformer models on the cleaned data
   and serves the best one via a Streamlit demo.

`mbert/` holds the current best fine-tuned model's weights/tokenizer
(`bert-base-multilingual-cased`, test F1 = 0.5947), loaded directly by `app.py`.

## Commands

Dependency management is via `uv` (Python ≥3.14, see `pyproject.toml`). Prefix
Python invocations with `uv run` unless a `.venv` is already active.

```bash
# Run the full unit test suite for a module
uv run python -m unittest test_convert -v
uv run python -m unittest test_normalize -v
uv run python -m unittest test_normalization -v

# Run a single test case / method
uv run python -m unittest test_convert.TestSimpleSentence
uv run python -m unittest test_convert.TestSimpleSentence.test_round_trip

# Run all three suites at once
uv run python -m unittest test_convert test_normalize test_normalization -v

# Diagnose Arabic Presentation Forms in a file (read-only)
uv run python analyze_presentation_forms.py processed_results.xlsx

# NFKC-normalize an .xlsx / directory / text file (never mutates input)
uv run python normalize_dataset.py IN.xlsx OUT.xlsx \
    --detection-report DET.txt --verification-report VER.txt

# Convert the NER_IOB2 column between vertical CoNLL and horizontal review format
uv run python xlsx_ner.py to_horizontal IN.xlsx OUT.xlsx [--lenient --report REPORT.txt]
uv run python xlsx_ner.py to_vertical IN.xlsx OUT.xlsx

# Launch the Streamlit NER demo
uv run streamlit run app.py
```

There is no lint/build step configured; correctness is verified via the
`unittest` suites above.

## Data pipeline architecture

The dataset moves through **strictly additive, non-destructive** stages —
every tool writes a *new* file and never mutates its input. Each stage lives
in its own `data/` subfolder so the lineage is inspectable:

```
data/1_original/            byte-for-byte original processed_results.xlsx
        │  normalize_dataset.py  (NFKC: folds Arabic Presentation Forms
        │                         U+FB50–FDFF / U+FE70–FEFF to canonical
        │                         letters; reorders combining diacritics)
        ▼
data/2_normalized/           0 Presentation Forms remain (verified)
        │  xlsx_ner.py to_horizontal --lenient  (formats NER_IOB2 column;
        │                         normalize.py repairs structural defects —
        │                         literal \n/\t, space-separated cells,
        │                         multiword-token splits — and flags any
        │                         token with no tag using sentinel "O?",
        │                         NEVER silently guessing "O")
        ▼
data/3_normalized_horizontal/  reviewer-friendly TOKEN/TAG per sentence,
                                tagless tokens flagged for human QC
```

Key invariants enforced by the tools (see their docstrings for detail):
- **Idempotence**: re-running NFKC normalization changes nothing.
- **Round-trip safety**: `vertical_to_horizontal` → `horizontal_to_vertical`
  reproduces well-formed input byte-for-byte (`convert.py`).
- **No silent labeling**: `normalize.py` only repairs *formatting*; anything
  touching a label's correctness is flagged with `REVIEW_TAG = "O?"` instead
  of guessed, so it can never leak into training data unreviewed.
- **Vertical IOB2 format**: `TOKEN<TAB>TAG` per line, blank line between
  sentences. **Horizontal format**: `TOKEN/TAG` space-separated, one sentence
  per line (used for human review in spreadsheets). Tags follow `_TAG_RE` =
  `O` or `[BI]-[A-Za-z]+`.

## Model training architecture (notebooks)

`chagatai_ner_v4.ipynb` is the canonical, cleaned-up training pipeline (v3 is
the earlier iteration). Flow:

1. Load sentences from the cleaned vertical IOB2 data.
2. **Oversample** sentences containing rare entity types
   (`{DATE, MISC, WORK, EVENT}`) 3x, then shuffle (`seed=42`) and split
   70/15/15 into train/val/test.
3. Build a HF `Dataset`, tokenize with `is_split_into_words=True`, and align
   labels to the first subword of each word (`-100` elsewhere, so subword
   fragments don't get double-counted).
4. `train_model(model_name, ...)` fine-tunes with a **two-phase freeze
   schedule** — bottom `freeze_layers` encoder layers frozen for the first
   `freeze_epochs`, then unfrozen — via `Trainer`/`TrainingArguments`.
   Metrics are computed with `seqeval` (`f1`, `precision`, `recall`).
5. Four backbones are trained and compared: `bert-base-multilingual-cased`
   (mBERT), `xlm-roberta-base`, `xlm-roberta-large`, `dbmdz/bert-base-turkish-cased`.
   Best result on the test set: mBERT, F1 = 0.5947 (per-entity F1 ranges from
   0.71 for `PER` down to 0.00 for rare types like `WORK`/`EVENT` — support is
   very small for those classes).
6. Results per run are written to `results_v{1,3,4}/*.txt` (`table.txt` for
   the comparison table, `infer.txt` for example inference output).

`app.py` (Streamlit) loads a model directory per entry in `MODELS` (currently
only `mbert/` is checked into the repo; `xlmr-large`/`xlmr-base`/`turkish-bert`
paths are referenced but not present locally) and runs the HF `pipeline("ner",
aggregation_strategy="first")` — `"first"` was chosen specifically to fix
Arabic subword fragmentation in aggregated entity spans.

## Working with Arabic/Chagatai text

- All I/O in the CLI tools is UTF-8. Text is RTL Arabic script; when adding
  test fixtures or debugging, be aware combining diacritics and Presentation
  Form glyphs are visually near-identical to their canonical counterparts —
  compare code points, not just rendered glyphs.
- NFKC is lossy in specific, documented ways (ligature expansion shifts
  character offsets, doesn't reorder visually-reversed RTL runs, doesn't unify
  non-compatibility letter variants like yeh/farsi-yeh or kaf/keheh) — see the
  "Risks of NFKC" section in `README.md` before changing normalization logic.

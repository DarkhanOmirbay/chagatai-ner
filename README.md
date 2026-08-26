# Chagatai NER

Training code and data tools for the first named-entity recognition (NER) system
for **Chagatai**, a historical Turkic language (13th–20th c.) written in Arabic
script. The source text is the *Shajarei Türki* by Abu al-Ghazi Bahadur Khan
(17th c.), transcribed and hand-annotated into a 181-sentence dataset.

Entity types: `PER`, `LOC`, `ORG`, `DATE`, `MISC`, `EVENT`, `WORK`.

**Best model (mBERT):** F1 = **0.5947** · Precision 0.5901 · Recall 0.5995 — weights
on the Hugging Face Hub: [Darkhan04/chagatai-ner-mbert](https://huggingface.co/Darkhan04/chagatai-ner-mbert)

## Results

| Model | F1 | Precision | Recall |
| --- | --- | --- | --- |
| **bert-base-multilingual-cased (mBERT)** | **0.5947** | 0.5901 | 0.5995 |
| xlm-roberta-large | 0.5528 | 0.5996 | 0.5128 |
| xlm-roberta-base | 0.4189 | 0.5120 | 0.3544 |
| dbmdz/bert-base-turkish-cased | 0.3936 | 0.4283 | 0.3640 |

Per-entity F1 for mBERT (test set): `PER` 0.71 · `LOC` 0.57 · `ORG` 0.51 ·
`DATE` 0.26 · `MISC` 0.22 · `WORK`/`EVENT` ~0 (very low support). Full reports in
[results_v4/](results_v4/) (and earlier iterations in [results_v1/](results_v1/),
[results_v3/](results_v3/)).

## Repo layout

| Path | Purpose |
| --- | --- |
| [chagatai_ner_v4.ipynb](chagatai_ner_v4.ipynb) | **Canonical training notebook.** Loads cleaned IOB2 data, oversamples rare entity types, splits 70/15/15, fine-tunes mBERT / XLM-R-base / XLM-R-large / Turkish-BERT with a two-phase layer-freeze schedule, and evaluates with `seqeval`. |
| [chagatai_ner_v3.ipynb](chagatai_ner_v3.ipynb) | Earlier training iteration, kept for reference. |
| [app.py](app.py) | Streamlit demo: paste Chagatai text, pick a model, see highlighted entities. |
| [data/](data/) | The dataset through 3 non-destructive cleaning stages (original → NFKC-normalized → horizontal IOB2 view). See [data/README.md](data/README.md) for full lineage and the Unicode normalization write-up. |
| [normalize_dataset.py](normalize_dataset.py), [analyze_presentation_forms.py](analyze_presentation_forms.py) | Detect and NFKC-normalize Arabic Presentation Form characters in the dataset. |
| [convert.py](convert.py), [xlsx_ner.py](xlsx_ner.py), [normalize.py](normalize.py) | Convert the `NER_IOB2` column between vertical CoNLL and horizontal review formats, with a lenient mode that repairs formatting defects and flags (never guesses) missing labels. |
| [test_convert.py](test_convert.py), [test_normalize.py](test_normalize.py), [test_normalization.py](test_normalization.py) | Unit tests for the tools above. |
| [results_v1/](results_v1/), [results_v3/](results_v3/), [results_v4/](results_v4/) | Per-run model comparison tables and example inference output. |

## Setup

Requires Python ≥ 3.14 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

## Training

Open [chagatai_ner_v4.ipynb](chagatai_ner_v4.ipynb) and run it top to bottom
(needs a GPU for reasonable training time). It trains all four backbones and
prints a comparison table plus a per-entity `seqeval` report for the best one.
Model weights for the best run (mBERT) are published at
[Darkhan04/chagatai-ner-mbert](https://huggingface.co/Darkhan04/chagatai-ner-mbert) —
they aren't checked into this repo (weight files are too large for a plain git
repo).

## Demo

```bash
uv run streamlit run app.py
```

Loads a local model directory per entry in `app.py`'s `MODELS` dict — download
the mBERT weights from the [Hugging Face repo](https://huggingface.co/Darkhan04/chagatai-ner-mbert)
into `mbert/` to run the demo locally.

## Data pipeline

The dataset moves through three additive stages, each tool writing a *new*
file and never mutating its input — see [data/README.md](data/README.md) for
the full lineage, commands, and a detailed discussion of the Unicode
normalization involved (why Arabic Presentation Forms break NLP tokenizers,
what NFKC does and doesn't fix, and how it affects NER labels/offsets).

```bash
# Diagnose Arabic Presentation Forms (read-only)
uv run python analyze_presentation_forms.py processed_results.xlsx

# NFKC-normalize an .xlsx / directory / text file
uv run python normalize_dataset.py IN.xlsx OUT.xlsx \
    --detection-report DET.txt --verification-report VER.txt

# Convert the NER_IOB2 column between vertical CoNLL and horizontal review format
uv run python xlsx_ner.py to_horizontal IN.xlsx OUT.xlsx [--lenient --report REPORT.txt]
uv run python xlsx_ner.py to_vertical IN.xlsx OUT.xlsx
```

## Tests

```bash
uv run python -m unittest test_convert test_normalize test_normalization -v
```

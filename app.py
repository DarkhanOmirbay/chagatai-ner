import streamlit as st
import pandas as pd
from transformers import pipeline
import os

# ── Constants ────────────────────────────────────────────────────────────────

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

MODELS = {
    "mBERT  (F1=0.595)": os.path.join(BASE_DIR, "mbert"),
    "XLM-R Large  (F1=0.553)": os.path.join(BASE_DIR, "xlmr-large"),
    "XLM-R Base  (F1=0.419)": os.path.join(BASE_DIR, "xlmr-base"),
    "Turkish BERT  (F1=0.394)": os.path.join(BASE_DIR, "turkish-bert"),
}

MODEL_STATS = {
    "mBERT  (F1=0.595)":        {"F1": 0.5947, "Precision": 0.5901, "Recall": 0.5995},
    "XLM-R Large  (F1=0.553)":  {"F1": 0.5528, "Precision": 0.5996, "Recall": 0.5128},
    "XLM-R Base  (F1=0.419)":   {"F1": 0.4189, "Precision": 0.5120, "Recall": 0.3544},
    "Turkish BERT  (F1=0.394)": {"F1": 0.3936, "Precision": 0.4283, "Recall": 0.3640},
}

ENTITY_COLORS = {
    "PER":   "#4A90D9",
    "LOC":   "#27AE60",
    "ORG":   "#E67E22",
    "DATE":  "#F1C40F",
    "MISC":  "#9B59B6",
    "EVENT": "#E74C3C",
    "WORK":  "#1ABC9C",
}

EXAMPLE_SENTENCE = "چنکز خان نینک ایکنچی اوغلی چغتای خان نینک اولادیندین ماور النهر دا"

PER_ENTITY_STATS = {
    "PER":   {"F1": 0.71, "P": 0.65, "R": 0.78, "support": 774},
    "LOC":   {"F1": 0.57, "P": 0.52, "R": 0.63, "support": 327},
    "ORG":   {"F1": 0.51, "P": 0.52, "R": 0.50, "support": 177},
    "DATE":  {"F1": 0.26, "P": 0.34, "R": 0.21, "support": 56},
    "MISC":  {"F1": 0.22, "P": 0.46, "R": 0.14, "support": 231},
    "WORK":  {"F1": 0.00, "P": 0.00, "R": 0.00, "support": 3},
    "EVENT": {"F1": 0.00, "P": 0.00, "R": 0.00, "support": 0},
}

# ── CSS ──────────────────────────────────────────────────────────────────────

CSS = """
<style>
.rtl-input textarea {
    direction: rtl !important;
    text-align: right !important;
    font-size: 1.1rem !important;
    font-family: 'Noto Naskh Arabic', 'Arial Unicode MS', serif !important;
    line-height: 2 !important;
}
.ner-output {
    direction: rtl;
    text-align: right;
    font-size: 1.25rem;
    font-family: 'Noto Naskh Arabic', 'Arial Unicode MS', serif;
    line-height: 2.5;
    padding: 1rem;
    border: 1px solid #ddd;
    border-radius: 8px;
    background: #fafafa;
}
.entity-span {
    border-radius: 4px;
    padding: 2px 6px;
    margin: 0 2px;
    font-weight: 600;
    color: white;
    white-space: nowrap;
}
.entity-label {
    font-size: 0.65rem;
    font-weight: 700;
    vertical-align: super;
    margin-left: 2px;
    opacity: 0.9;
}
.legend-dot {
    display: inline-block;
    width: 12px;
    height: 12px;
    border-radius: 3px;
    margin-right: 6px;
}
</style>
"""

# ── Model loading ─────────────────────────────────────────────────────────────

@st.cache_resource(show_spinner="Loading model…")
def load_model(model_path: str):
    return pipeline(
        "ner",
        model=model_path,
        tokenizer=model_path,
        aggregation_strategy="first",  # fixes Arabic subword fragmentation (v3 fix)
    )

# ── Helpers ───────────────────────────────────────────────────────────────────

def highlight_entities(text: str, entities: list) -> str:
    """Build RTL HTML with colored entity spans."""
    if not entities:
        return f'<div class="ner-output">{text}</div>'

    parts = []
    prev = 0
    for ent in sorted(entities, key=lambda e: e["start"]):
        start, end = ent["start"], ent["end"]
        label = ent["entity_group"]
        score = ent["score"]
        color = ENTITY_COLORS.get(label, "#888888")

        # plain text before this entity
        if prev < start:
            parts.append(text[prev:start])

        span = (
            f'<span class="entity-span" style="background:{color}" '
            f'title="{label}: {score:.3f}">'
            f'{text[start:end]}'
            f'<sup class="entity-label">{label}</sup>'
            f'</span>'
        )
        parts.append(span)
        prev = end

    if prev < len(text):
        parts.append(text[prev:])

    return '<div class="ner-output">' + "".join(parts) + "</div>"


def entities_to_df(entities: list) -> pd.DataFrame:
    rows = []
    for ent in entities:
        rows.append({
            "Entity": ent["word"],
            "Type": ent["entity_group"],
            "Score": round(ent["score"], 4),
            "Start": ent["start"],
            "End": ent["end"],
        })
    return pd.DataFrame(rows)

# ── Sidebar ───────────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="Chagatai NER Demo",
    page_icon="📜",
    layout="wide",
)
st.markdown(CSS, unsafe_allow_html=True)

with st.sidebar:
    st.title("📜 Chagatai NER")
    st.caption("First NER system for Chagatai — a historical Turkic language (13th–20th c.)")

    st.subheader("Model")
    selected_model_name = st.selectbox(
        "Select model",
        list(MODELS.keys()),
        index=0,
        label_visibility="collapsed",
    )

    stats = MODEL_STATS[selected_model_name]
    st.metric("F1", f"{stats['F1']:.4f}")
    c1, c2 = st.columns(2)
    c1.metric("Precision", f"{stats['Precision']:.4f}")
    c2.metric("Recall", f"{stats['Recall']:.4f}")

    st.divider()
    st.subheader("All models (test set)")
    all_stats_df = pd.DataFrame(MODEL_STATS).T.rename_axis("Model").reset_index()
    all_stats_df["Model"] = all_stats_df["Model"].str.split("(").str[0].str.strip()
    st.dataframe(all_stats_df, hide_index=True, use_container_width=True)

    st.divider()
    st.subheader("Per-entity (mBERT best)")
    per_ent_df = pd.DataFrame(PER_ENTITY_STATS).T.rename_axis("Entity").reset_index()
    st.dataframe(per_ent_df, hide_index=True, use_container_width=True)

    st.divider()
    st.subheader("Entity legend")
    for label, color in ENTITY_COLORS.items():
        st.markdown(
            f'<span class="legend-dot" style="background:{color}"></span>**{label}**',
            unsafe_allow_html=True,
        )

    st.divider()
    st.caption("Source: *Shajarei Türki* by Abu al-Ghazi Bahadur Khan (17th c.)")

# ── Main area ─────────────────────────────────────────────────────────────────

st.title("Chagatai Named Entity Recognition")
st.markdown(
    "Enter Chagatai text in Arabic script. The model will detect **PER**, **LOC**, **ORG**, "
    "**DATE**, **MISC**, **EVENT**, and **WORK** entities."
)

col_input, col_btn = st.columns([5, 1])
with col_input:
    # RTL text area via CSS class injection workaround
    st.markdown('<div class="rtl-input">', unsafe_allow_html=True)
    text_input = st.text_area(
        "Input text",
        value=EXAMPLE_SENTENCE,
        height=100,
        label_visibility="collapsed",
        key="input_text",
    )
    st.markdown("</div>", unsafe_allow_html=True)

with col_btn:
    st.write("")  # vertical alignment nudge
    st.write("")
    run = st.button("▶ Run NER", type="primary", use_container_width=True)

# ── Inference ─────────────────────────────────────────────────────────────────

if run and text_input.strip():
    model_path = MODELS[selected_model_name]
    ner_pipeline = load_model(model_path)

    with st.spinner("Running inference…"):
        results = ner_pipeline(text_input.strip())

    st.subheader("Highlighted entities")
    html = highlight_entities(text_input.strip(), results)
    st.markdown(html, unsafe_allow_html=True)

    st.subheader("Entity table")
    if results:
        df = entities_to_df(results)
        st.dataframe(df, hide_index=True, use_container_width=True)
    else:
        st.info("No entities detected.")

elif run and not text_input.strip():
    st.warning("Please enter some text first.")

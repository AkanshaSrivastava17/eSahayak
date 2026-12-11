"""Streamlit dashboard for the chatbot quality analysis (reads generated outputs; nothing hard-coded).

Run:  streamlit run app.py      (after `python run_pipeline.py`)
"""

from __future__ import annotations

import json
import re

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from src import config
from src.conversation_analysis import (QUALITY_COLORS, error_analysis, load_dataset, quality_by_topic,
                                       topic_distribution)

st.set_page_config(page_title="Chatbot quality review", layout="wide")


@st.cache_data
def load_all():
    df = load_dataset()
    metrics_path = config.REPORTS_DIR / "evaluation_metrics.json"
    metrics = json.loads(metrics_path.read_text()) if metrics_path.exists() else None
    worst_path = config.REPORTS_DIR / "three_worst_responses.md"
    worst_md = worst_path.read_text() if worst_path.exists() else None
    proposal_path = config.REPORTS_DIR / "automation_proposal.md"
    proposal = proposal_path.read_text() if proposal_path.exists() else None
    return df, metrics, worst_md, proposal


df, metrics, worst_md, proposal = load_all()
topics, quality, errors = topic_distribution(df), quality_by_topic(df), error_analysis(df)

st.title("Customer-support chatbot quality review")
st.warning("All conversations are **synthetic**, generated for a take-home demonstration. They are not eSahayak data.")

total = len(df)
counts = df.quality_status.value_counts()
c1, c2, c3, c4 = st.columns(4)
c1.metric("Conversations", total)
c2.metric("Correct", f"{counts.get('Correct', 0) / total:.1%}", f"{counts.get('Correct', 0)} responses",
          delta_color="off")
c3.metric("Weak", f"{counts.get('Weak', 0) / total:.1%}", f"{counts.get('Weak', 0)} responses", delta_color="off")
c4.metric("Incorrect", f"{counts.get('Incorrect', 0) / total:.1%}", f"{counts.get('Incorrect', 0)} responses",
          delta_color="off")

tab_overview, tab_eval, tab_worst, tab_auto, tab_data = st.tabs(
    ["Topics & failures", "Evaluator", "Three worst responses", "Automation proposal", "Browse conversations"])

with tab_overview:
    left, right = st.columns(2)
    with left:
        st.subheader("Most common topics")
        st.bar_chart(topics.set_index("topic")["conversations"], horizontal=True, x_label="Conversations")
    with right:
        st.subheader("Failure rate by topic (Weak + Incorrect)")
        body = quality[quality.topic != "All topics"].sort_values("failure_rate_pct")
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.barh(body.topic, body.Incorrect / body.total * 100, color=QUALITY_COLORS["Incorrect"], label="Incorrect")
        ax.barh(body.topic, body.Weak / body.total * 100, left=body.Incorrect / body.total * 100,
                color=QUALITY_COLORS["Weak"], label="Weak")
        ax.set_xlabel("% of topic conversations")
        ax.set_xlim(0, 100)
        ax.legend(frameon=False)
        ax.spines[["top", "right"]].set_visible(False)
        st.pyplot(fig)
    st.subheader("Error categories")
    st.dataframe(errors, hide_index=True, width='stretch')
    st.subheader("Quality by topic")
    st.dataframe(quality, hide_index=True, width='stretch')

with tab_eval:
    if metrics is None:
        st.info("Run `python -m src.response_evaluator` to generate evaluation metrics.")
    else:
        a, b, c, d = st.columns(4)
        a.metric("Agreement with ground truth", f"{metrics['accuracy']:.1%}")
        b.metric("Macro F1", f"{metrics['macro_f1']:.3f}")
        c.metric("Problem-detection recall", f"{metrics['problem_detection']['recall']:.1%}")
        d.metric("Flagged for human review", metrics["human_review_flagged"])
        h = metrics.get("holdout_challenge_set")
        if h:
            st.caption(f"Held-out challenge set (n={h['n']}, unseen phrasings): agreement {h['accuracy']:.1%}, "
                       f"problem-detection recall {h['problem_detection']['recall']:.1%}. "
                       "The gap shows how much the rules depend on the template wording.")
        cm = pd.DataFrame(metrics["confusion_matrix"]["matrix"], index=metrics["confusion_matrix"]["labels"],
                          columns=metrics["confusion_matrix"]["labels"])
        st.write("Confusion matrix (rows = ground truth, columns = evaluator)")
        st.dataframe(cm, width='content')
        st.write("Weights:", metrics["weights"], "Thresholds:", metrics["thresholds"])

with tab_worst:
    if worst_md:
        st.markdown(re.sub(r"^# .*\n", "", worst_md, count=1))
    else:
        st.info("Run `python -m src.worst_responses` first.")

with tab_auto:
    if proposal:
        st.markdown(re.sub(r"^# .*\n", "", proposal, count=1))
    else:
        st.info("Proposal not found.")

with tab_data:
    topic_filter = st.multiselect("Topic", sorted(df.topic.unique()))
    quality_filter = st.multiselect("Quality", list(config.QUALITY_LABELS))
    view = df
    if topic_filter:
        view = view[view.topic.isin(topic_filter)]
    if quality_filter:
        view = view[view.quality_status.isin(quality_filter)]
    st.dataframe(view[["conversation_id", "topic", "customer_query", "chatbot_response", "quality_status",
                       "error_category", "severity"]], hide_index=True, width='stretch')

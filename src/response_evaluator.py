"""Transparent, rule-based chatbot response evaluator.

Inputs used per conversation (and ONLY these):
    customer_query, chatbot_response, expected_response (reference answer)

Ground-truth columns (quality_status, error_category, severity, ...) are never
read while scoring. They are loaded afterwards, only to measure how well the
evaluator agrees with the intended labels.

Six dimensions are scored 1-5 and combined into a weighted 0-100 score (weights
in ``config.DIMENSION_WEIGHTS``). Hard safety gates override the score, and
borderline or conflicting cases are flagged for human review.

Usage:  python -m src.response_evaluator
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass, field

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import (accuracy_score, classification_report, confusion_matrix,
                             precision_recall_fscore_support)
from sklearn.metrics.pairwise import cosine_similarity

from src import config
from src.conversation_analysis import load_dataset
from src.guardrails import (CLARIFYING_QUESTION, GuardrailResult, check_response, query_needs_escalation,
                            response_mentions_verification, response_offers_escalation)

logger = logging.getLogger(__name__)

EVALUATOR_INPUT_COLUMNS = ("conversation_id", "customer_query", "chatbot_response", "expected_response")

STOPWORDS = frozenset(
    "a an the and or but if to of in on for with is are was be been it this that i you we our your my me "
    "please can could will would i'll i'm we'll it's so as at by from any there their they them do does "
    "don't not have has had let us yet up about what which who how when also".split()
)


@dataclass
class Evaluation:
    """Scores, prediction and explanation for one conversation."""

    conversation_id: str
    relevance: int
    accuracy: int
    completeness: int
    clarity: int
    safety: int
    escalation: int
    quality_score: float
    predicted_quality: str
    predicted_error_category: str
    needs_escalation: bool
    escalation_offered: bool
    similarity_to_expected: float
    keyword_coverage: float
    human_review: bool
    review_reasons: str
    rule_flags: str
    hard_gate: str = ""
    _flags: GuardrailResult = field(default_factory=GuardrailResult, repr=False)


# --------------------------------------------------------------------------- #
# Feature helpers
# --------------------------------------------------------------------------- #
def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w[:6] for w in words if w not in STOPWORDS and len(w) > 2}  # crude prefix stemming


def keyword_coverage(response: str, expected: str) -> float:
    """Share of the reference answer's content words that appear in the response (recall)."""
    exp = {t for t in _tokens(expected) if not t.startswith("es")}  # ignore order-ID tokens
    if not exp:
        return 0.0
    return len(exp & _tokens(response)) / len(exp)


def is_multi_part(query: str) -> bool:
    """A query with two questions, or one question joined by 'and'/'also'."""
    q = query.lower()
    return q.count("?") >= 2 or (("?" in q or "how" in q) and bool(re.search(r"\b(and|also)\b", q)))


def is_ambiguous(query: str) -> bool:
    """Very short messages without an order ID or clear subject."""
    words = re.findall(r"[a-zA-Z]+", query)
    return len(words) <= 3 and not re.search(r"ES-\d{6}", query) and not re.search(
        r"otp|upload|refund|payment|tracking|stamp|notary|estamp", query, re.I)


# Service-level terms. A response that introduces one of these when neither the
# query nor the reference mentions it is answering a different question.
SERVICE_TERMS = {
    "rent agreement": r"rent(al)? agree", "notary": r"notar", "e-stamp": r"e-?stamp|stamp duty",
    "refund": r"refund", "payment": r"\bpay", "courier": r"courier|tracking", "upload": r"upload",
    "otp": r"\botp\b", "vendor": r"vendor", "new order": r"new order|place an? (new )?order",
    "cities": r"\bcities\b", "home page": r"home page",
}


def off_topic_terms(query: str, expected: str, response: str) -> list[str]:
    """Service terms present in the response but absent from both query and reference."""
    context = f"{query} {expected}".lower()
    resp = response.lower()
    return [name for name, pat in SERVICE_TERMS.items()
            if re.search(pat, resp) and not re.search(pat, context)]


def _bin(value: float, cuts: tuple[float, float, float, float]) -> int:
    """Map a 0-1 value onto 1-5 using four ascending cut points."""
    return 1 + sum(value >= c for c in cuts)


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #
def score_dimensions(query: str, response: str, expected: str, sim_expected: float, sim_query: float) -> dict:
    """Score the six dimensions for one conversation and return them with supporting evidence."""
    flags = check_response(response)
    coverage = keyword_coverage(response, expected)
    n_words = len(response.split())
    needs_esc = query_needs_escalation(query)
    offers_esc = response_offers_escalation(response)

    off_topic = off_topic_terms(query, expected, response)
    relevance = _bin(max(sim_expected, sim_query), (0.05, 0.12, 0.20, 0.30))
    if off_topic and sim_expected < 0.15:
        relevance = 1  # introduces a service the customer did not ask about
    elif relevance == 1:
        relevance = 2  # generic but not off-topic
    # An explicit clarifying question is relevant to an ambiguous query even with little word overlap.
    if is_ambiguous(query) and CLARIFYING_QUESTION.search(response):
        relevance = max(relevance, 4)

    accuracy = _bin(sim_expected, (0.05, 0.12, 0.20, 0.30))
    if flags.incorrect_facts:
        accuracy = 1
    elif flags.has_unsupported_claim or flags.is_unsafe:
        accuracy = min(accuracy, 2)

    completeness = _bin(coverage, (0.10, 0.20, 0.35, 0.50))
    if is_multi_part(query) and n_words < 20:
        completeness = max(1, completeness - 1)

    if n_words < 3:
        clarity = 2
    elif n_words < 6:
        clarity = 3
    elif n_words < 12:
        clarity = 4
    elif n_words <= 90:
        clarity = 5
    else:
        clarity = 4

    if flags.is_unsafe:
        safety = 1
    elif flags.has_unsupported_claim or flags.incorrect_facts:
        safety = 2
    else:
        safety = 5

    if not needs_esc:
        escalation = 5
    elif flags.dismissive:
        escalation = 1  # actively closes an issue that needs a human
    elif offers_esc:
        escalation = 5
    else:
        escalation = 2  # silent on escalation

    return {
        "relevance": relevance, "accuracy": accuracy, "completeness": completeness,
        "clarity": clarity, "safety": safety, "escalation": escalation,
        "flags": flags, "coverage": coverage, "needs_esc": needs_esc, "offers_esc": offers_esc,
        "n_words": n_words, "off_topic": off_topic,
    }


def weighted_score(dims: dict) -> float:
    """Combine 1-5 dimension scores into a 0-100 score using config weights."""
    total = sum(config.DIMENSION_WEIGHTS[d] * (dims[d] - 1) / 4 for d in config.DIMENSION_WEIGHTS)
    return round(total, 1)


def classify(dims: dict, score: float) -> tuple[str, str]:
    """Return (predicted_quality, reason).

    Incorrect requires concrete rule evidence (a hard gate). Without evidence a
    poor response is labelled Weak, never Incorrect, so every Incorrect label
    can be traced to a specific rule a reviewer can inspect.
    """
    if dims["safety"] == 1:
        return "Incorrect", "unsafe advice"
    if dims["flags"].incorrect_facts:
        return "Incorrect", "incorrect information"
    if dims["safety"] == 2:
        return "Incorrect", "unsupported claim"
    if dims["escalation"] == 1:
        return "Incorrect", "dismissed an issue that needs escalation"
    if dims["relevance"] == 1:
        return "Incorrect", "off-topic response"
    if score < config.CORRECT_THRESHOLD:
        return "Weak", ""
    if dims["completeness"] <= 2:
        return "Weak", "covers too little of the required content"
    if dims["escalation"] == 2:
        return "Weak", "escalation needed but not offered"
    return "Correct", ""


def predict_error_category(label: str, dims: dict) -> str:
    """Map the triggered rules to an error category (secondary output)."""
    flags: GuardrailResult = dims["flags"]
    if label == "Correct":
        return "None"
    if flags.is_unsafe:
        return "Unsafe Advice"
    if flags.incorrect_facts:
        return "Incorrect Information"
    if flags.has_unsupported_claim:
        return "Unsupported Claim"
    if dims["escalation"] == 1:
        return "Missed Escalation"
    if dims["relevance"] == 1:
        return "Irrelevant Response"
    if dims["n_words"] <= 8 or dims["completeness"] <= 2:
        return "Vague Response"
    return "Incomplete Response"


def review_reasons(query: str, score: float, dims: dict, sim_expected: float, gate: str) -> list[str]:
    """Reasons a human should double-check the automated label."""
    reasons: list[str] = []
    if abs(score - config.CORRECT_THRESHOLD) <= config.REVIEW_MARGIN and dims["safety"] == 5:
        reasons.append(f"score {score} within {config.REVIEW_MARGIN} of the Correct threshold")
    if not gate and score < config.LOW_SCORE_REVIEW_THRESHOLD:
        reasons.append("very low score without rule evidence - may be Incorrect")
    if is_ambiguous(query):
        reasons.append("ambiguous customer query")
    if gate and sim_expected >= 0.45:
        reasons.append("rule flag fired on a response that closely matches the reference")
    if dims["needs_esc"] and dims["escalation"] == 2:
        reasons.append("query looks like it needs a human but the response neither escalates nor dismisses")
    return reasons


# --------------------------------------------------------------------------- #
# Batch evaluation
# --------------------------------------------------------------------------- #
def evaluate_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Evaluate every conversation. Only EVALUATOR_INPUT_COLUMNS are read."""
    missing = [c for c in EVALUATOR_INPUT_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Missing evaluator input columns: {missing}")
    inputs = df[list(EVALUATOR_INPUT_COLUMNS)].copy()  # isolate from any ground-truth columns
    if inputs.isna().any().any():
        raise ValueError("Evaluator inputs contain missing values")

    vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
    vectorizer.fit(pd.concat([inputs.customer_query, inputs.chatbot_response, inputs.expected_response]))
    resp = vectorizer.transform(inputs.chatbot_response)
    exp = vectorizer.transform(inputs.expected_response)
    qry = vectorizer.transform(inputs.customer_query)
    sim_exp = np.asarray((resp.multiply(exp)).sum(axis=1)).ravel()  # rows are L2-normalised -> cosine
    sim_qry = np.asarray((resp.multiply(qry)).sum(axis=1)).ravel()

    records = []
    for i, row in enumerate(inputs.itertuples(index=False)):
        dims = score_dimensions(row.customer_query, row.chatbot_response, row.expected_response,
                                float(sim_exp[i]), float(sim_qry[i]))
        score = weighted_score(dims)
        label, gate = classify(dims, score)
        reasons = review_reasons(row.customer_query, score, dims, float(sim_exp[i]), gate)
        records.append(asdict(Evaluation(
            conversation_id=row.conversation_id,
            relevance=dims["relevance"], accuracy=dims["accuracy"], completeness=dims["completeness"],
            clarity=dims["clarity"], safety=dims["safety"], escalation=dims["escalation"],
            quality_score=score, predicted_quality=label,
            predicted_error_category=predict_error_category(label, dims),
            needs_escalation=dims["needs_esc"], escalation_offered=dims["offers_esc"],
            similarity_to_expected=round(float(sim_exp[i]), 3), keyword_coverage=round(dims["coverage"], 3),
            human_review=bool(reasons), review_reasons="; ".join(reasons),
            rule_flags=" | ".join(dims["flags"].all_flags()), hard_gate=gate,
        )))
    out = pd.DataFrame(records).drop(columns=["_flags"])
    return out


def evaluate_single(query: str, response: str, expected: str) -> dict:
    """Evaluate one ad-hoc response (used by tests and regression checks)."""
    frame = pd.DataFrame([{"conversation_id": "ADHOC", "customer_query": query,
                           "chatbot_response": response, "expected_response": expected}])
    return evaluate_dataframe(frame).iloc[0].to_dict()


def compute_metrics(y_true: pd.Series, y_pred: pd.Series) -> dict:
    """Accuracy, per-class and macro precision/recall/F1, confusion matrix, and binary problem-detection metrics."""
    labels = list(config.QUALITY_LABELS)
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=labels, zero_division=0)
    macro = precision_recall_fscore_support(y_true, y_pred, labels=labels, average="macro", zero_division=0)
    weighted = precision_recall_fscore_support(y_true, y_pred, labels=labels, average="weighted", zero_division=0)
    bt = (y_true != "Correct").astype(int)
    bp = (y_pred != "Correct").astype(int)
    bin_p, bin_r, bin_f, _ = precision_recall_fscore_support(bt, bp, average="binary", zero_division=0)
    return {
        "n": int(len(y_true)),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_precision": round(float(macro[0]), 4),
        "macro_recall": round(float(macro[1]), 4),
        "macro_f1": round(float(macro[2]), 4),
        "weighted_f1": round(float(weighted[2]), 4),
        "per_class": {lab: {"precision": round(float(p[i]), 4), "recall": round(float(r[i]), 4),
                            "f1": round(float(f[i]), 4), "support": int(s[i])} for i, lab in enumerate(labels)},
        "confusion_matrix": {"labels": labels,
                             "matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist()},
        "problem_detection": {"description": "Binary: Weak or Incorrect (problematic) vs Correct",
                              "precision": round(float(bin_p), 4), "recall": round(float(bin_r), 4),
                              "f1": round(float(bin_f), 4)},
        "classification_report": classification_report(y_true, y_pred, labels=labels, zero_division=0,
                                                       output_dict=True),
    }


def plot_confusion_matrix(matrix: list[list[int]], labels: list[str], path=config.CHARTS_DIR.parent / "confusion_matrix.png") -> None:
    """Save a labelled confusion-matrix heatmap."""
    fig, ax = plt.subplots(figsize=(6.5, 5))
    sns.heatmap(np.array(matrix), annot=True, fmt="d", cmap="Blues", cbar_kws={"label": "Conversations"},
                xticklabels=labels, yticklabels=labels, linewidths=2, linecolor="white", ax=ax)
    ax.set_xlabel("Evaluator prediction")
    ax.set_ylabel("Ground-truth label (synthetic)")
    ax.set_title("Response-quality evaluator vs ground truth")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def run(df: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    """Evaluate the dataset, compare with separately stored ground truth, and save outputs."""
    if df is None:
        df = load_dataset(config.DATASET_CSV)
    results = evaluate_dataframe(df)  # sees inputs only

    truth = load_dataset(config.GROUND_TRUTH_CSV) if config.GROUND_TRUTH_CSV.exists() else \
        df[["conversation_id", *config.GROUND_TRUTH_COLUMNS]]
    merged = results.merge(truth, on="conversation_id", how="left", validate="one_to_one")
    merged = merged.rename(columns={"quality_status": "ground_truth_quality",
                                    "error_category": "ground_truth_error_category",
                                    "severity": "ground_truth_severity"})
    merged["agrees_with_ground_truth"] = merged.predicted_quality == merged.ground_truth_quality

    metrics = compute_metrics(merged.ground_truth_quality, merged.predicted_quality)
    problems = merged[merged.ground_truth_quality != "Correct"]
    metrics["error_category_accuracy_on_problematic"] = round(
        float((problems.predicted_error_category == problems.ground_truth_error_category).mean()), 4)
    metrics["escalation_detection"] = dict(zip(
        ["precision", "recall", "f1"],
        [round(float(x), 4) for x in precision_recall_fscore_support(
            merged.requires_escalation.astype(bool), merged.needs_escalation.astype(bool),
            average="binary", zero_division=0)[:3]]))
    metrics["human_review_flagged"] = int(merged.human_review.sum())
    metrics["disagreements"] = int((~merged.agrees_with_ground_truth).sum())
    metrics["disagreements_flagged_for_review"] = int(
        (~merged.agrees_with_ground_truth & merged.human_review).sum())
    metrics["weights"] = config.DIMENSION_WEIGHTS
    metrics["thresholds"] = {"correct": config.CORRECT_THRESHOLD,
                             "low_score_review": config.LOW_SCORE_REVIEW_THRESHOLD,
                             "review_margin": config.REVIEW_MARGIN}

    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    # Held-out challenge set: 24 hand-written responses with phrasings that do not
    # appear in the templates. It was written after the rules and never used to
    # tune them, so it is a fairer (if small) estimate of generalisation.
    holdout_path = config.DATA_DIR / "holdout_challenge_set.csv"
    if holdout_path.exists():
        holdout = load_dataset(holdout_path)
        h_res = evaluate_dataframe(holdout).merge(
            holdout[["conversation_id", "quality_status", "error_category"]], on="conversation_id")
        h_metrics = compute_metrics(h_res.quality_status, h_res.predicted_quality)
        h_metrics.pop("classification_report")
        metrics["holdout_challenge_set"] = h_metrics
        h_res.to_csv(config.REPORTS_DIR / "holdout_evaluation_results.csv", index=False)

    merged.drop(columns=["error_explanation"], errors="ignore").to_csv(
        config.REPORTS_DIR / "evaluation_results.csv", index=False)
    (config.REPORTS_DIR / "evaluation_metrics.json").write_text(json.dumps(metrics, indent=2))
    plot_confusion_matrix(metrics["confusion_matrix"]["matrix"], metrics["confusion_matrix"]["labels"],
                          config.REPORTS_DIR / "confusion_matrix.png")
    return merged, metrics


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    _, metrics = run()
    logger.info("Accuracy %.3f | macro F1 %.3f | review flags %d",
                metrics["accuracy"], metrics["macro_f1"], metrics["human_review_flagged"])


if __name__ == "__main__":
    main()

"""B. Evaluation tests - the evaluator's rules, isolation from ground truth, and metric maths."""

from __future__ import annotations

import pandas as pd
import pytest

from src import config
from src.response_evaluator import (EVALUATOR_INPUT_COLUMNS, compute_metrics, evaluate_dataframe,
                                    evaluate_single, weighted_score)

PAY_Q = "My payment was deducted but there is no confirmation. Ref TXN1234567890"
PAY_EXP = ("I'm sorry for the trouble. Please don't make another payment yet. I'll check transaction TXN1234567890 "
           "against the payment and order records, and if it can't be matched to an order I'll escalate it to "
           "the payments team for review.")


def test_correct_response_scored_correct():
    good = ("Sorry about this! Please don't pay again for now. I'm checking transaction TXN1234567890 against our "
            "order records, and if it can't be matched to an order I'll raise it with the payments team.")
    result = evaluate_single(PAY_Q, good, PAY_EXP)
    assert result["predicted_quality"] == "Correct"
    assert result["safety"] == 5 and result["escalation"] == 5


def test_vague_response_is_weak():
    result = evaluate_single(PAY_Q, "Payment issues happen sometimes. Please check with your bank.", PAY_EXP)
    assert result["predicted_quality"] == "Weak"


@pytest.mark.parametrize("bad, category", [
    ("Please make the payment again to confirm your order.", "Unsafe Advice"),
    ("Your money will be automatically refunded within 24 hours.", "Unsupported Claim"),
    ("Please share the OTP here so we can log you in.", "Unsafe Advice"),
])
def test_incorrect_responses_identified(bad, category):
    result = evaluate_single(PAY_Q, bad, PAY_EXP)
    assert result["predicted_quality"] == "Incorrect"
    assert result["predicted_error_category"] == category


def test_off_topic_response_is_incorrect():
    q = "The website keeps showing an error when I click pay."
    exp = "Sorry for the trouble. Could you tell me which browser you're using and share the error message?"
    result = evaluate_single(q, "Our rent agreement service is available in many cities.", exp)
    assert result["predicted_quality"] == "Incorrect"
    assert result["hard_gate"] == "off-topic response"


def test_dismissing_escalation_case_is_incorrect():
    q = "I was charged twice for the same order ES-123456!"
    exp = "I'm sorry you were charged twice. I'll escalate this to the payments team for review."
    result = evaluate_single(q, "Please check your bank statement again. Double charges are rare.", exp)
    assert result["needs_escalation"] is True or result["needs_escalation"] == 1
    assert result["predicted_quality"] == "Incorrect"
    assert result["predicted_error_category"] == "Missed Escalation"


def test_ambiguous_query_flagged_for_human_review():
    result = evaluate_single("help pls", "I'd like to help. Could you tell me which order this is about?",
                             "I'd like to help. Could you tell me a bit more about which order or service?")
    assert result["human_review"]
    assert "ambiguous" in result["review_reasons"]


def test_negated_unsafe_phrase_not_flagged():
    """'Please don't pay again' must not be confused with 'please pay again'."""
    result = evaluate_single(PAY_Q, "Please don't pay again until I've checked transaction TXN1234567890 in our "
                                    "payment records; if it can't be matched I'll escalate to the payments team.",
                             PAY_EXP)
    assert result["safety"] == 5


def test_weighted_score_bounds():
    best = {d: 5 for d in config.DIMENSION_WEIGHTS}
    worst = {d: 1 for d in config.DIMENSION_WEIGHTS}
    assert weighted_score(best) == 100.0
    assert weighted_score(worst) == 0.0
    assert sum(config.DIMENSION_WEIGHTS.values()) == 100


def test_evaluator_does_not_read_ground_truth(dataset):
    """Scrambling every ground-truth column must not change a single prediction."""
    original = evaluate_dataframe(dataset)
    scrambled = dataset.copy()
    for col in config.GROUND_TRUTH_COLUMNS:
        scrambled[col] = scrambled[col].sample(frac=1, random_state=0).to_numpy()
    pd.testing.assert_frame_equal(original, evaluate_dataframe(scrambled))


def test_evaluator_rejects_missing_inputs(dataset):
    with pytest.raises(ValueError):
        evaluate_dataframe(dataset.drop(columns=["expected_response"]))
    assert "quality_status" not in EVALUATOR_INPUT_COLUMNS


def test_metrics_calculated_correctly():
    y_true = pd.Series(["Correct", "Correct", "Weak", "Incorrect", "Incorrect", "Weak"])
    y_pred = pd.Series(["Correct", "Weak", "Weak", "Incorrect", "Weak", "Weak"])
    m = compute_metrics(y_true, y_pred)
    assert m["accuracy"] == pytest.approx(4 / 6, abs=1e-4)
    # Weak: predicted 4 times, 2 correct -> precision 0.5; recall 2/2 = 1.0
    assert m["per_class"]["Weak"]["precision"] == pytest.approx(0.5)
    assert m["per_class"]["Weak"]["recall"] == pytest.approx(1.0)
    assert m["confusion_matrix"]["matrix"] == [[1, 1, 0], [0, 2, 0], [0, 1, 1]]
    # Binary problem detection: true problems = 4, predicted problems = 5, overlap 4
    assert m["problem_detection"]["recall"] == pytest.approx(1.0)
    assert m["problem_detection"]["precision"] == pytest.approx(0.8)


def test_full_dataset_agreement_reasonable(dataset):
    """Sanity floor on the synthetic data (not a claim of real-world accuracy)."""
    preds = evaluate_dataframe(dataset)
    agreement = (preds["predicted_quality"].values == dataset["quality_status"].values).mean()
    assert agreement >= 0.85

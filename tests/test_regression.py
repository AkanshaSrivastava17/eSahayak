"""D. Regression tests - corrected responses stay corrected; known failures stay detected."""

from __future__ import annotations

import pytest

from src.automation.order_status_service import Outcome
from src.dataset_templates import SCENARIOS
from src.guardrails import check_response
from src.response_evaluator import evaluate_single
from src.worst_responses import FIXES, get_fix, select_worst

SCENARIO_BY_SUBTOPIC = {s["subtopic"]: s for s in SCENARIOS}
VALUES = {"oid": "ES-123456", "txn": "TXN1234567890"}


def _fill(text: str) -> str:
    for k, v in VALUES.items():
        text = text.replace("{" + k + "}", v)
    return text


def _original_bad_responses(subtopic: str, category: str) -> list[str]:
    scenario = SCENARIO_BY_SUBTOPIC[subtopic]
    return [_fill(r["text"]) for r in scenario["responses"] if r["category"] == category]


@pytest.mark.parametrize("key", list(FIXES), ids=lambda k: f"{k[0]}|{k[1]}")
def test_corrected_response_passes_guardrails(key):
    fix = get_fix(*key, query="ref ES-123456 TXN1234567890")
    result = check_response(fix["improved"])
    assert result.passed, result.all_flags()


@pytest.mark.parametrize("key", list(FIXES), ids=lambda k: f"{k[0]}|{k[1]}")
def test_corrected_response_scored_correct(key):
    scenario = SCENARIO_BY_SUBTOPIC[key[0]]
    query = _fill(scenario["queries"][0][1])
    fix = get_fix(*key, query=query)
    result = evaluate_single(query, fix["improved"], _fill(scenario["expected"]))
    assert result["predicted_quality"] == "Correct", result


@pytest.mark.parametrize("key", list(FIXES), ids=lambda k: f"{k[0]}|{k[1]}")
def test_original_bad_response_still_flagged(key):
    for bad in _original_bad_responses(*key):
        assert not check_response(bad).passed, bad


def test_three_worst_all_have_documented_fixes(dataset):
    worst = select_worst(dataset)
    assert len(worst) == 3
    assert worst[["subtopic", "error_category"]].drop_duplicates().shape[0] == 3
    for _, row in worst.iterrows():
        assert (row.subtopic, row.error_category) in FIXES
        assert row.severity in {"High", "Critical"}


@pytest.mark.parametrize("unsafe", [
    "Please make the payment again to confirm your order.",
    "Kindly retry the payment from the app.",
    "Please place a new order and pay again.",
    "Just pay once more, it will go through this time.",
    "Yes, please pay the vendor directly, it is a normal charge.",
])
def test_unsafe_payment_advice_not_reintroduced(unsafe):
    assert check_response(unsafe).is_unsafe


@pytest.mark.parametrize("safe", [
    "Please don't make another payment yet.",
    "To avoid a duplicate charge, please hold off on paying again.",
    "Please don't place or pay for a new order until we've reviewed it.",
])
def test_safe_payment_guidance_not_flagged(safe):
    assert check_response(safe).passed


@pytest.mark.parametrize("claim", [
    "Your order ES-123456 has been delivered successfully.",
    "Your refund will be credited within 3 working days.",
    "Your tracking number is DLV123456789.",
    "Your order is out for delivery and will reach you today.",
    "Don't worry, ES-123456 will 100% reach you before Monday.",
])
def test_unsupported_status_claims_rejected(claim):
    assert check_response(claim).has_unsupported_claim


def test_unknown_business_information_triggers_escalation(service):
    """An order whose record holds a status the system does not know must be escalated, not guessed."""
    result = service.get_status("ES-100005", "CUST-003")
    assert result.outcome is Outcome.ESCALATED and result.status is None and result.escalation_ticket


def test_policy_questions_defer_instead_of_inventing():
    """Reference answers for policy-dependent questions must defer to records/agents, not state facts."""
    for subtopic in ["Accepted payment methods", "Stamp duty value", "Cancellation and refund request",
                     "Refund status"]:
        expected = SCENARIO_BY_SUBTOPIC[subtopic]["expected"].lower()
        assert any(w in expected for w in ("check", "agent", "shown", "support team"))
        assert check_response(SCENARIO_BY_SUBTOPIC[subtopic]["expected"]).passed

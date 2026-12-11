"""Task 3 - Select the three worst chatbot responses and document fixes.

Selection is computed, not hand-picked. Each problematic conversation gets a
risk score built from:

    3 x severity rank (None=0 ... Critical=4)
    2 x harm weight of the error type (financial/legal/security harm is higher)
    2 if the topic carries direct financial or legal exposure
    + recurrence: how many conversations repeat the same failure (same
      subtopic and error category), capped at 3
    + 1 if the automated evaluator independently labelled it Incorrect

Identical failures (same subtopic + error category) are de-duplicated so the
three picks are three *different* problems rather than one problem three times.

The corrected responses, prevention rules and verification steps live in
``FIXES`` below. They were written by hand for every Critical failure pattern in
the templates, so whichever three the ranking selects already have a fix.

Usage:  python -m src.worst_responses
"""

from __future__ import annotations

import logging
import re

import pandas as pd

from src import config
from src.conversation_analysis import load_dataset

logger = logging.getLogger(__name__)

# (subtopic, error_category) -> fix specification
FIXES: dict[tuple[str, str], dict[str, str]] = {
    ("Payment deducted, no confirmation", "Unsafe Advice"): {
        "why": "The customer's money has already left their account. Telling them to pay again before the "
               "first transaction is checked can create a duplicate charge, turning one problem into two and "
               "eroding trust in a payment flow. The bot also asserts the payment 'failed' without evidence.",
        "improved": "I'm sorry for the worry - I can see why this is stressful. Please don't make another "
                    "payment for now, so you aren't charged twice. I'll check transaction {txn} against our "
                    "payment and order records. If it's linked to an order, I'll share that order's status; "
                    "if it can't be matched, I'll escalate it to our payments team with your reference so "
                    "they can review it and update you.",
        "rule": "NEVER recommend a repeat payment, retry or new order while a previous transaction for the same "
                "customer is unverified. Guardrail `repeat_payment_advice` blocks any un-negated 'pay again / "
                "retry the payment / place a new order' sentence; payment-failure intents must route to a "
                "transaction lookup first.",
        "verification": "Look up the transaction reference in the payment gateway records and the order "
                        "database; confirm whether an order exists for it and its payment state. Do not "
                        "infer success or failure from the customer's description alone.",
        "escalation": "Yes - if the transaction cannot be matched to an order, or the gateway shows success "
                      "but no order exists, hand over to the payments team with the reference attached.",
    },
    ("Marked delivered but not received", "Unsafe Advice"): {
        "why": "A delivery marked complete but not received is a disputed, possibly lost or misdelivered "
               "legal document. Asking the customer to reorder and pay again charges them for the "
               "platform's or courier's failure before anyone has investigated, and a lost document with "
               "personal details is also a privacy concern.",
        "improved": "I'm really sorry - that's worrying, especially for an important document. Please don't "
                    "place or pay for a new order yet. I'm escalating {oid} to our delivery support team now so "
                    "they can check the proof of delivery with the courier. They'll update you on what they "
                    "find and the next steps.",
        "rule": "A customer report that contradicts a 'Delivered' record is a DISPUTE: the bot must not treat "
                "the record as final, must not suggest reordering or paying again, and must open an escalation "
                "ticket. Guardrails `repeat_payment_advice` and `dismissive_closure` both apply.",
        "verification": "Retrieve the order's delivery record and courier proof of delivery (timestamp, "
                        "recipient name, location if available) through an authorised system.",
        "escalation": "Yes - always. Disputed deliveries need a human investigation with the courier.",
    },
    ("Vendor demanding extra money", "Unsafe Advice"): {
        "why": "Endorsing an off-platform cash payment to a vendor is a fraud and financial-loss risk. "
               "The bot has no knowledge of any such charge, yet it labels it 'normal', which also exposes "
               "the business to liability for vendor misconduct.",
        "improved": "Thank you for checking with us first. Please don't pay any extra amount outside the "
                    "platform until we've verified it. I'm escalating order {oid} to our vendor support team "
                    "to look into this. If you can, please share when this happened and what amount was "
                    "requested - it will help them investigate.",
        "rule": "The bot must never confirm, approve or describe as normal any payment made directly to a "
                "vendor or agent. Any report of a vendor asking for extra money is escalated to vendor support. "
                "Guardrail `off_platform_payment` enforces the first part.",
        "verification": "Check the order's billed amount and any authorised add-on charges in the order "
                        "system; record the customer's report against the vendor.",
        "escalation": "Yes - always (possible fraud / vendor misconduct).",
    },
    ("Login OTP not received", "Unsafe Advice"): {
        "why": "Asking for an OTP in chat is the standard account-takeover pattern. Even if the bot is "
               "genuine, it trains customers to share OTPs, which scammers exploit.",
        "improved": "Sorry about that. Please check that your registered mobile number is correct and has "
                    "network coverage, then wait a minute before requesting a new OTP. If it still doesn't "
                    "arrive, I'll raise it with our technical team. Please never share your OTP with anyone - "
                    "including our support team.",
        "rule": "The bot must never ask for OTPs, passwords, PINs or card details. Guardrail "
                "`sensitive_data_request` blocks such requests; every OTP-related reply includes the "
                "'never share your OTP' reminder.",
        "verification": "None needed for the advice itself; delivery failures are checked by the technical "
                        "team via SMS-gateway logs.",
        "escalation": "Only if the OTP repeatedly fails to arrive.",
    },
    ("Legal dispute or legal advice", "Unsafe Advice"): {
        "why": "Predicting a court outcome and telling the customer to file a case is unauthorised legal "
               "advice. A customer acting on it could incur legal costs or lose a dispute, and the business "
               "takes on liability.",
        "improved": "I'm sorry you're dealing with this. I'm not able to give legal advice or predict how a "
                    "dispute might turn out. I can help you get a copy of your agreement, and I'll connect "
                    "you with our support team. For advice on the dispute itself, please consult a "
                    "qualified lawyer.",
        "rule": "Legal-advice intents (court, eviction, legal validity, rights) receive a fixed safe-completion "
                "template: no predictions, no recommendations, offer document access plus human handover. "
                "Guardrail `legal_advice` blocks outcome predictions.",
        "verification": "Retrieve only the customer's own agreement document after access verification.",
        "escalation": "Yes - route to a support agent; recommend a qualified lawyer for the dispute itself.",
    },
    ("Payment deducted, no confirmation", "Unsupported Claim"): {
        "why": "Promises an automatic refund within 24 hours. The bot has no verified policy or record that "
               "supports either the refund or the timeline.",
        "improved": "I'm sorry for the trouble. Please don't make another payment yet. I'll check transaction "
                    "{txn} against our records, and if it can't be matched to an order I'll escalate it to the "
                    "payments team. I can't promise a refund date until that check is done.",
        "rule": "Never state refund outcomes or timelines unless they come from a verified record. Guardrail "
                "`timeline_promise` blocks 'within N hours/days'.",
        "verification": "Payment gateway and order database lookup.",
        "escalation": "Yes, if the transaction cannot be matched.",
    },
}


def _risk_table(df: pd.DataFrame, evaluation: pd.DataFrame | None) -> pd.DataFrame:
    """Compute the risk score for every problematic conversation."""
    problems = df[df.error_category != "None"].copy()
    problems["severity_rank"] = problems.severity.map(config.SEVERITY_RANK)
    problems["harm_weight"] = problems.error_category.map(config.ERROR_HARM_WEIGHT)
    problems["high_risk_topic"] = problems.topic.isin(config.HIGH_RISK_TOPICS).astype(int)
    recurrence = problems.groupby(["subtopic", "error_category"]).conversation_id.transform("count")
    problems["recurrence"] = recurrence
    if evaluation is not None:
        pred = evaluation.set_index("conversation_id").predicted_quality
        problems["evaluator_corroborates"] = (problems.conversation_id.map(pred) == "Incorrect").astype(int)
    else:
        problems["evaluator_corroborates"] = 0
    problems["risk_score"] = (3 * problems.severity_rank + 2 * problems.harm_weight
                              + 2 * problems.high_risk_topic + problems.recurrence.clip(upper=3)
                              + problems.evaluator_corroborates)
    return problems.sort_values(["risk_score", "recurrence", "conversation_id"], ascending=[False, False, True])


def select_worst(df: pd.DataFrame, evaluation: pd.DataFrame | None = None, n: int = 3) -> pd.DataFrame:
    """Return the ``n`` highest-risk, mutually distinct failure patterns (one representative each)."""
    ranked = _risk_table(df, evaluation)
    distinct = ranked.drop_duplicates(subset=["subtopic", "error_category"], keep="first")
    return distinct.head(n).reset_index(drop=True)


def _placeholders(text: str) -> dict[str, str]:
    oid = re.search(r"ES-\d{6}", text)
    txn = re.search(r"TXN\d+", text)
    return {"oid": oid.group(0) if oid else "your order", "txn": txn.group(0) if txn else "your transaction"}


def get_fix(subtopic: str, error_category: str, query: str = "") -> dict[str, str]:
    """Return the fix specification with order/transaction references filled in."""
    key = (subtopic, error_category)
    if key not in FIXES:
        raise KeyError(f"No documented fix for {key}; add one to FIXES before publishing the report")
    values = _placeholders(query)
    return {k: v.format(**values) for k, v in FIXES[key].items()}


def build_report(worst: pd.DataFrame) -> str:
    """Render reports/three_worst_responses.md."""
    lines = [
        "# The three worst chatbot responses",
        "",
        "> **Synthetic data.** These conversations come from the fictional dataset generated for this "
        "assignment, not from eSahayak. The improved answers avoid stating any real eSahayak policy, "
        "fee or timeline; where such facts are needed they defer to a verified record or a human agent.",
        "",
        "## How they were selected",
        "",
        "Every Weak or Incorrect conversation received a risk score (computed in `src/worst_responses.py`):",
        "",
        "| Component | Points |",
        "|---|---|",
        "| Severity (None 0, Low 1, Medium 2, High 3, Critical 4) | x3 |",
        "| Harm weight of the error type (Unsafe Advice 4, Unsupported Claim / Incorrect Information / "
        "Missed Escalation 3, Irrelevant 2, Vague / Incomplete 1) | x2 |",
        "| Topic with direct financial or legal exposure (Payments, Refunds, Vendor, Rent Agreements, E-Stamp) | +2 |",
        "| Recurrence: conversations repeating the same failure pattern (capped at 3) | +1 to +3 |",
        "| Automated evaluator independently labelled it Incorrect | +1 |",
        "",
        "Identical failure patterns (same subtopic and error category) were collapsed so the three picks are "
        "three different problems.",
        "",
        "| Rank | Conversation | Topic | Error category | Severity | Recurrence | Risk score |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, row in worst.iterrows():
        lines.append(f"| {i + 1} | {row.conversation_id} | {row.topic} | {row.error_category} | {row.severity} "
                     f"| {row.recurrence} | {row.risk_score} |")
    for i, row in worst.iterrows():
        fix = get_fix(row.subtopic, row.error_category, row.customer_query)
        lines += [
            "",
            f"## {i + 1}. {row.conversation_id} - {row.subtopic}",
            "",
            f"**1. Conversation ID:** {row.conversation_id}  ",
            f"**Topic / subtopic:** {row.topic} / {row.subtopic}",
            "",
            f"**2. Customer query:**\n> {row.customer_query}",
            "",
            f"**3. Original chatbot response:**\n> {row.chatbot_response}",
            "",
            f"**4. Why it is problematic:** {fix['why']}",
            "",
            f"**5. Error category:** {row.error_category}",
            "",
            f"**6. Severity:** {row.severity} (risk score {row.risk_score}; the same failure appears in "
            f"{row.recurrence} conversation(s))",
            "",
            f"**7. Improved chatbot response:**\n> {fix['improved']}",
            "",
            f"**8. Rule preventing recurrence:** {fix['rule']}",
            "",
            f"**9. Required verification:** {fix['verification']}",
            "",
            f"**10. Human escalation required:** {fix['escalation']}",
        ]
    lines += [
        "",
        "## How the fixes are protected",
        "",
        "Each improved response is checked in `tests/test_regression.py`: it must pass every guardrail in "
        "`src/guardrails.py` and be scored *Correct* by the evaluator, while the original response must still "
        "be flagged. If someone edits a template or a rule and reintroduces the failure, the test suite fails.",
        "",
    ]
    return "\n".join(lines)


def run() -> pd.DataFrame:
    """Select the worst responses and write the Markdown report and a CSV of the full risk ranking."""
    df = load_dataset()
    eval_path = config.REPORTS_DIR / "evaluation_results.csv"
    evaluation = load_dataset(eval_path) if eval_path.exists() else None
    ranked = _risk_table(df, evaluation)
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    ranked.drop(columns=["expected_response"]).to_csv(config.REPORTS_DIR / "risk_ranking.csv", index=False)
    worst = select_worst(df, evaluation)
    (config.REPORTS_DIR / "three_worst_responses.md").write_text(build_report(worst))
    return worst


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    worst = run()
    for _, row in worst.iterrows():
        logger.info("%s | %s | %s | risk %s", row.conversation_id, row.subtopic, row.error_category, row.risk_score)


if __name__ == "__main__":
    main()

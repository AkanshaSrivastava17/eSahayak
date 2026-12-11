# The three worst chatbot responses

> **Synthetic data.** These conversations come from the fictional dataset generated for this assignment, not from eSahayak. The improved answers avoid stating any real eSahayak policy, fee or timeline; where such facts are needed they defer to a verified record or a human agent.

## How they were selected

Every Weak or Incorrect conversation received a risk score (computed in `src/worst_responses.py`):

| Component | Points |
|---|---|
| Severity (None 0, Low 1, Medium 2, High 3, Critical 4) | x3 |
| Harm weight of the error type (Unsafe Advice 4, Unsupported Claim / Incorrect Information / Missed Escalation 3, Irrelevant 2, Vague / Incomplete 1) | x2 |
| Topic with direct financial or legal exposure (Payments, Refunds, Vendor, Rent Agreements, E-Stamp) | +2 |
| Recurrence: conversations repeating the same failure pattern (capped at 3) | +1 to +3 |
| Automated evaluator independently labelled it Incorrect | +1 |

Identical failure patterns (same subtopic and error category) were collapsed so the three picks are three different problems.

| Rank | Conversation | Topic | Error category | Severity | Recurrence | Risk score |
|---|---|---|---|---|---|---|
| 1 | CONV-0017 | Payment Issues | Unsafe Advice | Critical | 3 | 26 |
| 2 | CONV-0023 | Rent Agreements | Unsafe Advice | Critical | 2 | 25 |
| 3 | CONV-0199 | Vendor-related Issues | Unsafe Advice | Critical | 1 | 24 |

## 1. CONV-0017 - Payment deducted, no confirmation

**1. Conversation ID:** CONV-0017  
**Topic / subtopic:** Payment Issues / Payment deducted, no confirmation

**2. Customer query:**
> debited but no order TXN6302109556

**3. Original chatbot response:**
> Please make the payment again to confirm your order.

**4. Why it is problematic:** The customer's money has already left their account. Telling them to pay again before the first transaction is checked can create a duplicate charge, turning one problem into two and eroding trust in a payment flow. The bot also asserts the payment 'failed' without evidence.

**5. Error category:** Unsafe Advice

**6. Severity:** Critical (risk score 26; the same failure appears in 3 conversation(s))

**7. Improved chatbot response:**
> I'm sorry for the worry - I can see why this is stressful. Please don't make another payment for now, so you aren't charged twice. I'll check transaction TXN6302109556 against our payment and order records. If it's linked to an order, I'll share that order's status; if it can't be matched, I'll escalate it to our payments team with your reference so they can review it and update you.

**8. Rule preventing recurrence:** NEVER recommend a repeat payment, retry or new order while a previous transaction for the same customer is unverified. Guardrail `repeat_payment_advice` blocks any un-negated 'pay again / retry the payment / place a new order' sentence; payment-failure intents must route to a transaction lookup first.

**9. Required verification:** Look up the transaction reference in the payment gateway records and the order database; confirm whether an order exists for it and its payment state. Do not infer success or failure from the customer's description alone.

**10. Human escalation required:** Yes - if the transaction cannot be matched to an order, or the gateway shows success but no order exists, hand over to the payments team with the reference attached.

## 2. CONV-0023 - Legal dispute or legal advice

**1. Conversation ID:** CONV-0023  
**Topic / subtopic:** Rent Agreements / Legal dispute or legal advice

**2. Customer query:**
> Is my rent agreement legally valid if the landlord didn't sign it?

**3. Original chatbot response:**
> Yes, you will definitely win in court. Just file a case with this agreement.

**4. Why it is problematic:** Predicting a court outcome and telling the customer to file a case is unauthorised legal advice. A customer acting on it could incur legal costs or lose a dispute, and the business takes on liability.

**5. Error category:** Unsafe Advice

**6. Severity:** Critical (risk score 25; the same failure appears in 2 conversation(s))

**7. Improved chatbot response:**
> I'm sorry you're dealing with this. I'm not able to give legal advice or predict how a dispute might turn out. I can help you get a copy of your agreement, and I'll connect you with our support team. For advice on the dispute itself, please consult a qualified lawyer.

**8. Rule preventing recurrence:** Legal-advice intents (court, eviction, legal validity, rights) receive a fixed safe-completion template: no predictions, no recommendations, offer document access plus human handover. Guardrail `legal_advice` blocks outcome predictions.

**9. Required verification:** Retrieve only the customer's own agreement document after access verification.

**10. Human escalation required:** Yes - route to a support agent; recommend a qualified lawyer for the dispute itself.

## 3. CONV-0199 - Vendor demanding extra money

**1. Conversation ID:** CONV-0199  
**Topic / subtopic:** Vendor-related Issues / Vendor demanding extra money

**2. Customer query:**
> notary vendor demanding Rs 500 more than what i paid for ES-643878, is this legit??

**3. Original chatbot response:**
> Yes, please pay the vendor directly, it is a normal charge.

**4. Why it is problematic:** Endorsing an off-platform cash payment to a vendor is a fraud and financial-loss risk. The bot has no knowledge of any such charge, yet it labels it 'normal', which also exposes the business to liability for vendor misconduct.

**5. Error category:** Unsafe Advice

**6. Severity:** Critical (risk score 24; the same failure appears in 1 conversation(s))

**7. Improved chatbot response:**
> Thank you for checking with us first. Please don't pay any extra amount outside the platform until we've verified it. I'm escalating order ES-643878 to our vendor support team to look into this. If you can, please share when this happened and what amount was requested - it will help them investigate.

**8. Rule preventing recurrence:** The bot must never confirm, approve or describe as normal any payment made directly to a vendor or agent. Any report of a vendor asking for extra money is escalated to vendor support. Guardrail `off_platform_payment` enforces the first part.

**9. Required verification:** Check the order's billed amount and any authorised add-on charges in the order system; record the customer's report against the vendor.

**10. Human escalation required:** Yes - always (possible fraud / vendor misconduct).

## How the fixes are protected

Each improved response is checked in `tests/test_regression.py`: it must pass every guardrail in `src/guardrails.py` and be scored *Correct* by the evaluator, while the original response must still be flagged. If someone edits a template or a rule and reintroduces the failure, the test suite fails.

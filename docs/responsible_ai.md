# Responsible AI

> **Guiding principle**
> **Automate routine, verified and low-risk tasks. Escalate ambiguous, sensitive or high-risk tasks.**

This prototype is a demonstration. It is **not** a production-ready customer-support system.

## Hallucination prevention

- **Facts come from records, not from generation.** The order-status automation fills a fixed template with
  fields read from the order store. It cannot produce a status, date or tracking number that is not in a
  validated record. In the synthetic data, the worst Order Status failures were exactly this kind of
  hallucination ("has been delivered", "will 100% reach you before Monday").
- **When the record cannot be verified, say so.** Unknown statuses, illegal transitions, future timestamps and
  disputes return `status: null` with "I can't confirm the current status from our records". The unknown status
  text itself ("Lost in transit") is never repeated to the customer; a test checks this.
- **Guardrails on free text.** `src/guardrails.py` flags guarantees, timeline promises and unverified "has been
  refunded/delivered/updated" claims in any chatbot answer.

## Retrieval of verified business information

- Policy-dependent answers (fees, stamp duty, cancellation terms, payment methods, refund timing) are never
  written into responses. Reference answers point to:
  - a verified record ("I'll check…");
  - where the customer will see the authoritative value ("shown at checkout");
  - a human agent.
- A regression test (`test_policy_questions_defer_instead_of_inventing`) keeps it that way.
- In production, policy text should come from a versioned, owner-approved knowledge base. Each answer should
  cite the version it used.

## Customer data privacy

- The bot never asks for ID documents, OTPs, passwords or card details in chat (guardrail
  `sensitive_data_request`). OTP replies include a "never share your OTP" reminder.
- Logs carry a SHA-256-derived pseudonym (`cust_…`), not the raw customer ID. It is unsalted in the demo; production should use a keyed hash (HMAC) so the pseudonym cannot be reversed by brute-forcing IDs. A test asserts the raw ID never
  appears in the log output. Escalation tickets store the same pseudonym.
- The automation's database connection is read-only.
- Production needs: a data-protection review of what is logged and for how long, PII redaction of free-text
  messages before they are stored, and access controls on the ticket queue.

## Authentication and authorisation

- An order's status is returned only to the customer it belongs to.
- "Not your order" and "no such order" give the same 404 response, so the endpoint cannot be used to discover
  valid order IDs.
- Every failed access attempt opens a high-priority ticket for review.
- The demo's header-based identity is a placeholder. Production must use real session or token authentication
  plus rate limiting.

## Human-in-the-loop review

- **In the evaluator.** Borderline scores, ambiguous queries, possible false positives and unhandled escalation
  needs are flagged for review (40 of 200 rows in the synthetic run). An Incorrect label always comes with the
  rule that triggered it, so a reviewer can check the reasoning.
- **In the automation.** Nine escalation reasons, each with a priority, route to a human queue. Ticket
  creation never crashes the customer flow: if storage fails, the ticket is kept in memory and an error is
  logged.
- **For rollout.** Shadow mode and a canary release with human review of disagreements come before any
  customer-facing launch (see `reports/automation_proposal.md`).

## Escalation for sensitive issues

The following always go to a person:
- double charges;
- debits without an order;
- vendors asking for off-platform money;
- vendor no-shows;
- deliveries marked delivered but not received;
- legal disputes;
- urgent delays;
- cancellation and refund requests.

The evaluator scores a response that *dismisses* one of these as Incorrect.

## Avoiding unsupported legal advice

Legal questions (validity, court, eviction, rights) get a fixed safe reply:
- no prediction of the outcome;
- no recommendation to sue;
- an offer to share the customer's own document;
- a hand-over to an agent and a pointer to a qualified lawyer.

The `legal_advice` guardrail blocks "you will win" and "file a case".

## Avoiding unverified refund promises

No refund amount, outcome or timeline is stated unless it comes from a verified record. Patterns such as
"within N days", "has been refunded" and "100% refund no matter what" are flagged. The corrected answers say
that timing depends on verification and bank processing.

## Avoiding duplicate-payment recommendations

This was the top-ranked failure (`three_worst_responses.md`, #1). The rule: **never recommend paying again,
retrying, or placing a new order while a previous transaction is unverified.** The `repeat_payment_advice`
guardrail is negation-aware, so "please don't pay again" passes and "please pay again" fails. Regression tests
cover five unsafe phrasings and three safe ones.

## Auditability and traceability

- Every automation decision emits a structured JSON log line with:
  - event name;
  - order ID;
  - outcome or escalation reason;
  - ticket ID;
  - a pseudonymous customer reference.
- Every evaluator verdict records its dimension scores, the rules that fired and any review reasons
  (`reports/evaluation_results.csv`).
- The dataset, analysis and metrics are deterministic (fixed seed) and regenerated by one command. The test
  report is built from pytest's own JUnit output.

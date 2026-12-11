# Automation proposal: order-status query resolution

> **Scope note.** This is a design proposal plus a small working demonstration built on **fictional** order
> records in SQLite. The statuses (Created, Stamped, Shipped, Delivered) are the illustrative set given in the
> assignment brief. They are not eSahayak's real order lifecycle. Thresholds such as the 10-day "stale" window
> are placeholders for the operations team to set.

## 1. The problem

Customers contact support again and again to ask whether their document has been created, stamped, shipped or
delivered. In the synthetic dataset, **Order Status is the largest topic (30 of 200 conversations, 15%)**. It also
has the most High/Critical errors of any topic (8, tied with Payment Issues). The failures follow one pattern:
the chatbot *states a status it never looked up* ("Your order has been delivered successfully",
"will definitely be delivered tomorrow", "out for delivery" before it even knows the order ID).
Figures: `reports/quality_summary.csv`.

An order-status answer should never be generated text. It should be **read from the order system**. This makes it
the best first candidate for automation:

| Criterion | Why order status qualifies |
|---|---|
| High volume, repetitive | The largest topic in the sample; the same question about different orders |
| Answer exists in a system of record | Status and timestamps live in the order database |
| Low risk if done right | Read-only lookup; no money moves, no legal judgement |
| Clear failure signal | A missing, contradictory or disputed record is easy to detect, and those cases go to a human |

Payment, refund, legal and vendor questions were rejected as first candidates. They involve money or legal
judgement, and the data shows they are where unsafe answers do the most damage (see `three_worst_responses.md`).

## 2. Workflow

Diagram: [`automation_workflow.mmd`](automation_workflow.mmd) (rendered:
[`charts/automation_workflow.png`](charts/automation_workflow.png)).

1. **Intent detection.** A rule-based detector (`is_order_status_query`) recognises plain status questions and
   *excludes* messages about refunds, payments, cancellations, delays and other topics, which go to the general
   flow. A miss is safe: the message falls back to the normal assistant or a human.
2. **Order ID.** If the ID is missing, the bot asks for it. The ID is normalised (`es 123456` → `ES-123456`) and
   validated against `^ES-\d{6}$` before any database call. Malformed input is rejected, so injection strings
   never reach SQL. All queries are parameterised as well.
3. **Access verification.** The order must belong to the authenticated customer. In the demo, an
   `X-Customer-Id` header stands in for a real session token. "Not yours" and "does not exist" return the
   **same** 404 response, so the endpoint cannot be used to discover valid order IDs.
4. **Retrieval.** The order and its full status history are read through a **read-only** connection.
5. **Validation.** The record is trusted only if:
   - the status is one of the known states;
   - the history follows legal one-step transitions (Created→Stamped→Shipped→Delivered) and matches the
     current status;
   - the timestamps parse, have a timezone, are not in the future and never go backwards;
   - there is no open dispute flag.
6. **Response.** A fixed, customer-safe explanation for the verified status plus its last-updated time.
   **No predicted dates.**
7. **Escalation.** Any failed check opens a ticket (`ESC-…`) with a reason and priority, and the customer is told
   a person will follow up. In these cases the API returns `status: null`. The bot never fills the gap with a
   guess. Two cases return the recorded status *as dated history* (not as current fact) together with a ticket:
   - the status has not changed within the stale window;
   - the customer says something is wrong ("delivered but I never received it").
8. **Audit.** Every decision is logged as structured JSON with a hashed customer reference.

### Outcomes and HTTP codes (demo API)

| Outcome | HTTP | Status in body | Ticket |
|---|---|---|---|
| resolved | 200 | verified status | - |
| need_order_id (chat) | 200 | null | - |
| invalid_input | 400 | null | - |
| unauthenticated (no header) | 401 | null | - |
| not_found (missing *or* not owned) | 404 | null | yes |
| escalated (unknown / inconsistent / disputed / future timestamp) | 202 | null | yes |
| escalated (stale, or customer-reported problem) | 202 | last recorded, dated | yes |
| service_unavailable (DB down) | 503 | null | yes |

The real responses from a demo run are in [`automation_demo_output.md`](automation_demo_output.md).

## 3. Implementation (demo)

| File | Role |
|---|---|
| `src/automation/order_status_service.py` | Intent detection, ID validation, repository, record validation, response building, demo data seeding |
| `src/automation/order_status_api.py` | FastAPI app: `GET /orders/{order_id}/status`, `POST /chat`, `GET /health` |
| `src/automation/escalation.py` | Escalation tickets (JSON-lines queue that never crashes the flow), JSON logging, ID masking |
| `src/automation/demo.py` | Runs 18 scenarios against the real app and writes the demo report |

Run it:

```bash
uvicorn src.automation.order_status_api:app --reload
curl -H "X-Customer-Id: CUST-001" http://127.0.0.1:8000/orders/ES-100001/status
```

## 4. How to test it before deployment

Testing moves from cheap and deterministic to realistic and monitored. Each stage has an exit criterion. Failing
it blocks the next stage.

**Stage 1. Unit and contract tests (done in this repo).** `tests/test_automation.py` covers:
- every outcome in the table above;
- injection strings and over-long IDs;
- the enumeration check (404 bodies identical);
- a corrupt or missing database;
- a ticket store that cannot be written;
- logs that must not contain the raw customer ID.

`tests/test_regression.py` makes sure an unknown status is escalated, never guessed.
*Exit: 100% pass in CI on every change.*

**Stage 2. Replay against real historical data (offline).** Take a few thousand past order-status conversations
and the matching order records *as they were at the time*. Run the service on them and compare its answer with:
- what the record really showed;
- what the human agent finally told the customer.

Measure:
- **wrong-status rate**: the bot states a status that differs from the record. Target: **zero**; any case is a bug.
- **coverage**: the share of queries resolved without escalation.
- **escalation precision**: the share of escalations an agent agrees were needed.
- **intent-detector precision and recall**: labelled by agents. The demo's 100% on synthetic data says nothing
  about real traffic.

**Stage 3. Data-quality audit.** Profile the real order table. Look for statuses outside the known set, illegal
transitions, missing timezones and stale records. This sets the real stale window and tells you whether the
escalation volume is manageable.

**Stage 4. Shadow mode.** Run the bot alongside human agents on live traffic. It produces answers, but customers
never see them. Agents review disagreements daily.
*Exit: zero wrong-status answers over an agreed volume, and an escalation rate the support team can absorb.*

**Stage 5. Canary rollout.** Expose the bot to a small share of customers, with:
- a one-click "talk to a person" on every reply;
- a kill switch;
- alerts on escalation-rate spikes, 5xx/503 rates, ticket-store failures and complaint keywords after a
  "resolved" answer.

Widen the rollout gradually.

**Stage 6. Ongoing monitoring and regression.** Every incident becomes a regression test. Re-run Stage 2 on a
fresh sample each time the order lifecycle or a status name changes. Review a random sample of resolved
conversations each week.

**Security review before launch.** Replace the header with real authentication, add rate limiting per customer
and per IP, run a penetration test of the enumeration behaviour, and confirm log retention and PII handling with
the data-protection owner.

## 5. Known gaps in the demo

- The `X-Customer-Id` header is not authentication.
- SQLite with seeded fictional data stands in for the real order API.
- The intent detector is a keyword rule tuned on synthetic phrasing.
- There is no courier-tracking integration. "Shipped" does not include a tracking reference, because the demo has
  no verified source for one.
- There is no multilingual support beyond the Hinglish/typo variants in the dataset.

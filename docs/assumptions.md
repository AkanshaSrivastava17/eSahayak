# Assumptions

This file separates four kinds of statement so a reader always knows what each one rests on.

## A. Facts from the assignment brief

- The applicant is asked to:
  - analyse 200 customer-support conversations and the chatbot's responses;
  - group them by topic;
  - identify incorrect or weak responses and explain why;
  - fix the three worst responses with better answers or rules;
  - propose one support pattern that can be automated safely;
  - explain how to test that automation before deployment.
- The brief says the company would send the 200 conversations. **They were not provided.**
- The illustrative order statuses Created, Stamped, Shipped and Delivered, and the suggested topic list, come
  from the brief I was given.

## B. Assumptions made for the synthetic demonstration

| Assumption | Where it is used | Why |
|---|---|---|
| All 200 conversations, customer messages, chatbot answers and labels are **invented** | `data/` | No real data was provided |
| Topic volumes (Order Status 30 … Vendor 12) | `config.TOPIC_TARGETS` | A plausible spread in which "where is my order" leads; not measured |
| Per-topic failure rates (e.g. Refunds 60%, Technical 31%) are **injected** by design | `config.TOPIC_FAILURE_MIX` | Gives the analysis real variation to find; they are not findings about eSahayak's bot |
| Ground-truth quality, error category and severity were assigned by me, the author | `dataset_templates.py` | No second annotator; see limitations |
| Order IDs look like `ES-NNNNNN`; transactions like `TXN…` | Generator, automation | Invented format |
| The order lifecycle is a strict one-step chain Created→Stamped→Shipped→Delivered | `ALLOWED_TRANSITIONS` | Illustrative statuses from the brief; real lifecycles may branch (cancelled, re-stamped, returned) |
| A status unchanged for 10 days is "stale" | `config.STALE_STATUS_DAYS` | Placeholder for operations to set |
| `X-Customer-Id` header = authenticated customer | API demo | Stand-in for real authentication |
| Severity scale: Critical = direct financial loss, security breach or legal harm; High = false information a customer may act on; Medium = unhelpful or unverified; Low = minor | Labels | Author's rubric |

### Business facts deliberately *not* assumed

No refund timelines, fees, stamp-duty amounts, cancellation rules, accepted payment methods, vendor
commitments, service areas or document checklists are stated as eSahayak facts anywhere in the dataset,
answers or automation. Where a correct answer would need one, the reference answer says it will check a
verified record, shows where the customer will see it (for example, at checkout), or hands over to an agent.

The few general statements in reference answers are hedged ("usually", "generally", "may not be accepted") and
concern widely known Indian practice, not eSahayak policy:
- stamp duty is set by each state;
- an e-stamp is tied to the state where it was issued;
- a notary verifies the signatory's identity;
- a bilateral agreement is normally signed by both parties.

## C. Results calculated from the dataset

Every number in `reports/` and in the README results section is produced by the code at run time:
- `quality_summary.csv`, `error_analysis.csv`, `evaluation_metrics.json`, `risk_ranking.csv`;
- `automation_demo_output.md`;
- `test_results.md`.

Re-running `python run_pipeline.py` regenerates them.

## D. Recommendations for a real production environment

These are recommendations, not things this repo implements:
- Real authentication (session or token) and rate limiting.
- An order API in place of SQLite.
- A data-protection review of logging and retention.
- Reviewer-labelled real data with measured inter-annotator agreement.
- Rules re-tuned on a split of real data.
- Shadow-mode and canary rollout with a kill switch.
- Courier tracking from the courier integration, never generated.

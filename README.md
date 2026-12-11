# Customer-support chatbot quality analysis & safe automation

**eSahayak – Operations Engineer Intern take-home assignment**

> ⚠️ **Synthetic data disclosure.** The 200 conversations were **not** provided with the assignment, so every
> conversation, chatbot answer, label and order record in this repository was **generated for this
> demonstration**. None of it came from eSahayak. Nothing here states a real eSahayak policy, fee, refund
> timeline, vendor commitment or procedure. Where such information would be needed, the answers defer to a
> verified record or a human agent. The project shows *how* the assignment would be done on the real data.

---

## 1. Overview

This is a working Python project that:

1. **analyses** 200 support conversations by topic, quality, error type and severity (CSV, Excel and charts);
2. **evaluates** every chatbot answer with a transparent, rule-based scorer and measures that scorer against
   separately stored ground truth;
3. **ranks and fixes** the three worst answers, with prevention rules that are locked in by regression tests;
4. **automates** one safe pattern, order-status lookup, as a FastAPI + SQLite demo that never states a status it
   has not verified;
5. **tests** all of it with 108 pytest cases;
6. presents the results in a small **Streamlit dashboard**.

## 2. Assignment requirements → where they are answered

| Requirement (from the brief) | Answer |
|---|---|
| Analyse 200 conversations with chatbot responses | `src/conversation_analysis.py` → `reports/conversation_analysis.xlsx`, CSVs, `reports/charts/` |
| Group conversations by topic | Topic Analysis sheet, `reports/topic_distribution.csv` |
| Identify weak or incorrect responses and explain why | Ground-truth explanations in the dataset, plus `src/response_evaluator.py` → `reports/evaluation_results.csv` (scores, rule flags, review reasons) |
| Fix the three worst responses with better answers or rules | `reports/three_worst_responses.md`, `src/guardrails.py`, `tests/test_regression.py` |
| Propose one pattern that can be automated safely | `reports/automation_proposal.md`, `src/automation/` |
| Explain how to test it before deployment | `reports/automation_proposal.md` §4, `tests/test_automation.py` |

## 3. Architecture

```
generate_dataset ──► data/*.csv|xlsx ──┬─► conversation_analysis ──► reports/*.csv, *.xlsx, charts/
 (templates, seed 42)                  ├─► response_evaluator ──► evaluation_results / metrics / confusion matrix
                                       │        ▲ uses guardrails.py (shared safety rules)
                                       └─► worst_responses ──► three_worst_responses.md, risk_ranking.csv
                                                ▲ fixes verified by guardrails + evaluator in regression tests

automation/: intent → order-ID check → access check → read-only DB → record validation → reply | escalate
             (order_status_service.py)  (order_status_api.py: FastAPI)  (escalation.py: tickets + JSON logs)

run_pipeline.py runs everything in order; scripts/run_tests.py writes reports/test_results.md from pytest output.
app.py (Streamlit) reads the generated files only.
```

Configuration (paths, label sets, weights, thresholds, injected failure rates) lives in `src/config.py`, separate
from the logic.

## 4. Technology stack

- Python 3.11+ (developed on 3.13)
- pandas, NumPy
- scikit-learn: TF-IDF and metrics
- Matplotlib and Seaborn: charts
- OpenPyXL: formatted Excel
- FastAPI, Uvicorn and SQLite: automation demo
- pytest
- Streamlit (optional dashboard)

## 5. Folder structure

```
eSahayak-Operations-Engineer/
├── data/
│   ├── customer_support_conversations.csv    # primary synthetic dataset (200 rows)
│   ├── customer_support_conversations.xlsx   # same, formatted, with a disclosure sheet
│   ├── ground_truth_labels.csv               # labels kept apart from evaluator inputs
│   └── holdout_challenge_set.csv             # 24 unseen phrasings for an honest evaluator check
├── src/
│   ├── config.py                 # paths, labels, weights, thresholds
│   ├── dataset_templates.py      # 26 fictional scenarios
│   ├── generate_dataset.py
│   ├── conversation_analysis.py  # Task 1
│   ├── guardrails.py             # shared safety rules
│   ├── response_evaluator.py     # Task 2
│   ├── worst_responses.py        # Task 3
│   ├── excel_utils.py
│   └── automation/               # Task 4
│       ├── order_status_service.py
│       ├── order_status_api.py
│       ├── escalation.py
│       └── demo.py
├── tests/                        # Task 5 (108 tests) + README.md describing each test
├── reports/                      # all generated outputs (see section 18)
├── docs/                         # methodology, assumptions, limitations, responsible_ai
├── scripts/run_tests.py
├── run_pipeline.py
├── app.py
├── requirements.txt
├── AI_USAGE.md
└── .gitignore
```

## 6. Setup & installation

Clone the repository and install dependencies in a virtual environment (Python 3.11+):

```bash
git clone https://github.com/AkanshaSrivastava17/eSahayak.git
cd eSahayak

# macOS / Linux
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

```powershell
# Windows (PowerShell)
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 7. Database initialization & running the project

Runtime artefacts (`data/demo_orders.sqlite3`, `data/escalations.jsonl`, `reports/.pytest_junit.xml`, and Python/pytest caches) are excluded via `.gitignore` and recreated automatically as needed:

- **Demo order database (`data/demo_orders.sqlite3`):** Defined in code (`SCHEMA` and `seed_demo_database()` in `src/automation/order_status_service.py`). Created automatically when you start the FastAPI server (`create_app()`), run `python run_pipeline.py`, or run the initializer directly:
  ```bash
  python -m src.automation.order_status_service
  ```
- **Escalation queue (`data/escalations.jsonl`):** Created automatically on the first escalated request by `EscalationManager.escalate()`.
- **Output directories (`data/`, `reports/`, `reports/charts/`):** Created automatically by each script before writing files.

### Run the full pipeline

```bash
python run_pipeline.py                 # data → evaluation → analysis → worst-3 → demo DB & API demo → tests → output check
```

### Run modules individually

```bash
python -m src.generate_dataset                  # regenerate synthetic CSV/XLSX and ground truth
python -m src.response_evaluator                # score responses & generate evaluation metrics + confusion matrix
python -m src.conversation_analysis             # generate CSVs, conversation_analysis.xlsx and charts
python -m src.worst_responses                   # compute risk ranking & three_worst_responses.md
python -m src.automation.order_status_service   # initialize/reset data/demo_orders.sqlite3
python -m src.automation.demo                   # run 18 end-to-end API/chat scenarios (uses an isolated temp DB)
python scripts/run_tests.py                     # run pytest and update reports/test_results.md (or: python -m pytest)
```

### Run the FastAPI order-status server

Starting the API automatically seeds `data/demo_orders.sqlite3` if it does not exist:

```bash
uvicorn src.automation.order_status_api:app --reload
```

Test it in another terminal (or open `http://127.0.0.1:8000/docs`):

```bash
# macOS / Linux
curl -H "X-Customer-Id: CUST-001" http://127.0.0.1:8000/orders/ES-100001/status
```

```powershell
# Windows (PowerShell)
Invoke-RestMethod -Headers @{"X-Customer-Id"="CUST-001"} http://127.0.0.1:8000/orders/ES-100001/status
```

### Run the Streamlit dashboard

```bash
streamlit run app.py
```

## 8. Results (calculated from the synthetic dataset)

> These numbers describe the **synthetic** data. Per-topic failure rates were *injected by design*
> (`config.TOPIC_FAILURE_MIX`), so the topic ranking shows the analysis recovering the design. It is not a
> finding about eSahayak's chatbot.

**Volume and quality:** 200 conversations.

| Label | Count | Share |
|---|---|---|
| Correct | 106 | 53.0% |
| Weak | 42 | 21.0% |
| Incorrect | 52 | 26.0% |

Overall failure rate: **47.0%**.

**Topics:**
- Order Status 30 (15%), Payment Issues 26 (13%), Rent Agreements 24 (12%), Refunds 20, Courier and
  Delivery 20, Document Uploads 18, E-Stamp Paper 18, Notary 16, Technical 16, Vendor 12.
- Highest failure rates: Refunds 60.0%, Vendor-related 58.3%, Courier 55.0%, Payment 53.8%.
- Highest-risk topic: **Vendor-related Issues** (58.3% failure; 5 of 12 High or Critical).
- Most High/Critical errors: Order Status and Payment Issues (8 each).

**Errors (94 problematic responses):**

| Error category | Count |
|---|---|
| Vague | 24 |
| Unsupported Claim | 21 |
| Incomplete | 18 |
| Unsafe Advice | 12 |
| Missed Escalation | 11 |
| Incorrect Information | 4 |
| Irrelevant | 4 |

Severity: Critical 9, High 31, Medium 43, Low 11.

**Escalation:** 71 conversations needed a human. **42 of them (59%) were not handled correctly** by the bot.
This is the most important operational finding.

## 9. Analysis methodology

Validate the data, then group it by topic and compute:
- counts and shares;
- Correct / Weak / Incorrect counts;
- failure rate = (Weak + Incorrect) / total;
- Incorrect rate;
- High/Critical counts.

Topics are ranked by **risk index** = failure rate + 2 × High/Critical share, because volume alone overweights
harmless vague answers. Details: [docs/methodology.md](docs/methodology.md).

## 10. Evaluation methodology

**Inputs: query, response and reference answer only.** A test proves that ground truth is never read.

Six dimensions, each scored 1–5:

| Dimension | Weight |
|---|---|
| Relevance | 20 |
| Accuracy | 25 |
| Completeness | 15 |
| Clarity | 10 |
| Safety | 20 |
| Escalation | 10 |

Weighted score = Σ w·(s−1)/4, on a 0–100 scale. Evidence comes from TF-IDF similarity to the reference and the
query, keyword coverage, negation-aware guardrail regexes, query risk signals and an off-topic check.

**Thresholds:**
- **Incorrect**: a hard gate fires (unsafe advice, unsupported claim, incorrect fact, dismissed escalation, or
  off-topic). Every Incorrect label names its rule.
- **Correct**: no gate, score ≥ 75, completeness ≥ 3, and escalation handled.
- **Weak**: everything else.

Borderline, ambiguous and conflicting cases get a **human-review flag**.

| Measure (`reports/evaluation_metrics.json`) | Synthetic set (n=200) | **Held-out challenge set (n=24)** |
|---|---|---|
| Accuracy (agreement) | 0.980 | **0.542** |
| Macro precision / recall / F1 | 0.971 / 0.971 / 0.971 | 0.756 / 0.633 / 0.497 |
| Problem detection (Weak+Incorrect vs Correct): precision / recall | 1.000 / 1.000 | 0.875 / **1.000** |
| Escalation-need detection: precision / recall | 1.000 / 0.958 | – |
| Error-category accuracy on problematic rows | 0.734 | – |
| Rows flagged for human review | 40 | – |

The confusion matrix on the synthetic set is in `reports/confusion_matrix.png`. Two Weak answers were predicted
Incorrect and two Incorrect answers were predicted Weak.

**Read the two columns together.** The 98% figure is inflated, because the same author wrote the rules and the
templates. On unseen wordings, the evaluator still caught **every** problematic answer, but it graded 9 of 10
Incorrect ones as only Weak. It is a good triage filter, not a judge. See
[docs/limitations.md](docs/limitations.md).

## 11. The three worst responses and their fixes

These were selected by a computed risk score: severity, harm type, financial or legal exposure, recurrence and
evaluator corroboration. Identical failure patterns were de-duplicated. Full write-up:
[reports/three_worst_responses.md](reports/three_worst_responses.md).

| # | Conversation | Original answer | Why it's dangerous | Prevention rule |
|---|---|---|---|---|
| 1 | CONV-0017 (Payment deducted, no confirmation; Critical; recurs 3×) | "Please make the payment again to confirm your order." | Duplicate charge before the first transaction is verified | Never advise pay again / retry / reorder while a transaction is unverified; look up the transaction first; escalate unmatched debits |
| 2 | CONV-0023 (Rent agreement legal question; Critical) | "Yes, you will definitely win in court. Just file a case with this agreement." | Unauthorised legal advice and outcome prediction | Fixed safe reply for legal intents: no predictions, offer the document, hand over to an agent, recommend a lawyer |
| 3 | CONV-0199 (Vendor demanding extra money; Critical) | "Yes, please pay the vendor directly, it is a normal charge." | Endorses a possibly fraudulent off-platform payment | Never approve off-platform payments; always escalate to vendor support |

Each improved answer passes every guardrail and is scored Correct. Each original answer is still flagged.
Both facts are enforced in `tests/test_regression.py`.

## 12. Automation design: order-status resolution

```
message → order-status intent? → order ID present & valid? → customer authenticated & owns order?
        → read order + history (read-only) → validate (known status, legal transitions, sane timestamps,
          no dispute, not stale) → reply from verified fields   |   otherwise → "can't confirm" + escalation ticket
```

- `GET /orders/{order_id}/status` returns the order ID, status, last-updated time and a customer-safe
  explanation.
- Unknown, inconsistent, disputed or future-dated records return `status: null` and a ticket.
- "Not yours" and "doesn't exist" return identical 404s, so order IDs cannot be enumerated.
- A database outage returns 503 and a ticket.
- Logs are structured JSON with pseudonymous customer references.
- A demo run of 18 scenarios is recorded in `reports/automation_demo_output.md`.
- Design and the pre-deployment test plan: [reports/automation_proposal.md](reports/automation_proposal.md).
- Flowchart: `reports/automation_workflow.mmd`.

## 13. Testing methodology

There are four suites (documented test by test in [tests/README.md](tests/README.md)):

| Suite | What it covers |
|---|---|
| A. Dataset | Size, uniqueness, columns, vocabularies, consistency, reproducibility |
| B. Evaluator | Correct, Weak and Incorrect detection, review flags, ground-truth isolation, metric maths |
| C. Automation | Every outcome path, injection strings, enumeration, database failure, ticket-store failure, log privacy |
| D. Regression | Fixes stay fixed; unsafe payment advice and unsupported status claims stay blocked; unknown information escalates |

The **before-deployment** plan runs in this order:
1. Unit tests.
2. Historical replay (target: zero wrong-status answers).
3. Data-quality audit.
4. Shadow mode.
5. Canary rollout with a kill switch.
6. Continuous regression.

## 14. Actual test results

From [reports/test_results.md](reports/test_results.md), generated from pytest's JUnit output:

**108 passed, 0 failed, 0 skipped.**

| File | Tests |
|---|---|
| `test_automation.py` | 40 |
| `test_dataset.py` | 20 |
| `test_evaluator.py` | 14 |
| `test_regression.py` | 34 |

## 15. Limitations (summary)

- Synthetic, single-author labels. Failure rates were injected.
- The evaluator overfits its own templates (98% vs 54% held-out). Regex rules are brittle to new phrasing and
  typos. There is no multi-turn context.
- The automation uses header-based identity, SQLite, nine fictional orders, a keyword intent detector and a
  strict linear lifecycle.
- **This is not production-ready.** Full list: [docs/limitations.md](docs/limitations.md).

## 16. Responsible AI

> **Automate routine, verified, low-risk tasks. Escalate ambiguous, sensitive or high-risk tasks.**

The project covers:
- hallucination prevention (facts from records only);
- verified retrieval;
- privacy (no OTPs or ID documents in chat, pseudonymous logs, read-only DB);
- authorisation and anti-enumeration;
- human-in-the-loop review;
- escalation for money, legal, fraud and dispute cases;
- no legal advice;
- no unverified refund promises;
- no duplicate-payment advice;
- audit logs.

See [docs/responsible_ai.md](docs/responsible_ai.md).

## 17. AI-assisted development

The project was built with an AI coding assistant working from the applicant's written brief.
[AI_USAGE.md](AI_USAGE.md) records:
- what it did;
- ten concrete problems it found and fixed by running the code (including a wrong claim in its own draft
  docs);
- the decisions the applicant must review personally.

## 18. Deliverables

| Kind | Files |
|---|---|
| Data | `customer_support_conversations.csv` / `.xlsx`, `ground_truth_labels.csv`, `holdout_challenge_set.csv` |
| Analysis | `topic_distribution.csv`, `quality_summary.csv`, `error_analysis.csv`, `conversation_analysis.xlsx` (7 sheets), `charts/topic_distribution.png`, `response_quality.png`, `error_categories.png`, `topic_failure_rates.png` |
| Evaluation | `evaluation_results.csv`, `evaluation_metrics.json`, `confusion_matrix.png`, `holdout_evaluation_results.csv` |
| Worst responses | `three_worst_responses.md`, `risk_ranking.csv` |
| Automation | `automation_proposal.md`, `automation_workflow.mmd`, `charts/automation_workflow.png`, `automation_demo_output.md` |
| Testing | `test_results.md`, `tests/README.md` |
| Docs | `README.md`, `docs/methodology.md`, `docs/assumptions.md`, `docs/limitations.md`, `docs/responsible_ai.md`, `AI_USAGE.md` |

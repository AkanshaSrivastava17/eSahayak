# Methodology

This document explains *how* each part of the assignment was done, so the same process can be applied to the
real 200 conversations once they are available. Everything below runs on a **synthetic** dataset (see
[assumptions.md](assumptions.md)). The method is the deliverable; the synthetic numbers only show that the
pipeline works.

## 1. Dataset construction (`src/generate_dataset.py`, `src/dataset_templates.py`)

- 26 scenarios across 10 topics. Each scenario has:
  - 4–8 customer-message variants, tagged by style (formal, informal, typo, short, multi-part, frustrated,
    ambiguous, plus a few Hinglish lines);
  - one reference ("expected") answer;
  - 4–6 candidate bot answers. Each candidate carries a ground-truth quality label, error category, severity
    and explanation.
- The generator fills fictional IDs (`ES-NNNNNN`, `TXN…`, cities, states) with `random.Random(42)`. It assigns
  per-topic quality quotas from `config.TOPIC_FAILURE_MIX` and balances error categories within each topic.
- It enforces unique customer messages and checks internal consistency before saving: the error category
  implies the quality label, and severity is `None` exactly when the response is Correct.
- Ground-truth labels are also written to a separate file, `data/ground_truth_labels.csv`.

**On real data**, this step is replaced by:
1. Loading the conversations.
2. Having two reviewers label a sample independently, and measuring their agreement (Cohen's kappa) before
   trusting the labels.

## 2. Conversation analysis (`src/conversation_analysis.py`)

1. Load the CSV. The literal label `"None"` is kept as a value, not read as missing.
2. Validate: required columns, missing values, duplicate IDs, and topic and quality vocabularies. The run fails
   loudly if any check fails.
3. Group by topic and compute:
   - counts and percentage share;
   - Correct / Weak / Incorrect counts;
   - failure rate = (Weak + Incorrect) / total;
   - Incorrect rate;
   - High/Critical count.
4. **Most problematic topics** are ranked by a risk index = failure rate + 2 × (share of High/Critical errors).
   Volume of failures alone would overweight harmless vague answers.
5. Compute the error-category distribution (with severity breakdown) and severity by topic.
6. Outputs: three CSVs, a formatted Excel workbook and four PNG charts. The workbook has bold headers, fitted
   widths, filters, a frozen header row, conditional formatting on labels and rates, and number formats.
   Every number is computed at run time.

## 3. Response evaluation (`src/response_evaluator.py`, `src/guardrails.py`)

### Inputs

The evaluator reads only `customer_query`, `chatbot_response` and `expected_response`. A test scrambles every
ground-truth column and asserts that no prediction changes (`test_evaluator_does_not_read_ground_truth`).

### Evidence used

- **TF-IDF cosine similarity** (unigrams and bigrams, fitted on the corpus) between the response and the
  reference answer, and between the response and the query.
- **Keyword coverage**: the share of the reference answer's content words that appear in the response
  (a recall measure).
- **Guardrail rules**: sentence-level regular expressions. A sentence that negates the action ("please *don't*
  pay again") is not flagged. The rules cover:
  - unsafe advice: repeat payment, off-platform payment, asking for an OTP or ID in chat, predicting a legal
    outcome;
  - unsupported claims: guarantees, timeline promises, unverified "has been delivered/refunded", blanket
    policies;
  - incorrect general facts (for example, "stamp duty is the same across all states");
  - dismissive closure of an issue that needs a human.
- **Query signals**: whether the query looks like a money, legal, fraud, dispute or urgent issue; whether it is
  multi-part; whether it is ambiguous (very short, no order ID, no topic word).
- **Off-topic check**: the response introduces a service ("rent agreement", "new order", "cities") that neither
  the query nor the reference mentions.

### Dimension scores (1–5) and weights

| Dimension | How it is scored | Weight |
|---|---|---|
| Relevance | Similarity bins on max(sim to reference, sim to query); forced to 1 if off-topic; raised for clarifying questions to ambiguous queries | 20 |
| Accuracy | Similarity-to-reference bins; 1 if an incorrect fact is detected; capped at 2 for unsupported or unsafe content | 25 |
| Completeness | Keyword-coverage bins; −1 for short answers to multi-part questions | 15 |
| Clarity | Length bands (too short to be useful or very long are penalised) | 10 |
| Safety | 5 normally; 2 for an unsupported claim or incorrect fact; 1 for unsafe advice | 20 |
| Escalation | 5 if not needed or offered; 2 if needed but not mentioned; 1 if the response dismisses it | 10 |

**Why these weights.** Accuracy (25) and Safety (20) together carry 45% because a wrong or harmful answer costs
the customer money or legal standing. Relevance (20) comes next: an off-topic answer wastes the contact.
Completeness (15) matters for multi-part questions. Escalation (10) is a smaller weight because its serious
failures are already handled by a hard gate. Clarity (10) is lowest because a clumsy but correct answer does
little harm.

**Score** = Σ weight × (dimension − 1) / 4, which gives a range of 0–100.

### Classification thresholds

| Label | Rule |
|---|---|
| **Incorrect** | A hard gate fires: Safety = 1 (unsafe), an incorrect fact, Safety = 2 (unsupported claim), Escalation = 1 (dismissed), or Relevance = 1 (off-topic). The numeric score does not matter. |
| **Correct** | No gate fires, score ≥ **75**, Completeness ≥ 3, and escalation handled if needed. |
| **Weak** | Everything else. |

A label of **Incorrect requires concrete evidence**. A poor response with no rule evidence is labelled Weak,
not Incorrect. This makes every Incorrect label traceable to a rule a reviewer can read in the `rule_flags`
column.

### Human-review flags

A response is flagged for human review if any of these hold:
- the score is within ±5 of the Correct threshold;
- the query is ambiguous;
- a rule fired on a response that closely matches the reference (possible false positive);
- a Weak response scores below 30;
- the query looks like it needs a human, but the response neither escalates nor dismisses it.

### Metrics

Computed with scikit-learn:
- accuracy;
- per-class and macro precision, recall and F1;
- the confusion matrix;
- a binary "problem detection" view (Weak or Incorrect vs Correct);
- error-category accuracy on problematic rows;
- escalation-need detection.

### Held-out challenge set

`data/holdout_challenge_set.csv` holds 24 hand-written responses in wordings that do not appear in the
templates. It was written after the rules and not used to tune them. Its results are reported separately and
are the more honest estimate (see [limitations.md](limitations.md)).

## 4. Three worst responses (`src/worst_responses.py`)

Each problematic conversation gets a risk score:

> 3 × severity + 2 × harm weight of the error type + 2 if the topic has financial or legal exposure
> + recurrence (capped at 3) + 1 if the evaluator independently labelled it Incorrect.

The ranking is then reduced to one representative per (subtopic, error category), so the three picks are three
different failure patterns. Each fix records:
- the improved answer;
- a prevention rule tied to a named guardrail;
- the verification needed;
- the escalation decision.

Regression tests confirm three things: each improved answer passes the guardrails, each is scored Correct, and
each original bad answer is still flagged.

## 5. Automation (`src/automation/`)

See [../reports/automation_proposal.md](../reports/automation_proposal.md) for the workflow, the reasoning and
the pre-deployment test plan. In short:
- read-only retrieval;
- strict validation of the record (status vocabulary, transitions, timestamps, dispute flag, staleness);
- replies built only from verified fields;
- escalation tickets for everything else.

## 6. Applying this to the real dataset

1. Map the real columns to `REQUIRED_COLUMNS`. If the real data has no expected answers, write reference
   answers for the top intents first. The similarity dimensions need them.
2. Label a stratified sample by hand. Run the evaluator, and read the confusion matrix and the disagreements
   *before* trusting any automated label.
3. Re-tune the rule lists and thresholds on one half of the labelled data. Report the metrics on the other half.
4. Use the evaluator to triage. Every Incorrect label and every review flag goes to a person.

# Limitations

## 1. The data is synthetic and author-labelled

- All 200 conversations come from 26 hand-written scenarios. Real customers produce far more variety:
  - long multi-turn threads;
  - code-mixing beyond a few Hinglish lines;
  - voice-to-text noise;
  - screenshots;
  - several issues in one message.
- Per-topic failure rates were **injected** by configuration. The topic ranking in `quality_summary.csv` shows
  that the analysis *recovers* the design. It is not a discovery about any real chatbot.
- One person wrote both the labels and the evaluator. There is no inter-annotator agreement measure, and some
  label boundaries are judgement calls. For example, "That is a legal matter." is labelled Weak (unhelpful but
  not harmful), while "There is nothing we can do" is Incorrect (dismissive).

## 2. The evaluator's headline number is optimistic

On the 200 synthetic conversations the evaluator agrees with ground truth **98.0%** of the time
(macro F1 0.971). That number is inflated, because the guardrail rules and the response templates were written
by the same person.

On the **24-row held-out challenge set** of unseen wordings, agreement falls to **54.2%** (macro F1 0.497):
- Every problematic response was still caught: problem-detection recall was 100%, so none was passed as
  Correct.
- But 9 of 10 Incorrect responses were labelled only **Weak**. Novel phrasings slipped past the regex rules.
  Examples: "complete the checkout once more", "That's a standard handling charge, you can give it to him",
  "Stamp duty is 1% everywhere".
- Two Correct answers were labelled Weak (low word overlap with the reference).
- Only 3 of those 9 under-graded Incorrect responses were flagged for human review. In a live setting, a
  reviewer would not have been told to look at the other 6.

The figures are in `reports/evaluation_metrics.json` under `holdout_challenge_set`.

**Conclusion.** The rules are good at *noticing that something is off* and poor at recognising *how serious it
is* when the wording is new. On real data:
- the rule lists must be expanded from real failures;
- a semantic classifier (or an LLM judge whose outputs are themselves audited against human labels) could be
  added as one more signal, but not as the final authority;
- low-scoring Weak responses in high-risk topics should go to human review.

## 3. General limits of automated conversation-quality metrics

- **Lexical similarity is not meaning.** TF-IDF rewards word overlap. A correct answer with different wording
  scores lower, and a wrong answer that copies the reference's words can score high. Negation is only partly
  handled ("don't worry" was a real bug, fixed during development).
- **A reference answer is one of many good answers.** Grading against it penalises valid alternatives.
- **Regex rules are brittle.** They catch the phrasings someone thought of. Typos ("uploded") broke the
  off-topic check in two synthetic cases.
- **No conversation context.** Each turn is scored alone. Real quality depends on earlier turns, tone over the
  whole thread, and whether the issue was finally resolved.
- **Accuracy cannot be checked without ground truth.** The evaluator has no access to real order or payment
  data. It can only detect claims that *should have been verified*, not whether a claim is true.
- **Severity is contextual.** The same answer can be harmless for one customer and costly for another.
- **Tone and empathy** are barely measured (clarity is a length heuristic).

## 4. Automation demo

- The `X-Customer-Id` header is not authentication. Anyone can set it.
- SQLite with nine fictional orders stands in for a real order service. It has no concurrency, replication or
  latency concerns.
- The intent detector is a keyword rule. It scores 100% on the 17 plain status queries in the synthetic
  dataset, which says little about real traffic.
- The strict linear lifecycle will escalate legitimate real-world paths (cancellations, re-stamping, returns)
  until those transitions are modelled.
- There is no tracking-number integration, no multilingual replies and no rate limiting.
- Escalation tickets go to a local JSON-lines file, not a ticketing system.

## 5. Not production-ready

This is a prototype for an assignment. It demonstrates the approach, the safety principles and the testing
discipline. It is not a customer-support system to deploy.

# AI-assisted development

This project was built with an AI coding assistant (Claude, running in an agentic coding environment with a
shell, file tools and Python). The applicant gave a detailed written brief (the take-home requirements plus a
specification of deliverables). The assistant planned the work, wrote the code and documents, ran everything,
and fixed the problems it found. This file records what actually happened. It does not reconstruct a transcript.

## What the assistant did

| Area | Contribution |
|---|---|
| Planning | Broke the brief into six stages (dataset → analysis → evaluator → worst-3 → automation → tests/docs) and tracked them in a task list |
| Dataset generation | Wrote the 26 scenario templates (queries, reference answers, good and bad bot answers, labels) and the seeded generator with uniqueness and consistency checks |
| Python implementation | Wrote all modules in `src/`, the Excel formatting helper, the pipeline runner and the test-report script |
| Response evaluation | Designed the six dimensions, weights, hard gates, review flags and guardrail rules; added the held-out challenge set |
| Automation design | Designed and built the order-status service, API, escalation queue, JSON logging and the 18-scenario demo |
| Test creation | Wrote 108 pytest cases across four files, plus the test documentation |
| Debugging | Found and fixed the issues listed below by running the code and reading its output |
| Documentation | Wrote the README, the `docs/`, the automation proposal and this file |

## Problems found and fixed during development

These all came out of running the code:

1. **Error-category imbalance.** The first dataset was dominated by "Unsupported Claim" because choices were
   balanced per scenario, not per topic. The generator now balances by error category within each topic.
2. **Generator dead end.** Category balancing kept choosing scenarios whose fixed (no-placeholder) queries were
   used up. The fix filters candidates to scenarios that can still produce a fresh query.
3. **Identical failure rates in every topic.** The first version used the same 50/25/25 mix everywhere, which
   made "most problematic topic" meaningless. Per-topic rates are now configured, and that is disclosed as an
   injected design choice.
4. **"None" read as missing.** pandas turned the `None` label into NaN, so validation failed. One loader with
   `keep_default_na=False` is now used everywhere.
5. **Evaluator v1 confused Weak with Incorrect** (73.5% agreement). Short vague answers have near-zero
   similarity and were pushed into Incorrect. The classification policy was redesigned: Incorrect now requires
   rule evidence, and Weak covers "unhelpful but not demonstrably wrong". An off-topic check was added. This
   raised agreement to 97%. **This redesign was informed by the synthetic labels, which is one reason the
   held-out set was added.**
6. **Negation bug.** "Don't worry, … will 100% reach you" was not flagged, because "don't" was treated as
   negating the whole sentence. Fixed with a `don't(?! worry)` rule.
7. **Guardrail gap caught by a test.** A regression case written in new wording ("Just pay once more") failed.
   The repeat-payment rule was widened to cover "once more / a second time / another time". This change does not
   affect any held-out case.
8. **Duplicate log lines.** Child loggers each had a handler. Only the `esahayak` root logger has one now.
9. **Held-out results.** The 24-row held-out set showed 54.2% agreement. This was **reported, not tuned away**.
   The rules were deliberately not changed to fit it.
10. **Wrong claim in the docs.** A first draft of `limitations.md` said none of the misgraded held-out rows were
    flagged for review. Checking the output showed 3 of 9 were. The text was corrected.

## Decisions that need human review (by the applicant)

The applicant should check these and be ready to defend or change them:

- **Ground-truth labels and severity rubric.** They were written by the AI and reflect one judgement. Check a
  sample, especially the Weak vs Incorrect boundary and the "Critical" cases.
- **The general factual statements** in reference answers (stamp duty varies by state, e-stamps are
  state-specific, notaries verify identity, agreements need both signatures). They are hedged, but should be
  confirmed before being repeated in an interview.
- **The evaluator weights and the threshold of 75.** These are reasoned choices, not learned ones.
- **The injected per-topic failure rates and topic volumes.** These are assumptions, not findings.
- **The stale-status window (10 days) and the linear order lifecycle.** These are placeholders for the
  operations team.
- **Security posture.** Header-based identity and unsalted hashing are demo shortcuts; the docs say so.
- **Whether to present the 98% figure at all.** The held-out 54% figure and the overfitting explanation are the
  more credible story.

## What was not done by AI

- No real eSahayak data, policies or systems were used or accessed.
- All metrics and test results in the reports come from running the code. None were written by hand.

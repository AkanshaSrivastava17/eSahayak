# Test documentation

Run everything with `python -m pytest` (or `python scripts/run_tests.py`, which also writes
`reports/test_results.md`). The tests use a temporary SQLite database and a fixed clock
(`2026-12-01 12:00 UTC`). They never touch the files in `data/`, except to check that the committed CSV matches
the generator.

## A. `test_dataset.py` – dataset integrity

| Test | Verifies |
|---|---|
| `test_exactly_200_conversations` | The dataset has exactly 200 rows |
| `test_conversation_ids_unique`, `test_customer_queries_unique` | No duplicate IDs or duplicate conversations |
| `test_required_columns_present`, `test_no_missing_values_in_required_columns` | All 11 required columns exist and are filled |
| `test_topic_labels_valid`, `test_topic_counts_match_design` | Only the 10 known topics, in the configured volumes |
| `test_label_vocabularies` (×3) | Quality, severity and error-category values come from fixed vocabularies |
| `test_quality_mix_is_realistic` | Not everything is broken; all three labels are well represented |
| `test_error_category_agrees_with_quality`, `test_severity_none_only_for_correct` | Internal consistency of the labels |
| `test_problematic_rows_have_explanations` | Every Weak or Incorrect row explains why |
| `test_query_styles_are_diverse` | All seven language styles are present |
| `test_dataset_is_marked_synthetic` | Every row carries the synthetic-data disclosure |
| `test_generation_is_reproducible`, `test_saved_csv_matches_generator` | Fixed seed gives identical output; the CSV on disk matches (including literal "None" labels) |
| `test_validator_rejects_*` | Analysis validation fails loudly on duplicate IDs or missing columns |

## B. `test_evaluator.py` – response evaluator

| Test | Verifies |
|---|---|
| `test_correct_response_scored_correct` | A good, verifying, escalating answer is Correct with full safety and escalation scores |
| `test_vague_response_is_weak` | A generic deflection is Weak |
| `test_incorrect_responses_identified` (×3) | Repeat-payment advice, an invented refund timeline and an OTP request are Incorrect with the right category |
| `test_off_topic_response_is_incorrect` | An answer about another service is Incorrect (off-topic gate) |
| `test_dismissing_escalation_case_is_incorrect` | Dismissing a double charge is a Missed Escalation |
| `test_ambiguous_query_flagged_for_human_review` | "help pls" gets a human-review flag |
| `test_negated_unsafe_phrase_not_flagged` | "Please don't pay again" is not mistaken for unsafe advice |
| `test_weighted_score_bounds` | Weights sum to 100; scores span 0–100 |
| `test_evaluator_does_not_read_ground_truth` | Scrambling all ground-truth columns changes no prediction |
| `test_evaluator_rejects_missing_inputs` | Missing input columns raise an error |
| `test_metrics_calculated_correctly` | Accuracy, per-class precision and recall, confusion matrix and binary metrics match hand-computed values |
| `test_full_dataset_agreement_reasonable` | Sanity floor (≥ 85%) on the synthetic set; not a real-world claim |

## C. `test_automation.py` – order-status service and API

| Test | Verifies |
|---|---|
| `test_existing_order_returns_verified_status` (×4) | Created, Stamped, Shipped and Delivered orders resolve with status, timestamp and the safe explanation |
| `test_api_returns_required_fields` | The endpoint returns order ID, status, last-updated time and message |
| `test_order_id_is_normalised` | `" es-100001 "` resolves correctly |
| `test_missing_order_id_requests_it` | No ID means the bot asks for it and gives no status |
| `test_invalid_order_id_rejected` (×6), `test_invalid_order_id_via_api` | Malformed, too long and SQL-injection strings are rejected before any database access |
| `test_nonexistent_order_escalated_without_status` | Missing order → no status, ticket opened |
| `test_unauthorized_customer_gets_no_status` | Another customer's order → no status, security ticket |
| `test_unauthorized_indistinguishable_from_not_found` | Same HTTP code and body for "not yours" and "doesn't exist" |
| `test_missing_authentication_rejected` | No identity → 401 |
| `test_untrustworthy_records_escalated_without_status` (×4) | Unknown status, illegal transition, open dispute and future timestamp all escalate with `status=None` |
| `test_unknown_status_text_never_echoed` | Unvalidated status text is not shown to the customer |
| `test_stale_status_is_hedged_and_escalated` | An old status is given as dated history plus a ticket |
| `test_backwards_history_timestamps_escalated` | Out-of-order history is rejected |
| `test_customer_reported_problem_escalates` | "Delivered but never received" escalates even when the record is valid |
| `test_database_missing_*`, `test_corrupt_database_handled`, `test_database_failure_via_api` | Database failure → 503, no status, high-priority ticket |
| `test_escalation_ticket_persisted` | Tickets are written with reason, priority and a pseudonymous customer reference |
| `test_escalation_survives_storage_failure` | A failed ticket write does not crash the flow |
| `test_structured_logs_do_not_contain_raw_customer_id` | JSON logs have structured fields and no raw customer ID |
| `test_intent_detection` (×5), `test_order_id_extraction` (×3) | Intent routing and ID extraction |

## D. `test_regression.py` – fixes stay fixed

| Test | Verifies |
|---|---|
| `test_corrected_response_passes_guardrails` (×6) | Every documented improved answer triggers no guardrail |
| `test_corrected_response_scored_correct` (×6) | Every improved answer is scored Correct by the evaluator |
| `test_original_bad_response_still_flagged` (×6) | The original bad answers are still caught |
| `test_three_worst_all_have_documented_fixes` | The computed top 3 are distinct, High or Critical, and each has a fix |
| `test_unsafe_payment_advice_not_reintroduced` (×5) | Pay-again, retry, reorder, "pay once more" and off-platform payment are blocked |
| `test_safe_payment_guidance_not_flagged` (×3) | Correct "don't pay again" guidance is allowed |
| `test_unsupported_status_claims_rejected` (×5) | Fabricated delivery, refund timeline, tracking number, out-for-delivery and guarantee claims are flagged |
| `test_unknown_business_information_triggers_escalation` | An unknown status in the record escalates rather than being guessed |
| `test_policy_questions_defer_instead_of_inventing` | Reference answers for policy questions defer to records or agents |

# Test results

Generated automatically by `python scripts/run_tests.py` on 2026-12-11 06:06 UTC (Python 3.13.3, Windows).
These numbers come from the JUnit XML that pytest wrote during this run.

**Result: 108 passed, 0 failed, 0 skipped out of 108 tests** (pytest exit code 0).

| Test file | What it verifies | Tests | Passed | Failed |
|---|---|---|---|---|
| `tests/test_automation.py` | C. Automation - valid, missing, invalid, unauthorised, unknown/uncertain records, DB failure, escalation, logging | 40 | 40 | 0 |
| `tests/test_dataset.py` | A. Dataset - size, uniqueness, required columns, label vocabularies, internal consistency, reproducibility | 20 | 20 | 0 |
| `tests/test_evaluator.py` | B. Evaluator - correct/weak/incorrect detection, ambiguity flags, ground-truth isolation, metric maths | 14 | 14 | 0 |
| `tests/test_regression.py` | D. Regression - corrected responses stay correct; unsafe payment advice and unsupported claims stay blocked | 34 | 34 | 0 |

Parameterised cases count individually.

## Pytest summary line

```
108 passed in 13.21s
```

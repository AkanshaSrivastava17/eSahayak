"""Run the whole project end to end, in order.

    python run_pipeline.py

1. Generate the synthetic dataset           -> data/
2. Evaluate chatbot responses               -> reports/evaluation_*.csv/json, confusion_matrix.png
3. Conversation analysis, Excel and charts  -> reports/*.csv, conversation_analysis.xlsx, charts/
4. Select and fix the three worst responses -> reports/three_worst_responses.md, risk_ranking.csv
5. Seed the demo order DB and run the API   -> data/demo_orders.sqlite3, reports/automation_demo_output.md
6. Run the test suite                       -> reports/test_results.md
7. Check every expected output exists
"""

from __future__ import annotations

import logging
import subprocess
import sys

from src import config, conversation_analysis, generate_dataset, response_evaluator, worst_responses
from src.automation import demo
from src.automation.order_status_service import seed_demo_database

EXPECTED_OUTPUTS = [
    "data/customer_support_conversations.csv", "data/customer_support_conversations.xlsx",
    "data/ground_truth_labels.csv", "data/demo_orders.sqlite3",
    "reports/topic_distribution.csv", "reports/quality_summary.csv", "reports/error_analysis.csv",
    "reports/conversation_analysis.xlsx", "reports/evaluation_results.csv", "reports/evaluation_metrics.json",
    "reports/confusion_matrix.png", "reports/three_worst_responses.md", "reports/risk_ranking.csv",
    "reports/automation_proposal.md", "reports/automation_workflow.mmd", "reports/automation_demo_output.md",
    "reports/test_results.md", "reports/charts/topic_distribution.png", "reports/charts/response_quality.png",
    "reports/charts/error_categories.png", "reports/charts/topic_failure_rates.png",
]


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    log = logging.getLogger("pipeline")

    log.info("1/7 Generating synthetic dataset")
    df = generate_dataset.generate_dataset()
    generate_dataset.save_dataset(df)

    log.info("2/7 Evaluating chatbot responses")
    _, metrics = response_evaluator.run(df)
    log.info("    accuracy=%.3f macro_f1=%.3f", metrics["accuracy"], metrics["macro_f1"])

    log.info("3/7 Conversation analysis")
    conversation_analysis.run(df)

    log.info("4/7 Three worst responses")
    worst = worst_responses.run()
    log.info("    %s", ", ".join(worst.conversation_id))

    log.info("5/7 Automation demo")
    seed_demo_database(config.DEMO_ORDERS_DB)
    logging.getLogger("esahayak").setLevel(logging.WARNING)
    demo.run()

    log.info("6/7 Test suite")
    rc = subprocess.call([sys.executable, "scripts/run_tests.py"], cwd=config.PROJECT_ROOT)

    log.info("7/7 Checking outputs")
    missing = [p for p in EXPECTED_OUTPUTS if not (config.PROJECT_ROOT / p).exists()]
    if missing:
        log.error("Missing outputs: %s", missing)
        return 1
    log.info("All %d expected outputs present", len(EXPECTED_OUTPUTS))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())

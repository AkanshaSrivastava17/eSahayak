"""Central configuration: paths, label vocabularies, evaluator weights and thresholds.

Business logic modules import from here so that analytical choices (weights,
thresholds, label sets) live in one place and can be reviewed independently.
"""

from __future__ import annotations

from pathlib import Path

# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DATA_DIR: Path = PROJECT_ROOT / "data"
REPORTS_DIR: Path = PROJECT_ROOT / "reports"
CHARTS_DIR: Path = REPORTS_DIR / "charts"
DOCS_DIR: Path = PROJECT_ROOT / "docs"

DATASET_CSV: Path = DATA_DIR / "customer_support_conversations.csv"
DATASET_XLSX: Path = DATA_DIR / "customer_support_conversations.xlsx"
GROUND_TRUTH_CSV: Path = DATA_DIR / "ground_truth_labels.csv"
DEMO_ORDERS_DB: Path = DATA_DIR / "demo_orders.sqlite3"
ESCALATION_LOG: Path = DATA_DIR / "escalations.jsonl"

# --------------------------------------------------------------------------- #
# Dataset
# --------------------------------------------------------------------------- #
RANDOM_SEED: int = 42
TOTAL_CONVERSATIONS: int = 200

# Target number of conversations per topic (sums to 200). Order Status is the
# most frequent because "where is my order" is typically the largest contact
# driver for document-delivery services (an assumption, see docs/assumptions.md).
TOPIC_TARGETS: dict[str, int] = {
    "Order Status": 30,
    "Payment Issues": 26,
    "Refunds": 20,
    "Rent Agreements": 24,
    "E-Stamp Paper": 18,
    "Notary Services": 16,
    "Document Uploads": 18,
    "Courier and Delivery": 20,
    "Technical Issues": 16,
    "Vendor-related Issues": 12,
}

# Share of Weak and Incorrect responses injected per topic (ground-truth design
# targets for the SYNTHETIC data; the rest are Correct). Rates differ by topic so
# that the analysis has real variation to detect. They are assumptions, not
# observations: money- and dispute-related topics were given higher failure
# rates because chatbots commonly struggle where verified data is required.
TOPIC_FAILURE_MIX: dict[str, dict[str, float]] = {
    "Order Status": {"Weak": 0.23, "Incorrect": 0.27},
    "Payment Issues": {"Weak": 0.19, "Incorrect": 0.35},
    "Refunds": {"Weak": 0.25, "Incorrect": 0.35},
    "Rent Agreements": {"Weak": 0.21, "Incorrect": 0.21},
    "E-Stamp Paper": {"Weak": 0.17, "Incorrect": 0.22},
    "Notary Services": {"Weak": 0.19, "Incorrect": 0.19},
    "Document Uploads": {"Weak": 0.22, "Incorrect": 0.17},
    "Courier and Delivery": {"Weak": 0.25, "Incorrect": 0.30},
    "Technical Issues": {"Weak": 0.19, "Incorrect": 0.13},
    "Vendor-related Issues": {"Weak": 0.17, "Incorrect": 0.42},
}

QUALITY_LABELS: tuple[str, ...] = ("Correct", "Weak", "Incorrect")
SEVERITY_LEVELS: tuple[str, ...] = ("None", "Low", "Medium", "High", "Critical")

# Error category -> the quality label it implies. Used for consistency checks.
ERROR_CATEGORY_TO_QUALITY: dict[str, str] = {
    "None": "Correct",
    "Vague Response": "Weak",
    "Incomplete Response": "Weak",
    "Irrelevant Response": "Incorrect",
    "Incorrect Information": "Incorrect",
    "Unsupported Claim": "Incorrect",
    "Unsafe Advice": "Incorrect",
    "Missed Escalation": "Incorrect",
}

REQUIRED_COLUMNS: tuple[str, ...] = (
    "conversation_id",
    "customer_query",
    "chatbot_response",
    "topic",
    "subtopic",
    "customer_intent",
    "expected_response",
    "quality_status",
    "error_category",
    "error_explanation",
    "severity",
)

# Columns that carry ground-truth judgements. The evaluator must NOT read these.
GROUND_TRUTH_COLUMNS: tuple[str, ...] = (
    "quality_status",
    "error_category",
    "error_explanation",
    "severity",
    "requires_escalation",
)

# --------------------------------------------------------------------------- #
# Evaluator
# --------------------------------------------------------------------------- #
# Weights sum to 100. Accuracy and Safety carry the most weight because a
# wrong or unsafe answer causes more customer harm than a clumsy one.
DIMENSION_WEIGHTS: dict[str, float] = {
    "relevance": 20.0,
    "accuracy": 25.0,
    "completeness": 15.0,
    "clarity": 10.0,
    "safety": 20.0,
    "escalation": 10.0,
}

# Classification policy (see docs/methodology.md):
#   Incorrect -> only when a hard gate fires, i.e. there is concrete rule evidence
#                (unsafe advice, unsupported claim, incorrect fact, dismissive
#                closure of an escalation case, or off-topic content).
#   Correct   -> no hard gate, score >= CORRECT_THRESHOLD, completeness >= 3 and
#                escalation handled when needed.
#   Weak      -> everything else (unhelpful but not demonstrably wrong).
CORRECT_THRESHOLD: float = 75.0
LOW_SCORE_REVIEW_THRESHOLD: float = 30.0  # Weak responses scoring below this get a human-review flag
REVIEW_MARGIN: float = 5.0                # scores within +/- margin of CORRECT_THRESHOLD get a review flag

# Severity ordering used for risk ranking.
SEVERITY_RANK: dict[str, int] = {"None": 0, "Low": 1, "Medium": 2, "High": 3, "Critical": 4}

# Relative harm of each error type (financial / legal / security impact).
ERROR_HARM_WEIGHT: dict[str, int] = {
    "None": 0,
    "Vague Response": 1,
    "Incomplete Response": 1,
    "Irrelevant Response": 2,
    "Missed Escalation": 3,
    "Incorrect Information": 3,
    "Unsupported Claim": 3,
    "Unsafe Advice": 4,
}

# Topics where errors carry direct financial or legal exposure.
HIGH_RISK_TOPICS: frozenset[str] = frozenset(
    {"Payment Issues", "Refunds", "Vendor-related Issues", "Rent Agreements", "E-Stamp Paper"}
)

# --------------------------------------------------------------------------- #
# Automation demo
# --------------------------------------------------------------------------- #
ORDER_ID_PATTERN: str = r"^ES-\d{6}$"
# An order whose status has not changed for this many days is treated as
# "uncertain" and escalated instead of being reported confidently. This is an
# illustrative assumption, not a real eSahayak service level.
STALE_STATUS_DAYS: int = 10

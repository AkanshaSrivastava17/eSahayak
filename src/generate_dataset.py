"""Generate the SYNTHETIC customer-support dataset (200 fictional conversations).

The conversations are built from the templates in ``dataset_templates.py`` with a
fixed random seed, so running this script twice produces identical files.

Outputs
-------
data/customer_support_conversations.csv   primary dataset (all required columns)
data/customer_support_conversations.xlsx  same data, formatted for reading
data/ground_truth_labels.csv              ground-truth labels kept separately so the
                                          evaluator can be scored against them

Usage:  python -m src.generate_dataset
"""

from __future__ import annotations

import logging
import random
from collections import Counter
from pathlib import Path

import pandas as pd

from src import config
from src.dataset_templates import SCENARIOS, Scenario

logger = logging.getLogger(__name__)

CITIES = ["Bengaluru", "Pune", "Gurugram", "Hyderabad", "Chennai", "Noida", "Kolkata", "Jaipur", "Ahmedabad", "Lucknow"]
STATES = ["Karnataka", "Maharashtra", "Haryana", "Telangana", "Tamil Nadu", "Uttar Pradesh", "West Bengal", "Rajasthan", "Gujarat", "Delhi"]


class DatasetGenerationError(RuntimeError):
    """Raised when the templates cannot satisfy the requested distribution."""


def _fill(template: str, values: dict[str, str]) -> str:
    """Substitute placeholders that appear in ``values``; leave the text otherwise unchanged."""
    out = template
    for key, value in values.items():
        out = out.replace("{" + key + "}", value)
    return out


def _random_values(rng: random.Random) -> dict[str, str]:
    """Create fictional identifiers for one conversation."""
    return {
        "oid": f"ES-{rng.randint(100000, 999999)}",
        "txn": f"TXN{rng.randint(10**9, 10**10 - 1)}",
        "city": rng.choice(CITIES),
        "state": rng.choice(STATES),
        "track": f"DLV{rng.randint(10**8, 10**9 - 1)}",
    }


def _has_fresh_query(scenario: Scenario, used_queries: set[str]) -> bool:
    """True if the scenario can still produce a query not used before.

    Templates containing placeholders can always produce a new query (random IDs);
    literal templates can be used only once.
    """
    return any("{" in text or text not in used_queries for _, text in scenario["queries"])


def _quality_slots(topic: str, topic_total: int) -> list[str]:
    """Split a topic's conversation count into quality labels following TOPIC_FAILURE_MIX."""
    mix = config.TOPIC_FAILURE_MIX[topic]
    n_weak = round(topic_total * mix["Weak"])
    n_incorrect = round(topic_total * mix["Incorrect"])
    n_correct = topic_total - n_weak - n_incorrect
    return ["Correct"] * n_correct + ["Weak"] * n_weak + ["Incorrect"] * n_incorrect


def _build_topic_rows(topic: str, total: int, scenarios: list[Scenario], rng: random.Random,
                      used_queries: set[str]) -> list[dict]:
    """Create ``total`` unique conversations for one topic."""
    slots = _quality_slots(topic, total)
    rng.shuffle(slots)
    # Track how often each (scenario, response) pair has been used to spread choices evenly.
    response_use: Counter = Counter()
    category_use: Counter = Counter()
    rows: list[dict] = []

    for quality in slots:
        # Candidate (scenario, response) pairs for this quality label. Prefer the
        # least-used error category, then the least-used pair, so that every error
        # type and every scenario is represented rather than whichever is first.
        built = None
        for _attempt in range(200):
            pairs = [(s, r) for s in scenarios if _has_fresh_query(s, used_queries)
                     for r in s["responses"] if r["quality"] == quality]
            if not pairs:
                break
            min_cat = min(category_use[r["category"]] for _, r in pairs)
            pool = [(s, r) for s, r in pairs if category_use[r["category"]] == min_cat]
            min_pair = min(response_use[(s["subtopic"], r["text"])] for s, r in pool)
            pool = [(s, r) for s, r in pool if response_use[(s["subtopic"], r["text"])] == min_pair]
            scenario, response = rng.choice(pool)
            style, query_tpl = rng.choice(scenario["queries"])
            values = _random_values(rng)
            query = _fill(query_tpl, values)
            if query in used_queries:
                # This pair has no fresh query variant left; deprioritise it and retry.
                response_use[(scenario["subtopic"], response["text"])] += 1
                continue
            response_use[(scenario["subtopic"], response["text"])] += 1
            category_use[response["category"]] += 1
            built = {
                "customer_query": query,
                "chatbot_response": _fill(response["text"], values),
                "topic": topic,
                "subtopic": scenario["subtopic"],
                "customer_intent": scenario["intent"],
                "query_style": style,
                "expected_response": _fill(scenario["expected"], values),
                "quality_status": response["quality"],
                "error_category": response["category"],
                "error_explanation": response["why"],
                "severity": response["severity"],
                "requires_escalation": bool(scenario["requires_escalation"]),
            }
            used_queries.add(query)
            break
        if built is None:
            raise DatasetGenerationError(f"Could not build a unique {quality} conversation for topic {topic!r}")
        rows.append(built)
    return rows


def generate_dataset(seed: int = config.RANDOM_SEED) -> pd.DataFrame:
    """Build the full synthetic dataset as a DataFrame (deterministic for a given seed)."""
    if sum(config.TOPIC_TARGETS.values()) != config.TOTAL_CONVERSATIONS:
        raise DatasetGenerationError("TOPIC_TARGETS must sum to TOTAL_CONVERSATIONS")

    rng = random.Random(seed)
    used_queries: set[str] = set()
    rows: list[dict] = []
    for topic, total in config.TOPIC_TARGETS.items():
        topic_scenarios = [s for s in SCENARIOS if s["topic"] == topic]
        if not topic_scenarios:
            raise DatasetGenerationError(f"No scenarios defined for topic {topic!r}")
        rows.extend(_build_topic_rows(topic, total, topic_scenarios, rng, used_queries))

    rng.shuffle(rows)  # interleave topics so the file looks like a support log
    df = pd.DataFrame(rows)
    df.insert(0, "conversation_id", [f"CONV-{i:04d}" for i in range(1, len(df) + 1)])
    df["data_source"] = "SYNTHETIC - generated for demonstration, not eSahayak data"
    _validate(df)
    return df


def _validate(df: pd.DataFrame) -> None:
    """Internal consistency checks; raise if the generated data violates them."""
    if len(df) != config.TOTAL_CONVERSATIONS:
        raise DatasetGenerationError(f"Expected {config.TOTAL_CONVERSATIONS} rows, got {len(df)}")
    if df["conversation_id"].duplicated().any() or df["customer_query"].duplicated().any():
        raise DatasetGenerationError("Duplicate conversations generated")
    implied = df["error_category"].map(config.ERROR_CATEGORY_TO_QUALITY)
    if (implied != df["quality_status"]).any():
        raise DatasetGenerationError("error_category and quality_status disagree")
    if ((df["quality_status"] == "Correct") != (df["severity"] == "None")).any():
        raise DatasetGenerationError("severity must be 'None' exactly when the response is Correct")


def save_dataset(df: pd.DataFrame, csv_path: Path = config.DATASET_CSV, xlsx_path: Path = config.DATASET_XLSX,
                 ground_truth_path: Path = config.GROUND_TRUTH_CSV) -> None:
    """Write the dataset as CSV and formatted XLSX, plus the separate ground-truth file."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(csv_path, index=False)
    df[["conversation_id", *config.GROUND_TRUTH_COLUMNS]].to_csv(ground_truth_path, index=False)

    from src.excel_utils import write_formatted_sheets  # local import keeps generation light

    notice = pd.DataFrame({
        "Notice": [
            "This dataset is SYNTHETIC. All 200 conversations were generated for a take-home demonstration.",
            "They did not come from eSahayak and do not describe real eSahayak policies, timelines or vendors.",
            f"Generated by src/generate_dataset.py with random seed {config.RANDOM_SEED}.",
        ]
    })
    write_formatted_sheets(xlsx_path, {"README": notice, "Conversations": df})


def main() -> None:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    df = generate_dataset()
    save_dataset(df)
    logger.info("Wrote %d synthetic conversations to %s", len(df), config.DATASET_CSV)
    logger.info("Quality mix: %s", df["quality_status"].value_counts().to_dict())


if __name__ == "__main__":
    main()

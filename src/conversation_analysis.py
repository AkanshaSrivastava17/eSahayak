"""Task 1 - Conversation analysis: topics, quality, failure rates, errors and severity.

All statistics are computed from data/customer_support_conversations.csv at run
time; nothing is hard-coded.

Usage:  python -m src.conversation_analysis
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from src import config
from src.excel_utils import write_formatted_sheets

logger = logging.getLogger(__name__)

# Chart styling (validated categorical/status palette; text stays in neutral inks).
BLUE = "#257de0"
QUALITY_COLORS = {"Correct": "#008a17", "Weak": "#f2a600", "Incorrect": "#ec4647"}
TEXT = "#191919"
MUTED = "#666666"
plt.rcParams.update({
    "font.size": 10, "axes.edgecolor": "#cccccc", "axes.labelcolor": TEXT, "xtick.color": MUTED,
    "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False, "axes.titleweight": "bold",
    "axes.titlesize": 12, "axes.grid": True, "grid.color": "#eeeeee", "axes.axisbelow": True,
})


class DataValidationError(ValueError):
    """Raised when the dataset fails structural validation."""


@dataclass
class ValidationReport:
    total_rows: int
    missing_values: dict[str, int]
    duplicate_ids: int
    invalid_topics: int
    invalid_quality_labels: int


# --------------------------------------------------------------------------- #
# Loading and validation
# --------------------------------------------------------------------------- #
def load_dataset(path: Path = config.DATASET_CSV) -> pd.DataFrame:
    """Load the CSV dataset; raise a clear error if it is missing."""
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found at {path}. Run `python -m src.generate_dataset` first.")
    # "None" is a real label (error_category/severity of correct responses), so
    # pandas must not convert it to NaN; only truly empty cells count as missing.
    return pd.read_csv(path, keep_default_na=False, na_values=[""])


def validate_dataset(df: pd.DataFrame, strict: bool = True) -> ValidationReport:
    """Check required columns, missing values, duplicate IDs and label vocabularies."""
    missing_cols = [c for c in config.REQUIRED_COLUMNS if c not in df.columns]
    if missing_cols:
        raise DataValidationError(f"Missing required columns: {missing_cols}")
    required = df[list(config.REQUIRED_COLUMNS)]
    missing = {c: int(v) for c, v in required.isna().sum().items() if v}
    report = ValidationReport(
        total_rows=len(df),
        missing_values=missing,
        duplicate_ids=int(df["conversation_id"].duplicated().sum()),
        invalid_topics=int((~df["topic"].isin(config.TOPIC_TARGETS)).sum()),
        invalid_quality_labels=int((~df["quality_status"].isin(config.QUALITY_LABELS)).sum()),
    )
    if strict and (report.missing_values or report.duplicate_ids or report.invalid_topics
                   or report.invalid_quality_labels):
        raise DataValidationError(f"Dataset failed validation: {report}")
    return report


# --------------------------------------------------------------------------- #
# Analysis
# --------------------------------------------------------------------------- #
def topic_distribution(df: pd.DataFrame) -> pd.DataFrame:
    """Conversations per topic with percentage share."""
    out = df.groupby("topic").size().rename("conversations").reset_index()
    out["share_pct"] = (out["conversations"] / len(df) * 100).round(1)
    return out.sort_values("conversations", ascending=False, ignore_index=True)


def quality_by_topic(df: pd.DataFrame) -> pd.DataFrame:
    """Correct / Weak / Incorrect counts and failure rates per topic, plus a total row."""
    counts = pd.crosstab(df["topic"], df["quality_status"]).reindex(columns=config.QUALITY_LABELS, fill_value=0)
    counts.loc["All topics"] = counts.sum()
    counts["total"] = counts.sum(axis=1)
    counts["failure_rate_pct"] = ((counts["Weak"] + counts["Incorrect"]) / counts["total"] * 100).round(1)
    counts["incorrect_rate_pct"] = (counts["Incorrect"] / counts["total"] * 100).round(1)
    sev_rank = df["severity"].map(config.SEVERITY_RANK)
    high_risk = df.assign(hr=sev_rank >= config.SEVERITY_RANK["High"]).groupby("topic")["hr"].sum()
    counts["high_or_critical"] = high_risk.reindex(counts.index).fillna(int((sev_rank >= 3).sum())).astype(int)
    out = counts.reset_index().rename(columns={"index": "topic"})
    body = out[out.topic != "All topics"].sort_values(["failure_rate_pct", "high_or_critical"], ascending=False)
    return pd.concat([body, out[out.topic == "All topics"]], ignore_index=True)


def problematic_topics(quality: pd.DataFrame, top_n: int = 3) -> pd.DataFrame:
    """Rank topics by a risk index: High/Critical errors weigh double relative to failure rate."""
    body = quality[quality.topic != "All topics"].copy()
    body["risk_index"] = (body["failure_rate_pct"] / 100 + 2 * body["high_or_critical"] / body["total"]).round(3)
    return body.sort_values("risk_index", ascending=False).head(top_n)[
        ["topic", "total", "failure_rate_pct", "high_or_critical", "risk_index"]].reset_index(drop=True)


def error_analysis(df: pd.DataFrame) -> pd.DataFrame:
    """Error-category frequency, share of problematic responses and dominant severity."""
    problems = df[df["error_category"] != "None"]
    out = problems.groupby("error_category").agg(
        conversations=("conversation_id", "count"),
        topics_affected=("topic", "nunique"),
        critical=("severity", lambda s: int((s == "Critical").sum())),
        high=("severity", lambda s: int((s == "High").sum())),
        medium=("severity", lambda s: int((s == "Medium").sum())),
        low=("severity", lambda s: int((s == "Low").sum())),
    ).reset_index()
    out["share_of_problems_pct"] = (out["conversations"] / len(problems) * 100).round(1)
    out["implied_quality"] = out["error_category"].map(config.ERROR_CATEGORY_TO_QUALITY)
    return out.sort_values("conversations", ascending=False, ignore_index=True)


def severity_analysis(df: pd.DataFrame) -> pd.DataFrame:
    """Severity counts overall and by topic."""
    table = pd.crosstab(df["topic"], df["severity"]).reindex(columns=config.SEVERITY_LEVELS, fill_value=0)
    table.loc["All topics"] = table.sum()
    return table.reset_index().rename(columns={"index": "topic"})


def executive_summary(df: pd.DataFrame, topics: pd.DataFrame, quality: pd.DataFrame,
                      errors: pd.DataFrame, risky: pd.DataFrame) -> pd.DataFrame:
    """Key findings, each computed from the tables above."""
    total = len(df)
    q = df["quality_status"].value_counts()
    top = topics.iloc[0]
    worst = risky.iloc[0]
    top_err = errors.iloc[0]
    crit = int((df["severity"] == "Critical").sum())
    esc = df[df["requires_escalation"]]
    esc_fail = int((esc["quality_status"] != "Correct").sum())
    rows = [
        ("Data source", "SYNTHETIC dataset generated for this demonstration (not eSahayak data)"),
        ("Total conversations", f"{total}"),
        ("Correct responses", f"{q.get('Correct', 0)} ({q.get('Correct', 0) / total:.1%})"),
        ("Weak responses", f"{q.get('Weak', 0)} ({q.get('Weak', 0) / total:.1%})"),
        ("Incorrect responses", f"{q.get('Incorrect', 0)} ({q.get('Incorrect', 0) / total:.1%})"),
        ("Overall failure rate (Weak + Incorrect)",
         f"{(q.get('Weak', 0) + q.get('Incorrect', 0)) / total:.1%}"),
        ("Most frequent topic", f"{top.topic} - {top.conversations} conversations ({top.share_pct}%)"),
        ("Highest-risk topic", f"{worst.topic} - failure rate {worst.failure_rate_pct}%, "
                               f"{worst.high_or_critical} High/Critical errors"),
        ("Most common error category", f"{top_err.error_category} - {top_err.conversations} conversations "
                                       f"({top_err.share_of_problems_pct}% of problems)"),
        ("Critical-severity responses", f"{crit}"),
        ("Conversations needing escalation", f"{len(esc)}, of which {esc_fail} were not handled correctly"),
    ]
    return pd.DataFrame(rows, columns=["Finding", "Value"])


# --------------------------------------------------------------------------- #
# Charts
# --------------------------------------------------------------------------- #
def _save(fig, name: str) -> Path:
    config.CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.CHARTS_DIR / name
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def plot_topic_distribution(topics: pd.DataFrame) -> Path:
    data = topics.sort_values("conversations")
    fig, ax = plt.subplots(figsize=(8, 5))
    bars = ax.barh(data.topic, data.conversations, color=BLUE, height=0.6, label="Conversations")
    ax.bar_label(bars, labels=[f"{c} ({p}%)" for c, p in zip(data.conversations, data.share_pct)],
                 padding=4, color=TEXT, fontsize=9)
    ax.set_title("Conversations by topic (synthetic dataset, n=%d)" % topics.conversations.sum())
    ax.set_xlabel("Number of conversations")
    ax.set_ylabel("Topic")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower right", frameon=False)
    ax.set_xlim(0, data.conversations.max() * 1.25)
    return _save(fig, "topic_distribution.png")


def plot_response_quality(df: pd.DataFrame) -> Path:
    counts = df["quality_status"].value_counts().reindex(config.QUALITY_LABELS, fill_value=0)
    fig, ax = plt.subplots(figsize=(6.5, 4.5))
    bars = ax.bar(counts.index, counts.values, color=[QUALITY_COLORS[k] for k in counts.index], width=0.55)
    ax.bar_label(bars, labels=[f"{v} ({v / len(df):.0%})" for v in counts.values], padding=3, color=TEXT)
    ax.set_title("Chatbot response quality (ground-truth labels)")
    ax.set_xlabel("Quality label")
    ax.set_ylabel("Number of conversations")
    ax.grid(axis="x", visible=False)
    ax.legend(bars, counts.index, title="Quality", frameon=False)
    ax.set_ylim(0, counts.max() * 1.2)
    return _save(fig, "response_quality.png")


def plot_error_categories(errors: pd.DataFrame) -> Path:
    data = errors.sort_values("conversations")
    colors = [QUALITY_COLORS[q] for q in data.implied_quality]
    fig, ax = plt.subplots(figsize=(8, 4.8))
    bars = ax.barh(data.error_category, data.conversations, color=colors, height=0.6)
    ax.bar_label(bars, padding=4, color=TEXT, fontsize=9)
    ax.set_title("Error categories among problematic responses")
    ax.set_xlabel("Number of conversations")
    ax.set_ylabel("Error category")
    ax.grid(axis="y", visible=False)
    handles = [plt.Rectangle((0, 0), 1, 1, color=QUALITY_COLORS[k]) for k in ("Weak", "Incorrect")]
    ax.legend(handles, ["Implies Weak", "Implies Incorrect"], frameon=False, loc="lower right")
    return _save(fig, "error_categories.png")


def plot_topic_failure_rates(quality: pd.DataFrame) -> Path:
    body = quality[quality.topic != "All topics"].copy()
    body["weak_pct"] = body["Weak"] / body["total"] * 100
    body["incorrect_pct"] = body["Incorrect"] / body["total"] * 100
    body = body.sort_values("failure_rate_pct")
    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    ax.barh(body.topic, body.incorrect_pct, color=QUALITY_COLORS["Incorrect"], height=0.6,
            label="Incorrect", edgecolor="white", linewidth=2)
    ax.barh(body.topic, body.weak_pct, left=body.incorrect_pct, color=QUALITY_COLORS["Weak"], height=0.6,
            label="Weak", edgecolor="white", linewidth=2)
    for y, total in enumerate(body.failure_rate_pct):
        ax.text(total + 1, y, f"{total:.0f}%", va="center", color=TEXT, fontsize=9)
    ax.set_title("Chatbot failure rate by topic (Weak + Incorrect)")
    ax.set_xlabel("Share of the topic's conversations (%)")
    ax.set_ylabel("Topic")
    ax.set_xlim(0, 100)
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, loc="lower right")
    return _save(fig, "topic_failure_rates.png")


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #
def run(df: pd.DataFrame | None = None) -> dict[str, pd.DataFrame]:
    """Run the full analysis, write CSV/XLSX/PNG outputs and return the tables."""
    if df is None:
        df = load_dataset()
    report = validate_dataset(df)
    logger.info("Validated %d rows; duplicate IDs=%d; missing=%s", report.total_rows, report.duplicate_ids,
                report.missing_values or "none")

    topics = topic_distribution(df)
    quality = quality_by_topic(df)
    errors = error_analysis(df)
    severity = severity_analysis(df)
    risky = problematic_topics(quality)
    summary = executive_summary(df, topics, quality, errors, risky)

    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    topics.to_csv(config.REPORTS_DIR / "topic_distribution.csv", index=False)
    quality.to_csv(config.REPORTS_DIR / "quality_summary.csv", index=False)
    errors.to_csv(config.REPORTS_DIR / "error_analysis.csv", index=False)

    write_formatted_sheets(config.REPORTS_DIR / "conversation_analysis.xlsx", {
        "Executive Summary": summary,
        "All Conversations": df,
        "Topic Analysis": topics.merge(quality.drop(columns=["total"]), on="topic", how="left"),
        "Quality Analysis": quality,
        "Error Analysis": errors,
        "Severity Analysis": severity,
        "Most Problematic Topics": risky,
    })

    plot_topic_distribution(topics)
    plot_response_quality(df)
    plot_error_categories(errors)
    plot_topic_failure_rates(quality)
    return {"topics": topics, "quality": quality, "errors": errors, "severity": severity,
            "risky": risky, "summary": summary}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    tables = run()
    for _, row in tables["summary"].iterrows():
        logger.info("%s: %s", row.Finding, row.Value)


if __name__ == "__main__":
    main()

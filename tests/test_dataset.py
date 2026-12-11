"""A. Dataset tests - structure, uniqueness, vocabularies and internal consistency."""

from __future__ import annotations

import pandas as pd
import pytest

from src import config
from src.conversation_analysis import DataValidationError, load_dataset, validate_dataset
from src.generate_dataset import generate_dataset


def test_exactly_200_conversations(dataset):
    assert len(dataset) == 200


def test_conversation_ids_unique(dataset):
    assert dataset["conversation_id"].is_unique


def test_customer_queries_unique(dataset):
    """No duplicate conversations: every customer message is distinct."""
    assert dataset["customer_query"].is_unique


def test_required_columns_present(dataset):
    assert set(config.REQUIRED_COLUMNS) <= set(dataset.columns)


def test_no_missing_values_in_required_columns(dataset):
    assert not dataset[list(config.REQUIRED_COLUMNS)].isna().any().any()


def test_topic_labels_valid(dataset):
    assert set(dataset["topic"]) == set(config.TOPIC_TARGETS)


def test_topic_counts_match_design(dataset):
    assert dataset["topic"].value_counts().to_dict() == config.TOPIC_TARGETS


@pytest.mark.parametrize("column, allowed", [
    ("quality_status", set(config.QUALITY_LABELS)),
    ("severity", set(config.SEVERITY_LEVELS)),
    ("error_category", set(config.ERROR_CATEGORY_TO_QUALITY)),
])
def test_label_vocabularies(dataset, column, allowed):
    assert set(dataset[column]) <= allowed


def test_quality_mix_is_realistic(dataset):
    """Not every conversation is problematic, and all three labels are well represented."""
    shares = dataset["quality_status"].value_counts(normalize=True)
    assert 0.4 <= shares["Correct"] <= 0.65
    assert shares["Weak"] >= 0.15 and shares["Incorrect"] >= 0.15


def test_error_category_agrees_with_quality(dataset):
    implied = dataset["error_category"].map(config.ERROR_CATEGORY_TO_QUALITY)
    assert (implied == dataset["quality_status"]).all()


def test_severity_none_only_for_correct(dataset):
    assert ((dataset["severity"] == "None") == (dataset["quality_status"] == "Correct")).all()


def test_problematic_rows_have_explanations(dataset):
    problems = dataset[dataset["quality_status"] != "Correct"]
    assert problems["error_explanation"].str.len().gt(20).all()


def test_query_styles_are_diverse(dataset):
    expected = {"formal", "informal", "typo", "short", "multi-part", "frustrated", "ambiguous"}
    assert expected <= set(dataset["query_style"])


def test_dataset_is_marked_synthetic(dataset):
    assert dataset["data_source"].str.contains("SYNTHETIC").all()


def test_generation_is_reproducible():
    pd.testing.assert_frame_equal(generate_dataset(), generate_dataset())


def test_saved_csv_matches_generator(dataset):
    """The committed CSV is exactly what the generator produces (None labels survive the round trip)."""
    saved = load_dataset()
    pd.testing.assert_frame_equal(saved.reset_index(drop=True), dataset.reset_index(drop=True), check_dtype=False)


def test_validator_rejects_duplicate_ids(dataset):
    broken = pd.concat([dataset, dataset.head(1)], ignore_index=True)
    with pytest.raises(DataValidationError):
        validate_dataset(broken)


def test_validator_rejects_missing_columns(dataset):
    with pytest.raises(DataValidationError):
        validate_dataset(dataset.drop(columns=["topic"]))

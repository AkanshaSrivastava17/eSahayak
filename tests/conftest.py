"""Shared fixtures. Tests never touch the real data/ or reports/ order store."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.automation.escalation import EscalationManager  # noqa: E402
from src.automation.order_status_service import (OrderRepository, OrderStatusService,  # noqa: E402
                                                 seed_demo_database)
from src.generate_dataset import generate_dataset  # noqa: E402

FIXED_NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="session")
def dataset() -> pd.DataFrame:
    """The synthetic dataset, regenerated in memory (deterministic)."""
    return generate_dataset()


@pytest.fixture()
def order_db(tmp_path) -> Path:
    return seed_demo_database(tmp_path / "orders.sqlite3", now=FIXED_NOW)


@pytest.fixture()
def escalations(tmp_path) -> EscalationManager:
    return EscalationManager(tmp_path / "escalations.jsonl")


@pytest.fixture()
def service(order_db, escalations) -> OrderStatusService:
    return OrderStatusService(OrderRepository(order_db), escalations, now=lambda: FIXED_NOW)

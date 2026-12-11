"""C. Automation tests - every success and failure path of the order-status service and API."""

from __future__ import annotations

from contextlib import closing
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from src.automation.escalation import EscalationManager, EscalationReason
from src.automation.order_status_api import create_app
from src.automation.order_status_service import (STATUS_EXPLANATIONS, OrderRepository, OrderStatus,
                                                 OrderStatusService, Outcome, extract_order_id,
                                                 is_order_status_query)
from tests.conftest import FIXED_NOW


@pytest.fixture()
def client(service):
    return TestClient(create_app(service))


# ---- existing / valid orders ------------------------------------------------ #
@pytest.mark.parametrize("order_id, customer, status", [
    ("ES-100001", "CUST-001", "Created"),
    ("ES-100002", "CUST-001", "Stamped"),
    ("ES-100003", "CUST-002", "Shipped"),
    ("ES-100004", "CUST-002", "Delivered"),
])
def test_existing_order_returns_verified_status(service, order_id, customer, status):
    result = service.get_status(order_id, customer)
    assert result.outcome is Outcome.RESOLVED
    assert result.status == status
    assert result.last_updated is not None
    assert STATUS_EXPLANATIONS[OrderStatus(status)] in result.message
    assert result.escalation_ticket is None


def test_api_returns_required_fields(client):
    resp = client.get("/orders/ES-100003/status", headers={"X-Customer-Id": "CUST-002"})
    body = resp.json()
    assert resp.status_code == 200
    assert {"order_id", "status", "last_updated", "message"} <= body.keys()
    assert body["order_id"] == "ES-100003" and body["status"] == "Shipped"


def test_order_id_is_normalised(service):
    assert service.get_status("  es-100001 ", "CUST-001").status == "Created"


# ---- missing / invalid input ---------------------------------------------- #
def test_missing_order_id_requests_it(service):
    result = service.handle_message("is my thing done yet", "CUST-001")
    assert result.outcome is Outcome.NEED_ORDER_ID
    assert "order ID" in result.message and result.status is None


@pytest.mark.parametrize("bad_id", ["ES-12", "123456", "ES-1234567", "ES-12345A", "'; DROP TABLE orders;--", "x" * 500])
def test_invalid_order_id_rejected(service, bad_id):
    result = service.get_status(bad_id, "CUST-001")
    assert result.outcome is Outcome.INVALID_INPUT
    assert result.status is None


def test_invalid_order_id_via_api(client):
    resp = client.get("/orders/ES-12/status", headers={"X-Customer-Id": "CUST-001"})
    assert resp.status_code == 400 and resp.json()["status"] is None


def test_nonexistent_order_escalated_without_status(service, escalations):
    result = service.get_status("ES-999999", "CUST-001")
    assert result.outcome is Outcome.NOT_FOUND
    assert result.status is None
    assert escalations.tickets[-1].reason == EscalationReason.ORDER_NOT_FOUND.value


# ---- access control ------------------------------------------------------- #
def test_unauthorized_customer_gets_no_status(service, escalations):
    result = service.get_status("ES-100003", "CUST-001")  # belongs to CUST-002
    assert result.outcome is Outcome.UNAUTHORIZED
    assert result.status is None and result.last_updated is None
    assert escalations.tickets[-1].reason == EscalationReason.ACCESS_DENIED.value


def test_unauthorized_indistinguishable_from_not_found(client):
    """Prevents order-ID enumeration: same HTTP code, outcome and message."""
    h = {"X-Customer-Id": "CUST-001"}
    other = client.get("/orders/ES-100003/status", headers=h)
    missing = client.get("/orders/ES-999999/status", headers=h)
    assert other.status_code == missing.status_code == 404
    strip = lambda b: {k: v for k, v in b.items() if k not in {"escalation_ticket", "order_id"}}  # noqa: E731
    assert strip(other.json()) == strip(missing.json())


def test_missing_authentication_rejected(client):
    resp = client.get("/orders/ES-100001/status")
    assert resp.status_code == 401 and resp.json()["status"] is None


# ---- record validation / uncertain states --------------------------------- #
@pytest.mark.parametrize("order_id, customer, reason", [
    ("ES-100005", "CUST-003", EscalationReason.UNKNOWN_STATUS),
    ("ES-100006", "CUST-003", EscalationReason.INCONSISTENT_RECORD),
    ("ES-100008", "CUST-004", EscalationReason.DISPUTED_ORDER),
    ("ES-100009", "CUST-005", EscalationReason.INVALID_TIMESTAMP),
])
def test_untrustworthy_records_escalated_without_status(service, escalations, order_id, customer, reason):
    result = service.get_status(order_id, customer)
    assert result.outcome is Outcome.ESCALATED
    assert result.status is None, "must not state a status it could not verify"
    assert escalations.tickets[-1].reason == reason.value
    assert result.escalation_ticket == escalations.tickets[-1].ticket_id


def test_unknown_status_text_never_echoed(service):
    result = service.get_status("ES-100005", "CUST-003")
    assert "Lost in transit" not in result.message


def test_stale_status_is_hedged_and_escalated(service, escalations):
    result = service.get_status("ES-100007", "CUST-004")
    assert result.outcome is Outcome.ESCALATED
    assert "last recorded update" in result.message.lower()
    assert escalations.tickets[-1].reason == EscalationReason.STALE_STATUS.value


def test_backwards_history_timestamps_escalated(order_db, escalations):
    with closing(sqlite3.connect(order_db)) as conn:
        with conn:
            conn.execute("UPDATE order_status_history SET changed_at='2020-01-01T00:00:00+00:00' "
                         "WHERE order_id='ES-100003' AND status='Shipped'")
    svc = OrderStatusService(OrderRepository(order_db), escalations, now=lambda: FIXED_NOW)
    result = svc.get_status("ES-100003", "CUST-002")
    assert result.outcome is Outcome.ESCALATED and result.status is None


def test_customer_reported_problem_escalates(service, escalations):
    result = service.handle_message("status of ES-100004 says delivered but I never received it", "CUST-002")
    assert result.outcome is Outcome.ESCALATED
    assert escalations.tickets[-1].reason == EscalationReason.CUSTOMER_DISPUTE.value


# ---- infrastructure failures ---------------------------------------------- #
def test_database_missing_returns_service_unavailable(tmp_path, escalations):
    svc = OrderStatusService(OrderRepository(tmp_path / "does_not_exist.sqlite3"), escalations)
    result = svc.get_status("ES-100001", "CUST-001")
    assert result.outcome is Outcome.SERVICE_UNAVAILABLE
    assert result.status is None
    assert escalations.tickets[-1].reason == EscalationReason.SYSTEM_UNAVAILABLE.value


def test_corrupt_database_handled(tmp_path, escalations):
    bad = tmp_path / "corrupt.sqlite3"
    bad.write_bytes(b"this is not a database")
    result = OrderStatusService(OrderRepository(bad), escalations).get_status("ES-100001", "CUST-001")
    assert result.outcome is Outcome.SERVICE_UNAVAILABLE


def test_database_failure_via_api(tmp_path, escalations):
    svc = OrderStatusService(OrderRepository(tmp_path / "missing.sqlite3"), escalations)
    resp = TestClient(create_app(svc)).get("/orders/ES-100001/status", headers={"X-Customer-Id": "CUST-001"})
    assert resp.status_code == 503 and resp.json()["escalation_ticket"]


# ---- escalation ----------------------------------------------------------- #
def test_escalation_ticket_persisted(service, escalations):
    service.get_status("ES-100008", "CUST-004")
    lines = escalations.queue_path.read_text().splitlines()
    ticket = json.loads(lines[-1])
    assert ticket["reason"] == "disputed_order" and ticket["priority"] == "high"
    assert ticket["customer_ref"].startswith("cust_") and "CUST-004" not in lines[-1]


def test_escalation_survives_storage_failure(tmp_path):
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("x")
    manager = EscalationManager(blocker / "queue.jsonl")  # parent is a file -> write fails
    ticket = manager.escalate(EscalationReason.UNKNOWN_STATUS, order_id="ES-100005")
    assert ticket.ticket_id.startswith("ESC-") and ticket.persisted is False
    assert manager.tickets == [ticket]


def test_structured_logs_do_not_contain_raw_customer_id(service, caplog):
    caplog.set_level("INFO", logger="esahayak")
    service.get_status("ES-100001", "CUST-001")
    record = next(r for r in caplog.records if getattr(r, "event", "") == "order_status_resolved")
    assert record.order_id == "ES-100001" and record.customer.startswith("cust_")
    assert "CUST-001" not in caplog.text


# ---- intent detection ----------------------------------------------------- #
@pytest.mark.parametrize("message, expected", [
    ("hey whats up with my order ES-123456", True),
    ("status ES-123456", True),
    ("I want a refund for ES-123456", False),
    ("I was charged twice for ES-123456", False),
    ("otp not coming", False),
])
def test_intent_detection(message, expected):
    assert is_order_status_query(message) is expected


@pytest.mark.parametrize("message, expected", [
    ("where is es 123456?", "ES-123456"),
    ("status ES-100001 please", "ES-100001"),
    ("no id here", None),
])
def test_order_id_extraction(message, expected):
    assert extract_order_id(message) == expected

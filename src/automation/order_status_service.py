"""Automated order-status query resolution (demonstration with fictional SQLite data).

Workflow (see reports/automation_proposal.md):
    1. Detect an order-status intent in the customer's message.
    2. Ask for the order ID if it is missing; reject malformed IDs.
    3. Verify the customer may access the order.
    4. Read the order and its status history from the authorised store.
    5. Validate the record: known status, legal transition history, sane timestamps,
       no open dispute, not stale.
    6. Reply ONLY from the verified record, using customer-safe wording.
    7. Escalate to a human whenever any check fails.

Guarantee: the service never produces a status that was not read from the
database and validated. When it cannot verify, it says so and escalates.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Callable

from src import config
from src.automation.escalation import EscalationManager, EscalationReason, get_logger, mask_customer_id

logger = get_logger("esahayak.automation.order_status")


class OrderStatus(str, Enum):
    CREATED = "Created"
    STAMPED = "Stamped"
    SHIPPED = "Shipped"
    DELIVERED = "Delivered"


# Only forward, one-step transitions are legal in this illustrative lifecycle.
ALLOWED_TRANSITIONS: dict[OrderStatus | None, set[OrderStatus]] = {
    None: {OrderStatus.CREATED},
    OrderStatus.CREATED: {OrderStatus.STAMPED},
    OrderStatus.STAMPED: {OrderStatus.SHIPPED},
    OrderStatus.SHIPPED: {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED: set(),
}

# Customer-safe explanations. They describe the stage only - no promised dates.
STATUS_EXPLANATIONS: dict[OrderStatus, str] = {
    OrderStatus.CREATED: "Your order has been created and is being prepared. The next stage is stamping.",
    OrderStatus.STAMPED: "Your document has been stamped. The next stage is dispatch.",
    OrderStatus.SHIPPED: "Your document has been handed to the courier and is on its way.",
    OrderStatus.DELIVERED: "Our records show your document was delivered. If you haven't received it, "
                           "reply here and I'll connect you with our delivery support team.",
}

ORDER_ID_RE = re.compile(config.ORDER_ID_PATTERN)
ORDER_ID_CANDIDATE_RE = re.compile(r"\bES[-\s]?\d+\b", re.I)


class Outcome(str, Enum):
    RESOLVED = "resolved"
    NEED_ORDER_ID = "need_order_id"
    INVALID_INPUT = "invalid_input"
    NOT_FOUND = "not_found"
    UNAUTHORIZED = "unauthorized"
    ESCALATED = "escalated"
    SERVICE_UNAVAILABLE = "service_unavailable"
    NOT_ORDER_STATUS = "not_order_status"


# What the outside world sees. NOT_FOUND and UNAUTHORIZED are deliberately
# indistinguishable so the endpoint cannot be used to discover valid order IDs.
PUBLIC_OUTCOME = {Outcome.UNAUTHORIZED: Outcome.NOT_FOUND}

NOT_FOUND_MESSAGE = ("I couldn't find an order with that ID on your account. Please check the ID in your "
                     "confirmation message. I've also asked a support agent to look into it in case "
                     "something is wrong on our side.")


@dataclass
class StatusResponse:
    outcome: Outcome
    message: str
    order_id: str | None = None
    status: str | None = None
    last_updated: str | None = None
    escalation_ticket: str | None = None

    @property
    def public_outcome(self) -> Outcome:
        return PUBLIC_OUTCOME.get(self.outcome, self.outcome)

    def to_public_dict(self) -> dict:
        return {"order_id": self.order_id, "status": self.status, "last_updated": self.last_updated,
                "message": self.message, "outcome": self.public_outcome.value,
                "escalation_ticket": self.escalation_ticket}


class RepositoryError(RuntimeError):
    """The order store could not be read."""


# --------------------------------------------------------------------------- #
# Data access
# --------------------------------------------------------------------------- #
class OrderRepository:
    """Read-only access to the demo order store."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        if not self.db_path.exists():
            raise RepositoryError(f"Order database not found at {self.db_path}")
        try:
            # mode=ro: the automation never needs to write order data.
            conn = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True, timeout=2)
            conn.row_factory = sqlite3.Row
            return conn
        except sqlite3.Error as exc:
            raise RepositoryError(str(exc)) from exc

    def get_order(self, order_id: str) -> dict | None:
        try:
            with closing(self._connect()) as conn:
                row = conn.execute("SELECT order_id, customer_id, service, status, updated_at, disputed "
                                   "FROM orders WHERE order_id = ?", (order_id,)).fetchone()
                return dict(row) if row else None
        except sqlite3.Error as exc:
            raise RepositoryError(str(exc)) from exc

    def get_history(self, order_id: str) -> list[dict]:
        try:
            with closing(self._connect()) as conn:
                rows = conn.execute("SELECT status, changed_at FROM order_status_history WHERE order_id = ? "
                                    "ORDER BY changed_at, rowid", (order_id,)).fetchall()
                return [dict(r) for r in rows]
        except sqlite3.Error as exc:
            raise RepositoryError(str(exc)) from exc


# --------------------------------------------------------------------------- #
# Intent detection
# --------------------------------------------------------------------------- #
STATUS_INTENT_RE = re.compile(
    r"\b(status|staus|where\s+is|wher|update on|any update|progress|whats up with|what's up with|"
    r"is my .{0,20}(done|ready)|been prepared|chek my order|check my order|know about my document)\b", re.I)
# Messages about these topics are handled elsewhere, even if they contain an order ID.
OTHER_INTENT_RE = re.compile(r"\b(refund|payment|paid|charged|cancel|upload|address|reschedul|notary slot|"
                             r"e-?stamp|tracking|courier|vendor|delay|ridiculous|disappointed)\b", re.I)
CUSTOMER_DISPUTE_RE = re.compile(r"\b(not received|never received|didn't get|didnt get|nothing came|wrong "
                                 r"document|missing)\b", re.I)


def is_order_status_query(message: str) -> bool:
    """Rule-based intent check for plain order-status questions."""
    return bool(STATUS_INTENT_RE.search(message)) and not OTHER_INTENT_RE.search(message)


def extract_order_id(message: str) -> str | None:
    """Return the first order-ID-like token, normalised to 'ES-NNNNNN' form (may still be invalid)."""
    match = ORDER_ID_CANDIDATE_RE.search(message)
    if not match:
        return None
    digits = re.sub(r"\D", "", match.group(0))
    return f"ES-{digits}"


# --------------------------------------------------------------------------- #
# Service
# --------------------------------------------------------------------------- #
class OrderStatusService:
    """Resolve order-status queries from verified records, escalating anything uncertain."""

    def __init__(self, repository: OrderRepository, escalations: EscalationManager,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 stale_after_days: int = config.STALE_STATUS_DAYS) -> None:
        self.repository = repository
        self.escalations = escalations
        self.now = now
        self.stale_after = timedelta(days=stale_after_days)

    # ---- helpers ---------------------------------------------------------- #
    def _escalate(self, reason: EscalationReason, order_id: str | None, customer_id: str | None,
                  message: str, outcome: Outcome = Outcome.ESCALATED, **details) -> StatusResponse:
        ticket = self.escalations.escalate(reason, order_id=order_id, customer_id=customer_id, **details)
        logger.warning("order_status_escalated", extra={"event": "order_status_escalated", "order_id": order_id,
                                                         "reason": reason.value, "ticket_id": ticket.ticket_id,
                                                         "customer": mask_customer_id(customer_id)})
        return StatusResponse(outcome=outcome, message=message, order_id=order_id,
                              escalation_ticket=ticket.ticket_id)

    @staticmethod
    def _parse_ts(value: str) -> datetime:
        ts = datetime.fromisoformat(value)
        if ts.tzinfo is None:
            raise ValueError("timestamp lacks a timezone")
        return ts

    def _validate_record(self, order: dict, history: list[dict]) -> tuple[EscalationReason | None, str]:
        """Return (reason, detail) if the record cannot be trusted, else (None, '')."""
        try:
            status = OrderStatus(order["status"])
        except ValueError:
            return EscalationReason.UNKNOWN_STATUS, f"status '{order['status']}' is not a recognised state"
        try:
            updated_at = self._parse_ts(order["updated_at"])
        except (TypeError, ValueError):
            return EscalationReason.INVALID_TIMESTAMP, "updated_at missing or unparseable"
        if updated_at > self.now() + timedelta(minutes=5):
            return EscalationReason.INVALID_TIMESTAMP, "updated_at is in the future"
        if not history:
            return EscalationReason.INCONSISTENT_RECORD, "no status history"
        previous: OrderStatus | None = None
        previous_ts: datetime | None = None
        for event in history:
            try:
                current = OrderStatus(event["status"])
                ts = self._parse_ts(event["changed_at"])
            except (ValueError, TypeError):
                return EscalationReason.INCONSISTENT_RECORD, f"bad history entry {event}"
            if current not in ALLOWED_TRANSITIONS[previous]:
                return EscalationReason.INCONSISTENT_RECORD, (
                    f"illegal transition {previous.value if previous else 'START'} -> {current.value}")
            if previous_ts and ts < previous_ts:
                return EscalationReason.INCONSISTENT_RECORD, "history timestamps go backwards"
            previous, previous_ts = current, ts
        if previous != status:
            return EscalationReason.INCONSISTENT_RECORD, "current status does not match latest history entry"
        if order.get("disputed"):
            return EscalationReason.DISPUTED_ORDER, "order has an open dispute"
        return None, ""

    # ---- public API ------------------------------------------------------- #
    def get_status(self, order_id: str | None, customer_id: str | None,
                   customer_reported_problem: bool = False) -> StatusResponse:
        """Return a verified status, or a safe message plus an escalation ticket."""
        if order_id is None or not str(order_id).strip():
            return StatusResponse(Outcome.NEED_ORDER_ID, "Could you share your order ID? It looks like "
                                  "ES-123456 and is in your order confirmation message.")
        order_id = str(order_id).strip().upper()
        if not ORDER_ID_RE.fullmatch(order_id):
            logger.info("invalid_order_id", extra={"event": "invalid_order_id", "length": len(order_id)})
            return StatusResponse(Outcome.INVALID_INPUT, "That doesn't look like a valid order ID. Order IDs "
                                  "look like ES-123456 - could you check and send it again?")
        if not customer_id or not str(customer_id).strip():
            return StatusResponse(Outcome.UNAUTHORIZED, "Please sign in so I can verify that this order "
                                  "belongs to you before sharing its status.", order_id=order_id)

        try:
            order = self.repository.get_order(order_id)
            history = self.repository.get_history(order_id) if order else []
        except RepositoryError as exc:
            return self._escalate(EscalationReason.SYSTEM_UNAVAILABLE, order_id, customer_id,
                                  "I can't access order information right now, so I won't guess the status. "
                                  "I've passed your request to a support agent who will update you.",
                                  outcome=Outcome.SERVICE_UNAVAILABLE, error=type(exc).__name__)

        if order is None:
            return self._escalate(EscalationReason.ORDER_NOT_FOUND, order_id, customer_id, NOT_FOUND_MESSAGE,
                                  outcome=Outcome.NOT_FOUND)
        if order["customer_id"] != customer_id:
            # Same customer-facing message as NOT_FOUND to avoid revealing that the order exists.
            return self._escalate(EscalationReason.ACCESS_DENIED, order_id, customer_id, NOT_FOUND_MESSAGE,
                                  outcome=Outcome.UNAUTHORIZED)

        reason, detail = self._validate_record(order, history)
        if reason is not None:
            return self._escalate(reason, order_id, customer_id,
                                  "I can't confirm the current status of this order from our records, so I've "
                                  "asked a support agent to check it and update you.", detail=detail)

        status = OrderStatus(order["status"])
        updated_at = self._parse_ts(order["updated_at"])
        last_updated = updated_at.isoformat(timespec="minutes")

        if customer_reported_problem:
            resp = self._escalate(EscalationReason.CUSTOMER_DISPUTE, order_id, customer_id,
                                  f"Our records show this order as '{status.value}' (last updated "
                                  f"{last_updated}). Since you've reported a problem, I've asked a support "
                                  "agent to look into it and update you.")
            resp.status, resp.last_updated = status.value, last_updated
            return resp

        if status != OrderStatus.DELIVERED and self.now() - updated_at > self.stale_after:
            resp = self._escalate(EscalationReason.STALE_STATUS, order_id, customer_id,
                                  f"The last recorded update for this order was '{status.value}' on "
                                  f"{last_updated}. It hasn't changed for a while, so I've asked a support "
                                  "agent to check on it rather than guess.", detail="status not updated recently")
            resp.status, resp.last_updated = status.value, last_updated
            return resp

        logger.info("order_status_resolved", extra={"event": "order_status_resolved", "order_id": order_id,
                                                     "status": status.value,
                                                     "customer": mask_customer_id(customer_id)})
        return StatusResponse(Outcome.RESOLVED, f"{STATUS_EXPLANATIONS[status]} (Last updated: {last_updated}.)",
                              order_id=order_id, status=status.value, last_updated=last_updated)

    def handle_message(self, message: str, customer_id: str | None) -> StatusResponse:
        """End-to-end handling of a free-text customer message."""
        if not isinstance(message, str) or not message.strip():
            return StatusResponse(Outcome.INVALID_INPUT, "Could you tell me what you need help with?")
        if len(message) > 1000:
            return StatusResponse(Outcome.INVALID_INPUT, "That message is too long - could you shorten it?")
        order_id = extract_order_id(message)
        disputed = bool(CUSTOMER_DISPUTE_RE.search(message))
        if not is_order_status_query(message) and not (order_id and disputed):
            return StatusResponse(Outcome.NOT_ORDER_STATUS, "Routing to the general assistant / support team.")
        return self.get_status(order_id, customer_id, customer_reported_problem=disputed)


# --------------------------------------------------------------------------- #
# Demo data
# --------------------------------------------------------------------------- #
SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    order_id    TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    service     TEXT NOT NULL,
    status      TEXT NOT NULL,
    updated_at  TEXT,
    disputed    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS order_status_history (
    order_id   TEXT NOT NULL REFERENCES orders(order_id),
    status     TEXT NOT NULL,
    changed_at TEXT NOT NULL
);
"""


def seed_demo_database(db_path: Path, now: datetime | None = None) -> Path:
    """Create a fictional order store covering every success and failure path."""
    now = now or datetime.now(timezone.utc)
    ts = lambda days: (now - timedelta(days=days)).isoformat(timespec="seconds")  # noqa: E731
    chain = ["Created", "Stamped", "Shipped", "Delivered"]

    def history(n_steps: int, start_days: float, step: float = 1.0) -> list[tuple[str, str]]:
        return [(chain[i], ts(start_days - i * step)) for i in range(n_steps)]

    orders = [
        # order_id, customer, service, status, updated_at, disputed, history
        ("ES-100001", "CUST-001", "Rent agreement", "Created", ts(1), 0, history(1, 1)),
        ("ES-100002", "CUST-001", "E-stamp paper", "Stamped", ts(1), 0, history(2, 2)),
        ("ES-100003", "CUST-002", "Rent agreement", "Shipped", ts(1), 0, history(3, 3)),
        ("ES-100004", "CUST-002", "Affidavit", "Delivered", ts(1), 0, history(4, 4)),
        ("ES-100005", "CUST-003", "Rent agreement", "Lost in transit", ts(1), 0,
         history(3, 4) + [("Lost in transit", ts(1))]),                     # unknown status
        ("ES-100006", "CUST-003", "Notary", "Shipped", ts(1), 0,
         [("Created", ts(3)), ("Shipped", ts(1))]),                           # skipped Stamped
        ("ES-100007", "CUST-004", "Rent agreement", "Stamped", ts(20), 0, history(2, 21)),  # stale
        ("ES-100008", "CUST-004", "E-stamp paper", "Delivered", ts(2), 1, history(4, 5)),   # disputed
        ("ES-100009", "CUST-005", "Affidavit", "Shipped", (now + timedelta(days=3)).isoformat(timespec="seconds"),
         0, history(3, 3)),                                                  # timestamp in the future
    ]
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    with closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.executescript(SCHEMA)
            for oid, cust, service, status, updated, disputed, hist in orders:
                conn.execute("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?)", (oid, cust, service, status, updated, disputed))
                conn.executemany("INSERT INTO order_status_history VALUES (?, ?, ?)", [(oid, s, t) for s, t in hist])
    return db_path


def build_service(db_path: Path = config.DEMO_ORDERS_DB, queue_path: Path | None = config.ESCALATION_LOG,
                  now: Callable[[], datetime] | None = None) -> OrderStatusService:
    """Factory used by the API and the demo."""
    kwargs = {"now": now} if now else {}
    return OrderStatusService(OrderRepository(db_path), EscalationManager(queue_path), **kwargs)


if __name__ == "__main__":
    path = seed_demo_database(config.DEMO_ORDERS_DB)
    print(f"Seeded demo order database at {path}")

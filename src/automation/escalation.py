"""Human-escalation tickets and structured (JSON) logging for the automation demo.

Escalation must never break the customer flow: if the ticket store cannot be
written, the ticket is kept in memory and the failure is logged, and the
customer still receives a safe hand-over message.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any


# --------------------------------------------------------------------------- #
# Structured logging
# --------------------------------------------------------------------------- #
class JsonFormatter(logging.Formatter):
    """Render log records as one JSON object per line (easy to ship to a log pipeline)."""

    RESERVED = set(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime"}

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(timespec="seconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        payload.update({k: v for k, v in vars(record).items() if k not in self.RESERVED})
        return json.dumps(payload, default=str)


def get_logger(name: str = "esahayak.automation") -> logging.Logger:
    """Return a logger under the 'esahayak' namespace; the namespace root emits JSON lines.

    Only the root 'esahayak' logger gets a handler, so child loggers do not
    print duplicates. Records still propagate to the Python root logger, which
    lets pytest's caplog capture them.
    """
    root = logging.getLogger("esahayak")
    if not any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        root.addHandler(handler)
        root.setLevel(logging.INFO)
    return logging.getLogger(name)


def mask_customer_id(customer_id: str | None) -> str | None:
    """Pseudonymise a customer identifier for logs (no raw identifiers in log lines)."""
    if not customer_id:
        return None
    return "cust_" + hashlib.sha256(customer_id.encode()).hexdigest()[:10]


# --------------------------------------------------------------------------- #
# Escalation
# --------------------------------------------------------------------------- #
class EscalationReason(str, Enum):
    ORDER_NOT_FOUND = "order_not_found"
    ACCESS_DENIED = "access_denied"
    UNKNOWN_STATUS = "unknown_status"
    INCONSISTENT_RECORD = "inconsistent_record"
    INVALID_TIMESTAMP = "invalid_timestamp"
    STALE_STATUS = "stale_status"
    DISPUTED_ORDER = "disputed_order"
    CUSTOMER_DISPUTE = "customer_reported_problem"
    SYSTEM_UNAVAILABLE = "system_unavailable"


PRIORITY: dict[EscalationReason, str] = {
    EscalationReason.SYSTEM_UNAVAILABLE: "high",
    EscalationReason.DISPUTED_ORDER: "high",
    EscalationReason.CUSTOMER_DISPUTE: "high",
    EscalationReason.ACCESS_DENIED: "high",  # possible account-enumeration attempt
    EscalationReason.INCONSISTENT_RECORD: "medium",
    EscalationReason.UNKNOWN_STATUS: "medium",
    EscalationReason.INVALID_TIMESTAMP: "medium",
    EscalationReason.STALE_STATUS: "medium",
    EscalationReason.ORDER_NOT_FOUND: "low",
}


@dataclass
class EscalationTicket:
    ticket_id: str
    reason: str
    priority: str
    order_id: str | None
    customer_ref: str | None
    details: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    persisted: bool = False


class EscalationManager:
    """Create escalation tickets and append them to a JSON-lines queue file."""

    def __init__(self, queue_path: Path | None = None, logger: logging.Logger | None = None) -> None:
        self.queue_path = queue_path
        self.tickets: list[EscalationTicket] = []
        self.logger = logger or get_logger()

    def escalate(self, reason: EscalationReason, order_id: str | None = None, customer_id: str | None = None,
                 **details: Any) -> EscalationTicket:
        """Open a ticket for human review. Never raises for storage problems."""
        ticket = EscalationTicket(
            ticket_id=f"ESC-{uuid.uuid4().hex[:8].upper()}",
            reason=reason.value,
            priority=PRIORITY[reason],
            order_id=order_id,
            customer_ref=mask_customer_id(customer_id),
            details={k: str(v) for k, v in details.items()},
        )
        if self.queue_path is not None:
            try:
                self.queue_path.parent.mkdir(parents=True, exist_ok=True)
                with self.queue_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(asdict(ticket) | {"persisted": True}) + "\n")
                ticket.persisted = True
            except OSError as exc:  # keep the ticket in memory; an operator alert would fire here
                self.logger.error("escalation_store_failed", extra={"event": "escalation_store_failed",
                                                                     "ticket_id": ticket.ticket_id,
                                                                     "error": str(exc)})
        self.tickets.append(ticket)
        self.logger.info("escalation_created", extra={"event": "escalation_created", "ticket_id": ticket.ticket_id,
                                                      "reason": ticket.reason, "priority": ticket.priority,
                                                      "order_id": order_id})
        return ticket

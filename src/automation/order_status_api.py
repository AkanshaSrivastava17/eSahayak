"""FastAPI demonstration endpoint for automated order-status resolution.

Run:  uvicorn src.automation.order_status_api:app --reload
Then: curl -H "X-Customer-Id: CUST-001" http://127.0.0.1:8000/orders/ES-100001/status

The X-Customer-Id header stands in for real authentication (a signed session
or token). It is NOT secure and exists only to demonstrate the access check.
"""

from __future__ import annotations

from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from src import config
from src.automation.order_status_service import Outcome, OrderStatusService, build_service, seed_demo_database

HTTP_STATUS = {
    Outcome.RESOLVED: 200,
    Outcome.ESCALATED: 202,            # accepted for human follow-up; no confident status given
    Outcome.INVALID_INPUT: 400,
    Outcome.NEED_ORDER_ID: 200,        # a conversational prompt, not an error
    Outcome.UNAUTHORIZED: 404,         # identical to NOT_FOUND by design (no order-ID enumeration)
    Outcome.NOT_FOUND: 404,
    Outcome.SERVICE_UNAVAILABLE: 503,
    Outcome.NOT_ORDER_STATUS: 200,
}


class StatusPayload(BaseModel):
    order_id: str | None = Field(None, description="Normalised order ID")
    status: str | None = Field(None, description="Verified status, or null when it could not be verified")
    last_updated: str | None = Field(None, description="ISO timestamp of the last verified status change")
    message: str = Field(..., description="Customer-safe explanation")
    outcome: str = Field(..., description="resolved | escalated | not_found | invalid_input | ...")
    escalation_ticket: str | None = Field(None, description="Ticket ID when a human was asked to follow up")


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)


def create_app(service: OrderStatusService | None = None) -> FastAPI:
    """Application factory; tests inject a service backed by a temporary database."""
    if service is None:
        if not config.DEMO_ORDERS_DB.exists():
            seed_demo_database(config.DEMO_ORDERS_DB)
        service = build_service()

    app = FastAPI(title="Order-status automation (demo)", version="0.1.0",
                  description="Fictional demo data only. Not a production system.")

    def respond(result) -> JSONResponse:
        return JSONResponse(status_code=HTTP_STATUS[result.outcome], content=result.to_public_dict())

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/orders/{order_id}/status", response_model=StatusPayload,
             responses={202: {"model": StatusPayload}, 400: {"model": StatusPayload},
                        401: {"model": StatusPayload}, 404: {"model": StatusPayload},
                        503: {"model": StatusPayload}})
    def order_status(order_id: str, x_customer_id: str | None = Header(default=None)) -> JSONResponse:
        if not x_customer_id:
            return JSONResponse(status_code=401, content=StatusPayload(
                order_id=None, message="Authentication required to view order status.",
                outcome="unauthenticated").model_dump())
        return respond(service.get_status(order_id, x_customer_id))

    @app.post("/chat", response_model=StatusPayload)
    def chat(request: ChatRequest, x_customer_id: str | None = Header(default=None)) -> JSONResponse:
        return respond(service.handle_message(request.message, x_customer_id))

    return app


app = create_app()

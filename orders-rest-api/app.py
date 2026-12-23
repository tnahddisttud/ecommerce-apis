"""Toy E-Commerce Orders REST API (Port 8001).

Intentionally simulates real-world enterprise REST quirks:
- Bloated payloads with internal ERP audit keys
- Sensitive PII fields that adapters must redact before sending to an LLM
- Numeric amounts serialized as strings (e.g., "129.99")

Every order endpoint needs a Keycloak token (see auth.py):
- "user" and "manager" may list orders and request a refund
- only "manager" may approve a refund, and never their own request
"""

from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from auth import allow_roles

app = FastAPI(title="Toy E-Commerce Orders REST API", version="1.0.0")

ORDERS_DB: dict[str, dict[str, Any]] = {
    "ORD-1001": {
        "order_id": "ORD-1001",
        "customer_id": "CUST-101",
        "sku": "SKU-HEADSET-3",
        "item_name": "Noise-Canceling Headset",
        "quantity": 1,
        "status": "DELIVERED",
        "total_amount": "129.99",  # Legacy ERP sends money as a string!
        "currency": "USD",
        "refundable": True,
        "ordered_at": "2026-12-01T10:15:00Z",
        # --- Enterprise Bloat & PII (should NEVER reach the LLM!) ---
        "customer_ssn_last4": "4821",
        "customer_phone": "+1-555-0194",
        "shipping_address_raw": "221B Baker St, Apt 4, Seattle, WA 98101",
        "internal_margin_cents": 3450,
        "gl_account_uuid": "gl-99481-prod-us",
        "warehouse_bin_code": "BIN-A14-SHELF-3",
        "audit_flags": ["AUTO_TAX_OK", "ERP_SYNCED_V2", "NO_FRAUD_FLAG", "LEGACY_INV_04"],
    },
    "ORD-1002": {
        "order_id": "ORD-1002",
        "customer_id": "CUST-102",
        "sku": "SKU-LAPTOP-1",
        "item_name": "ProBook 14 Laptop",
        "quantity": 1,
        "status": "SHIPPED",
        "total_amount": "899.00",
        "currency": "USD",
        "refundable": True,
        "ordered_at": "2026-12-10T14:30:00Z",
        # --- Enterprise Bloat & PII ---
        "customer_ssn_last4": "9103",
        "customer_phone": "+1-555-0148",
        "shipping_address_raw": "742 Evergreen Terrace, Austin, TX 78701",
        "internal_margin_cents": 18500,
        "gl_account_uuid": "gl-10244-prod-us",
        "warehouse_bin_code": "BIN-C02-SHELF-1",
        "audit_flags": ["AUTO_TAX_OK", "CARRIER_TRACK_99", "HIGH_VALUE_HOLD_CLEARED"],
    },
    "ORD-1003": {
        "order_id": "ORD-1003",
        "customer_id": "CUST-101",
        "sku": "SKU-EBOOK-9",
        "item_name": "Cloud Architecture E-Book (Digital)",
        "quantity": 1,
        "status": "DELIVERED",
        "total_amount": "29.00",
        "currency": "USD",
        "refundable": False,
        "ordered_at": "2026-12-12T08:05:00Z",
        # --- Enterprise Bloat & PII ---
        "customer_ssn_last4": "4821",
        "customer_phone": "+1-555-0194",
        "shipping_address_raw": "DIGITAL_DELIVERY_ONLY",
        "internal_margin_cents": 2500,
        "gl_account_uuid": "gl-77100-digital",
        "warehouse_bin_code": "DIGITAL-CDN-01",
        "audit_flags": ["FINAL_SALE", "NO_REFUND_DIGITAL", "AUTO_TAX_OK"],
    },
}


class HealthResponse(BaseModel):
    status: str
    service: str


@app.exception_handler(HTTPException)
async def custom_http_exception_handler(_, exc: HTTPException) -> JSONResponse:
    """Return a consistent JSON error envelope for REST clients."""
    detail = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": detail.get("code", "HTTP_ERROR"), "detail": detail.get("message", str(exc.detail))},
    )


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", service="orders-rest-api")


@app.get("/orders", dependencies=[Depends(allow_roles("user", "manager"))])
async def list_orders(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=2, ge=1, le=20),
) -> dict[str, Any]:
    """Paginated list of orders (demonstrates offset pagination limits)."""
    all_orders = list(ORDERS_DB.values())
    start = (page - 1) * size
    end = start + size
    items = all_orders[start:end]
    return {
        "page": page,
        "size": size,
        "total": len(all_orders),
        "has_more": end < len(all_orders),
        "orders": items,
    }


@app.post("/orders/{order_id}/refund-request")
async def request_refund(order_id: str, user: dict = Depends(allow_roles("user", "manager"))) -> dict[str, Any]:
    """Ask for a refund. No money moves yet."""
    order = find_order(order_id)
    if order["status"] == "REFUND_REQUESTED":
        return order  # asking twice changes nothing
    if not order["refundable"]:
        raise HTTPException(409, f"Order '{order['order_id']}' cannot be refunded.")
    order["status"] = "REFUND_REQUESTED"
    order["refund_requested_by"] = user["preferred_username"]
    return order


@app.post("/orders/{order_id}/refund-approval")
async def approve_refund(order_id: str, user: dict = Depends(allow_roles("manager"))) -> dict[str, Any]:
    """Approve a requested refund. Managers only."""
    order = find_order(order_id)
    if order["status"] != "REFUND_REQUESTED":
        raise HTTPException(409, f"Order '{order['order_id']}' has no refund request to approve.")
    if order["refund_requested_by"] == user["preferred_username"]:
        raise HTTPException(403, "You cannot approve your own refund request.")
    order["status"] = "REFUNDED"
    order["refundable"] = False  # an order is refunded once
    order["refund_approved_by"] = user["preferred_username"]
    return order


def find_order(order_id: str) -> dict[str, Any]:
    normalized_id = order_id.strip().upper()
    order = ORDERS_DB.get(normalized_id)
    if not order:
        raise HTTPException(
            status_code=404,
            detail={"code": "ORDER_NOT_FOUND", "message": f"Order '{normalized_id}' does not exist."},
        )
    return order

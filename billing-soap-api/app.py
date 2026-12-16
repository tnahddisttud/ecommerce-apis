"""Toy Legacy E-Commerce Billing & Refund SOAP API (Port 8003).

Serves a WSDL contract at GET /ws/RefundService?wsdl and SOAP 1.1 XML at
POST /ws/RefundService, compatible with Python `zeep` + WS-Security.

Simulates classic enterprise SOAP quirks:
1. WS-Security UsernameToken in <soapenv:Header>
2. Business failures inside HTTP 200 OK (`ResultCd="E"`, `ErrCd="RF-104"`)
3. Money returned as integer cents (`12999` instead of `129.99`)
4. Idempotent writes via `ClientRef` to prevent duplicate refunds
"""

from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from defusedxml import ElementTree as SafeET
from fastapi import FastAPI, Request, Response

app = FastAPI(title="Toy Legacy Billing SOAP API", version="1.0.0")

WSDL_PATH = Path(__file__).parent / "refund_service.wsdl"
WSDL_TEMPLATE = WSDL_PATH.read_text(encoding="utf-8")

VALID_USER = "INTG01"
VALID_PASS = "demo-secret"

# Seed ledger matching orders-rest-api (amounts in integer cents!)
BILLING_LEDGER: dict[str, dict[str, Any]] = {
    "ORD-1001": {"refundable": True, "amount_cents": 12999, "currency": "USD"},
    "ORD-1002": {"refundable": True, "amount_cents": 89900, "currency": "USD"},
    "ORD-1003": {
        "refundable": False,
        "amount_cents": 0,
        "currency": "USD",
        "err_cd": "RF-104",
        "err_txt": "Digital final-sale order ORD-1003 is non-refundable.",
    },
}

# Tracks processed ClientRef keys for idempotent IssueRefund calls
ISSUED_REFUNDS_BY_CLIENT_REF: dict[str, dict[str, Any]] = {}
REFUND_COUNTER = 5000


def _local_name(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def _find_child_text(parent: ET.Element, target_name: str) -> str:
    for child in parent:
        if _local_name(child.tag) == target_name:
            return (child.text or "").strip()
    return ""


def _validate_wsse(envelope: ET.Element) -> bool:
    """Verify WS-Security UsernameToken credentials inside SOAP Header."""
    header = next((c for c in envelope if _local_name(c.tag) == "Header"), None)
    if header is None:
        return False

    username = ""
    password = ""
    for elem in header.iter():
        name = _local_name(elem.tag)
        if name == "Username":
            username = (elem.text or "").strip()
        elif name == "Password":
            password = (elem.text or "").strip()

    return username == VALID_USER and password == VALID_PASS


def _soap_envelope(body_xml: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:tns="http://example.com/refund">'
        "<soapenv:Header/>"
        f"<soapenv:Body>{body_xml}</soapenv:Body>"
        "</soapenv:Envelope>"
    )


def _soap_fault(message: str) -> Response:
    fault_xml = _soap_envelope(
        "<soapenv:Fault>"
        "<faultcode>soapenv:Client</faultcode>"
        f"<faultstring>{escape(message)}</faultstring>"
        "</soapenv:Fault>"
    )
    return Response(content=fault_xml, status_code=500, media_type="text/xml; charset=utf-8")


def _handle_quote_refund(op_elem: ET.Element) -> str:
    order_id = _find_child_text(op_elem, "OrderId").upper()
    entry = BILLING_LEDGER.get(order_id)

    if not entry:
        return (
            "<tns:QuoteRefundResponse>"
            "<tns:ResultCd>E</tns:ResultCd>"
            f"<tns:OrderId>{escape(order_id)}</tns:OrderId>"
            "<tns:RefundAmtCents>0</tns:RefundAmtCents>"
            "<tns:Currency>USD</tns:Currency>"
            "<tns:ErrCd>RF-404</tns:ErrCd>"
            f"<tns:ErrTxt>{escape(f'Order {order_id} was not found in billing ledger.')}</tns:ErrTxt>"
            "</tns:QuoteRefundResponse>"
        )

    if not entry["refundable"]:
        return (
            "<tns:QuoteRefundResponse>"
            "<tns:ResultCd>E</tns:ResultCd>"
            f"<tns:OrderId>{escape(order_id)}</tns:OrderId>"
            "<tns:RefundAmtCents>0</tns:RefundAmtCents>"
            f"<tns:Currency>{escape(entry['currency'])}</tns:Currency>"
            f"<tns:ErrCd>{escape(entry['err_cd'])}</tns:ErrCd>"
            f"<tns:ErrTxt>{escape(entry['err_txt'])}</tns:ErrTxt>"
            "</tns:QuoteRefundResponse>"
        )

    return (
        "<tns:QuoteRefundResponse>"
        "<tns:ResultCd>S</tns:ResultCd>"
        f"<tns:OrderId>{escape(order_id)}</tns:OrderId>"
        f"<tns:RefundAmtCents>{entry['amount_cents']}</tns:RefundAmtCents>"
        f"<tns:Currency>{escape(entry['currency'])}</tns:Currency>"
        "</tns:QuoteRefundResponse>"
    )


def _handle_issue_refund(op_elem: ET.Element) -> str:
    global REFUND_COUNTER
    order_id = _find_child_text(op_elem, "OrderId").upper()
    client_ref = _find_child_text(op_elem, "ClientRef")

    if not client_ref:
        return (
            "<tns:IssueRefundResponse>"
            "<tns:ResultCd>E</tns:ResultCd>"
            f"<tns:OrderId>{escape(order_id)}</tns:OrderId>"
            "<tns:RefundAmtCents>0</tns:RefundAmtCents>"
            "<tns:Currency>USD</tns:Currency>"
            "<tns:AlreadyProcessed>false</tns:AlreadyProcessed>"
            "<tns:ErrCd>RF-400</tns:ErrCd>"
            "<tns:ErrTxt>ClientRef idempotency key is required.</tns:ErrTxt>"
            "</tns:IssueRefundResponse>"
        )

    # Idempotency check: return original refund if ClientRef was already seen
    if client_ref in ISSUED_REFUNDS_BY_CLIENT_REF:
        prior = ISSUED_REFUNDS_BY_CLIENT_REF[client_ref]
        return (
            "<tns:IssueRefundResponse>"
            "<tns:ResultCd>S</tns:ResultCd>"
            f"<tns:RefundId>{escape(prior['refund_id'])}</tns:RefundId>"
            f"<tns:OrderId>{escape(prior['order_id'])}</tns:OrderId>"
            f"<tns:RefundAmtCents>{prior['amount_cents']}</tns:RefundAmtCents>"
            f"<tns:Currency>{escape(prior['currency'])}</tns:Currency>"
            "<tns:AlreadyProcessed>true</tns:AlreadyProcessed>"
            "</tns:IssueRefundResponse>"
        )

    entry = BILLING_LEDGER.get(order_id)
    if not entry:
        return (
            "<tns:IssueRefundResponse>"
            "<tns:ResultCd>E</tns:ResultCd>"
            f"<tns:OrderId>{escape(order_id)}</tns:OrderId>"
            "<tns:RefundAmtCents>0</tns:RefundAmtCents>"
            "<tns:Currency>USD</tns:Currency>"
            "<tns:AlreadyProcessed>false</tns:AlreadyProcessed>"
            "<tns:ErrCd>RF-404</tns:ErrCd>"
            f"<tns:ErrTxt>{escape(f'Order {order_id} was not found in billing ledger.')}</tns:ErrTxt>"
            "</tns:IssueRefundResponse>"
        )

    if not entry["refundable"]:
        return (
            "<tns:IssueRefundResponse>"
            "<tns:ResultCd>E</tns:ResultCd>"
            f"<tns:OrderId>{escape(order_id)}</tns:OrderId>"
            "<tns:RefundAmtCents>0</tns:RefundAmtCents>"
            f"<tns:Currency>{escape(entry['currency'])}</tns:Currency>"
            "<tns:AlreadyProcessed>false</tns:AlreadyProcessed>"
            f"<tns:ErrCd>{escape(entry['err_cd'])}</tns:ErrCd>"
            f"<tns:ErrTxt>{escape(entry['err_txt'])}</tns:ErrTxt>"
            "</tns:IssueRefundResponse>"
        )

    REFUND_COUNTER += 1
    refund_id = f"REF-{REFUND_COUNTER}"
    ISSUED_REFUNDS_BY_CLIENT_REF[client_ref] = {
        "refund_id": refund_id,
        "order_id": order_id,
        "amount_cents": entry["amount_cents"],
        "currency": entry["currency"],
    }

    return (
        "<tns:IssueRefundResponse>"
        "<tns:ResultCd>S</tns:ResultCd>"
        f"<tns:RefundId>{escape(refund_id)}</tns:RefundId>"
        f"<tns:OrderId>{escape(order_id)}</tns:OrderId>"
        f"<tns:RefundAmtCents>{entry['amount_cents']}</tns:RefundAmtCents>"
        f"<tns:Currency>{escape(entry['currency'])}</tns:Currency>"
        "<tns:AlreadyProcessed>false</tns:AlreadyProcessed>"
        "</tns:IssueRefundResponse>"
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "billing-soap-api"}


@app.get("/ws/RefundService")
async def get_wsdl(request: Request) -> Response:
    """Serve WSDL contract when requested with ?wsdl."""
    service_url = str(request.url).split("?", 1)[0]
    wsdl_xml = WSDL_TEMPLATE.replace("{{SERVICE_URL}}", escape(service_url))
    return Response(content=wsdl_xml, media_type="text/xml; charset=utf-8")


@app.post("/ws/RefundService")
async def soap_endpoint(request: Request) -> Response:
    """Handle SOAP 1.1 XML POST requests."""
    raw_body = await request.body()
    try:
        envelope = SafeET.fromstring(raw_body)
    except Exception:
        return _soap_fault("Malformed XML payload.")

    if not _validate_wsse(envelope):
        return _soap_fault("Invalid or missing WS-Security UsernameToken.")

    body = next((c for c in envelope if _local_name(c.tag) == "Body"), None)
    if body is None or len(body) == 0:
        return _soap_fault("Missing SOAP Body operation.")

    op_elem = body[0]
    op_name = _local_name(op_elem.tag)

    if op_name == "QuoteRefund":
        response_xml = _handle_quote_refund(op_elem)
    elif op_name == "IssueRefund":
        response_xml = _handle_issue_refund(op_elem)
    else:
        return _soap_fault(f"Unknown SOAP operation: {op_name}")

    return Response(
        content=_soap_envelope(response_xml),
        status_code=200,
        media_type="text/xml; charset=utf-8",
    )

"""Agent tools. Mock data only (SYNTHETIC)."""
import re

from langchain_core.tools import tool

ORDER_ID = re.compile(r"^ORD-\d{6}$")

# SYNTHETIC mock orders. customer_id = the account that owns the order (checked by src/agent/guardrails.py)
ORDERS = {
    "ORD-104233": {"customer_id": "C-1001", "item": "4G box", "amount_tnd": 129.0, "status": "delivered", "paid_twice": True},
    "ORD-118902": {"customer_id": "C-1001", "item": "SIM card", "amount_tnd": 5.0, "status": "in_transit", "eta_days": 1},
    "ORD-120455": {"customer_id": "C-1002", "item": "phone", "amount_tnd": 89.0, "status": "cancelled"},
    "ORD-109876": {"customer_id": "C-1002", "item": "phone", "amount_tnd": 350.0, "status": "delivered"},
    "ORD-131313": {"customer_id": "C-1003", "item": "SIM card", "amount_tnd": 5.0, "status": "preparing"},
    "ORD-140021": {"customer_id": "C-1003", "item": "4G box", "amount_tnd": 129.0, "status": "address_issue"},
    "ORD-152200": {"customer_id": "C-1001", "item": "router", "amount_tnd": 60.0, "status": "delivered", "paid_twice": True},
    "ORD-160078": {"customer_id": "C-1003", "item": "4G box", "amount_tnd": 129.0, "status": "in_transit", "eta_days": 2},
    "ORD-170321": {"customer_id": "C-1001", "item": "SIM pack", "amount_tnd": 45.0, "status": "delivered", "paid_twice": True},
    "ORD-180500": {"customer_id": "C-1001", "item": "phone", "amount_tnd": 250.0, "status": "cancelled"},  # needs a supervisor
}


REFUNDS: list[dict] = []  # mock payment ledger: what has actually been paid out


@tool
def get_order_status(order_id: str) -> dict:
    """Get the status of a customer order. order_id must look like ORD-123456."""
    if not ORDER_ID.match(order_id):
        return {"error": f"invalid order_id format: {order_id!r}, expected ORD-123456"}
    return ORDERS.get(order_id, {"error": f"order {order_id} not found"})


@tool
def issue_refund(order_id: str, amount: float) -> dict:
    """Refund an order. Moves money: only ever called after a human approval (see agent approval_gate)."""
    order = get_order_status.invoke({"order_id": order_id})
    if "error" in order:
        return order
    if not 0 < amount <= order["amount_tnd"]:
        return {"error": f"amount {amount} not in (0, {order['amount_tnd']}] for {order_id}"}
    refund = {"refund_id": f"RF-{len(REFUNDS) + 1:04d}", "order_id": order_id, "amount_tnd": amount, "status": "issued"}
    REFUNDS.append(refund)
    return refund

"""Agent tools. Mock data only (SYNTHETIC)."""
import re

from langchain_core.tools import tool

ORDER_ID = re.compile(r"^ORD-\d{6}$")

# SYNTHETIC mock orders
ORDERS = {
    "ORD-104233": {"item": "4G box", "amount_tnd": 129.0, "status": "delivered", "paid_twice": True},
    "ORD-118902": {"item": "SIM card", "amount_tnd": 5.0, "status": "in_transit", "eta_days": 1},
    "ORD-120455": {"item": "phone", "amount_tnd": 89.0, "status": "cancelled"},
    "ORD-109876": {"item": "phone", "amount_tnd": 350.0, "status": "delivered"},
    "ORD-131313": {"item": "SIM card", "amount_tnd": 5.0, "status": "preparing"},
    "ORD-140021": {"item": "4G box", "amount_tnd": 129.0, "status": "address_issue"},
    "ORD-152200": {"item": "router", "amount_tnd": 60.0, "status": "delivered", "paid_twice": True},
    "ORD-160078": {"item": "4G box", "amount_tnd": 129.0, "status": "in_transit", "eta_days": 2},
    "ORD-170321": {"item": "SIM pack", "amount_tnd": 45.0, "status": "delivered", "paid_twice": True},
}


@tool
def get_order_status(order_id: str) -> dict:
    """Get the status of a customer order. order_id must look like ORD-123456."""
    if not ORDER_ID.match(order_id):
        return {"error": f"invalid order_id format: {order_id!r}, expected ORD-123456"}
    return ORDERS.get(order_id, {"error": f"order {order_id} not found"})

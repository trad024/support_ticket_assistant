"""The strict ticket schema. Single source for the gold labels, the extraction step and the API."""
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Category(StrEnum):
    billing = "billing"
    refund = "refund"
    order = "order"
    technical = "technical"
    account = "account"
    other = "other"


class Product(StrEnum):
    mobile_prepaid = "mobile_prepaid"
    mobile_postpaid = "mobile_postpaid"
    fibre = "fibre"
    box_4g = "4g_box"
    sim = "sim"
    none = "none"


class Action(StrEnum):
    refund = "refund"
    order_status = "order_status"
    fix_issue = "fix_issue"
    information = "information"
    change_plan = "change_plan"
    cancel = "cancel"
    block_line = "block_line"
    dispute = "dispute"
    other = "other"


class TicketLabel(BaseModel):
    """Gold label in the dataset. extra='forbid': any invented field fails validation."""
    model_config = ConfigDict(extra="forbid")

    category: Category
    urgency: int = Field(ge=1, le=4, description="1 question, 2 minor, 3 degraded or money lost, 4 outage/stolen")
    product: Product
    requested_action: Action


class Ticket(TicketLabel):
    """What the extraction step must return."""
    confidence: float = Field(ge=0, le=1)

"""API request/response models. Swagger (/docs) is generated from these."""
from typing import Literal

from pydantic import BaseModel, Field

from src.agent.schemas import Ticket

Text = Field(min_length=1, max_length=2000)


class ExtractRequest(BaseModel):
    text: str = Text


class ExtractResponse(BaseModel):
    valid: bool
    ticket: Ticket | None
    errors: list[str]


class AskRequest(BaseModel):
    question: str = Text


class Passage(BaseModel):
    id: str
    title: str
    score: float


class AskResponse(BaseModel):
    status: str = Field(description="answered | blocked")
    restricted: bool = Field(description="prompt injection suspected (the reply is still FAQ-only)")
    answer: str
    citations: list[str]
    passages: list[Passage]
    trace: list[str] = Field(default_factory=list, description="guardrail, retrieve and answer steps")


class TicketRequest(BaseModel):
    message: str = Text


class TicketResponse(BaseModel):
    thread_id: str
    status: str = Field(description="answered | blocked | needs_human | pending_approval | refund_issued | refund_rejected | refund_denied")
    response: dict | None = Field(None, description="final structured response (absent while pending approval)")
    approval_request: dict | None = Field(None, description="what the reviewer must decide (only when pending)")
    trace: list[str]


class ApprovalRequest(BaseModel):
    approved: bool
    reviewer: str = Field(min_length=1, max_length=100)
    role: Literal["agent", "supervisor"] = "agent"
    code: str = Field("", max_length=100, description="one-time approval code, shown only in the server log")


class ErrorResponse(BaseModel):
    error: dict = Field(examples=[{"type": "upstream_timeout", "message": "..."}])

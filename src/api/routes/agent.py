from fastapi import APIRouter, Depends, Header, Request

from src.api.schemas.agent import (ApprovalRequest, AskRequest, AskResponse, ErrorResponse, ExtractRequest,
                                   ExtractResponse, TicketRequest, TicketResponse)
from src.api.services.agent_service import AgentService

router = APIRouter(tags=["agent"], responses={502: {"model": ErrorResponse}, 504: {"model": ErrorResponse}})


def get_agent_service(request: Request) -> AgentService:
    return request.app.state.agent


@router.post("/extract", response_model=ExtractResponse, summary="Extract ticket fields into the strict schema")
async def extract(body: ExtractRequest, svc: AgentService = Depends(get_agent_service)):
    return await svc.extract(body.text)


@router.post("/ask", response_model=AskResponse, summary="Answer from the FAQ with citations, or 'not in FAQ'")
async def ask(body: AskRequest, svc: AgentService = Depends(get_agent_service)):
    return await svc.ask(body.question)


@router.post("/tickets", response_model=TicketResponse,
             summary="Run the full agent; refunds pause with status=pending_approval")
async def process_ticket(body: TicketRequest, svc: AgentService = Depends(get_agent_service),
                         customer_id: str = Header(alias="X-Customer-Id", pattern=r"^C-\d{4}$",
                                                   description="authenticated customer, e.g. C-1001")):
    # ponytail: a header stands in for real auth (a verified session/JWT would set it server-side)
    return await svc.process_ticket(body.message, body.version, customer_id)


@router.post("/approvals/{thread_id}", response_model=TicketResponse,
             responses={404: {"model": ErrorResponse}},
             summary="Human decision on a paused refund. Idempotent: repeating it never pays twice")
async def approve(thread_id: str, body: ApprovalRequest, svc: AgentService = Depends(get_agent_service)):
    return await svc.approve(thread_id, body.model_dump())

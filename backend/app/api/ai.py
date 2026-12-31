from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.ai import (
    AiChatRequest,
    AiChatResponse,
    AiClassifyComplaintRequest,
    AiClassifyComplaintResponse,
    AiConfirmFollowUpRequest,
    AiConfirmFollowUpResponse,
    AiCustomerSummaryResponse,
    AiNaturalSearchRequest,
    AiNaturalSearchResponse,
    AiSuggestFollowUpResponse,
    AiToolDefinition,
)
from app.services.ai_service import (
    classify_complaint_ai,
    confirm_suggested_follow_up,
    handle_ai_chat,
    natural_language_customer_search,
    reject_suggested_follow_up,
    suggest_next_follow_up,
    summarize_customer,
)
from app.services.ai_tools import TOOL_DEFINITIONS

router = APIRouter(
    prefix="/api/ai",
    tags=["AI Assistant"],
)


@router.get("/tools", response_model=list[AiToolDefinition])
async def list_ai_tools(_: User = Depends(get_current_user)):
    return TOOL_DEFINITIONS


@router.post("/chat", response_model=AiChatResponse)
async def chat_with_ai(
    payload: AiChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await handle_ai_chat(db, payload, current_user)


@router.post(
    "/customers/{customer_id}/summary",
    response_model=AiCustomerSummaryResponse,
)
async def generate_customer_summary(
    customer_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await summarize_customer(db, customer_id, current_user)


@router.post(
    "/customers/{customer_id}/suggest-follow-up",
    response_model=AiSuggestFollowUpResponse,
)
async def generate_follow_up_suggestion(
    customer_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await suggest_next_follow_up(db, customer_id, current_user)


@router.post(
    "/pending-actions/{action_id}/confirm",
    response_model=AiConfirmFollowUpResponse,
)
async def confirm_pending_action(
    action_id: str,
    payload: AiConfirmFollowUpRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await confirm_suggested_follow_up(
        db, action_id, payload, current_user
    )


@router.post("/pending-actions/{action_id}/reject")
async def reject_pending_action(
    action_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await reject_suggested_follow_up(db, action_id, current_user)


@router.post(
    "/complaints/classify",
    response_model=AiClassifyComplaintResponse,
)
async def classify_complaint(
    payload: AiClassifyComplaintRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await classify_complaint_ai(db, payload, current_user)


@router.post(
    "/customers/search",
    response_model=AiNaturalSearchResponse,
)
async def search_customers_nl(
    payload: AiNaturalSearchRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await natural_language_customer_search(db, payload, current_user)

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.customer import CustomerListResponse


class AiToolDefinition(BaseModel):
    name: str
    description: str
    is_write_action: bool = False
    requires_confirmation: bool = False


class AiSourceRecord(BaseModel):
    type: str
    id: str
    label: str
    path: str


class AiPendingAction(BaseModel):
    action_id: str
    tool_name: str
    summary: str
    arguments: dict[str, Any]
    expires_at: datetime


class AiChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    tool_hint: str | None = Field(default=None, max_length=64)
    tool_args: dict[str, Any] | None = None


class AiUsageInfo(BaseModel):
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    duration_ms: int = 0


class AiChatResponse(BaseModel):
    reply: str
    tool_used: str | None = None
    sources: list[AiSourceRecord] = []
    data: dict[str, Any] | None = None
    pending_action: AiPendingAction | None = None
    is_mock: bool = False
    usage: AiUsageInfo


# Allowlisted tool argument schemas
class SearchCustomersArgs(BaseModel):
    q: str = Field(..., min_length=1, max_length=200)
    page_size: int = Field(default=5, ge=1, le=20)


class GetCustomerHistoryArgs(BaseModel):
    customer_id: UUID


class ListFollowUpsArgs(BaseModel):
    view: str = Field(
        default="overdue",
        pattern="^(overdue|today|upcoming|completed|all)$",
    )
    page_size: int = Field(default=10, ge=1, le=25)


class ListComplaintsArgs(BaseModel):
    q: str | None = Field(default=None, max_length=200)
    urgency: str | None = Field(default=None, pattern="^(low|medium|high)$")
    page_size: int = Field(default=10, ge=1, le=25)


class CreateFollowUpArgs(BaseModel):
    lead_id: UUID | None = None
    customer_id: UUID | None = None
    type: str = Field(default="call", pattern="^(call|email|meeting)$")
    due_at: datetime


class LogActivityArgs(BaseModel):
    customer_id: UUID
    type: str = Field(default="note", pattern="^(call|email|meeting|note)$")
    title: str = Field(..., min_length=1, max_length=255)
    details: str | None = Field(default=None, max_length=2000)


class ClassifyComplaintArgs(BaseModel):
    description: str = Field(..., min_length=3, max_length=4000)


class AiRiskIndicator(BaseModel):
    level: str = Field(..., pattern="^(low|medium|high)$")
    reason: str


class AiNarrativeSummary(BaseModel):
    overview: str = Field(..., min_length=1, max_length=2000)
    recent_contact: str = Field(..., min_length=1, max_length=1000)
    open_issues: str = Field(..., min_length=1, max_length=1000)
    pending_follow_ups: str = Field(..., min_length=1, max_length=1000)


class AiCustomerSummaryResponse(BaseModel):
    customer_id: UUID
    overview: str
    recent_contact: str
    open_issues: str
    pending_follow_ups: str
    risk: AiRiskIndicator
    sources: list[AiSourceRecord] = []
    has_history: bool = False
    is_mock: bool = False
    usage: AiUsageInfo


class AiFollowUpSuggestionPayload(BaseModel):
    type: str = Field(..., pattern="^(call|email|meeting)$")
    due_at: datetime
    reason: str = Field(..., min_length=1, max_length=1000)
    draft_message: str = Field(..., min_length=1, max_length=2000)


class AiSuggestFollowUpResponse(BaseModel):
    action_id: str
    customer_id: UUID
    type: str
    due_at: datetime
    reason: str
    draft_message: str
    sources: list[AiSourceRecord] = []
    is_mock: bool = False
    usage: AiUsageInfo


class AiConfirmFollowUpRequest(BaseModel):
    type: str | None = Field(default=None, pattern="^(call|email|meeting)$")
    due_at: datetime | None = None
    outcome: str | None = Field(default=None, max_length=2000)


class AiConfirmFollowUpResponse(BaseModel):
    follow_up_id: UUID
    customer_id: UUID | None
    type: str
    due_at: datetime
    status: str = "confirmed"


class AiClassifyComplaintRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    description: str = Field(..., min_length=3, max_length=4000)


class AiClassifyComplaintPayload(BaseModel):
    suggested_category: str = Field(..., min_length=2, max_length=100)
    suggested_urgency: str = Field(..., pattern="^(low|medium|high)$")
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    reason: str = Field(..., min_length=1, max_length=1000)


class AiClassifyComplaintResponse(BaseModel):
    suggested_category: str
    suggested_urgency: str
    confidence: float
    reason: str
    is_mock: bool = False
    usage: AiUsageInfo


class AiNaturalSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class AiCustomerFilterPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: str | None = Field(default=None, max_length=255)
    status: str | None = Field(default=None, pattern="^(active|inactive|blocked)$")
    priority: str | None = Field(default=None, pattern="^(low|normal|high|vip)$")
    tag: str | None = Field(default=None, max_length=100)
    owner: str | None = Field(default=None, max_length=255)
    contacted_before: date | None = None


class AiNaturalSearchResponse(BaseModel):
    filters: AiCustomerFilterPayload
    results: CustomerListResponse
    is_mock: bool = False
    usage: AiUsageInfo

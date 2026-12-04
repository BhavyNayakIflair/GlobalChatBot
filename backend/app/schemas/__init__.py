from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth ----------
class RegisterRequest(BaseModel):
    company_name: str = Field(min_length=1, max_length=200)
    full_name: str = Field(default="", max_length=200)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str = ""
    token_type: str = "bearer"
    requires_verification: bool = False


class UserOut(ORMModel):
    id: str
    email: str
    full_name: str
    role: str
    tenant_id: str
    tenant_name: str = ""
    is_active: bool = True
    email_verified: bool = True
    created_at: datetime | None = None


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class TeamInviteCreate(BaseModel):
    email: EmailStr
    role: str = Field(default="member", pattern=r"^(admin|member)$")


class TeamInviteOut(ORMModel):
    id: str
    email: str
    role: str
    expires_at: datetime
    accepted_at: datetime | None = None
    created_at: datetime
    invite_url: str | None = None


class AcceptInviteRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)
    full_name: str = Field(default="", max_length=200)
    password: str = Field(min_length=8, max_length=128)


class TeamUserUpdate(BaseModel):
    role: str | None = Field(default=None, pattern=r"^(owner|admin|member)$")
    is_active: bool | None = None


class AuditLogOut(ORMModel):
    id: str
    actor_user_id: str | None = None
    actor_email: str
    action: str
    target_type: str
    target_id: str
    ip_address: str
    meta: dict[str, Any]
    created_at: datetime


# ---------- Chatbots ----------
class ChatbotBase(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    is_active: bool = True
    system_prompt: str | None = None
    welcome_message: str | None = None
    suggested_questions: list[str] = []
    llm_provider: str | None = None
    llm_model: str | None = None
    temperature: float = Field(default=0.3, ge=0, le=2)
    max_tokens: int = Field(default=600, ge=50, le=8000)
    enabled_tools: list[str] = []
    allowed_domains: list[str] = []
    theme: dict[str, Any] = {}


class ChatbotCreate(ChatbotBase):
    pass


class ChatbotUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None
    system_prompt: str | None = None
    welcome_message: str | None = None
    suggested_questions: list[str] | None = None
    llm_provider: str | None = None
    llm_model: str | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=50, le=8000)
    enabled_tools: list[str] | None = None
    allowed_domains: list[str] | None = None
    theme: dict[str, Any] | None = None


class ChatbotOut(ORMModel):
    id: str
    name: str
    public_key: str
    is_active: bool
    system_prompt: str
    welcome_message: str
    suggested_questions: list[str]
    llm_provider: str | None
    llm_model: str | None
    temperature: float
    max_tokens: int
    enabled_tools: list[str]
    allowed_domains: list[str]
    theme: dict[str, Any]
    created_at: datetime
    updated_at: datetime



# ---------- Knowledge ----------
class KnowledgeTextCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1)


class KnowledgeUrlCreate(BaseModel):
    url: str = Field(pattern=r"^https?://")
    title: str | None = None
    crawl_site: bool = False
    max_pages: int = Field(default=10, ge=1, le=50)
    max_depth: int = Field(default=2, ge=0, le=4)
    sync_interval_hours: int | None = Field(default=None, ge=1, le=720)


class KnowledgeSyncScheduleUpdate(BaseModel):
    sync_interval_hours: int | None = Field(default=None, ge=1, le=720)


class KnowledgeDocumentOut(ORMModel):
    id: str
    title: str
    source_type: str
    source: str
    content_hash: str = ""
    status: str = "ready"
    sync_interval_hours: int | None = None
    last_synced_at: datetime | None = None
    next_sync_at: datetime | None = None
    meta: dict[str, Any] = {}
    created_at: datetime
    chunk_count: int = 0
    characters: int = 0


class KnowledgeDocumentDetail(KnowledgeDocumentOut):
    content: str


# ---------- Conversations ----------
class MessageOut(ORMModel):
    id: str
    role: str
    content: str
    meta: dict[str, Any]
    feedback_rating: str | None = None
    feedback_comment: str = ""
    created_at: datetime


class MessageFeedbackRequest(BaseModel):
    visitor_id: str = Field(min_length=1, max_length=64)
    rating: Literal["up", "down"]
    comment: str = Field(default="", max_length=1000)


class UnansweredQuestionOut(ORMModel):
    id: str
    chatbot_id: str
    conversation_id: str | None = None
    message_id: str | None = None
    question: str
    reason: str
    resolved: bool
    created_at: datetime


class UnansweredResolveRequest(BaseModel):
    resolved: bool = True


class ConversationOut(ORMModel):
    id: str
    chatbot_id: str
    visitor_id: str
    page_url: str
    status: str
    assigned_user_id: str | None = None
    bot_paused: bool = False
    meta: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    message_count: int = 0
    last_message: str = ""


class ConversationUpdateRequest(BaseModel):
    status: Literal["open", "pending", "closed"] | None = None
    bot_paused: bool | None = None
    assigned_user_id: str | None = None


class AgentReplyRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    pause_bot: bool = True


class RetentionUpdateRequest(BaseModel):
    retention_days: int | None = Field(default=None, ge=1, le=3650)


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]
    integration_calls: list["IntegrationCallOut"] = []


class IntegrationCallOut(ORMModel):
    id: str
    conversation_id: str | None = None
    integration_id: str | None
    integration_type: str
    integration_name: str
    crm_type: str
    api_name: str
    status: str
    status_code: int | None = None
    latency_ms: int | None = None
    error_code: str = ""
    request_meta: dict[str, Any]
    response_meta: dict[str, Any]
    error_message: str
    created_at: datetime


class LeadOut(ORMModel):
    id: str
    chatbot_id: str
    conversation_id: str | None
    name: str
    email: str
    phone: str
    note: str
    data: dict[str, Any]
    created_at: datetime


# ---------- Integrations ----------
class IntegrationCreate(BaseModel):
    type: str
    name: str = ""
    config: dict[str, Any] = {}
    is_enabled: bool = True


class IntegrationUpdate(BaseModel):
    name: str | None = None
    config: dict[str, Any] | None = None
    is_enabled: bool | None = None


class IntegrationOut(ORMModel):
    id: str
    chatbot_id: str
    type: str
    name: str
    config: dict[str, Any]
    is_enabled: bool
    created_at: datetime


class IntegrationTestResponse(BaseModel):
    ok: bool
    status_code: int | None = None
    latency_ms: int = 0
    error_code: str = ""
    error_message: str = ""
    response_preview: str = ""


# ---------- Jobs ----------
class JobOut(ORMModel):
    id: str
    tenant_id: str | None = None
    chatbot_id: str | None = None
    job_type: str
    status: str
    progress: int
    payload: dict[str, Any] = {}
    result: dict[str, Any] = {}
    retries: int = 0
    max_retries: int = 3
    error_message: str | None = None
    next_retry_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


# ---------- Usage & Quotas ----------
class UsageLogOut(ORMModel):
    id: str
    tenant_id: str
    chatbot_id: str
    conversation_id: str | None = None
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float
    created_at: datetime




# ---------- Public widget ----------
class WidgetConfig(BaseModel):
    name: str
    welcome_message: str
    suggested_questions: list[str]
    theme: dict[str, Any] = {}
    widget_token: str | None = None
    turnstile_site_key: str | None = None



class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    visitor_id: str = Field(min_length=1, max_length=64)
    conversation_id: str | None = None
    page_url: str = Field(default="", max_length=1000)
    metadata: dict[str, Any] = {}
    captcha_token: str | None = Field(default=None, max_length=2048)


class ChatResponse(BaseModel):
    conversation_id: str
    message_id: str
    reply: str
    sources: list[str] = []

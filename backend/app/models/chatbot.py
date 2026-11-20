from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.security import generate_public_key
from app.models.base import Base, IdMixin, TimestampMixin

DEFAULT_SYSTEM_PROMPT = (
    "You are a friendly, concise assistant for this website. "
    "Answer using the provided knowledge when relevant. "
    "If you don't know the answer, say so and offer to collect the visitor's contact details "
    "so the team can follow up."
)

DEFAULT_THEME = {
    "primary_color": "#4f46e5",
    "text_color": "#ffffff",
    "position": "right",  # right | left
    "color_scheme": "light",  # light | dark | auto (follow visitor's OS)
    "avatar_url": "",
    "launcher_text": "",
    "text_animation": "stream",
}


class Chatbot(IdMixin, TimestampMixin, Base):
    __tablename__ = "chatbots"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    public_key: Mapped[str] = mapped_column(String(64), unique=True, index=True, default=generate_public_key)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Behaviour
    system_prompt: Mapped[str] = mapped_column(Text, default=DEFAULT_SYSTEM_PROMPT)
    welcome_message: Mapped[str] = mapped_column(Text, default="Hi! 👋 How can I help you today?")
    suggested_questions: Mapped[list] = mapped_column(JSON, default=list)
    llm_provider: Mapped[str | None] = mapped_column(String(50), nullable=True)  # None -> platform default
    llm_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    temperature: Mapped[float] = mapped_column(Float, default=0.3)
    max_tokens: Mapped[int] = mapped_column(Integer, default=600)
    enabled_tools: Mapped[list] = mapped_column(JSON, default=list)  # names from the tool registry

    # Website integration
    allowed_domains: Mapped[list] = mapped_column(JSON, default=list)  # empty -> any domain
    theme: Mapped[dict] = mapped_column(JSON, default=lambda: dict(DEFAULT_THEME))

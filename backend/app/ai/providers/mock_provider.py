import json
import re
import uuid
from collections.abc import Iterator

from app.ai.providers.base import LLMProvider, StreamEvent, ToolCall

KNOWLEDGE_HEADER = "Relevant knowledge base excerpts"

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
BOOKING_RE = re.compile(r"\b(book|booking|appointment|meeting|demo|schedule|call)\b", re.I)
GREETING_RE = re.compile(r"^\s*(hi|hello|hey|hola|namaste|good (morning|afternoon|evening))\b", re.I)


class MockProvider(LLMProvider):
    """Offline, deterministic stand-in for an LLM.

    Used automatically when no API key is configured, so the whole platform (widget, tools,
    knowledge base) can be developed and demoed without paying for tokens.
    """

    name = "mock"

    def stream(self, messages, *, model, temperature, max_tokens, tools=None) -> Iterator[StreamEvent]:
        tool_names = {t["function"]["name"] for t in tools or []}
        last = messages[-1] if messages else {"role": "user", "content": ""}

        if last["role"] == "tool":
            yield from self._words(self._after_tool(last))
            return

        text = last.get("content") or ""
        email = EMAIL_RE.search(text)
        if email and "capture_lead" in tool_names:
            yield self._call("capture_lead", {"email": email.group(0), "note": text[:500]})
            return
        if BOOKING_RE.search(text) and "book_appointment" in tool_names:
            yield self._call("book_appointment", {"topic": text[:200]})
            return

        excerpt = self._first_knowledge_excerpt(messages)
        if GREETING_RE.match(text):
            reply = "Hello! How can I help you today?"
        elif excerpt:
            reply = f"Here's what I found:\n\n{excerpt}"
        else:
            reply = (
                "I'm running in demo mode (no AI provider key configured), and I couldn't find that "
                "in my knowledge base. Leave your email and the team will get back to you."
            )
        yield from self._words(reply)

    @staticmethod
    def _call(name: str, args: dict) -> StreamEvent:
        return StreamEvent(type="tool_calls", tool_calls=[ToolCall(id=f"call_{uuid.uuid4().hex[:8]}", name=name, arguments=args)])

    @staticmethod
    def _words(text: str) -> Iterator[StreamEvent]:
        for word in re.findall(r"\S+\s*|\n", text):
            yield StreamEvent(type="text", text=word)

    @staticmethod
    def _after_tool(message: dict) -> str:
        try:
            result = json.loads(message.get("content") or "{}")
        except json.JSONDecodeError:
            result = {}
        if result.get("booking_url"):
            return f"You can pick a time that suits you here: {result['booking_url']}"
        if result.get("ok"):
            return result.get("message") or "Done! The team will be in touch soon."
        return "Sorry, I couldn't complete that right now. Please try again later."

    @staticmethod
    def _first_knowledge_excerpt(messages: list[dict]) -> str:
        from app.ai.safety import UNTRUSTED_END, UNTRUSTED_START

        for m in messages:
            content = m.get("content") or ""
            if m["role"] == "system" and content.startswith(KNOWLEDGE_HEADER):
                parts = content.split("\n---\n")
                if len(parts) > 1:
                    body = parts[1].split("\n", 1)[-1].strip()  # drop the "[source]" line
                    body = body.replace(UNTRUSTED_START, "").replace(UNTRUSTED_END, "").strip()
                    return body[:500] + ("…" if len(body) > 500 else "")
        return ""

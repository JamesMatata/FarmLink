"""Chat session persistence helpers."""

from core.models import ChatMessage, ChatSession


def get_or_create_session(user) -> ChatSession:
    session, _ = ChatSession.objects.get_or_create(user=user)
    return session


def serialize_messages(session: ChatSession) -> list[dict]:
    return [
        {
            "role": msg.role,
            "content": msg.content,
            "actions": msg.actions or [],
        }
        for msg in session.messages.all()
    ]


def load_llm_history(session: ChatSession) -> list[dict]:
    return [
        {"role": msg.role, "content": msg.content}
        for msg in session.messages.all()
    ]


def save_message(session: ChatSession, role: str, content: str, actions: list | None = None) -> ChatMessage:
    msg = ChatMessage.objects.create(
        session=session,
        role=role,
        content=content,
        actions=actions or [],
    )
    session.save(update_fields=["updated_at"])
    return msg

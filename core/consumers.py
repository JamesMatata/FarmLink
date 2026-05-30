import asyncio

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from accounts.models import User
from core.chat_service import (
    get_or_create_session,
    load_llm_history,
    save_message,
    serialize_messages,
)
from services.report_generator import build_chat_context, stream_chat_response


class AgriOSChatConsumer(AsyncJsonWebsocketConsumer):
    """WebSocket consumer with DB-backed single chat per user."""

    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close(code=4001)
            return

        is_verified = await self._user_kyc_verified(user)
        if not is_verified:
            await self.close(code=4003)
            return

        self.session = await self._get_session(user)
        self.history = await self._load_history(self.session)
        self.pending_actions: list[dict] = []

        await self.accept()

        messages = await self._serialize_messages(self.session)
        await self.send_json({"type": "history", "messages": messages})

    async def receive_json(self, content, **kwargs):
        message = (content.get("message") or "").strip()
        if not message:
            await self.send_json({"type": "error", "message": "Empty message."})
            return

        user = self.scope["user"]
        context = await self._load_context(user)

        await self._save_user_message(self.session, message)
        self.history.append({"role": "user", "content": message})

        assistant_buffer = ""
        self.pending_actions = []

        try:
            loop = asyncio.get_event_loop()
            events = await loop.run_in_executor(
                None,
                lambda: list(stream_chat_response(message, context, self.history)),
            )

            for event in events:
                event_type = event.get("type")

                if event_type == "chunk":
                    assistant_buffer += event.get("content", "")
                    await self.send_json(event)

                elif event_type == "replace":
                    assistant_buffer = event.get("content", "")
                    await self.send_json(event)

                elif event_type == "action":
                    self.pending_actions.append({
                        "action_type": event.get("action_type"),
                        "asset_id": event.get("asset_id"),
                        "label": event.get("label"),
                        "params": event.get("params", {}),
                    })
                    await self.send_json(event)

                elif event_type == "done":
                    if assistant_buffer:
                        await self._save_assistant_message(
                            self.session,
                            assistant_buffer,
                            self.pending_actions,
                        )
                        self.history.append({
                            "role": "assistant",
                            "content": assistant_buffer,
                        })
                    await self.send_json(event)

                elif event_type == "error":
                    await self.send_json(event)

        except Exception as exc:
            await self.send_json({
                "type": "error",
                "message": f"Assistant unavailable: {exc}",
            })

    @database_sync_to_async
    def _user_kyc_verified(self, user) -> bool:
        return User.objects.filter(pk=user.pk).first().is_kyc_verified

    @database_sync_to_async
    def _get_session(self, user):
        return get_or_create_session(user)

    @database_sync_to_async
    def _load_history(self, session):
        return load_llm_history(session)

    @database_sync_to_async
    def _serialize_messages(self, session):
        return serialize_messages(session)

    @database_sync_to_async
    def _save_user_message(self, session, content):
        return save_message(session, "user", content)

    @database_sync_to_async
    def _save_assistant_message(self, session, content, actions):
        return save_message(session, "assistant", content, actions)

    @database_sync_to_async
    def _load_context(self, user) -> dict:
        user = User.objects.select_related("profile").get(pk=user.pk)
        return build_chat_context(user)

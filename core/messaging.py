"""Investor–landowner direct messaging helpers."""

from django.utils import timezone

from core.models import ConversationThread, DirectMessage


def get_or_create_thread(asset, investor):
    if not asset.owner_id:
        raise ValueError("Asset has no landowner.")
    thread, _ = ConversationThread.objects.get_or_create(
        asset=asset,
        investor=investor,
        defaults={"landowner_id": asset.owner_id},
    )
    return thread


def post_message(thread, sender, content: str) -> DirectMessage:
    msg = DirectMessage.objects.create(
        thread=thread,
        sender=sender,
        content=content.strip(),
    )
    thread.save(update_fields=["updated_at"])
    return msg


def unread_count_for(user) -> int:
    qs = DirectMessage.objects.filter(read_at__isnull=True).exclude(sender=user)
    return qs.filter(thread__investor=user).count() + qs.filter(thread__landowner=user).count()


def mark_thread_read(thread, reader):
    thread.messages.filter(read_at__isnull=True).exclude(sender=reader).update(
        read_at=timezone.now()
    )

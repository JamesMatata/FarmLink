from core.messaging import unread_count_for


def nav_context(request):
    if request.user.is_authenticated:
        return {"unread_messages": unread_count_for(request.user)}
    return {"unread_messages": 0}


from .models import ChatMessage


def chat_unread_count(request):
    if not request.user.is_authenticated:
        return {"chat_unread_count": 0}

    count = ChatMessage.objects.filter(
        recipient=request.user,
        read_at__isnull=True,
    ).count()

    return {"chat_unread_count": count}

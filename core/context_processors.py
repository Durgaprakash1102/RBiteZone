
from .models import FeedNotification


def social_notification_count(request):
    if not request.user.is_authenticated:
        return {"unread_notification_count": 0}

    return {
        "unread_notification_count": FeedNotification.objects.filter(
            recipient=request.user,
            is_read=False,
        ).count()
    }

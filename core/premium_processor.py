
from django.utils import timezone

from .models import ProfessionalPremiumSubscription


def premium_status(request):
    """
    Makes premium subscription information available
    globally in Django templates.

    Premium is available to:
    - Professionals
    - Trainers
    - Recruiters

    Subscription status and validity dates are the
    source of truth.
    """

    context = {
        "is_premium": False,
        "premium_subscription": None,
        "premium_plan": None,
        "premium_expiry": None,
    }

    if not request.user.is_authenticated:
        return context

    allowed_roles = [
        "PROFESSIONAL",
        "TRAINER",
        "RECRUITER",
    ]

    if request.user.role not in allowed_roles:
        return context

    now = timezone.now()

    subscription = (
        ProfessionalPremiumSubscription.objects
        .filter(
            user=request.user,
            status=ProfessionalPremiumSubscription.Status.ACTIVE,
            starts_at__lte=now,
            ends_at__gt=now,
        )
        .select_related("plan")
        .order_by("-ends_at")
        .first()
    )

    if subscription:
        context.update({
            "is_premium": True,
            "premium_subscription": subscription,
            "premium_plan": subscription.plan,
            "premium_expiry": subscription.ends_at,
        })

    return context

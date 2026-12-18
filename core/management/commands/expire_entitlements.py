
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.models import (
    CompanySubscription,
    ProfessionalPremiumSubscription,
    User,
)

from core.services import sync_trainer_course_entitlements


class Command(BaseCommand):
    help = (
        "Expire ended subscriptions and synchronize trainer "
        "course-publishing entitlements."
    )

    def handle(self, *args, **options):
        now = timezone.now()

        with transaction.atomic():

            company_count = CompanySubscription.objects.filter(
                status=CompanySubscription.Status.ACTIVE,
                ends_at__lte=now,
            ).update(
                status=CompanySubscription.Status.EXPIRED
            )

            premium_count = ProfessionalPremiumSubscription.objects.filter(
                status=ProfessionalPremiumSubscription.Status.ACTIVE,
                ends_at__lte=now,
            ).update(
                status=ProfessionalPremiumSubscription.Status.EXPIRED
            )

        trainer_ids = User.objects.filter(
            role=User.Role.TRAINER,
            is_active=True,
        ).values_list("pk", flat=True)

        synced = 0

        for trainer_id in trainer_ids.iterator():
            trainer = User.objects.get(pk=trainer_id)

            sync_trainer_course_entitlements(trainer)
            synced += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Expired {company_count} company subscriptions and "
                f"{premium_count} shared Premium subscriptions; "
                f"synchronized {synced} trainers."
            )
        )

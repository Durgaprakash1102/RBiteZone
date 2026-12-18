from django.core.management.base import BaseCommand
from django.core.mail import send_mail
from django.conf import settings
from django.utils import timezone
from django.db.models import Q

from core.models import JobAlert, JobPosting
from core.external_jobs import get_external_jobs


class Command(BaseCommand):
    help = "Send matching job-alert emails to professionals."

    def handle(self, *args, **options):
        now = timezone.now()
        sent = 0
        processed = 0

        alerts = JobAlert.objects.filter(
            is_active=True
        ).select_related("user")

        for alert in alerts:
            processed += 1

            if not alert.user.email:
                continue

            since = alert.last_notified_at or alert.created_at

            keywords = [
                word.strip()
                for word in alert.keywords.split(",")
                if word.strip()
            ]

            internal_jobs = JobPosting.objects.filter(
                status=JobPosting.Status.PUBLISHED,
                company__is_active=True,
                company__is_verified=True,
                published_at__gte=since,
            ).select_related("company")

            if alert.location:
                internal_jobs = internal_jobs.filter(
                    location__icontains=alert.location
                )

            for keyword in keywords:
                internal_jobs = internal_jobs.filter(
                    Q(title__icontains=keyword)
                    | Q(description__icontains=keyword)
                    | Q(skills_required__icontains=keyword)
                    | Q(company__name__icontains=keyword)
                )

            if alert.source and alert.source.casefold() != "rbitezone":
                internal_jobs = internal_jobs.none()

            lines = [
                f"- {job.title} at {job.company.name}"
                for job in internal_jobs[:10]
            ]

            # External jobs
            if not alert.source or alert.source.casefold() != "rbitezone":
                for job in get_external_jobs():
                    source = str(job.get("source", ""))

                    if alert.source and (
                        source.casefold() != alert.source.casefold()
                    ):
                        continue

                    blob = " ".join([
                        str(job.get("title", "")),
                        str(job.get("description", "")),
                        str(job.get("location", "")),
                    ]).casefold()

                    if keywords and not any(
                        keyword.casefold() in blob
                        for keyword in keywords
                    ):
                        continue

                    if alert.location and (
                        alert.location.casefold()
                        not in str(job.get("location", "")).casefold()
                    ):
                        continue

                    apply_url = job.get("apply_url", "")

                    if apply_url.startswith("https://"):
                        lines.append(
                            f"- {job.get('title')} at "
                            f"{job.get('company_name')} ({source})\n"
                            f"{apply_url}"
                        )

            if lines:
                send_mail(
                    subject=f"RBiteZone Job Alert: {alert.name}",
                    message=(
                        "New opportunities matching your job alert:\n\n"
                        + "\n\n".join(lines[:20])
                    ),
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[alert.user.email],
                    fail_silently=False,
                )
                sent += 1

            alert.last_notified_at = now
            alert.save(update_fields=["last_notified_at"])

        self.stdout.write(
            self.style.SUCCESS(
                f"Processed {processed} alerts. Sent {sent} emails."
            )
        )
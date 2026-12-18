from django.core.management.base import BaseCommand
from core.external_jobs import sync_external_jobs


class Command(BaseCommand):
    help = "Synchronize external jobs into the RBiteZone JSON file."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Force refresh all external job sources.",
        )

    def handle(self, *args, **options):
        jobs = sync_external_jobs(force=options["force"])

        self.stdout.write(
            self.style.SUCCESS(
                f"Sync completed. {len(jobs)} unique external jobs stored."
            )
        )
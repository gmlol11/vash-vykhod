from django.core.management.base import BaseCommand, CommandError

from curator.ticketland import refresh


class Command(BaseCommand):
    def handle(self, **options):
        result = refresh()
        if not result.applied:
            raise CommandError(result.reason)
        return str(result.count)

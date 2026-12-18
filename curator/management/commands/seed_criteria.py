from django.core.management.base import BaseCommand

from curator.criteria import seed_criteria


class Command(BaseCommand):
    def handle(self, **kwargs):
        return str(seed_criteria())

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from curator.catalog_import import import_catalog


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("path", type=Path)
        parser.add_argument("--apply", action="store_true")

    def handle(self, path, apply, **options):
        try:
            return json.dumps(
                vars(import_catalog(path, apply=apply)), ensure_ascii=False
            )
        except (ValueError, TypeError, KeyError, OSError) as exc:
            raise CommandError(str(exc)) from exc

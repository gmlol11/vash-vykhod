from concurrent.futures import ThreadPoolExecutor
from itertools import islice

from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

from curator.articles import ProviderError
from curator.card import Conflict
from curator.guides import InvalidGuide, generate_guide, publish_guide
from curator.models import ArticleVariant
from curator.usage import BudgetStop, budget


def run_job(item):
    try:
        generate_guide(item)
    except InvalidGuide:
        return f"{item.production_id}/{item.category}"
    except (ValueError, ProviderError, BudgetStop, Conflict) as exc:
        raise CommandError(f"{item.production_id}/{item.category}: {exc or 'Проверьте редакцию.'}") from None


def worker(item):
    try:
        return run_job(item)
    finally:
        connections.close_all()


class Command(BaseCommand):
    help = "Подготовить подсказки для тестового стенда. Публикация отдельным запуском."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--publish", action="store_true")
        parser.add_argument("--workers", type=int, choices=range(1, 7), default=1)
        parser.add_argument("--limit", type=int)

    def handle(self, apply, publish, workers, limit, **options):
        items = ArticleVariant.objects.select_related("production").filter(
            production__archived=False, production__published__stage_preview=True,
            production__link__confirmed=True).order_by("pk")
        if limit is not None and (limit <= 0 or publish):
            raise CommandError("--limit — положительное число для пробной генерации.")
        pending = items.filter(guide={})[:limit]
        self.stdout.write(f"catalog={items.count()} todo={pending.count()} live={items.exclude(published={}).count()}")
        if not apply:
            return
        if publish:
            try:
                with transaction.atomic():
                    changed = 0
                    for item in items.select_for_update():
                        changed += publish_guide(item)
            except ValueError as exc:
                raise CommandError(f"{item.production_id}/{item.category}: {exc}") from None
            self.stdout.write(f"published={changed}")
            return
        work = iter(pending)
        count = len(pending)
        done = 0
        invalid = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            while group := list(islice(work, workers)):
                results = pool.map(worker, group) if workers > 1 else map(run_job, group)
                invalid.extend(failed for failed in results if failed)
                done += len(group)
                self.stdout.write(f"progress={done}/{count} invalid={len(invalid)} rub={budget()['rub']:.2f}")
                self.stdout.flush()
                if len(invalid) >= 5 and len(invalid)*4 >= done:
                    break
        if invalid:
            raise CommandError("Неполные подсказки: " + ", ".join(invalid))

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import islice

from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from curator.articles import FORMATS, ProviderError, TemplateError, clean_text, generate_one, polish_one
from curator.library import plan
from curator.models import ArticleVariant, Generation
from curator.usage import BudgetStop, budget


def run_job(job):
    p, code, basis = job
    try:
        if basis == "polish":
            return "saved" if polish_one(p, code) else "skipped"
        return "saved" if generate_one(p, code, basis=basis) else "skipped"
    except (BudgetStop, TemplateError, ProviderError) as exc:
        raise CommandError(str(exc) or "Проверьте параметры генерации и версию шаблона.") from None
    except (KeyError, ValueError, OSError) as exc:
        raise CommandError(f"{p.pk}/{code}: {type(exc).__name__}. Проверьте журнал расходов.") from None


def worker(job):
    try:
        return run_job(job)
    finally:
        connections.close_all()


class Command(BaseCommand):
    help = "План статей Ticketland. Платный запуск только с --apply."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--limit", type=int)
        parser.add_argument("--workers", type=int, default=1, choices=range(1, 5))
        parser.add_argument("--pid", action="append")
        parser.add_argument("--candidate", help="ID=код для постановки без предложенной категории")
        parser.add_argument("--retry-invalid", action="store_true")
        parser.add_argument("--polish", action="store_true", help="Поправить длину и ссылки в машинных черновиках")

    def handle(self, apply, limit, workers, pid, candidate, retry_invalid, polish, **options):
        if limit is not None and limit < 1:
            raise CommandError("Укажите положительный лимит.")
        extra = {}
        if candidate:
            key, _, code = candidate.partition("=")
            extra[key] = code
        jobs = plan(extra)
        if candidate and not any(p.pk == key and c == code and b == "candidate" for p, c, b in jobs):
            raise CommandError("Проверьте дополнительную категорию.")
        done = set(ArticleVariant.objects.values_list("production_id", "category"))
        exclude = Generation.objects.filter(hold_usd__gt=0)
        if not retry_invalid:
            exclude |= Generation.objects.filter(batch=True, state="invalid")
        blocked = set(exclude.values_list("production_id", "category"))
        if polish:
            jobs = []
            for item in ArticleVariant.objects.filter(
                    basis__in=["candidate", "assigned"], actor=None).select_related("production").order_by("pk"):
                fmt = FORMATS[item.category]
                text, _ = clean_text(item.block["text"], item.block["article"].get("sources", []))
                if text != item.block["text"] or not fmt.low <= len(text) <= fmt.high:
                    jobs.append((item.production, item.category, "polish"))
            done.clear()
        skip = done | blocked
        pending = [job for job in jobs if (not pid or job[0].pk in pid)
                   and (job[0].pk, job[1]) not in skip][:limit]
        self.stdout.write(f"catalog={len({p.pk for p, _, _ in jobs})} target={len(jobs)} "
                          f"pending={len(pending)} blocked={len(blocked)} "
                          f"remaining={budget()['remaining']:.2f} RUB")
        self.stdout.write(str(dict(Counter(code for _, code, _ in pending))))
        if not apply or not pending:
            return
        saved = processed = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            it = iter(pending)
            while chunk := list(islice(it, workers)):
                results = list(pool.map(worker, chunk)) if workers > 1 else [run_job(chunk[0])]
                saved += results.count("saved")
                processed += len(chunk)
                self.stdout.write(f"progress={processed}/{len(pending)} saved={saved} rub={budget()['rub']:.2f}")
                self.stdout.flush()

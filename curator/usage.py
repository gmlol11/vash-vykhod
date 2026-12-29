"""One shared spending ceiling for paid article requests, including the desk."""
from decimal import Decimal

from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone

from .models import ArticleVariant, Generation

MODEL = "gpt-6-luna"
CAP = Decimal("2000")
RUB = Decimal("90")
# At most 4 model passes, 1.05M context each at $0.25/M (long cache writes),
# plus output and 3 searches. Hold funds even if the HTTP response is lost.
HOLD = Decimal("1.15")
MAX_TOOLS = 3
MAX_OUTPUT = 4800


class BudgetStop(Exception):
    pass


def charge(response):
    u = response.get("usage")
    if not isinstance(u, dict):
        raise ValueError("Нет статистики OpenAI")
    detail = u.get("input_tokens_details") or {}
    inp, out = u.get("input_tokens"), u.get("output_tokens")
    cache, writes = detail.get("cached_tokens", 0), detail.get("cache_write_tokens", 0)
    if (not all(type(n) is int and n >= 0 for n in (inp, out, cache, writes))
            or inp == 0 or cache + writes > inp):
        raise ValueError("Недостаточно данных о расходе")
    searches = sum(1 for item in response.get("output", [])
                   if item.get("type") == "web_search_call"
                   and (item.get("action") or {}).get("type") not in ("open_page", "find_in_page"))
    # Billionths of a dollar per token. Cache reads and writes replace the base rate.
    normal, read, write, generated = (200, 20, 250, 750) if inp > 272000 else (100, 10, 125, 500)
    total = ((inp-cache-writes)*normal + cache*read + writes*write + out*generated
             + searches*10_000_000)
    return Decimal(total)/1_000_000_000, dict(input=inp, cached=cache, writes=writes, output=out,
            reasoning=(u.get("output_tokens_details") or {}).get("reasoning_tokens", 0), searches=searches)


def budget():
    data = Generation.objects.aggregate(spent=Sum("cost_usd"), held=Sum("hold_usd"))
    spent, held = data["spent"] or Decimal(0), data["held"] or Decimal(0)
    return dict(spent=spent, held=held, rub=spent*RUB, pending=held*RUB, rate=RUB,
                remaining=CAP-(spent+held)*RUB, cap=CAP, percent=min(100, round(spent*RUB*100/CAP)))


@transaction.atomic
def reserve(production, code, batch, *, editing=False):
    with connection.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(421219)")
    variants = ArticleVariant.objects.filter(production=production, category=code)
    revision = variants.values_list("revision", flat=True).first() or 0
    if batch and revision and not editing:
        return None, revision
    if Generation.objects.filter(production=production, category=code, hold_usd__gt=0).exists():
        raise BudgetStop("Запрос уже выполняется или требует сверки расходов.")
    # Edits and guides have at most 8,000 characters, 4,800 output tokens and no tools.
    hold = Decimal("0.01") if editing else HOLD
    if budget()["remaining"] < hold * RUB:
        raise BudgetStop("Недостаточно свободного лимита для безопасного запуска.")
    return Generation.objects.create(production=production, category=code, model=MODEL,
                                     batch=batch, hold_usd=hold), revision


def finish(entry, state, response=None, *, editing=False, length=0, guide=False):
    entry.finished = timezone.now()
    entry.state = state
    if response is not None:
        try:
            if response.get("model", MODEL).split("-20")[0] != MODEL:
                raise ValueError("Модель не совпала")
            entry.cost_usd, entry.usage = charge(response)
            if guide:
                entry.usage.update(guides=1)
            if editing:
                entry.usage.update(edits=1, length=length)
            entry.response_id = str(response.get("id", ""))[:128]
            entry.hold_usd = 0
        except (KeyError, AttributeError, ValueError, TypeError):
            entry.state = "unknown"
    elif state == "rejected":
        entry.cost_usd = entry.hold_usd = 0
    entry.save()

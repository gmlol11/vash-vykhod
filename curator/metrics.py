from collections import Counter
from dataclasses import dataclass

from .models import Event, Run

LABELS = {
    "stale": "Истекло время проверки",
    "age": "Возраст",
    "dates": "Период",
    "duration": "Длительность",
    "seen": "Уже видел",
    "unpublished": "Нет публикации",
    "age_conflict": "Конфликт возраста",
    "seats": "Мало мест",
    "inactive": "Показ закрыт",
    "price_unverified": "Нет подтверждения цены",
    "budget": "Дороже бюджета",
}


@dataclass
class Demand:
    requests: int
    empty_share: float | None
    one: int
    two: int
    additions: int
    opened: int
    causes: list


def demand(period=None):
    runs = Run.objects.filter(preview=False)
    if period:
        runs = runs.filter(at__date__range=period)
    counts = Counter()
    empty = 0
    n = runs.count()
    for data in runs.values_list("result", flat=True).iterator():
        if not data["public_items"]:
            empty += 1
        counts.update(
            {
                LABELS.get(code, code)
                for codes in data["excluded"].values()
                for code in codes
            }
        )
    events = Event.objects.filter(run__in=runs)
    from django.db.models import Count

    picks = events.filter(kind="chosen").values("run_id").annotate(n=Count("pk"))
    return Demand(
        n,
        empty / n if n else None,
        picks.filter(n=1).count(),
        picks.filter(n=2).count(),
        events.filter(kind="addition").count(),
        events.filter(kind="opened").count(),
        counts.most_common(5),
    )

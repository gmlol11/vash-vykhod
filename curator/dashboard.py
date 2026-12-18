from dataclasses import dataclass
from urllib.parse import urlencode

from django.db.models import Count, Max, Min, Q
from django.shortcuts import render
from django.utils import timezone

from .access import desk
from .catalog import select_catalog, show_filter
from .metrics import demand
from .models import Assessment, Change, Show


@dataclass
class Counter:
    label: str
    value: int
    unit: str
    href: str


def counters(filters, now):
    base = {k: filters[k] for k in ("from", "to", "theatre") if filters.get(k)}
    cards = []
    for label, extra in [
        ("Все постановки", {}),
        ("Будущие показы", {"shows": "yes"}),
        ("Сверить Ticketland", {"status": "На сверке"}),
        ("Расхождения возраста", {"age_check": "Расхождение"}),
        ("Проверить оценки", {"mark": "Проверить"}),
        ("Без подготовки", {"prep": "Нет текста", "shows": "yes", "sort": "date"}),
        ("Устаревшие данные", {"shows": "stale"}),
        ("Есть остаток в выгрузке", {"shows": "fresh"}),
    ]:
        params = {**base, **extra}
        qs = select_catalog(params, now, summary=True)
        count = qs.values("pk").count()
        unit = "постановок"
        target = "catalog"
        if label == "Проверить оценки":
            count = Assessment.objects.filter(
                production__in=qs, proposed="Проверить", decision={}
            ).count()
            unit = "ячеек"
            target = "matrix"
        if label == "Будущие показы":
            count = Show.objects.filter(
                show_filter(params, now), production__in=qs
            ).count()
            unit = "показов"
            target = "shows"
        cards.append(
            Counter(label, count, unit, f"/desk/{target}/?" + urlencode(params))
        )
    return cards


@desk()
def dashboard(request):
    now = timezone.now()
    rows = select_catalog(request.GET, now, summary=True)
    marks = (
        Assessment.objects.filter(production__in=rows)
        .values("criterion__name", "criterion__code")
        .annotate(
            suggested=Count("pk", filter=Q(proposed="Да")),
            approved=Count("pk", filter=Q(published__status="Да")),
        )
        .order_by("criterion__order")
    )
    theatres = (
        rows.order_by()
        .values("theatre_id", "theatre__name")
        .annotate(n=Count("pk", distinct=True))
        .order_by("-n")
    )
    runs = Change.objects.filter(kind__in=["import", "sync", "sync_error"]).order_by(
        "-pk"
    )
    return render(
        request,
        "dashboard.html",
        dict(
            demand=demand(),
            cards=counters(request.GET, now),
            marks=marks,
            theatres=theatres,
            last=runs.first(),
            success=runs.exclude(kind="sync_error").first(),
            params=request.GET.urlencode(),
        ),
    )


@desk()
def shows(request):
    now = timezone.now()
    rows = (
        Show.objects.filter(
            show_filter(request.GET, now),
            production__in=select_catalog(request.GET, now, summary=True),
        )
        .select_related("production")
        .order_by("start")
    )
    from django.core.paginator import Paginator

    params = request.GET.copy()
    params.pop("page", None)
    return render(
        request,
        "shows.html",
        dict(
            page=Paginator(rows, 40).get_page(request.GET.get("page")),
            params=params.urlencode(),
            prices=rows.aggregate(low=Min("low"), high=Max("high")),
        ),
    )

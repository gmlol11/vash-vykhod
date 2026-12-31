from dataclasses import dataclass
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.db.models import Count, Max, Min, Q
from django.shortcuts import render
from django.utils import timezone

from .access import can, desk
from .catalog import filter_error, select_catalog, show_filter
from .metrics import demand
from .models import Assessment, Change, Show, Theatre
from .ticketland import fresh, last_check


@dataclass
class Counter:
    label: str
    value: int
    unit: str
    href: str
    task: bool
    upcoming: bool


def counters(filters, now):
    base = {k: filters[k] for k in ("from", "to", "theatre") if filters.get(k)}
    cards = []
    period = "from" in base or "to" in base
    totals = {
        "Постановки с показами" if period else "Все постановки": {},
        "Будущие показы": {"shows": "yes"},
        "Устаревшие данные о билетах": {"shows": "stale"},
        "Постановки с билетами": {"shows": "fresh"},
        "Опубликовано с датами" if period else "Опубликовано": {"pub": "yes"},
        "Опубликовано без дат в периоде" if period else "Опубликовано без показов": {"pub": "yes", "shows": "none"},
    }
    tasks = {
        "Сверить Ticketland": {"status": "На сверке"},
        "Расхождения возраста": {"age_check": "Расхождение"},
        "Проверить оценки": {"mark": "Проверить"},
        "Без подготовки": {"prep": "Нет текста", "shows": "yes", "sort": "date"},
        "Уточнить возраст": {"missing": "age", "shows": "yes", "sort": "date"},
        "Уточнить длительность": {"missing": "minutes", "shows": "yes", "sort": "date"},
    }
    for label, extra in (totals | tasks).items():
        params = {**base, **extra}
        qs = select_catalog(params, now, summary=True)
        if label == "Проверить оценки":
            count = Assessment.objects.filter(
                production__in=qs, proposed="Проверить", decision={}
            ).count()
            unit = "ячеек"
            target = "matrix"
        elif label == "Будущие показы":
            count = Show.objects.filter(
                show_filter(params, now), production__in=qs
            ).count()
            unit = "показов"
            target = "shows"
        else:
            count = qs.values("pk").count()
            unit = "постановок"
            target = "catalog"
        cards.append(
            Counter(label, count, unit, f"/desk/{target}/?" + urlencode(params),
                    label in tasks, extra.get("shows") == "yes")
        )
    return cards


@desk()
def dashboard(request):
    now = timezone.now()
    filters = {k: request.GET[k] for k in ("from", "to", "theatre") if request.GET.get(k)}
    rows = select_catalog(filters, now, summary=True)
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
            manage=can(request.user, "manage"),
            cards=counters(filters, now),
            error=filter_error(filters),
            marks=marks,
            theatres=theatres,
            last=runs.first(),
            success=runs.exclude(kind="sync_error").first(),
            checked=last_check(),
            params=urlencode(filters),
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
        .select_related("production__theatre", "venue")
        .order_by("start", "pk")
    )
    params = request.GET.copy()
    params.pop("page", None)
    page = Paginator(rows, 40).get_page(request.GET.get("page"))
    for show in page:
        show.stale = not fresh(show, now)
    return render(
        request,
        "shows.html",
        dict(
            page=page,
            error=filter_error(params),
            f=params,
            theatres=Theatre.objects.order_by("name"),
            params=params.urlencode(),
            prices=rows.aggregate(low=Min("low"), high=Max("high")),
        ),
    )

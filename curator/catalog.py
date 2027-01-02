import csv
from collections import defaultdict
from datetime import date, timedelta
from uuid import uuid4
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, Count, Exists, F, Min, OuterRef, Q, Subquery, TextField, Value, When
from django.db.models.functions import Lower, Replace
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from .access import can, desk
from .articles import FORMATS
from .criteria import CODES
from .ticketland import current_stock
from .models import (
    ArticleVariant,
    Assessment,
    Change,
    Criterion,
    Production,
    Show,
    SourceLink,
    Theatre,
    Work,
)


def number(v, limit=10000000):
    return (
        int(v)
        if v and str(v).isdecimal() and len(str(v)) < 10 and int(v) <= limit
        else None
    )


def back(request):
    dest = request.POST.get("back") or request.GET.get("back", "")
    return (
        dest
        if dest.startswith("/desk/")
        and url_has_allowed_host_and_scheme(dest, {request.get_host()})
        else "/desk/catalog/"
    )


def filter_error(f):
    try:
        start, end = [date.fromisoformat(f[key]) if f.get(key) else None for key in ("from", "to")]
    except ValueError:
        return "Проверьте даты начала и конца периода."
    if start and end and start > end:
        return "Конец периода раньше начала. Исправьте даты."
    for key, label, low, high in (("price", "цену", 0, 10000000), ("age", "возраст", 0, 99),
                                  ("minutes", "длительность", 1, 1440)):
        if f.get(key) and (number(f[key], high) is None or int(f[key]) < low):
            return f"Проверьте {label}. Укажите целое число от {low} до {high}."
    return ""


def show_filter(f, now):
    q = Q(active=True, start__gt=now, production__link__confirmed=True)
    for k, op in [("from", "start__date__gte"), ("to", "start__date__lte")]:
        if f.get(k):
            try:
                q &= Q(**{op: date.fromisoformat(f[k])})
            except ValueError:
                return Q(pk__in=[])
    if number(f.get("price")) is not None:
        q &= Q(low__lte=int(f["price"]))
    if f.get("shows") == "fresh":
        q &= Q(
            tickets__gt=0,
            checked__gte=now - timedelta(hours=settings.FEED_TTL),
            checked__lte=now,
        )
    if f.get("shows") == "stale":
        q &= Q(checked__lt=now - timedelta(hours=settings.FEED_TTL)) | Q(checked__gt=now)
    return q


def with_prep_status(qs):
    variants = ArticleVariant.objects.filter(production_id=OuterRef("pk"))
    return qs.annotate(prep_display=Case(
        When(Exists(variants.exclude(published={})) & Q(published__stage_preview=True, archived=False),
             then=Value("Опубликовано")),
        When(Exists(variants) & Q(prep_status="Нет текста"), then=Value("Черновик")),
        default=F("prep_status"),
    ))


def attach_readiness(rows, now):
    """One global status for each visible card, independent of the catalog's date filters."""
    ids = [p.pk for p in rows]
    shows = Show.objects.filter(show_filter({}, now), production_id__in=ids)
    stock = {s["production_id"]: s for s in shows.values("production_id").annotate(
        selling=Count("pk", filter=show_filter({"shows": "fresh"}, now) & Q(url__startswith="https://")),
        stale=Count("pk", filter=show_filter({"shows": "stale"}, now)),
    )}
    approved, released, review = defaultdict(set), defaultdict(set), set()
    for pid, code in Assessment.objects.filter(
        production_id__in=ids, published__status="Да"
    ).values_list("production_id", "criterion_id"):
        approved[pid].add(code)
    for pid, code, published, pending in ArticleVariant.objects.filter(production_id__in=ids).values_list(
        "production_id", "category", ~Q(published={}), Q(guide__contains={"_review": True})
    ):
        if published:
            released[pid].add(code)
        if pending:
            review.add(pid)

    for p in rows:
        pid = p.pk
        link = getattr(p, "link", None)
        linked = bool(link and link.confirmed)
        data = stock.get(pid, {})
        selling, stale = data.get("selling", 0), data.get("stale", 0)
        conflict = p.age_check == "Расхождение"
        p.can_offer = bool(p.published and not p.archived and not conflict and selling)
        p.stock_stale = bool(stale)
        # Missing metadata affects some profiles. A general search can still return this card.
        if p.archived:
            card = "В архиве"
        elif conflict:
            card = "Сверить возраст"
        elif p.age is None:
            card = "Заполнить возраст"
        elif not p.minutes:
            card = "Уточнить длительность"
        elif not p.published:
            card = "Опубликовать карточку"
        elif any(p.published.get(k) != getattr(p, k) for k in ("title", "stage", "minutes", "age")):
            card = "Сверить публикацию"
        else:
            card = ""

        tickets = ""
        if not linked:
            tickets = "Нет связи"
        elif not data:
            tickets = "Нет будущих показов"
        elif not selling:
            tickets = "Обновить остатки" if stale else "Нет подтверждённых мест"

        preview = p.published.get("stage_preview")
        missing = (approved[pid] & FORMATS.keys()) - released[pid]
        prep = ""
        if pid in review:
            prep = "Сверить подсказки"
        elif not preview and p.prep_display == "Нет текста":
            prep = "Подключить категории" if p.published else "Сначала опубликовать карточку"
        elif p.prep_display != "Опубликовано":
            prep = {"Нет текста": "Добавить подготовку", "На проверке": "Проверить подготовку"}.get(
                p.prep_display, "Выпустить подготовку"
            )
        elif preview and missing:
            prep = "Нет текста · " + CODES[sorted(missing)[0]]
        p.checks = [
            ("card", "Карточка", card, "Тестовая публикация" if p.published.get("stage_preview") else "Опубликовано"),
            ("link", "Ticketland", "" if linked else "Сверить связь", link.status if linked else ""),
            ("stock", "Билеты", tickets, f"Показов с билетами · {selling}"),
            ("marks", "Критерии", "" if approved[pid] else "Проверить критерии", f"Одобрено · {len(approved[pid])}"),
            ("prep", "Подготовка", prep, "Опубликовано"),
        ]
        p.ready_count = sum(not task for _, _, task, _ in p.checks)
        tasks = {kind: task for kind, _, task, _ in p.checks}
        if p.archived or conflict or p.age is None or not p.minutes:
            p.next_check = card
        else:
            p.next_check = tasks["link"] or tickets or card or tasks["marks"] or prep


def select_catalog(filters, now, *, summary=False):
    f = filters
    qs = Production.objects.select_related("work", "theatre", "link").filter(
        archived=f.get("archive") == "1"
    )
    if filter_error(f):
        qs = qs.none()
    if query := f.get("q", "").strip():
        match = Q()
        for i, k in enumerate(
            [
                "id",
                "title",
                "work__author",
                "theatre__name",
                "details__director",
                "stage",
            ]
        ):
            alias = "term" + str(i)
            from django.db.models.fields.json import KT

            qs = qs.alias(
                **{
                    alias: Replace(
                        Lower(KT(k) if k.startswith("details") else k),
                        Value("ё"),
                        Value("е"),
                        output_field=TextField(),
                    )
                }
            )
            match |= Q(**{alias + "__contains": query.lower().replace("ё", "е")})
        qs = qs.filter(match)
    for k, op in [
        ("theatre", "theatre_id"),
        ("age", "age__lte"),
        ("minutes", "minutes__lte"),
    ]:
        if number(f.get(k)) is not None:
            qs = qs.filter(**{op: int(f[k])})
    if f.get("missing") in ("age", "minutes"):
        qs = qs.filter(**{f["missing"] + "__isnull": True})
    if f.get("stage"):
        qs = qs.filter(stage__icontains=f["stage"])
    if f.get("status"):
        qs = qs.filter(link__status=f["status"])
    if f.get("age_check"):
        qs = qs.filter(age_check=f["age_check"])
    if f.get("pub") == "yes":
        qs = qs.exclude(published={})
    if f.get("pub") == "no":
        qs = qs.filter(published={})
    if not summary or f.get("prep"):
        qs = with_prep_status(qs)
    if f.get("prep"):
        qs = qs.filter(prep_display=f["prep"])
    if f.get("mark"):
        qs = qs.filter(assessments__proposed=f["mark"], assessments__decision={})
    if f.get("without") == "1":
        qs = qs.exclude(assessments__published__status="Да")
    codes = f.getlist("code") if hasattr(f, "getlist") else f.get("code", [])
    for subset in (
        [[x] for x in codes] if f.get("mode") == "all" else [codes] if codes else []
    ):
        qs = qs.filter(
            assessments__criterion_id__in=subset, assessments__published__status="Да"
        )
    dates = Show.objects.filter(show_filter(f, now))
    if any(f.get(k) for k in ("from", "to", "shows", "price")):
        qs = (
            qs.filter(id__in=dates.values("production_id"))
            if f.get("shows") != "none"
            else qs.exclude(id__in=dates.values("production_id"))
        )
    if summary:
        return qs.order_by().distinct()
    active = Q(shows__pk__in=dates.values("pk"))
    own_dates = dates.filter(production_id=OuterRef("pk"))
    nearest = own_dates.order_by("start", "pk")
    return (
        qs.annotate(
            upcoming=Count("shows", distinct=True, filter=active),
            nearest=Min("shows__start", filter=active),
            nearest_price=Subquery(nearest.values("low")[:1]),
            nearest_checked=Subquery(nearest.values("checked")[:1]),
            price_checked=Subquery(own_dates.exclude(low=None).order_by("low", "-checked", "pk").values("checked")[:1]),
            price_from=Min("shows__low", filter=active),
        )
        .order_by(
            {"date": "nearest", "theatre": "theatre__name", "price": "price_from"}.get(
                f.get("sort"), "title"
            ),
            "id",
        )
        .distinct()
    )


@desk()
def catalog(request, export=False):
    error = ""
    if request.method == "POST":
        try:
            return mutate(request)
        except ValueError as exc:
            error = str(exc)
    now = timezone.now()
    rows = select_catalog(request.GET, now)
    if export:
        response = HttpResponse(
            content_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=catalog.csv"},
        )
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(
            [
                "ID",
                "Постановка",
                "Театр",
                "Минуты",
                "Возраст",
                "Ticketland",
                "Показов",
                "Цена от",
                "Подготовка",
            ]
        )
        for p in rows:
            writer.writerow(
                [
                    ("'" + str(v))
                    if str(v).lstrip().startswith(("=", "+", "-", "@"))
                    else v
                    for v in (
                        p.pk,
                        p.title,
                        p.theatre.name,
                        p.minutes,
                        p.age,
                        p.link.status,
                        p.upcoming,
                        p.price_from,
                        p.prep_display,
                    )
                ]
            )
        return response
    page = Paginator(rows, 30).get_page(request.GET.get("page"))
    attach_readiness(page.object_list, now)
    for p in page:
        p.price_stale = not current_stock(p.price_checked, now)
        p.nearest_stale = not current_stock(p.nearest_checked, now)
    params = request.GET.copy()
    params.pop("page", None)
    quick = params.copy()
    for key in ("pub", "shows", "status", "age_check", "without", "prep", "archive", "missing", "mark"):
        quick.pop(key, None)
    return render(
        request,
        "catalog.html",
        dict(
            page=page,
            error=error or filter_error(request.GET),
            create_error=error if not request.POST.get("pid") else "",
            quick=quick.urlencode() + "&" if quick else "",
            publisher=can(request.user, "publish"),
            f=request.GET,
            active_filters=sum(bool(v) for k, v in params.items() if k != "sort"),
            query=params.urlencode(),
            theatres=Theatre.objects.order_by("name"),
            codes=CODES,
            selected=request.GET.getlist("code"),
            statuses=["XML", "Карточка", "На сверке", "Не найдено", "Отклонено"],
        ),
        status=(409 if request.POST.get("pid") else 400) if error else 200,
    )


@desk("edit")
@transaction.atomic
def mutate(request):
    f = request.POST
    if f.get("pid"):
        p = get_object_or_404(Production.objects.select_for_update(), pk=f["pid"])
        if p.published and not can(request.user, "publish"):
            raise PermissionDenied
        if f.get("archive") not in ("0", "1") or number(f.get("revision")) != p.revision:
            raise ValueError("Карточка изменилась. Перед сменой статуса обновите каталог.")
        previous = p.archived
        p.archived = f.get("archive") == "1"
        p.revision += 1
        p.save()
        Change.objects.create(
            production=p,
            actor=request.user,
            kind="archive",
            before={"archived": previous},
            after={"archived": p.archived},
        )
        messages.success(request, f"«{p.title}» в архиве." if p.archived else f"«{p.title}» снова в каталоге.")
    else:
        title = f.get("title", "").strip()
        name = f.get("theatre", "").strip()
        if not title or not name or len(name) > 300:
            raise ValueError("Укажите название постановки и театр (до 300 знаков).")
        p = Production.objects.create(
            id=uuid4().hex,
            title=title,
            work=Work.objects.create(title=title),
            theatre=Theatre.objects.get_or_create(name=name)[0],
        )
        SourceLink.objects.create(production=p)
        Assessment.objects.bulk_create(
            [Assessment(production=p, criterion=c) for c in Criterion.objects.all()]
        )
        Change.objects.create(production=p, actor=request.user, kind="create")
        messages.success(request, "Постановка добавлена. Заполните карточку и проверьте критерии.")
        return redirect(f"/desk/catalog/{p.pk}/?" + urlencode({"back": request.get_full_path()}))
    return redirect(back(request))

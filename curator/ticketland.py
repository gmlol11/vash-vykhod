import os
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from http.client import HTTPException
from threading import Thread
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse
from urllib.request import urlopen
from xml.etree.ElementTree import ParseError

from defusedxml.ElementTree import iterparse
from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.db import connection, connections, transaction
from django.shortcuts import redirect, render
from django.utils import timezone

from .access import desk
from .catalog_import import age
from .models import Change, Production, Show, SourceLink

URL = "https://csvdata.ticketland.ru/yandex/foraffiliates_all.xml"


@dataclass
class SyncReport:
    applied: bool = False
    created: int = 0
    count: int = 0
    reason: str = ""


def current_stock(checked, now):
    return checked is not None and checked <= now <= checked + timedelta(hours=settings.FEED_TTL)


def fresh(show, now):
    return current_stock(show.checked, now)


def usable(show, now, seats=1):
    return bool(
        show.active
        and show.start > now
        and fresh(show, now)
        and seats > 0
        and (show.tickets or 0) >= seats
        and show.production.link.confirmed
    )


def parse_feed(stream):
    links = {
        l.event_id: l
        for l in SourceLink.objects.select_related("production")
        .filter(confirmed=True)
        .exclude(event_id="")
    }
    events = {}
    other_venues = set()
    total = 0
    for _, event in iterparse(stream, events=("end",)):
        if event.tag != "event":
            continue
        total += 1
        e = {node.tag: (node.text or "").strip() for node in event}
        event.clear()
        link = links.get(e.get("event_id"))
        if not link or e.get("open_date") == "true":
            continue
        if not e["venue_id"]:
            raise ValueError("Сменилась площадка, требуется сверка")
        if str(link.data.get("venueId") or e["venue_id"]) != e["venue_id"]:
            # Ticketland может прислать гастроли и основную сцену с одним event_id.
            other_venues.add(link.event_id)
            continue
        day = e.get("date") or e["first_date"]
        if e.get("last_date") and day != e["last_date"]:
            continue
        dt = datetime.fromisoformat(day)
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt)
        url = urlparse(e["url"])
        if (
            url.scheme != "https"
            or not (url.hostname or "").endswith((".ticketland.ru", "ticketland.ru"))
            or (
                url.hostname != "ticketland.ru"
                and not url.hostname.endswith(".ticketland.ru")
            )
        ):
            raise ValueError("Ссылка вне Ticketland")

        def money(key):
            if not e.get(key):
                return None
            value = Decimal(e[key])
            if not value.is_finite() or not 0 <= value < 10**10:
                raise ValueError("Цена")
            return value

        eid = e["id"]
        tickets = int(e["tickets_count"])
        if not eid or eid in events or tickets < 0:
            raise ValueError("Некорректный ID или остаток")
        events[eid] = (
            link,
            dict(
                start=dt,
                url=e["url"],
                tickets=tickets,
                low=money("min_price"),
                high=money("max_price"),
            ),
            age(e.get("age")),
        )
    if other_venues - {link.event_id for link, _, _ in events.values()}:
        raise ValueError("Сменилась площадка, требуется сверка")
    return events, total


def failed(reason):
    report = SyncReport(reason=reason)
    Change.objects.create(kind="sync_error", after=asdict(report))
    return report


def age_conflict(link, rating):
    p = link.production
    review = p.details.get("age_review")
    if review and p.age_check == "Проверено":
        # A higher curator threshold is intentional only for this exact offer and rating.
        theatre = age(review.get("theatre"))
        return not (
            rating is not None and rating == review.get("ticketland")
            and p.age == review.get("minimum") == p.published.get("age")
            and p.age is not None and theatre is not None and p.age >= max(rating, theatre)
            and link.event_id == review.get("event_id")
            and str(link.data.get("venueId")) == review.get("venue_id")
        )
    return rating is not None and p.age is not None and p.age != rating


def sync_feed(stream, now):
    try:
        events, total = parse_feed(stream)
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("SELECT pg_try_advisory_xact_lock(421217)")
                if not cur.fetchone()[0]:
                    raise ValueError("Уже идёт синхронизация")
            qs = Show.objects.filter(
                provider="ticketland", production__link__confirmed=True
            )
            active = qs.filter(active=True)
            if (
                not events
                or len(events) < active.count() * 0.65
                or active.filter(checked__gt=now).exists()
            ):
                raise ValueError("Неполная или устаревшая выгрузка")
            report = SyncReport(True, 0, len(events))
            for eid, (link, values, rating) in events.items():
                p = link.production
                if p.age_check != "Расхождение" and age_conflict(link, rating):
                    if not Production.objects.filter(pk=p.pk, revision=p.revision).update(
                        age_check="Расхождение", revision=p.revision + 1
                    ):
                        raise ValueError("Карточка изменилась во время сверки возраста")
                    p.age_check = "Расхождение"
                obj, created = Show.objects.update_or_create(
                    provider="ticketland",
                    external_id=eid,
                    production=p,
                    defaults={**values, "checked": now, "active": True},
                )
                report.created += int(created)
            active.exclude(external_id__in=events).update(active=False)
            Change.objects.create(kind="sync", after={**asdict(report), "rows": total})
            return report
    except (
        ParseError,
        ValueError,
        TypeError,
        KeyError,
        InvalidOperation,
        OSError,
    ) as exc:
        return failed(str(exc)[:240])


def refresh():
    # Protect the download as well as the shorter write transaction.
    with connection.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(421218)")
        if not cur.fetchone()[0]:
            return SyncReport(reason="Обновление уже идёт")
        try:
            with urlopen(URL, timeout=25) as f:
                return sync_feed(f, timezone.now())
        except (OSError, HTTPException) as exc:
            return failed(str(exc)[:240])
        finally:
            cur.execute("SELECT pg_advisory_unlock(421218)")


def last_check():
    return Show.objects.filter(provider="ticketland", active=True).order_by(
        "-checked"
    ).values_list("checked", flat=True).first()


def feed_status(now=None):
    now = now or timezone.now()
    checked = last_check()
    expires = checked + timedelta(hours=settings.FEED_TTL) if checked else None
    last = Change.objects.filter(kind__in=["sync", "sync_error"]).only("kind", "at").last()
    return dict(checked=checked, expires=expires, expired=not current_stock(checked, now),
                failed_at=last.at if last and last.kind == "sync_error" else None)


def refresh_if_due():
    if os.getenv("VV_REFRESH_ON_ACCESS") != "1":
        return
    checked = last_check()
    if checked and checked > timezone.now() - timedelta(hours=settings.FEED_TTL / 2):
        return
    if not cache.add("vv-feed-refresh", True, timeout=900):
        return

    def download():
        try:
            refresh()
        finally:
            connections.close_all()

    Thread(target=download, name="ticketland", daemon=True).start()


@desk("sync")
def sync_view(request):
    if request.method == "POST":
        report = refresh()
        if report.applied:
            messages.success(request, f"Обновлено показов · {report.count}")
        elif report.reason == "Обновление уже идёт":
            messages.info(request, report.reason)
        return redirect("/desk/sync/")
    return render(
        request,
        "sync.html",
        {"runs": Change.objects.filter(kind__startswith="sync").order_by("-pk")[:20],
         **feed_status()},
    )

from dataclasses import dataclass
from decimal import Decimal

from django.conf import settings
from django.db.models import Prefetch, Q
from django.utils import timezone

from .matrix import published_codes
from .models import Assessment, Show


@dataclass
class Snapshot:
    at: str
    shows: list
    total: int


@dataclass
class Eligibility:
    matches: list
    excluded: dict


def make_snapshot(now, ids=None):
    rows = Show.objects.select_related(
        "production__theatre", "production__link"
    ).defer("production__raw", "production__details", "production__link__data").prefetch_related(
        Prefetch(
            "production__assessments",
            queryset=Assessment.objects.filter(
                Q(published__status="Да") | Q(proposed="Да", published={}, decision={})
            ),
        )
    )
    if ids is not None:
        rows = rows.filter(pk__in=ids)
    shows = []
    for s in rows.order_by("pk"):
        p = s.production
        pub = p.published
        codes = published_codes(p.pk, s)
        evidence = {a.criterion_id: a.published for a in p.assessments.all() if a.criterion_id in codes}
        if pub.get("stage_preview"):
            for a in p.assessments.all():
                if not a.published and a.reason and a.criterion_id not in ("star", "mask"):
                    codes.add(a.criterion_id)
                    evidence[a.criterion_id] = {"reason": a.reason, "preview": True}
        linked = bool(getattr(getattr(p, "link", None), "confirmed", False))
        shows.append(
            dict(
                id=str(s.pk),
                pid=p.pk,
                work=p.work_id,
                title=pub.get("title", ""),
                theatre=p.theatre.name,
                published=bool(pub) and not p.archived,
                linked=linked,
                active=s.active and linked,
                stale=not 0
                <= (now - s.checked).total_seconds()
                <= settings.FEED_TTL * 3600,
                start=timezone.localtime(s.start).isoformat(),
                tickets=s.tickets,
                low=str(s.low) if s.low is not None else None,
                high=str(s.high) if s.high is not None else None,
                url=s.url if s.url.startswith("https://") else "",
                age=pub.get("age"),
                age_note=pub.get("age_note", ""),
                age_conflict=p.age_check == "Расхождение",
                minutes=pub.get("minutes"),
                genre=pub.get("genre"),
                fact=pub.get("fact", ""),
                codes=sorted(codes),
                revision=p.revision,
                evidence=evidence,
                poster=pub.get("poster", ""),
                stage_preview=bool(pub.get("stage_preview")),
                interests=pub.get("interests", []),
                motives=pub.get("motives", []),
            )
        )
    from .models import Production

    return Snapshot(
        timezone.localtime(now).isoformat(),
        shows,
        Production.objects.filter(archived=False).count(),
    )


def reasons(p, s, at):
    errors = []
    if not s["published"]:
        errors.append("unpublished")
    if not s["active"] or s["start"] <= at or not s["url"]:
        errors.append("inactive")
    if s["stale"]:
        errors.append("stale")
    if s["age_conflict"]:
        errors.append("age_conflict")
    return errors + profile_errors(p, s)


def profile_errors(p, s):
    errors = []
    if s["work"] in p.seen_work_ids:
        errors.append("seen")
    if (s["tickets"] or 0) < p.seats:
        errors.append("seats")
    if p.start and s["start"][:10] < p.start or p.end and s["start"][:10] > p.end:
        errors.append("dates")
    if p.age is not None and (s["age"] is None or s["age"] > p.age):
        errors.append("age")
    if p.minutes and (not s["minutes"] or s["minutes"] > p.minutes):
        errors.append("duration")
    if p.budget_rub:
        cost = s["high"] if p.seats > 1 else s["low"]
        if cost is None or s["low"] is None:
            errors.append("price_unverified")
        elif (
            Decimal(cost) * (p.seats if p.budget_unit == "party" else 1) > p.budget_rub
        ):
            errors.append(
                "price_unverified"
                if Decimal(s["low"]) * (p.seats if p.budget_unit == "party" else 1)
                <= p.budget_rub
                else "budget"
            )
    return errors


def eligible(profile, snapshot):
    result = Eligibility([], {})
    for s in snapshot.shows:
        errors = reasons(profile, s, snapshot.at)
        if errors:
            result.excluded[s["id"]] = errors
        else:
            result.matches.append(s)
    return result

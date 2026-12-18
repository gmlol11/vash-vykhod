import json
import re
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from django.conf import settings
from django.db import connection, transaction

from .criteria import CODES, STATES, seed_criteria
from .models import (
    Assessment,
    Change,
    Production,
    Show,
    SourceLink,
    Theatre,
    Venue,
    Work,
)


class ImportReport(SimpleNamespace):
    pass


def minutes(s):
    m = re.match(r"^\s*(?:(\d+)\s*ч\w*\s*)?(?:(\d+)\s*м\w*)?", str(s).lower())
    return int(m[1] or 0) * 60 + int(m[2] or 0) or None


def instant(value):
    dt = datetime.fromisoformat(value)
    if not dt.tzinfo:
        raise ValueError("Дата без часового пояса")
    return dt


def age(value):
    return (
        int(str(value).strip().rstrip("+"))
        if re.fullmatch(r"\d{1,2}\+?", str(value).strip())
        else None
    )


def source_show(pid, s, checked, venue):
    if not s.get("id") or not isinstance(s["id"], str):
        raise ValueError("Нет ID показа")
    for key in ["tickets", "minPrice", "maxPrice"]:
        if s.get(key) is not None and (
            not isinstance(s[key], (int, float)) or s[key] < 0
        ):
            raise ValueError(key)
    return Show(
        production_id=pid,
        external_id=s["id"],
        start=instant(s["start"]),
        venue=venue,
        low=s.get("minPrice"),
        high=s.get("maxPrice"),
        tickets=s.get("tickets"),
        checked=checked,
        url=s.get("url") or "",
    )


def import_catalog(path: Path, *, apply: bool = False) -> ImportReport:
    doc = json.loads(path.read_text(encoding="utf-8"))
    rows = doc["productions"]
    checked = instant(doc["asOf"])
    ids = {p["id"] for p in rows}
    if (
        not rows
        or len(ids) != len(rows)
        or not all(isinstance(k, str) and k for k in ids)
    ):
        raise ValueError("Пустой или повторный ID постановки")
    statuses = Counter()
    ratings = Counter()
    active = []
    held = []
    for p in rows:
        if not p["title"].strip() or not p["venue"].strip():
            raise ValueError(p["id"])
        status = p["ticketlandStatus"]
        if status not in ("XML", "Карточка", "На сверке", "Не найдено"):
            raise ValueError(status)
        statuses[status] += 1
        if Counter(c["code"] for c in p["criteria"]) != Counter(CODES.keys()):
            raise ValueError("Ожидаются 10 разных критериев")
        for a in p["criteria"]:
            if a["status"] not in STATES or (
                a["status"] == "Да" and not (a["reason"] and a["source"])
            ):
                raise ValueError(p["id"] + " · " + a["code"])
            ratings[a["status"]] += 1
        data = p["candidate"] if status == "На сверке" else p["ticketland"]
        for s in (data or {}).get("performances", []):
            target = active if status == "XML" else held
            target.append(source_show(p["id"], s, checked, None))
    if len({s.external_id for s in active}) != len(active):
        raise ValueError("Повторный показ")
    previous = json.loads(
        subprocess.check_output(["node", settings.BASE_DIR / "tools/legacy_cards.cjs"])
    )
    legacy = {p["id"]: p for p in previous}
    venues = {p["venue"] for p in rows}
    r = ImportReport(
        productions=len(rows),
        theatres=len(venues),
        assessments=10 * len(rows),
        xml=statuses["XML"],
        card=statuses["Карточка"],
        review=statuses["На сверке"],
        missing=statuses["Не найдено"],
        yes=ratings["Да"],
        no=ratings["Нет"],
        check=ratings["Проверить"],
        unknown=ratings["Н/д"],
        shows=len(active),
        held_shows=len(held),
        legacy_matches=len(ids & legacy.keys()),
        legacy_unlinked=len(legacy.keys() - ids),
        add_age=sum(p["ageCheck"] == "Дополнить" for p in rows),
        conflicts=sum(p["ageCheck"] == "Расхождение" for p in rows),
        without_yes=sum(
            not any(a["status"] == "Да" for a in p["criteria"]) for p in rows
        ),
        created=0,
    )
    if not apply:
        return r
    with transaction.atomic():
        seed_criteria()
        existing = set(
            Production.objects.filter(pk__in=ids).values_list("pk", flat=True)
        )
        additions = [p for p in rows if p["id"] not in existing]
        r.created = len(additions)
        if not additions:
            return r
        theatres = {v: Theatre.objects.get_or_create(name=v)[0] for v in venues}

        # Only curated links share a work. Never group on title alone.
        def work_key(pid):
            return "lenkom-sad" if pid == "fomenko-sad" else pid

        works = {
            work_key(p.pk): p.work
            for p in Production.objects.filter(
                pk__in=["lenkom-sad", "fomenko-sad"]
            ).select_related("work")
        }
        new_works = {
            work_key(p["id"]): Work(title=p["title"])
            for p in additions
            if work_key(p["id"]) not in works
        }
        Work.objects.bulk_create(new_works.values())
        works.update(new_works)
        cards, links, assessments = [], [], []
        stages = {}
        locations = {}
        for p in additions:
            pid = p["id"]
            raw = {
                k: v
                for k, v in p.items()
                if k not in ["criteria", "ticketland", "candidate"]
            }
            raw.update(asOf=doc["asOf"], source=doc["source"], legacy=legacy.get(pid))
            cards.append(
                Production(
                    id=pid,
                    title=p["title"],
                    work=works[work_key(pid)],
                    theatre=theatres[p["venue"]],
                    raw=raw,
                    stage=p.get("stage") or "",
                    age=age(p["ageSource"]),
                    age_check=p["ageCheck"],
                    minutes=minutes(p["durationSource"]),
                )
            )
            data = p["ticketland"] or p["candidate"] or {}
            matched = p["ticketlandStatus"] == "XML"
            links.append(
                SourceLink(
                    production_id=pid,
                    status=p["ticketlandStatus"],
                    event_id=str(data.get("eventId") or ""),
                    data=data,
                    confirmed=matched,
                )
            )
            vid = data.get("venueId")
            if vid and vid not in stages:
                stages[vid] = Venue.objects.get_or_create(
                    external_id=vid,
                    defaults={
                        "name": data["venue"] or p["venue"],
                        "address": data.get("venueAddress") or "",
                    },
                )[0]
            locations[pid] = stages.get(vid)
            for a in p["criteria"]:
                assessments.append(
                    Assessment(
                        production_id=pid,
                        criterion_id=a["code"],
                        proposed=a["status"],
                        reason=a.get("reason") or "",
                        source=a.get("source") or "",
                    )
                )
        Production.objects.bulk_create(cards)
        SourceLink.objects.bulk_create(links)
        Assessment.objects.bulk_create(assessments, batch_size=500)
        pending = [s for s in active if s.production_id in locations]
        for s in pending:
            s.venue = locations[s.production_id]
        Show.objects.bulk_create(pending)
        if len(cards) >= 100:
            with connection.cursor() as cursor:
                cursor.execute(
                    "ANALYZE curator_production, curator_show, curator_sourcelink, curator_assessment"
                )
        Change.objects.create(
            kind="import",
            after={**vars(r), "unlinked": [legacy[k] for k in legacy.keys() - ids]},
        )
    return r

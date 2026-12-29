import json
import os
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date

from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from .models import Work

INTERESTS = {"acting": "Актёры", "music": "Музыка", "space": "Сценография"}
MOTIVES = {
    "feel": "Испытать сильные эмоции",
    "understand": "Познакомиться с классикой",
    "beauty": "Увидеть необычное сценическое решение",
    "discuss": "Обсудить смелую режиссёрскую трактовку",
    "company": "Провести время вместе",
}


@dataclass
class Profile:
    company: str | None
    seats: int
    budget_rub: int | None
    budget_unit: str | None
    start: str
    end: str
    age: int | None
    minutes: int | None
    seen_work_ids: list
    signals: list
    motives: list
    interests: list
    depth: str
    genres: list
    catalog_pids: tuple = ()


def normalize_profile(payload):
    if not isinstance(payload, dict):
        raise ValueError("Ожидается профиль")

    def integer(k, limit, minimum=1):
        v = payload.get(k)
        if v is None or v == "":
            return None
        if not str(v).isdecimal() or not minimum <= int(v) <= limit:
            raise ValueError("Проверьте число зрителей, возраст, длительность и бюджет")
        return int(v)

    def choices(k, allowed):
        v = payload.get(k, [])
        if not isinstance(v, list):
            v = [v]
        return sorted({x for x in v if isinstance(x, str) and x in allowed})

    start, end = payload.get("start") or "", payload.get("end") or ""
    for value in (start, end):
        if value:
            date.fromisoformat(value)
    if start and end and start > end:
        raise ValueError("Конец периода раньше начала")
    budget = integer("budget_rub", 10000000)
    unit = payload.get("budget_unit")
    if budget and unit not in ("ticket", "party"):
        raise ValueError("Уточните бюджет на билет или на всю компанию")
    company = next(
        iter(choices("company", ["mother_daughter", "friends", "parents", "couple", "family"])),
        None,
    )
    signals = choices(
        "signals", ["classic", "avant", "wow", "catharsis", "mask", "star"]
    )
    style = {"classic": "classic", "modern": "avant"}.get(payload.get("register"))
    if style:
        signals.append(style)
    seen = payload.get("seen_work_ids", payload.get("seenWorkIds", []))
    if not isinstance(seen, list) or len(seen) > 1000:
        raise ValueError("Проверьте список произведений")
    pids = payload.get("catalog_pids", [])
    if not isinstance(pids, list) or len(pids) > 2 or not all(
        isinstance(k, str) and 0 < len(k) <= 100 for k in pids
    ):
        raise ValueError("Выберите один или два спектакля из афиши")
    return Profile(
        company,
        integer("seats", 50) or 1,
        budget,
        unit if budget else None,
        start,
        end,
        integer("age", 99, 0),
        integer("minutes", 1440),
        [int(k) for k in seen if str(k).isdecimal() and len(str(k)) < 15],
        sorted(set(signals)),
        choices("motives", MOTIVES),
        choices("interests", INTERESTS),
        "short" if payload.get("depth") in ("brief", "short") else "full",
        choices("genres", ["opera", "drama", "ballet", "symph", "art", "comedy", "music", "children"]),
        tuple(pids),
    )


@require_POST
def profile_api(request):
    try:
        return JsonResponse(asdict(normalize_profile(json.loads(request.body))))
    except (TypeError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)


@ensure_csrf_cookie
def viewer(request):
    poster_root = "/posters/" if os.getenv("VV_POSTER_CACHE") == "1" else "https://media.ticketland.ru/images/420x270/"
    return HttpResponse(render_to_string("viewer.html", {"poster_root": poster_root}))


def works(request):
    rows = Work.objects.filter(
        production__archived=False, production__published__has_key="title"
    ).order_by("title", "production__theatre__name").values_list(
        "id", "title", "author", "production__theatre__name"
    )
    items = {}
    for pk, title, author, theatre in rows:
        item = items.setdefault(pk, dict(id=pk, title=title, context=[author] if author else []))
        if theatre not in item["context"]:
            item["context"].append(theatre)
    counts = Counter(item["title"] for item in items.values())
    for item in items.values():
        item["context"] = " · ".join(item["context"]) if counts[item["title"]] > 1 else ""
    return JsonResponse({"items": list(items.values())})

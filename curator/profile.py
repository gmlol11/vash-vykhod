import json
from dataclasses import asdict, dataclass
from datetime import date

from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from .models import Work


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
        iter(choices("company", ["mother_daughter", "friends", "parents", "couple"])),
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
        choices("motives", ["feel", "understand", "discuss", "beauty", "company"]),
        choices("interests", ["acting", "music", "space"]),
        "short" if payload.get("depth") in ("brief", "short") else "full",
        choices("genres", ["opera", "drama", "ballet", "symph", "art"]),
    )


@require_POST
def profile_api(request):
    try:
        return JsonResponse(asdict(normalize_profile(json.loads(request.body))))
    except (TypeError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)


@ensure_csrf_cookie
def viewer(request):
    html = render_to_string("index.html")
    for name in (
        "style.css",
        "program.css",
        "hero.webp",
        "program-logic.js",
        "service-client.js",
        "program.js",
    ):
        html = html.replace('"' + name + '"', '"/static/viewer/' + name + '"')
    for script in ("prep-content.js", "auto-prep.js"):
        html = html.replace(f'<script defer src="{script}"></script>', "")
    return HttpResponse(html.replace("<body>", '<body data-service="live">'))


def works(request):
    return JsonResponse(
        {
            "items": list(
                Work.objects.filter(production__archived=False)
                .exclude(production__published={})
                .distinct()
                .order_by("title")
                .values("id", "title")
            )
        }
    )

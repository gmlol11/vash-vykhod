import json
import re
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .criteria import CODES
from .eligibility import eligible, make_snapshot, profile_errors
from .models import ArticleVariant, Assessment, RuleVersion, Run, SourceLink
from .profile import normalize_profile
from .ticketland import refresh_if_due

DEFAULTS = {"group": 1, "motive": 1, "interest": 1}
GROUPS = [
    ["classic", "avant"],
    ["friends", "mother_daughter", "parents", "couple"],
    ["catharsis", "wow", "star", "mask"],
]
REASONS = dict(
    zip(
        CODES,
        [
            "бережная трактовка",
            "сценический эксперимент",
            "вечер с подругами",
            "общая тема двух поколений",
            "вечер с родителями",
            "повод для разговора вдвоём",
            "эмоциональная разрядка",
            "необычное сценическое решение",
            "подтверждённый исполнитель",
            "лауреат «Золотой маски»",
        ],
    )
)


def current_rules():
    return RuleVersion.objects.last() or RuleVersion.objects.create(weights=DEFAULTS)


def owner(request):
    if not request.session.get("visitor"):
        request.session["visitor"] = secrets.token_urlsafe(24)
    return request.session["visitor"]


def points(profile, s, weights):
    wanted = set(profile.signals) | {profile.company}
    if s.get("stage_preview"):
        motive_signals = {"beauty": "wow", "understand": "classic", "discuss": "avant"}
        wanted.update(motive_signals[k] for k in profile.motives if k in motive_signals)
    consumed = set()
    if "feel" in profile.motives and "catharsis" in s["codes"]:
        wanted.add("catharsis")
        consumed.add("feel")
    why = []
    score = 0
    for group in GROUPS:
        matched = next((k for k in group if k in wanted and k in s["codes"]), None)
        if matched:
            score += weights["group"]
            why.append(matched)
    if set(profile.motives).difference(consumed).intersection(s.get("motives", [])):
        why.append("motive")
        score += weights["motive"]
    if (
        set(profile.interests).intersection(s.get("interests", []))
        or s.get("genre") in profile.genres
    ):
        why.append("interest")
        score += weights["interest"]
    return score, why


@dataclass
class RecommendationResult:
    public_items: list
    details: dict
    excluded: dict
    rule_version: int
    message: str


def public_item(s):
    return dict(pid=s["pid"], title=s["title"], theatre=s["theatre"], dates=[],
                poster=s.get("poster", ""), preview=s.get("stage_preview", False),
                age=None if s["age_conflict"] else s["age"],
                age_note="" if s["age_conflict"] else s.get("age_note", ""), genre=s.get("genre"))


def include_preparations(items):
    previews = {i["pid"]: i for i in items if i["preview"]}
    live = ArticleVariant.objects.filter(production_id__in=previews).exclude(published={})
    for pid, code in live.order_by("category").values_list("production_id", "category"):
        previews[pid].setdefault("preparations", []).append(code)


def expired_feed(snapshot):
    active = [s for s in snapshot.shows if s["published"] and s["active"]]
    return bool(active) and all(s["stale"] for s in active)


def ticket_checks(snapshot, profile, rules=None):
    """Manual observations can link to the seller, never supply a bookable show ID."""
    if profile.catalog_pids or expired_feed(snapshot):
        return []
    active = {s["pid"] for s in snapshot.shows if s["active"] and s["start"] > snapshot.at}
    cards = {
        s["pid"]: s for s in snapshot.shows
        if s["stage_preview"] and s["published"] and s["linked"] and not s["age_conflict"]
        and s["pid"] not in active
    }
    links = SourceLink.objects.filter(
        confirmed=True, production_id__in=cards,
        production__details__schedule_review__checks__isnull=False,
    ).values_list("production_id", "event_id", "data", "production__details__schedule_review")
    if profile.company:
        rejected = Assessment.objects.filter(criterion_id=profile.company, published__status="Нет")
        links = links.exclude(production_id__in=rejected.values("production_id"))
    now = datetime.fromisoformat(snapshot.at)
    matches = []
    for pid, event, data, review in links:
        if not isinstance(review, dict) or not isinstance(data, dict):
            continue
        base = str(data.get("url", "")).rstrip("/")
        if (str(event) != review.get("event_id") or not data.get("venueId")
                or str(data["venueId"]) != review.get("venue_id")
                or not re.fullmatch(r"https://www\.ticketland\.ru(?:/[a-z0-9_-]+)+", base)
                or not isinstance(review.get("checks"), list)):
            continue
        show = cards[pid]
        checks = []
        for entry in review["checks"]:
            if not isinstance(entry, dict):
                continue
            try:
                start = timezone.localtime(datetime.fromisoformat(entry["start"]))
                checked = timezone.localtime(datetime.fromisoformat(entry["checked"]))
                num = entry["performance"]
                low, high, adjacent = entry["low"], entry["high"], entry["adjacent"]
            except (TypeError, KeyError, ValueError, OverflowError):
                continue
            if (not re.fullmatch(r"[0-9]{1,14}", str(num)) or start <= now
                    or not timedelta() <= now - checked <= timedelta(hours=settings.FEED_TTL)
                    or not all(type(v) is int for v in (low, high, adjacent))
                    or not 0 < low <= high or adjacent < 1):
                continue
            if profile_errors(profile, {**show, "tickets": adjacent, "start": start.isoformat(),
                                        "low": low, "high": high}):
                continue
            checks.append({"start": start.isoformat(), "checked": checked.isoformat(),
                           "url": f"{base}/t_{start:%Y%m%d_%H%M}_p_{num}/"})
        if not checks:
            continue
        # A previous cast is not evidence that a star will appear on the new date.
        score, why = points(profile, {**show, "codes": set(show["codes"]) - {"star"}},
                            rules.weights if rules else DEFAULTS)
        item = public_item(show)
        item["checks"] = sorted(checks, key=lambda x: x["start"])
        item.update(category_fields(matched_category(profile, why)))
        matches.append((score, item))
    matches.sort(key=lambda x: (-x[0], x[1]["checks"][0]["start"], x[1]["pid"]))
    return [item for _, item in matches]


@require_GET
def afisha(request):
    refresh_if_due()
    snapshot = make_snapshot(timezone.now())
    profile = normalize_profile({})
    available = eligible(profile, snapshot)
    items = {}
    for s in snapshot.shows:
        if not s["published"] or not s["linked"]:
            continue
        item = items.setdefault(s["pid"], public_item(s))
        if not s["active"] or s["start"] <= snapshot.at:
            item.setdefault("hold", "В подборе пока нет доступных дат" if s.get("stage_preview") else "Новых дат пока нет")
            continue
        reasons = available.excluded.get(s["id"])
        if reasons:
            if "age_conflict" in reasons:
                item["hold"] = "Уточняем возрастное ограничение"
            elif "stale" in reasons:
                item["hold"] = "Расписание требует обновления"
            continue
        item["dates"].append({k: s[k] for k in ("id", "start", "low", "minutes")})
    for candidate in ticket_checks(snapshot, profile):
        items[candidate["pid"]]["checks"] = candidate["checks"]
    include_preparations(items.values())
    for item in items.values():
        item["dates"].sort(key=lambda d: d["start"])
    return JsonResponse({"stale": expired_feed(snapshot), "items": sorted(items.values(), key=lambda item: (
        item["dates"][0]["start"] if item["dates"] else "z", item["title"]
    ))})


def matched_category(profile, why):
    # Company, then an explicit preference, then a motive. Only scored reasons count.
    matched = [code for code in (profile.company, *profile.signals, *why) if code in why and code in CODES]
    return next((code for code in matched if code != "mask"), matched[0] if matched else "")


def category_fields(code):
    return {"category": code, "category_label": CODES[code]} if code in CODES else {}


def recommend(profile, snapshot, rules):
    result = eligible(profile, snapshot)
    items = {}
    details = {}
    for s in result.matches:
        if profile.catalog_pids and s["pid"] not in profile.catalog_pids:
            continue
        score, why = points(profile, s, rules.weights)
        reasons = [
            REASONS.get(
                code,
                "совпадение с вашими интересами"
                if code == "interest"
                else "подходит вашему настроению",
            )
            for code in why
        ]
        details[s["id"]] = {
            "pid": s["pid"],
            "score": score,
            "why": why,
            "evidence": {k: s["evidence"][k] for k in why if k in s["evidence"]},
        }
        date = {k: s[k] for k in ("id", "start", "low", "minutes", "url")}
        date.update(category_fields(matched_category(profile, why)))
        date["reason"] = ", ".join(reasons) or "подходит по условиям выхода"
        date["fact"] = s["fact"] or next(
            (s["evidence"][k].get("reason", "") for k in why if k in s["evidence"]), ""
        )
        item = items.setdefault(
            s["pid"],
            public_item(s),
        )
        item["dates"].append(date)

    def key(d):
        return (-details[d["id"]]["score"], d["start"], d["id"])

    for item in items.values():
        item["dates"].sort(key=key)
    ranked = sorted(items.values(), key=lambda i: (*key(i["dates"][0])[:2], i["pid"]))
    codes = {code for v in result.excluded.values() for code in v}
    if not ranked and expired_feed(snapshot):
        message = "Расписание устарело. Пока можно посмотреть афишу без выбора даты."
    elif codes & {"budget", "price_unverified"}:
        message = "Не удалось подтвердить цену в пределах бюджета. Попробуйте изменить сумму или даты."
    elif "dates" in codes:
        message = "Подходящих показов на эти даты нет. Попробуйте расширить период."
    else:
        message = "Пока нет доступных показов для этого запроса. Измените условия или вернитесь позже."
    return RecommendationResult(
        ranked[:4], details, result.excluded, rules.pk, message if not ranked else ""
    )


def record_run(result, profile, snapshot, rules, preview, visitor=""):
    run = Run.objects.create(
        profile=asdict(profile),
        snapshot=asdict(snapshot),
        rules=rules,
        preview=preview,
        result=asdict(result),
        owner=visitor,
    )
    return str(run.pk)


@require_POST
def recommendations(request):
    refresh_if_due()
    try:
        profile = normalize_profile(json.loads(request.body))
    except (ValueError, TypeError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    snapshot = make_snapshot(timezone.now())
    rules = current_rules()
    result = recommend(profile, snapshot, rules)
    run_id = record_run(result, profile, snapshot, rules, False, owner(request))
    checks = ticket_checks(snapshot, profile, rules)[:2]
    include_preparations(result.public_items + checks)
    return JsonResponse(
        {"items": result.public_items, "run_id": run_id, "message": result.message, "check_items": checks}
    )

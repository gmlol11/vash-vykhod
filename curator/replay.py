from collections import Counter
from datetime import datetime, timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .access import can, desk
from .articles import safe_url
from .criteria import CODES
from .eligibility import Snapshot, make_snapshot
from .metrics import LABELS
from .models import RuleVersion, Run
from .profile import INTERESTS, MOTIVES, Profile, normalize_profile
from .ranking import current_rules, expired_feed, recommend, record_run
from .ticketland import feed_status


def replay(run_id, draft_rules=None):
    run = get_object_or_404(Run.objects.select_related("rules"), pk=run_id)
    if not run.snapshot:
        raise ValueError("Снимок удалён. Точный повтор недоступен.")
    return recommend(
        Profile(**run.profile), Snapshot(**run.snapshot), draft_rules or run.rules
    )


def preserves_items(saved, current):
    """New display fields are allowed. Every prior value and list position must match."""
    if isinstance(saved, dict) and isinstance(current, dict):
        return all(k in current and preserves_items(v, current[k]) for k, v in saved.items())
    if isinstance(saved, list) and isinstance(current, list):
        return len(saved) == len(current) and all(preserves_items(a, b) for a, b in zip(saved, current))
    return saved == current


def details(items, scores, weights):
    for item in items:
        date = item["dates"][0]
        row = scores[date["id"]]
        evidence = []
        for key in row["why"]:
            fact = row["evidence"].get(key, {})
            source = fact.get("source", "")
            evidence.append(dict(label=CODES.get(key, "Интерес" if key == "interest" else "Мотив"),
                                 points=weights[key if key in ("interest", "motive") else "group"],
                                 reason=fact.get("reason"), preliminary=fact.get("preview"),
                                 source=source, link=safe_url(source)))
        yield dict(item=item, score=row["score"], date=date, start=datetime.fromisoformat(date["start"]),
                   evidence=evidence)


def describe(profile):
    tags = [CODES.get(profile.get("company"), "")]
    for key, names in (("signals", CODES), ("motives", MOTIVES), ("interests", INTERESTS)):
        tags.extend(names.get(v, "") for v in profile.get(key, []))
    return " · ".join(filter(None, tags))


def exclusions(run, query):
    errors = run.result["excluded"]
    counts = Counter(k for codes in errors.values() for k in codes)
    reason, q = query.get("cause"), query.get("q", "").strip().casefold().replace("ё", "е")
    rows = []
    for s in run.snapshot["shows"]:
        codes = errors.get(s["id"])
        if not codes or (reason and reason not in codes):
            continue
        if q and q not in f"{s['pid']} {s['title']} {s['theatre']}".casefold().replace("ё", "е"):
            continue
        rows.append((s["pid"], s["title"] or s["pid"], datetime.fromisoformat(s["start"]),
                     ", ".join(LABELS.get(k, k) for k in codes), s["theatre"]))
    at = datetime.fromisoformat(run.snapshot["at"])
    rows.sort(key=lambda row: (row[2] <= at, row[2]))
    return Paginator(rows, 20).get_page(query.get("page")), [
        (k, LABELS.get(k, k), n) for k, n in counts.most_common()]


def check_now(request, profile, live):
    snapshot = make_snapshot(timezone.now())
    result = recommend(profile, snapshot, live)
    run_id = record_run(result, profile, snapshot, live, True)
    request.session["new_preview"] = run_id
    return redirect(f"{request.path}?run={run_id}#result")


@desk()
def panel(request):
    live = current_rules()
    f = request.POST
    run_id = f.get("run") if request.method == "POST" else request.GET.get("run")
    source = f if request.method == "POST" else request.GET
    context = dict(
        live=live, feed=feed_status(),
        weights=live.weights,
        values={**f.dict(), "motives": f.getlist("motives"), "interests": f.getlist("interests")},
        versions=RuleVersion.objects.exclude(pk=live.pk).order_by("-pk")[:20],
        interests=INTERESTS, motives=MOTIVES,
        publisher=can(request.user, "publish"),
        runs=Run.objects.only("pk", "at", "preview", "profile", "rules_id")
        .order_by("-at")[:30],
    )
    for recent in context["runs"]:
        recent.summary = describe(recent.profile)
    try:
        weights = {k: int(source.get(k, v)) for k, v in live.weights.items()}
        context["weights"] = weights
        if not all(0 <= w <= 10 for w in weights.values()):
            raise ValueError("Вес должен быть от 0 до 10")
        if f.get("action") in ("publish", "rollback"):
            if not can(request.user, "publish"):
                raise PermissionDenied
            if f["action"] == "publish" and (
                not f.get("confirmed") or request.session.get("rules_compared") != [run_id, live.pk, weights]
            ):
                raise ValueError("Сравните выбранные веса с действующими перед публикацией.")
            if f["action"] == "rollback":
                weights = get_object_or_404(RuleVersion, pk=int(f.get("version", ""))).weights
            with transaction.atomic():
                RuleVersion.objects.select_for_update().get(pk=live.pk)
                if f.get("base", str(live.pk)) != str(current_rules().pk):
                    context["error"] = "Уже опубликована другая версия. Обновите страницу перед сохранением."
                    return render(request, "replay.html", context, status=409)
                updated = RuleVersion.objects.create(weights=weights, actor=request.user)
            messages.success(request, f"Действует версия правил № {updated.pk}.")
            return redirect(request.path)
        if run_id:
            run = get_object_or_404(Run.objects.select_related("rules"), pk=run_id)
            if f.get("action") == "refresh":
                return check_now(request, Profile(**run.profile), live)
            if not run.snapshot:
                raise ValueError("Снимок удалён. Точный повтор недоступен.")
            original = recommend(Profile(**run.profile), Snapshot(**run.snapshot), run.rules)
        elif request.method == "POST":
            payload = {
                "seats": 2,
                "budget_rub": 10000,
                "budget_unit": "party",
                "end": str(timezone.localdate() + timedelta(days=14)),
            }
            if f.get("profile") == "A":
                payload.update(
                    company="mother_daughter", register="classic", motives=["feel"]
                )
            elif f.get("profile") == "B":
                payload.update(register="modern", interests=["space"])
            else:
                payload = context["values"]
            profile = normalize_profile(payload)
            return check_now(request, profile, live)
        if run_id:
            if not f.get("profile"):
                signals = run.profile.get("signals", [])
                register = "classic" if "classic" in signals else "modern" if "avant" in signals else ""
                context["values"] = {**run.profile, "register": register, "profile": "manual"}
            trial = original if weights == run.rules.weights else recommend(
                Profile(**run.profile), Snapshot(**run.snapshot), RuleVersion(weights=weights)
            )
            rejected, causes = exclusions(run, request.GET)
            if f.get("action") == "compare" and context["publisher"] and weights != live.weights:
                active = original if run.rules_id == live.pk else recommend(
                    Profile(**run.profile), Snapshot(**run.snapshot), live
                )
                context["current_titles"] = [item["title"] for item in active.public_items]
                context["can_release"] = True
                request.session["rules_compared"] = [str(run.pk), live.pk, weights]
            filters = dict(run=run.pk, **weights)
            history = urlencode(filters)
            filters.update({k: request.GET[k] for k in ("q", "cause") if request.GET.get(k)})
            items = run.result["public_items"]
            same = (preserves_items(items, original.public_items)
                    and original.details == run.result["details"]
                    and original.excluded == run.result["excluded"])
            context.update(
                run=run,
                just_checked=request.method == "GET" and request.session.pop("new_preview", None) == str(run.pk),
                was_stale=expired_feed(Snapshot(**run.snapshot)),
                summary=describe(run.profile),
                rows=list(details(items, run.result["details"], run.rules.weights)),
                trial=list(details(trial.public_items, trial.details, weights)),
                trial_message=trial.message,
                back=request.path + "?" + history + "#result",
                excluded_back=request.path + "?" + urlencode({**filters, "page": rejected.number}) + "#excluded",
                causes=causes, excluded=len(run.result["excluded"]), query=urlencode(filters),
                weights=weights,
                rejected=rejected,
                total=run.snapshot["total"],
                shows=len(run.snapshot["shows"]),
                eligible=len(run.result["details"]),
                same=same,
                extra_fields=same and items != original.public_items,
                message_changed=run.result.get("message") != original.message,
                replay_message=original.message,
                trial_title="Сравнение весов" if trial is not original else "Повтор расчёта",
                comparing=trial is not original or not same,
            )
    except (ValidationError, ValueError, TypeError) as exc:
        context["error"] = (str(exc) if isinstance(exc, ValueError) and "А" <= str(exc)[:1] <= "Я"
                            else "Не удалось выполнить запрос. Проверьте даты, числа и ссылку на подбор.")
        return render(request, "replay.html", context, status=400)
    return render(request, "replay.html", context)

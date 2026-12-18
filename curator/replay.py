from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .access import can, desk
from .eligibility import Snapshot, make_snapshot
from .metrics import LABELS
from .models import RuleVersion, Run
from .profile import Profile, normalize_profile
from .ranking import REASONS, current_rules, recommend, record_run


def replay(run_id, draft_rules=None):
    run = get_object_or_404(Run.objects.select_related("rules"), pk=run_id)
    if not run.snapshot:
        raise ValueError("Снимок удалён. Точный повтор недоступен.")
    return recommend(
        Profile(**run.profile), Snapshot(**run.snapshot), draft_rules or run.rules
    )


def details(result):
    for item in result.public_items:
        sid = item["dates"][0]["id"]
        row = result.details[sid]
        yield dict(
            item=item,
            score=row["score"],
            date=item["dates"][0],
            why=[
                REASONS.get(k, "Интерес" if k == "interest" else "Мотив")
                for k in row["why"]
            ],
            evidence=row["evidence"].values(),
        )


@desk()
def panel(request):
    live = current_rules()
    f = request.POST
    run_id = f.get("run") or request.GET.get("run")
    context = dict(
        live=live,
        versions=RuleVersion.objects.order_by("-pk")[:20],
        publisher=can(request.user, "publish"),
        runs=Run.objects.select_related("rules")
        .defer("snapshot", "result")
        .order_by("-at")[:30],
    )
    try:
        weights = {k: int(f.get(k, v)) for k, v in live.weights.items()}
        if not all(0 <= w <= 10 for w in weights.values()):
            raise ValueError("Вес должен быть от 0 до 10")
        if f.get("action") in ("publish", "rollback"):
            if not can(request.user, "publish"):
                raise PermissionDenied
            if f["action"] == "rollback":
                weights = get_object_or_404(RuleVersion, pk=int(f["version"])).weights
            RuleVersion.objects.create(weights=weights, actor=request.user)
            return redirect(request.path)
        if run_id:
            run = get_object_or_404(Run, pk=run_id)
            original = replay(run_id)
        elif request.method == "POST":
            now = timezone.now()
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
                payload = {
                    **f.dict(),
                    "motives": f.getlist("motives"),
                    "interests": f.getlist("interests"),
                }
            profile = normalize_profile(payload)
            snapshot = make_snapshot(now)
            original = recommend(profile, snapshot, live)
            run_id = record_run(original, profile, snapshot, live, True)
            run = Run.objects.get(pk=run_id)
        if run_id:
            trial = replay(run_id, RuleVersion(weights=weights))
            rejected = [
                (
                    s["pid"],
                    s["title"] or s["pid"],
                    s["start"],
                    ", ".join(LABELS[k] for k in original.excluded[s["id"]]),
                )
                for s in run.snapshot["shows"]
                if s["id"] in original.excluded
            ]
            context.update(
                run=run,
                rows=list(details(original)),
                trial=list(details(trial)),
                weights=weights,
                rejected=rejected,
                total=run.snapshot["total"],
                shows=len(run.snapshot["shows"]),
                eligible=len(original.details),
                same=original.public_items == run.result["public_items"],
            )
    except (ValueError, TypeError) as exc:
        return HttpResponseBadRequest(str(exc))
    return render(request, "replay.html", context)

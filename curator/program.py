import json
from dataclasses import replace
from datetime import datetime, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .card import Conflict
from .eligibility import eligible, make_snapshot
from .models import Event, Program, Run, Show
from .profile import Profile
from .ranking import category_fields, matched_category, owner, points, recommend


def track_event(run_id, kind, show_id):
    Event.objects.get_or_create(run_id=run_id, kind=kind, show_id=show_id)


def conflict(a, b):
    if a["work"] == b["work"]:
        return True
    x, y = sorted([a, b], key=lambda s: s["start"])
    first = datetime.fromisoformat(x["start"])
    second = datetime.fromisoformat(y["start"])
    return (
        first.date() == second.date()
        or first + timedelta(minutes=x["minutes"] or 0) > second
    )


def choices(program, profile, snapshot):
    selected = [s for s in snapshot.shows if s["id"] in program.chosen]
    original = {s["id"]: s["start"] for s in program.run.snapshot["shows"]}
    snapshot.shows = [
        s for s in snapshot.shows
        if original.get(s["id"]) == s["start"] and not any(conflict(s, t) for t in selected)
    ]
    return recommend(replace(profile, catalog_pids=()), snapshot, program.run.rules)


def suggest_additions(program, profile):
    return choices(program, profile, make_snapshot(timezone.now()))


def categories(items):
    return {d["id"]: d.get("category", "") for item in items for d in item["dates"]}


def program_category(program, key):
    if key in program.categories:
        return program.categories[key]
    # Programs saved before category publication keep their original recommendation reasons.
    profile = Profile(**program.run.profile)
    why = program.run.result.get("details", {}).get(key, {}).get("why")
    if why is None:
        show = next((s for s in program.run.snapshot["shows"] if s["id"] == key), None)
        why = points(profile, show, program.run.rules.weights)[1] if show else []
    return matched_category(profile, why)


@transaction.atomic
def save_program(owner, run_id, chosen, additions, preview=False):
    if (
        not isinstance(chosen, list)
        or not isinstance(additions, list)
        or len(chosen) not in [1, 2]
        or len(additions) > 2
    ):
        raise ValueError("Выберите один или два вечера")
    ids = chosen + additions
    if not all(isinstance(s, str) and s.isdigit() and len(s) <= 15 for s in ids):
        raise ValueError("Проверьте даты")
    run = get_object_or_404(
        Run.objects.select_for_update(), pk=run_id, owner=owner, preview=False
    )
    initial = categories(run.result["public_items"])
    if not set(chosen) <= initial.keys():
        raise Conflict
    list(Show.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
    profile = Profile(**run.profile)
    snapshot = make_snapshot(timezone.now())
    valid = {s["id"]: s for s in eligible(profile, snapshot).matches}
    original = {s["id"]: s for s in run.snapshot["shows"]}
    for index, key in enumerate(ids):
        if (
            key not in valid
            or key not in original
            or valid[key]["start"] != original[key]["start"]
            or any(conflict(valid[key], valid[k]) for k in ids[:index])
        ):
            raise Conflict
    program = Program(owner=owner, chosen=chosen, additions=additions, run=run)
    options = choices(program, profile, snapshot).public_items
    extras = categories(options)
    if preview:
        run.result["addition_categories"] = extras
        run.save(update_fields=["result"])
        return options
    if not set(additions) <= extras.keys():
        raise Conflict
    extras.update(run.result.get("addition_categories", {}))
    selected = {k: initial[k] for k in chosen} | {k: extras[k] for k in additions}
    program, _ = Program.objects.update_or_create(
        owner=owner, defaults={"run": run, "chosen": chosen, "additions": additions, "categories": selected}
    )
    for key in ids:
        track_event(run.pk, "chosen" if key in chosen else "addition", key)
    return program


def public_program(program):
    profile = Profile(**program.run.profile)
    current = {
        s["id"]: s for s in eligible(
            profile, make_snapshot(timezone.now(), program.chosen + program.additions)
        ).matches
    }
    old = {s["id"]: s for s in program.run.snapshot["shows"]}
    result = {
        "chosen": program.chosen,
        "additions": program.additions,
        "unavailable": [],
        "shows": [],
    }
    for key in program.chosen + program.additions:
        s = old[key]
        available = key in current and s["start"] == current[key]["start"]
        if not available:
            result["unavailable"].append(key)
        result["shows"].append(
            {
                "id": key,
                "title": s["title"],
                "theatre": s["theatre"],
                "poster": s.get("poster", ""),
                "low": current[key]["low"] if available else None,
                "minutes": s.get("minutes"),
                "start": s["start"],
                "url": current[key]["url"] if available else "",
                **category_fields(program_category(program, key)),
                "depth": profile.depth,
                "interests": profile.interests,
            }
        )
    return result


@require_http_methods(["GET", "POST"])
def program_api(request):
    visitor = owner(request)
    try:
        if request.method == "POST":
            f = json.loads(request.body)
            preview = f.get("preview") is True
            response = save_program(
                visitor, f["run_id"], f["chosen"], f.get("additions", []), preview
            )
            if preview:
                return JsonResponse({"items": response})
            program = response
        else:
            if request.GET.get("optional") == "1":
                program = Program.objects.filter(owner=visitor).first()
                if program is None:
                    return JsonResponse({"shows": [], "unavailable": []})
            else:
                program = get_object_or_404(Program, owner=visitor)
        return JsonResponse(public_program(program))
    except (ValueError, TypeError, KeyError, AttributeError, ValidationError):
        return JsonResponse(
            {"error": "Проверьте выбор и идентификатор подбора"}, status=400
        )
    except Conflict:
        return JsonResponse(
            {
                "error": "Показы пересекаются, повторяют пьесу или недоступны. Выберите другие даты."
            },
            status=409,
        )

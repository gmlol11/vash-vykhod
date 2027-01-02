import json

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from .access import can, desk
from .card import Conflict
from .catalog import back, filter_error, select_catalog
from .criteria import CODES, STATES
from .models import Assessment, Change, Production


def values(a):
    return {"decision": a.decision, "published": a.published, "revision": a.revision}


def save_batch(rows, old, user, kind):
    Assessment.objects.bulk_update(rows, ["decision", "published", "revision"])
    op = Change.objects.create(
        actor=user, kind=kind, before=old, after={str(a.pk): values(a) for a in rows}
    )
    for pid in {a.production_id for a in rows}:
        part = {str(a.pk) for a in rows if a.production_id == pid}
        Change.objects.create(
            production_id=pid,
            actor=user,
            kind="marks",
            reason=f"Критерии · {op.pk}",
            before={k: old[k] for k in part},
            after={k: op.after[k] for k in part},
        )
    return op.pk


def validate_themes(rows, pids):
    for pid in pids:
        for field in ("published", "decision"):
            if (
                sum(
                    getattr(rows[pid, k], field).get("status") == "Да"
                    for k in ("classic", "avant")
                )
                > 1
            ):
                raise Conflict


@transaction.atomic
def apply_assessments(changes, actor):
    if not can(actor, "edit"):
        raise PermissionDenied
    if not isinstance(changes, list) or not 1 <= len(changes) <= 300:
        raise ValueError("Выберите от одной до 300 ячеек")
    pids = {c["pid"] for c in changes}
    rows = {
        (a.production_id, a.criterion_id): a
        for a in Assessment.objects.select_for_update()
        .filter(production_id__in=pids)
        .order_by("pk")
    }
    touched = []
    old = {}
    for c in changes:
        a = rows[c["pid"], c["code"]]
        if a.revision != c["revision"] or str(a.pk) in old:
            raise Conflict
        old[str(a.pk)] = values(a)
        data = {
            k: str(c.get(k, "")).strip()
            for k in ["status", "reason", "source", "artist"]
        }
        data.update(award=c.get("award") is True, sole=c.get("sole") is True)
        status = data["status"]
        if (
            status not in STATES
            or (status != "Н/д" and not data["reason"])
            or (status == "Да" and not data["source"])
        ):
            raise ValueError("Проверьте решение, основание и источник")
        if status == "Да" and (
            (a.criterion_id == "mask" and not data["award"])
            or (a.criterion_id == "star" and not (data["artist"] and data["sole"]))
        ):
            raise ValueError(
                "Подтвердите награду постановки или единственного исполнителя"
            )
        a.decision = data
        if c.get("publish"):
            if not can(actor, "publish"):
                raise PermissionDenied
            a.published = data
        a.revision += 1
        touched.append(a)
    validate_themes(rows, pids)
    return save_batch(touched, old, actor, "matrix")


@transaction.atomic
def undo_batch(op, actor, pid=None, *, cells=None):
    if not can(actor, "edit"):
        raise PermissionDenied
    if type(op) is not int or not 0 < op < 2**63:
        raise ValueError("Проверьте номер операции")
    record = Change.objects.get(pk=op, kind="matrix", actor=actor)
    if cells is None and len(record.after) == 1:
        cells = list(record.after)
    if (not isinstance(cells, list) or not 1 <= len(cells) <= 300
            or not all(isinstance(k, str) and k in record.after for k in cells)
            or len(set(cells)) != len(cells)):
        raise ValueError("Выберите конкретные оценки для отмены")
    expected = {key: record.after[key] for key in cells}
    pids = set(
        Assessment.objects.filter(pk__in=expected).values_list(
            "production_id", flat=True
        )
    )
    if pid and pids != {pid}:
        raise ValueError("Выберите оценки только этой постановки")
    all_rows = {
        (a.production_id, a.criterion_id): a
        for a in Assessment.objects.select_for_update()
        .filter(production_id__in=pids)
        .order_by("pk")
    }
    rows = [a for a in all_rows.values() if str(a.pk) in expected]
    old = {str(a.pk): values(a) for a in rows}
    if old != expected:
        raise Conflict
    for a in rows:
        prev = record.before[str(a.pk)]
        if a.published != prev["published"] and not can(actor, "publish"):
            raise PermissionDenied
        a.decision, a.published = prev["decision"], prev["published"]
        a.revision += 1
    validate_themes(all_rows, pids)
    return save_batch(rows, old, actor, "undone")


def published_codes(pid, show):
    rows = (
        show.production.assessments.all()
        if show and show.production_id == pid
        else Assessment.objects.filter(production_id=pid)
    )
    return {
        a.criterion_id
        for a in rows
        if a.published.get("status") == "Да"
        and (
            a.criterion_id != "star"
            or (
                show
                and show.cast
                and a.published.get("sole")
                and show.cast == a.published.get("artist")
            )
        )
    }


def undo_options(page, actor):
    """Offer only my edits that are still current on the visible page."""
    cells = {str(a.pk): (p, a) for p in page for _, a in p.cells if a.revision}
    if not cells or not can(actor, "edit"):
        return []
    publisher = can(actor, "publish")
    edits = Change.objects.filter(
        kind="matrix", actor=actor, after__has_any_keys=list(cells)
    ).order_by("-pk").only("pk", "at", "before", "after")
    options = []
    for edit in edits.iterator():
        for key in cells.keys() & edit.after.keys():
            p, a = cells[key]
            if values(a) != edit.after[key]:
                continue
            prev = edit.before[key]
            public = a.published != prev["published"]
            if public and not publisher:
                continue
            a.undo_id = edit.pk
            options.append(dict(
                edit=edit, p=p, a=a, previous=prev["decision"], public=public,
                published=prev["published"].get("status", "нет решения"),
            ))
    return sorted(options, key=lambda x: (-x["edit"].pk, x["p"].pk, x["a"].pk))


@desk()
def matrix(request):
    pid = request.GET.get("pid")
    if request.method == "POST":
        try:
            body = json.loads(request.body)
            if not isinstance(body, dict):
                raise ValueError("Проверьте данные операции")
            if pid and "changes" in body and any(c["pid"] != pid for c in body["changes"]):
                raise ValueError("В карточке можно изменить только одну постановку.")
            op = (
                undo_batch(body["undo"], request.user, pid, cells=body.get("cells"))
                if "undo" in body
                else apply_assessments(body["changes"], request.user)
            )
            messages.success(request, "Выбранные оценки восстановлены." if "undo" in body else
                             f"Сохранено оценок · {len(body['changes'])}")
            return JsonResponse({"operation": op})
        except Conflict:
            return JsonResponse(
                {
                    "error": "Изменилась версия или выбраны обе трактовки. Проверьте ячейки."
                },
                status=409,
            )
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            Change.DoesNotExist,
        ) as exc:
            return JsonResponse(
                {
                    "error": str(exc)
                    if isinstance(exc, ValueError)
                    else "Проверьте данные операции"
                },
                status=400,
            )
    params = request.GET.copy()
    if pid and Production.objects.filter(pk=pid, archived=True).exists():
        params["archive"] = "1"
    qs = select_catalog(params, timezone.now()).prefetch_related("assessments__criterion")
    if pid:
        qs = qs.filter(pk=pid)
    focus = params.get("focus") if not pid and params.get("focus") in CODES else ""
    criteria = {"criterion_id": focus} if focus else {}
    mark = params.get("mark") or (params.get("view") if params.get("view") in STATES else "")
    if mark:
        criteria.update(proposed=mark, decision={})
    elif params.get("view") == "suggested":
        criteria.update(proposed="Да")
    elif params.get("view") == "approved":
        criteria.update(published__status="Да")
    matching_cells = None
    if "proposed" in criteria or "published__status" in criteria:
        selected = Assessment.objects.filter(**criteria)
        qs = qs.filter(pk__in=selected.values("production_id"))
        matching_cells = selected.filter(production__in=qs).count()
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    for p in page:
        cells = {a.criterion_id: a for a in p.assessments.all()}
        p.cells = [(k, cells[k]) for k in ((focus,) if focus else CODES) if k in cells]
    params.pop("page", None)
    return render(
        request,
        "matrix.html",
        dict(
            page=page,
            back=back(request),
            codes=CODES,
            states=STATES,
            focus=focus, mark=mark,
            focus_label=CODES.get(focus),
            keep=[(k, v) for k, values in params.lists() if k not in ("q", "focus", "mark", "view") for v in values],
            matching_cells=matching_cells,
            error=filter_error(params),
            query=params.urlencode(),
            publisher=can(request.user, "publish"),
            undo_rows=undo_options(page, request.user),
        ),
    )

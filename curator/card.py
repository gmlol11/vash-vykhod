from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render

from .access import can, desk
from .catalog import back, number
from .catalog_import import instant, source_show
from .models import Change, Production, Show, SourceLink

FIELDS = ["title", "stage", "minutes", "age", "age_check", "details", "published"]
EXTRA = {
    "official": "Проверенная ссылка театра",
    "director": "Режиссёр",
    "cast": "Состав",
    "genre": "Жанр",
    "style": "Трактовка",
    "synopsis": "Описание",
    "fact": "Проверенная деталь",
    "evidence": "Источник",
    "photo_rights": "Права на фото",
    "note": "Личная заметка",
}


class Conflict(Exception):
    pass


def snapshot(p):
    return {f: getattr(p, f) for f in FIELDS}


def log(p, user, kind, old, new, reason):
    p.revision += 1
    p.save()
    Change.objects.create(
        production=p, actor=user, kind=kind, before=old, after=new, reason=reason
    )


@transaction.atomic
def edit_card(pid, patch, revision, actor):
    publish = patch.get("action") == "publish"
    if not can(actor, "publish" if publish else "edit"):
        raise PermissionDenied
    p = get_object_or_404(Production.objects.select_for_update(), pk=pid)
    if revision != p.revision:
        raise Conflict
    old = snapshot(p)
    reason = patch.get("reason", "").strip()
    if not reason:
        raise ValueError("Нужна причина правки")
    for k in ("title", "stage"):
        if k in patch:
            setattr(p, k, patch[k].strip())
    if not p.title:
        raise ValueError("Укажите название")
    for k, limit in [("minutes", 1440), ("age", 99)]:
        if k in patch:
            v = number(patch[k], limit)
            if patch[k] and (v is None or k == "minutes" and not v):
                raise ValueError("Проверьте возраст и длительность")
            setattr(p, k, v)
    p.details = {**p.details, **{k: patch[k].strip() for k in EXTRA if k in patch}}
    for key in ["interests", "motives"]:
        if key in patch:
            p.details[key] = [x.strip() for x in patch[key].split(",") if x.strip()]
    if patch.get("resolve") and p.age is not None:
        p.age_check = "Проверено"
    if publish:
        if p.age_check == "Расхождение":
            raise ValueError("Сверьте возраст")
        p.published = {k: getattr(p, k) for k in FIELDS[:4]}
        p.published.update(
            {
                k: v
                for k, v in p.details.items()
                if k in [*EXTRA, "interests", "motives"]
                and k not in ["note", "photo_rights", "evidence"]
            }
        )
    log(p, actor, "card", old, snapshot(p), reason)
    return p


def link_fields(link):
    return {"confirmed": link.confirmed, "status": link.status}


@transaction.atomic
def decide_link(pid, candidate_id, accept, actor, revision=None):
    if not can(actor, "publish"):
        raise PermissionDenied
    p = get_object_or_404(Production.objects.select_for_update(), pk=pid)
    if revision is not None and revision != p.revision:
        raise Conflict
    link = get_object_or_404(SourceLink, pk=candidate_id, production=p)
    old = link_fields(link)
    if accept:
        if (
            not link.event_id
            or SourceLink.objects.filter(event_id=link.event_id, confirmed=True)
            .exclude(pk=link.pk)
            .exists()
        ):
            raise ValueError("Событие отсутствует или уже связано")
        for raw in link.data.get("performances", []):
            s = source_show(pid, raw, instant(p.raw["asOf"]), None)
            if (
                Show.objects.filter(external_id=s.external_id)
                .exclude(production=p)
                .exists()
            ):
                raise ValueError("Показ принадлежит другой постановке")
            if not p.shows.filter(external_id=s.external_id).exists():
                s.save()
    link.confirmed = accept
    link.status = ("XML" if p.shows.exists() else "Карточка") if accept else "Отклонено"
    link.save()
    log(p, actor, "link", old, link_fields(link), "Сверка Ticketland")
    return link


@transaction.atomic
def undo(pid, revision, actor):
    if not can(actor, "publish"):
        raise PermissionDenied
    p = get_object_or_404(Production.objects.select_for_update(), pk=pid)
    if p.revision != revision:
        raise Conflict
    last = p.changes.filter(kind__in=["card", "link"]).order_by("-pk").first()
    if not last:
        raise ValueError("Нет версии для возврата")
    target = p.link if last.kind == "link" else p
    if (link_fields(target) if last.kind == "link" else snapshot(p)) != last.after:
        raise Conflict
    for k, v in last.before.items():
        setattr(target, k, v)
    target.save()
    log(p, actor, last.kind, last.after, last.before, "Возврат предыдущей версии")


@desk()
def card(request, pid):
    error = ""
    if request.method == "POST":
        f = request.POST
        rev = number(f.get("revision"))
        if rev is None:
            return HttpResponseBadRequest()
        action = f.get("action")
        try:
            if action == "undo":
                undo(pid, rev, request.user)
            elif action in ["accept", "reject"]:
                decide_link(
                    pid,
                    number(f.get("candidate")),
                    action == "accept",
                    request.user,
                    rev,
                )
            else:
                edit_card(pid, f, rev, request.user)
            return redirect(request.get_full_path())
        except Conflict:
            error = "Карточка изменилась. Ниже актуальная версия. Ваши значения показаны для сравнения."
        except ValueError as exc:
            error = str(exc)
    p = get_object_or_404(Production, pk=pid)
    return render(
        request,
        "card.html",
        dict(
            p=p,
            back=back(request),
            error=error,
            attempted={
                k: v for k, v in request.POST.items() if k in EXTRA or k in FIELDS[:4]
            },
            extras=[(k, v, p.details.get(k, "")) for k, v in EXTRA.items()],
            publisher=can(request.user, "publish"),
            shows=p.shows.order_by("start"),
            history=p.changes.order_by("-pk")[:40],
        ),
        status=409 if error else 200,
    )


from django.http import HttpResponse
from django.views.decorators.http import require_POST


@desk("publish")
@require_POST
@transaction.atomic
def update_cast(request, pid):
    p = get_object_or_404(Production.objects.select_for_update(), pk=pid)
    f = request.POST
    if number(f.get("revision")) != p.revision:
        return HttpResponse(
            "Карточка уже изменилась. Откройте свежую версию.", status=409
        )
    show = get_object_or_404(
        Show.objects.select_for_update(), production=p, pk=number(f.get("show"))
    )
    if not f.get("reason", "").strip():
        return HttpResponseBadRequest("Нужен источник сведений о составе")
    old = {"show": show.pk, "artist": show.cast}
    show.cast = f.get("artist", "").strip()
    show.save(update_fields=["cast"])
    if old["artist"] != show.cast and p.versions.exists():
        p.prep_status = "На проверке"
    log(
        p,
        request.user,
        "cast",
        old,
        {"show": show.pk, "artist": show.cast},
        f["reason"],
    )
    return redirect(f"/desk/catalog/{pid}/#shows")

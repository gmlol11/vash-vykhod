from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render

from .access import can, desk
from .articles import safe_url
from .catalog import back, number, with_prep_status
from .catalog_import import instant, source_show
from .models import Change, Production, Show, SourceLink
from .profile import INTERESTS, MOTIVES

TRAITS = {"interests": ("Интересы", INTERESTS), "motives": ("Мотивы", MOTIVES)}


def trait_values(patch, key, details):
    if "traits" in patch:
        return list(dict.fromkeys(patch.getlist(key)))
    if key in patch:
        return [v.strip() for v in patch[key].split(",") if v.strip()]
    return details.get(key, [])


class InvalidField(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field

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
        raise InvalidField("reason", "Укажите причину изменения")
    for k in ("title", "stage"):
        if k in patch:
            setattr(p, k, patch[k].strip())
    if not p.title:
        raise InvalidField("title", "Укажите название спектакля")
    for k, limit in [("minutes", 1440), ("age", 99)]:
        if k in patch:
            v = number(patch[k], limit)
            if patch[k] and (v is None or k == "minutes" and not v):
                raise InvalidField(k, "Допустимый возраст от 0 до 99 лет" if k == "age"
                                   else "Укажите от 1 до 1440 минут")
            setattr(p, k, v)
    p.details = {**p.details, **{k: patch[k].strip() for k in EXTRA if k in patch}}
    for key, (label, options) in TRAITS.items():
        if key in patch or "traits" in patch:
            values = trait_values(patch, key, p.details)
            if set(values).difference(options, p.details.get(key, [])):
                raise InvalidField(key, f"Выберите значения из списка «{label}»")
            p.details[key] = values
    if patch.get("resolve") and p.age is not None:
        p.age_check = "Проверено"
    review = p.details.get("age_review")
    if review and p.age != review.get("minimum"):
        p.details.pop("age_review")
        review = None
        if not patch.get("resolve") or p.age is None:
            p.age_check = "Расхождение"
    if publish:
        if p.age_check == "Расхождение":
            raise InvalidField("age", "Сверьте возраст с театром и подтвердите проверку")
        p.published = {k: getattr(p, k) for k in FIELDS[:4]}
        if review and review.get("note"):
            p.published["age_note"] = review["note"]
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
    field = ""
    conflict = False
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
            conflict = True
            error = "Постановку уже изменили. Ваш ввод сохранён на экране. Сравните с новой версией."
        except ValueError as exc:
            error = str(exc)
            field = getattr(exc, "field", "")
    p = get_object_or_404(with_prep_status(Production.objects.select_related("theatre", "link", "work")), pk=pid)
    review_url = (p.details.get("age_review") or p.details.get("schedule_review") or {}).get("url")
    submitted = request.POST if error and request.POST.get("action") not in ("undo", "accept", "reject") else {}
    values = {k: submitted.get(k, getattr(p, k)) for k in FIELDS[:4]}
    traits = []
    for key, (label, options) in TRAITS.items():
        chosen = trait_values(submitted, key, p.details)
        tags = [(code, name, code in chosen) for code, name in options.items()]
        tags.extend((code, f"Ранее записано · {code}", code in chosen)
                    for code in p.details.get(key, []) if code not in options)
        traits.append((key, label, tags))
    return render(
        request,
        "card.html",
        dict(
            p=p,
            back=back(request),
            official=review_url if safe_url(review_url) else "",
            error=error,
            values=values, traits=traits, field=field, conflict=conflict, submitted=submitted,
            extras=[(k, v, submitted.get(k, p.details.get(k, ""))) for k, v in EXTRA.items()],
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

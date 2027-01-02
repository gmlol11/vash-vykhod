import json
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .access import can, desk
from .articles import FORMATS, is_ticketland_url, safe_url
from .catalog import attach_readiness, back, number, with_prep_status
from .catalog_import import instant, source_show
from .models import Change, Production, Show, SourceLink
from .profile import INTERESTS, MOTIVES
from .ticketland import fresh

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
PUBLIC_DETAILS = (EXTRA.keys() | TRAITS.keys()) - {"note", "photo_rights", "evidence"}


def editable_details(p):
    # При импорте жанр и интересы могли попасть только в опубликованную карточку.
    return {k: v for k, v in p.published.items() if k in PUBLIC_DETAILS} | p.details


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
    p.details = editable_details(p) | {k: patch[k].strip() for k in EXTRA if k in patch}
    if "official" in patch and p.details["official"] and not safe_url(p.details["official"]):
        raise InvalidField("official", "Укажите полную ссылку театра с https://")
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
        retained = {k: p.published[k] for k in ("poster", "stage_preview") if k in p.published}
        if patch.get("category_prep") == "on":
            retained["stage_preview"] = True
        p.published = retained | {k: getattr(p, k) for k in FIELDS[:4]}
        if review and review.get("note"):
            p.published["age_note"] = review["note"]
        p.published.update({k: v for k, v in p.details.items() if k in PUBLIC_DETAILS})
    log(p, actor, "card", old, snapshot(p), reason)
    return p


def link_fields(link):
    return {"confirmed": link.confirmed, "status": link.status}


@transaction.atomic
def decide_link(pid, candidate_id, accept, actor, revision=None, *, page_only=False):
    if not can(actor, "publish"):
        raise PermissionDenied
    p = get_object_or_404(Production.objects.select_for_update(), pk=pid)
    if revision is not None and revision != p.revision:
        raise Conflict
    link = get_object_or_404(SourceLink, pk=candidate_id, production=p)
    old = link_fields(link)
    if page_only and (accept or link.confirmed or link.event_id or not is_ticketland_url(link.data.get("url"))):
        raise ValueError("Нельзя подтвердить страницу. Проверьте адрес и сведения о событии.")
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
    link.status = "Карточка" if page_only else "Отклонено"
    if accept:
        link.status = "XML" if p.shows.exists() else "Карточка"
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


def card_history(p):
    kinds = {"card": "Карточка", "link": "Связь с Ticketland", "create": "Постановка создана",
             "archive": "Архив", "marks": "Критерии", "cast": "Состав", "draft": "Черновик",
             "publish": "Публикация", "guide": "Подготовка", "article": "Статья",
             "article_publish": "Публикация статьи", "article_review": "Вычитка"}
    for row in p.changes.select_related("actor").order_by("-pk")[:40]:
        row.label = kinds.get(row.kind, "Изменение")
        if row.kind in ("article", "guide", "article_publish", "article_review") and row.reason in FORMATS:
            row.reason = FORMATS[row.reason].label
        if isinstance(row.before, dict) and isinstance(row.after, dict):
            common = {k for k in row.before.keys() & row.after.keys() if row.before[k] == row.after[k]}
            row.before = {k: v for k, v in row.before.items() if k not in common}
            row.after = {k: v for k, v in row.after.items() if k not in common}
        row.previous = json.dumps(row.before, ensure_ascii=False, indent=2) if row.before else ""
        row.current = json.dumps(row.after, ensure_ascii=False, indent=2) if row.after else ""
        yield row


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
            elif action in ["accept", "reject", "page"]:
                decide_link(
                    pid,
                    number(f.get("candidate")),
                    action == "accept",
                    request.user,
                    rev,
                    page_only=action == "page",
                )
            else:
                edit_card(pid, f, rev, request.user)
            messages.success(request, {"publish": "Карточка опубликована.", "undo": "Предыдущая версия восстановлена.",
                                       "accept": "Связь с Ticketland подтверждена.",
                                       "page": "Страница подтверждена. Показов из выгрузки пока нет.",
                                       "reject": "Связь с Ticketland снята."}.get(action, "Правки сохранены в карточке."))
            return redirect(request.get_full_path())
        except Conflict:
            conflict = True
            error = "Постановку уже изменили. Ваш ввод сохранён на экране. Сравните с новой версией."
        except ValueError as exc:
            error = str(exc)
            field = getattr(exc, "field", "")
    p = get_object_or_404(with_prep_status(Production.objects.select_related("theatre", "link", "work")), pk=pid)
    review_url = (p.details.get("age_review") or p.details.get("schedule_review") or {}).get("url")
    submitted = request.POST if error and request.POST.get("action") not in ("undo", "accept", "reject", "page") else {}
    link = getattr(p, "link", None)
    seller = link.data.get("url") if link else None
    values = {k: submitted.get(k, getattr(p, k)) for k in FIELDS[:4]}
    details = editable_details(p)
    source_reviewed = None
    if p.raw.get("reviewNote") and details.get("note") and safe_url(details.get("evidence", "")):
        source_reviewed = p.changes.filter(
            kind="card", after__details__note=details["note"], after__details__evidence=details["evidence"]
        ).order_by("pk").values_list("at", flat=True).first()
    now = timezone.now()
    shows = list(p.shows.select_related("venue").order_by("start", "pk"))
    for show in shows:
        show.past = show.start <= now
        show.stale = not fresh(show, now)
    shows.sort(key=lambda s: (s.past, not s.active, -s.start.timestamp() if s.past else s.start.timestamp()))
    upcoming = [s for s in shows if s.active and link and link.confirmed and not s.past]
    attach_readiness([p], now)
    traits = []
    for key, (label, options) in TRAITS.items():
        chosen = trait_values(submitted, key, details)
        tags = [(code, name, code in chosen) for code, name in options.items()]
        tags.extend((code, f"Ранее записано · {code}", code in chosen)
                    for code in details.get(key, []) if code not in options)
        traits.append((key, label, tags))
    return render(
        request,
        "card.html",
        dict(
            p=p,
            back=back(request),
            source_reviewed=source_reviewed,
            official=review_url if safe_url(review_url) else "",
            seller=seller if is_ticketland_url(seller) else "",
            error=error,
            values=values, traits=traits, field=field, conflict=conflict, submitted=submitted,
            extras=[(k, v, submitted.get(k, details.get(k, ""))) for k, v in EXTRA.items()],
            publisher=can(request.user, "publish"),
            shows=shows,
            upcoming=len(upcoming),
            history=list(card_history(p)),
            previous=p.changes.filter(kind__in=["card", "link"]).order_by("-pk").first(),
        ),
        status=409 if error else 200,
    )


@desk("publish")
@require_POST
@transaction.atomic
def update_cast(request, pid):
    p = get_object_or_404(Production.objects.select_for_update(), pk=pid)
    f = request.POST
    show = get_object_or_404(
        Show.objects.select_for_update(), production=p, pk=number(f.get("show"))
    )
    origin = back(request)
    target = f"/desk/catalog/{pid}/?" + urlencode({"back": origin}) + f"#show-{show.pk}"
    conflict = number(f.get("revision")) != p.revision
    if conflict or not f.get("reason", "").strip():
        return render(request, "action_error.html", {
            "title": "Состав не сохранён", "target": target, "label": "Вернуться к показу",
            "error": ("Карточка уже изменилась. Сравните состав перед сохранением." if conflict
                      else "Укажите источник сведений о составе."),
            "p": p, "s": show, "publisher": True, "back": origin, "conflict": conflict,
        }, status=409 if conflict else 400)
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
        f["reason"].strip(),
    )
    messages.success(request, "Состав на выбранную дату сохранён.")
    return redirect(target)

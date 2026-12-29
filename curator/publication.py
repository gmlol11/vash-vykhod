from dataclasses import asdict, dataclass
from urllib.parse import urlencode

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .access import can, desk
from .articles import FORMATS
from .catalog import back
from .editor import BLOCKS
from .models import Change, Draft, Production, Publication, Show


def release(pid, blocks, actor):
    if not can(actor, "publish"):
        raise PermissionDenied
    p = get_object_or_404(Production.objects.select_for_update(), pk=pid)
    if not blocks:
        raise ValueError("Подготовка пуста")
    for block in blocks:
        if block["kind"] == "article" and block.get("article"):
            fmt = FORMATS[block["article"]["category"]]
            if not fmt.low <= len(block["text"].strip()) <= fmt.high:
                raise ValueError(f"Исправьте объём статьи. Нужно от {fmt.low} до {fmt.high} знаков.")
        if not block.get("source") or not p.sources.filter(pk=block["source"]).exists():
            raise ValueError("У каждого блока должен быть проверенный источник")
        if block["kind"] == "cast" and not (
            block.get("show")
            and block.get("artist")
            and p.shows.filter(pk=block["show"], cast=block["artist"]).exists()
        ):
            raise ValueError("Подтвердите состав на выбранную дату")
    v = Publication.objects.create(production=p, actor=actor, blocks=blocks)
    p.prep_status = "Опубликовано"
    p.save(update_fields=["prep_status"])
    Change.objects.create(
        production=p, actor=actor, kind="publish", reason=f"Подготовка № {v.pk}"
    )
    return v


@transaction.atomic
def publish(draft, actor):
    draft = Draft.objects.select_for_update().get(pk=draft.pk, revision=draft.revision)
    v = release(draft.production_id, draft.blocks, actor)
    draft.published = True
    draft.save(update_fields=["published"])
    return v


@transaction.atomic
def restore_publication(pid, version_id, actor):
    version = get_object_or_404(Publication, pk=version_id, production_id=pid)
    return release(pid, version.blocks, actor)


@desk("publish")
@require_POST
def release_view(request, pid):
    f = request.POST
    if not all(f.get(k) for k in ("facts", "rights", "spoilers")):
        return HttpResponseBadRequest("Нужна проверка фактов, прав и спойлеров")
    try:
        if f.get("version"):
            restore_publication(pid, int(f["version"]), request.user)
        else:
            publish(
                get_object_or_404(
                    Draft, production_id=pid, revision=int(f["revision"])
                ),
                request.user,
            )
    except (ValueError, KeyError, Draft.DoesNotExist) as exc:
        return HttpResponseBadRequest(str(exc))
    return redirect(f"/desk/prep/{pid}/?" + urlencode({"back": back(request)}))


@dataclass
class PublicPrep:
    status: str
    version: int | None
    blocks: list
    links: list
    title: str
    has_article: bool = False


def read_prep(show_id, depth, interests):
    show = get_object_or_404(
        Show.objects.select_related("production"),
        pk=show_id,
        production__archived=False,
    )
    p = show.production
    if not p.published:
        from django.http import Http404

        raise Http404
    v = p.versions.last()
    blocks = []
    links = []
    has_article = bool(v and any(b["kind"] == "article" for b in v.blocks))
    if v:
        for b in v.blocks:
            k = b["kind"]
            if depth == "short" and k not in ["intro", "watch"]:
                continue
            if k in ["acting", "music", "space"] and k not in interests:
                continue
            if k == "cast" and (
                not show.active
                or not show.production.link.confirmed
                or str(b["show"]) != str(show.pk)
                or b["artist"] != show.cast
            ):
                continue
            blocks.append({"label": BLOCKS[k], "text": b["text"]})
        if not blocks and not has_article and depth == "short":
            return read_prep(show_id, "full", interests)
    if not blocks and not has_article and p.published.get("official", "").startswith("https://"):
        links.append(p.published["official"])
    return PublicPrep(
        "ready" if blocks or has_article else "preparing",
        v.pk if v else None,
        blocks,
        links,
        p.published["title"],
        has_article,
    )


def prep_api(request, show_id):
    return JsonResponse(
        asdict(
            read_prep(
                show_id, request.GET.get("depth"), request.GET.getlist("interest")
            )
        )
    )


def public_page(request, show_id):
    from .models import Program
    from .program import track_event

    program = Program.objects.filter(owner=request.session.get("visitor")).first()
    if program and str(show_id) in program.chosen + program.additions:
        track_event(program.run_id, "opened", str(show_id))
    show = (
        Show.objects.select_related("production__theatre")
        .filter(pk=show_id, production__archived=False)
        .exclude(production__published={})
        .first()
    )
    return render(request, "visit.html", {
        "show": show,
        "card": show.production.published if show else {},
    })

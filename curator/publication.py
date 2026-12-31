from dataclasses import asdict, dataclass, field
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .access import can, desk
from .articles import FORMATS
from .catalog import back, number
from .editor import BLOCKS
from .guides import FIELDS
from .models import Change, Draft, Production, Program, Publication, Show
from .program import program_category, track_event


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
    target = f"/desk/prep/{pid}/?" + urlencode({"back": back(request)}) + "#publish-prep"

    def problem(message, status=400):
        return render(request, "action_error.html", {
            "title": "Подготовка не опубликована", "error": message, "target": target,
            "label": "Вернуться к публикации",
        }, status=status)

    if not all(f.get(k) for k in ("facts", "rights", "spoilers")):
        return problem("Нужна проверка фактов, прав и спойлеров.")
    revision = number(f.get("version") or f.get("revision"))
    if revision is None:
        return problem("Редакция не указана или устарела. Проверьте её в редакторе.")
    try:
        if f.get("version"):
            restore_publication(pid, revision, request.user)
        else:
            publish(Draft.objects.get(production_id=pid, revision=revision), request.user)
    except Draft.DoesNotExist:
        return problem("Черновик изменился. Проверьте новую редакцию перед публикацией.", 409)
    except Http404:
        return problem("Выбранная версия недоступна. Выберите другую версию.", 409)
    except ValueError as exc:
        return problem(str(exc))
    messages.success(request, "Общая подготовка опубликована.")
    return redirect(target)


@dataclass
class PublicPrep:
    status: str
    version: int | None
    blocks: list
    links: list
    title: str
    has_article: bool = False
    category: str = ""
    category_label: str = ""
    guide: list = field(default_factory=list)
    choices: list = field(default_factory=list)


def category_prep(p, category, depth, *, pinned=False):
    if not p.published.get("stage_preview"):
        return None
    snapshots = {code: data for code, data in
                 p.articles.exclude(published={}).values_list("category", "published")}
    if not snapshots:
        return None
    withheld = set(p.assessments.exclude(published={}).exclude(
        published__status="Да").values_list("criterion_id", flat=True))
    title = p.published["title"]
    if not category and len(snapshots) == 1:
        category = next(iter(snapshots))
    if category not in snapshots:
        if category and not pinned:
            raise Http404
        choices = [{"code": c, "label": "К просмотру" if c in withheld else FORMATS[c].label}
                   for c in sorted(snapshots)]
        return PublicPrep("unavailable" if category else "choose", None, [], [], title, choices=choices)
    snap = snapshots[category]
    angle = "" if category in withheld else FORMATS[category].label
    guide = [{"label": label, "text": snap["guide"][key]} for key, label in FIELDS.items()]
    blocks = [] if depth == "short" else [{"label": BLOCKS["article"], "text": snap["text"]}]
    return PublicPrep("ready", snap["revision"], blocks, [], title, True,
                      category, angle, guide)


def read_prep(show_id, depth, interests, category="", *, pinned=False):
    show = get_object_or_404(
        Show.objects.select_related("production"),
        pk=show_id,
        production__archived=False,
    )
    p = show.production
    if not p.published:
        raise Http404
    release = category_prep(p, category, depth, pinned=pinned)
    if release:
        return release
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


def selected_program(request, show_id):
    visitor = request.session.get("visitor")
    if visitor:
        program = Program.objects.filter(owner=visitor).first()
        if program and str(show_id) in program.chosen + program.additions:
            return program


def prep_api(request, show_id):
    program = selected_program(request, show_id)
    code = program_category(program, str(show_id)) if program else ""
    return JsonResponse(asdict(read_prep(show_id, request.GET.get("depth"), request.GET.getlist("interest"),
                                         code or request.GET.get("category", ""), pinned=bool(code))))


def play_preparation(request, pid, *, api=False):
    p = get_object_or_404(Production.objects.select_related("theatre"), pk=pid, archived=False,
                          published__stage_preview=True)
    data = category_prep(p, request.GET.get("category"), request.GET.get("depth"))
    if not data:
        raise Http404
    if api:
        return JsonResponse(asdict(data))
    return render(request, "visit.html", {"production": p, "card": p.published})


def public_page(request, show_id):
    program = selected_program(request, show_id)
    if program:
        track_event(program.run_id, "opened", str(show_id))
    show = (
        Show.objects.select_related("production__theatre")
        .filter(pk=show_id, production__archived=False)
        .exclude(production__published={})
        .first()
    )
    return render(request, "visit.html", {
        "show": show,
        "production": show.production if show else None,
        "card": show.production.published if show else {},
    })

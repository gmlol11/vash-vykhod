from collections import Counter

from django.core.paginator import Paginator
from django.shortcuts import render

from .access import desk
from .articles import FORMATS, article_options, safe_url
from .guides import article_links
from .models import ArticleVariant, Change, Generation, Production
from .usage import MODEL, RUB, budget


def plan(fallback=None):
    catalog = (Production.objects.filter(link__confirmed=True, archived=False)
               .exclude(published={}).select_related("theatre", "link")
               .prefetch_related("assessments").order_by("pk"))
    saved = {pid: (code, basis) for pid, code, basis in ArticleVariant.objects.filter(
        basis__in=("candidate", "general")).values_list("production_id", "category", "basis")}
    first, rest = [], []
    for p in catalog:
        options = article_options(p)
        if yes := options["recommended"]:
            first.append((p, yes[0]["code"], "assigned"))
            rest.extend((p, item["code"], "assigned") for item in yes[1:])
            continue
        previous, basis = saved.get(p.pk, (None, None))
        if basis == "general":
            first.append((p, previous, basis))
            continue
        marks = {o["code"]: o["status"] for o in options["manual"]}
        # Prefer specific audience/format suggestions when several need review.
        order = ["mother_daughter", "catharsis", "avant", "couple", "parents", *FORMATS]
        candidate = next((c for c in order if marks.get(c) == "Проверить"), None)
        code = candidate or previous or (fallback or {}).get(p.pk)
        if code in marks and marks[code] != "Нет":
            first.append((p, code, "candidate"))
    return first + rest


@desk("edit")
def library(request):
    params = request.GET.copy()
    page = params.pop("page", ["1"])[0]
    q = params.get("q", "").strip()
    category, state = params.get("category", ""), params.get("state", "")
    jobs = {(p.pk, code): (p, basis) for p, code, basis in plan()}
    target = len(jobs)
    catalog = {pk for pk, _ in jobs}
    planned = set(jobs)
    saved = {}
    for item in ArticleVariant.objects.select_related("production__theatre").prefetch_related("production__sources"):
        key = (item.production_id, item.category)
        saved[key] = item
        jobs.setdefault(key, (item.production, item.basis))
    planned.intersection_update(saved)
    reviews = {}
    for pid, at, report in Change.objects.filter(kind="article_review").order_by("pk").values_list(
            "production_id", "at", "after"):
        key = (pid, report["category"])
        if key in saved and saved[key].updated <= at:
            report["date"] = at
            report["links"] = [s for s in report.get("links", []) if safe_url(s.get("url"))]
            reviews[key] = report
    spent, meter, last = Counter(), Counter(), {}
    requests = Generation.objects.order_by("pk")
    for entry in requests:
        key = (entry.production_id, entry.category)
        spent[key] += entry.cost_usd or 0
        meter.update(entry.usage)
        last[key] = entry.state
    rows = []
    counts = Counter()
    for key, (p, basis) in jobs.items():
        code = key[1]
        fmt, v = FORMATS[code], saved.get(key)
        block = v.block if v else {}
        size = len(block.get("text", "").strip())
        sources = len(article_links(v)) if v else 0
        candidate = (v.basis if v else basis) == "candidate"
        review = reviews.get(key, {})
        flags = []
        if v and not fmt.low <= size <= fmt.high:
            flags.append("Длина текста")
        if v and not sources:
            flags.append("Нет ссылок")
        if last.get(key) in ("invalid", "unknown", "rejected"):
            flags.append("Проверить запрос")
        live = bool(v and v.visible)
        pending = bool(v and not p.archived and not v.current)
        states = {"saved": bool(v), "missing": not v, "candidate": candidate, "check": bool(flags),
                  "live": live, "pending": pending, "reviewed": bool(review),
                  "decisions": bool(review.get("decision")), "questions": bool(review.get("questions"))}
        counts.update(states)
        title = p.published.get("title", p.title)
        if ((category and category != code) or (state and not states.get(state)) or
                q.casefold().replace("ё", "е") not in f"{title} {p.title} {p.theatre.name} {p.pk}".casefold().replace("ё", "е")):
            continue
        rows.append(dict(pid=p.pk, title=title, theatre=p.theatre.name, label=fmt.label, code=code,
                         candidate=candidate, size=size, sources=sources, cost=spent[key] * RUB,
                         live=live, pending=pending, guide=bool(v and v.guide),
                         flags=flags, running=last.get(key) == "running", review=review,
                         archived=p.archived, general=basis == "general"))
    rows.sort(key=lambda row: (row["title"].casefold(), row["theatre"], row["label"]))
    return render(request, "articles.html", dict(
        page=Paginator(rows, 30).get_page(page), query=params.urlencode(), q=q, state=state,
        formats=FORMATS, category=category, budget=budget(), model=MODEL, meter=meter,
        requests=len(requests), counts=counts, target=target, planned=len(planned),
        extra=len(saved)-len(planned), covered=len(catalog & {pk for pk, _ in saved}),
        catalog=len(catalog), filters=[("saved", "Сохранены"), ("missing", "Без текста"),
                                       ("live", "У зрителей"), ("pending", "Ждут публикации"),
                                       ("candidate", "Сверить категорию"), ("check", "Проверить текст или запрос"),
                                       ("reviewed", "Вычитка"), ("decisions", "Решения по категориям"),
                                       ("questions", "Вопросы к фактам")],
    ))

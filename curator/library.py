from collections import Counter

from django.core.paginator import Paginator
from django.shortcuts import render

from .access import desk
from .articles import FORMATS, article_options
from .models import ArticleVariant, Generation, Production
from .usage import MODEL, RUB, budget


def plan(fallback=None):
    catalog = (Production.objects.filter(link__confirmed=True, archived=False)
               .exclude(published={}).select_related("theatre", "link")
               .prefetch_related("assessments").order_by("pk"))
    saved = dict(ArticleVariant.objects.filter(basis="candidate").values_list("production_id", "category"))
    first, rest = [], []
    for p in catalog:
        options = article_options(p)
        if yes := options["recommended"]:
            first.append((p, yes[0]["code"], "assigned"))
            rest.extend((p, item["code"], "assigned") for item in yes[1:])
            continue
        marks = {o["code"]: o["status"] for o in options["manual"]}
        # Prefer specific audience/format suggestions when several need review.
        order = ["mother_daughter", "catharsis", "avant", "couple", "parents", *FORMATS]
        candidate = next((c for c in order if marks.get(c) == "Проверить"), None)
        code = candidate or saved.get(p.pk) or (fallback or {}).get(p.pk)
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
    saved = {}
    for item in ArticleVariant.objects.select_related("production__theatre"):
        key = (item.production_id, item.category)
        saved[key] = item
        jobs.setdefault(key, (item.production, item.basis))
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
        sources = len(block.get("article", {}).get("sources", []))
        candidate = (v.basis if v else basis) == "candidate"
        flags = []
        if v and not fmt.low <= size <= fmt.high:
            flags.append("Длина текста")
        if v and not (sources or block.get("source")):
            flags.append("Нет ссылок")
        if last.get(key) in ("invalid", "unknown", "rejected"):
            flags.append("Проверить запрос")
        live = bool(v and v.published)
        pending = bool(v and (not live or v.published["revision"] != v.revision or v.published["guide"] != v.guide))
        states = {"saved": bool(v), "missing": not v, "candidate": candidate, "check": bool(flags),
                  "live": live, "pending": pending}
        counts.update(states)
        title = p.published.get("title", p.title)
        if ((category and category != code) or (state and not states.get(state)) or
                q.casefold() not in f"{title} {p.theatre.name} {p.pk}".casefold()):
            continue
        rows.append(dict(pid=p.pk, title=title, theatre=p.theatre.name, label=fmt.label, code=code,
                         candidate=candidate, size=size, sources=sources, cost=spent[key] * RUB,
                         live=live, pending=pending, guide=bool(v and v.guide),
                         flags=flags, running=last.get(key) == "running"))
    rows.sort(key=lambda row: (row["title"].casefold(), row["theatre"], row["label"]))
    return render(request, "articles.html", dict(
        page=Paginator(rows, 30).get_page(page), query=params.urlencode(), q=q, state=state,
        formats=FORMATS, category=category, budget=budget(), model=MODEL, meter=meter,
        requests=len(requests), counts=counts, target=target, covered=len(catalog & {pk for pk, _ in saved}),
        catalog=len(catalog), filters=[("saved", "Сохранены"), ("missing", "Без текста"),
                                       ("live", "У зрителей"), ("pending", "Ждут публикации"),
                                       ("candidate", "Сверить категорию"), ("check", "Проверить текст или запрос")],
    ))

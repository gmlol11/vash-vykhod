from .articles import FORMATS, article_options
from .models import ArticleVariant, Production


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

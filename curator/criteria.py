from django.contrib.auth.models import Group

from .models import Criterion

CODES = dict(
    zip(
        "classic avant friends mother_daughter parents couple catharsis wow star mask".split(),
        [
            "Классика",
            "Авангард",
            "Девочкам",
            "Маме+дочери",
            "Родителям",
            "Паре",
            "Терапевтический",
            "WOW",
            "Легенда",
            "Золотая маска",
        ],
    )
)
STATES = ("Да", "Нет", "Проверить", "Н/д")


def seed_criteria():
    for role in ["editor", "publisher", "administrator"]:
        Group.objects.get_or_create(name=role)
    for i, (code, name) in enumerate(CODES.items()):
        group = "Тематика" if i < 2 else "Кто пойдёт" if i < 6 else "Ожидания"
        Criterion.objects.update_or_create(
            code=code, defaults={"name": name, "order": i, "group": group}
        )
    return Criterion.objects.count()

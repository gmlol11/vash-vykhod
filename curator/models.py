from django.conf import settings
from django.db import models as m


class Work(m.Model):
    title = m.TextField()
    author = m.TextField(blank=True)


class Theatre(m.Model):
    name = m.CharField(max_length=300, unique=True)

    def __str__(self):
        return self.name


class Venue(m.Model):
    name = m.TextField()
    external_id = m.CharField(max_length=100, unique=True)
    address = m.TextField(blank=True)


class Production(m.Model):
    id = m.CharField(primary_key=True, max_length=100)
    title = m.TextField()
    work = m.ForeignKey(Work, on_delete=m.PROTECT)
    theatre = m.ForeignKey(Theatre, on_delete=m.PROTECT)
    stage = m.TextField(blank=True)
    minutes = m.PositiveSmallIntegerField(null=True, blank=True)
    age = m.PositiveSmallIntegerField(null=True, blank=True)
    age_check = m.CharField(max_length=40, blank=True)
    raw = m.JSONField(default=dict)
    details = m.JSONField(default=dict)
    published = m.JSONField(default=dict)
    archived = m.BooleanField(default=False)
    prep_status = m.CharField(max_length=30, default="Нет текста")
    revision = m.PositiveIntegerField(default=0)

    def __str__(self):
        return self.title


class SourceLink(m.Model):
    production = m.OneToOneField(Production, on_delete=m.CASCADE, related_name="link")
    event_id = m.CharField(max_length=120, blank=True)
    status = m.CharField(max_length=40, default="Не найдено")
    data = m.JSONField(default=dict)
    confirmed = m.BooleanField(default=False)


class Show(m.Model):
    production = m.ForeignKey(Production, on_delete=m.CASCADE, related_name="shows")
    provider = m.CharField(max_length=30, default="ticketland")
    external_id = m.CharField(max_length=120)
    venue = m.ForeignKey(Venue, null=True, on_delete=m.PROTECT)
    start = m.DateTimeField(db_index=True)
    checked = m.DateTimeField()
    low = m.DecimalField(null=True, max_digits=12, decimal_places=2)
    high = m.DecimalField(null=True, max_digits=12, decimal_places=2)
    tickets = m.PositiveIntegerField(null=True)
    url = m.TextField(blank=True)
    cast = m.TextField(blank=True)
    active = m.BooleanField(default=True)

    class Meta:
        constraints = [
            m.UniqueConstraint(fields=["provider", "external_id"], name="provider_show")
        ]


class Criterion(m.Model):
    code = m.CharField(max_length=40, primary_key=True)
    name = m.CharField(max_length=80)
    group = m.CharField(max_length=40)
    order = m.PositiveSmallIntegerField()

    class Meta:
        ordering = ["order"]


class Assessment(m.Model):
    production = m.ForeignKey(
        Production, on_delete=m.CASCADE, related_name="assessments"
    )
    criterion = m.ForeignKey(Criterion, on_delete=m.PROTECT)
    proposed = m.CharField(max_length=20, default="Н/д")
    reason = m.TextField(blank=True)
    source = m.TextField(blank=True)
    decision = m.JSONField(default=dict)
    published = m.JSONField(default=dict)
    revision = m.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["production", "criterion"], name="one_assessment"
            )
        ]


class Change(m.Model):
    production = m.ForeignKey(
        Production, null=True, on_delete=m.PROTECT, related_name="changes"
    )
    actor = m.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=m.SET_NULL)
    at = m.DateTimeField(auto_now_add=True)
    kind = m.CharField(max_length=40)
    reason = m.TextField(blank=True)
    before = m.JSONField(default=dict)
    after = m.JSONField(default=dict)


class Source(m.Model):
    production = m.ForeignKey(Production, on_delete=m.CASCADE, related_name="sources")
    url = m.URLField(max_length=1500)
    author = m.TextField()
    fact = m.TextField()
    rights = m.TextField(blank=True)
    checked = m.DateTimeField(auto_now_add=True)


class Draft(m.Model):
    production = m.OneToOneField(Production, on_delete=m.CASCADE, related_name="draft")
    blocks = m.JSONField(default=list)
    revision = m.PositiveIntegerField(default=0)
    actor = m.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=m.SET_NULL)
    published = m.BooleanField(default=False)


class ArticleVariant(m.Model):
    production = m.ForeignKey(Production, on_delete=m.CASCADE, related_name="articles")
    category = m.CharField(max_length=32)
    basis = m.CharField(max_length=16)
    block = m.JSONField()
    guide = m.JSONField(default=dict, blank=True)
    published = m.JSONField(default=dict, blank=True)
    revision = m.PositiveIntegerField(default=1)
    actor = m.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=m.SET_NULL)
    updated = m.DateTimeField(auto_now=True)

    @property
    def visible(self):
        return bool(self.published and not self.production.archived and self.production.published.get("stage_preview"))

    @property
    def current(self):
        return bool(self.visible and self.published["revision"] == self.revision and self.published["guide"] == self.guide)

    class Meta:
        constraints = [m.UniqueConstraint(fields=["production", "category"], name="one_article_per_category")]


class Generation(m.Model):
    production = m.ForeignKey(Production, on_delete=m.PROTECT, related_name="generations")
    category = m.CharField(max_length=32)
    model = m.CharField(max_length=100)
    batch = m.BooleanField(default=False)
    started = m.DateTimeField(auto_now_add=True)
    finished = m.DateTimeField(null=True)
    state = m.CharField(max_length=16, default="running")
    response_id = m.CharField(max_length=128, blank=True)
    usage = m.JSONField(default=dict)
    cost_usd = m.DecimalField(max_digits=15, decimal_places=9, null=True)
    hold_usd = m.DecimalField(max_digits=9, decimal_places=4, default=0)


class Publication(m.Model):
    production = m.ForeignKey(Production, on_delete=m.PROTECT, related_name="versions")
    blocks = m.JSONField()
    actor = m.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=m.SET_NULL)
    at = m.DateTimeField(auto_now_add=True)


import uuid


class RuleVersion(m.Model):
    weights = m.JSONField(default=dict)
    created = m.DateTimeField(auto_now_add=True)
    actor = m.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=m.SET_NULL)


class Run(m.Model):
    id = m.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    profile = m.JSONField()
    snapshot = m.JSONField()
    result = m.JSONField()
    rules = m.ForeignKey(RuleVersion, on_delete=m.PROTECT)
    preview = m.BooleanField(default=False)
    owner = m.CharField(max_length=80, blank=True)
    at = m.DateTimeField(auto_now_add=True)


class Program(m.Model):
    owner = m.CharField(max_length=80, unique=True)
    run = m.ForeignKey(Run, on_delete=m.PROTECT)
    chosen = m.JSONField(default=list)
    additions = m.JSONField(default=list)
    categories = m.JSONField(default=dict, blank=True)


class Event(m.Model):
    run = m.ForeignKey(Run, on_delete=m.CASCADE, related_name="events")
    kind = m.CharField(max_length=32)
    show_id = m.CharField(max_length=32)
    at = m.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            m.UniqueConstraint(fields=["run", "kind", "show_id"], name="event_once")
        ]

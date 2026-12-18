from django.test import TestCase
from django.utils import timezone
from django.contrib.auth.models import User
from .test_eligibility import play
from curator.models import Run,RuleVersion

class Replay(TestCase):
    def test_replay_uses_frozen_catalog_and_excludes_preview(self):
        s=play("play",timezone.now())
        original=self.client.post("/api/recommendations/",{},content_type="application/json").json()
        s.active=False
        s.save()
        self.client.post("/api/recommendations/",{},content_type="application/json")
        u=User.objects.create_superuser("pub")
        self.client.force_login(u)
        url="/desk/recommendations/"
        self.assertEqual(self.client.get(url).status_code,200)
        from curator.metrics import demand
        from curator.replay import replay
        same=replay(original["run_id"])
        self.assertEqual(same.public_items,original["items"])
        self.assertEqual(same.rule_version,Run.objects.get(pk=original["run_id"]).rules_id)
        before=RuleVersion.objects.count()
        self.assertEqual(self.client.post(url,{"profile":"A","group":3,"motive":1,"interest":1}).status_code,200)
        self.assertEqual(demand().requests,2)
        self.assertEqual(demand().empty_share,.5)
        self.assertEqual(RuleVersion.objects.count(),before)

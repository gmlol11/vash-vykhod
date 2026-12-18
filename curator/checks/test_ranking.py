from django.test import TestCase
from django.utils import timezone
from curator.models import Assessment, Show
from curator.criteria import seed_criteria
from .test_eligibility import play

class Ranking(TestCase):
    def test_two_profiles_same_snapshot(self):
        seed_criteria()
        now=timezone.now()
        url="/api/recommendations/"
        def run(p):
            res=self.client.post(url,p,content_type="application/json")
            self.assertEqual(res.status_code,200)
            return res.json()
        self.assertEqual(run({})["items"],[])
        for pid,k in [("A","classic"),("B","avant"),("C","wow"),("D","couple"),("E","mask")]:
            s=play(pid,now)
            Assessment.objects.create(production=s.production,criterion_id=k,published={"status":"Да","reason":"Деталь","source":"Закрытый источник"})
        show=Show.objects.first()
        show.pk=None
        show.external_id="second"
        show.save()
        a=run({"register":"classic"})
        b=run({"register":"modern"})
        self.assertEqual(a["items"][0]["pid"],"A")
        self.assertEqual(b["items"][0]["pid"],"B")
        self.assertEqual(len(a["items"][0]["dates"]),2)
        self.assertEqual(len(set(x["pid"] for x in a["items"])),4)
        self.assertNotIn("Закрытый источник",str(a))
        self.assertTrue(a["run_id"])
        self.assertEqual([x["pid"] for x in run({})["items"]][:2],["A","B"])
        from curator.ranking import points
        from curator.profile import normalize_profile
        v,why=points(normalize_profile({"signals":["wow","mask"],"motives":["feel"]}),{"codes":["wow","mask","catharsis"],"motives":["feel"]},{"group":1,"interest":1,"motive":1})
        self.assertEqual(v,1)

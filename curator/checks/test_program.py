from django.test import TestCase,Client
from django.utils import timezone
from datetime import timedelta
from .test_eligibility import play
from curator.models import Show

class ProgramTest(TestCase):
    def test_saved_program_survives_withdrawal(self):
        now=timezone.now()
        a=play("A",now)
        b=play("B",now,start=now+timedelta(days=2))
        c=play("C",now)
        extra=play("D",now,start=now+timedelta(days=3))
        run=self.client.post("/api/recommendations/",{},content_type="application/json").json()
        def save(chosen,add=None,client=None):
            return (client or self.client).post("/api/program/",{"run_id":run["run_id"],"chosen":[str(x.pk) for x in chosen],"additions":[str(x.pk) for x in add or []]},content_type="application/json")
        self.assertEqual(save([a]).status_code,200)
        self.assertEqual(save([a,c]).status_code,409)
        self.assertEqual(save([a,b]).json()["additions"],[])
        self.assertEqual(save([a,b],[extra]).json()["additions"],[str(extra.pk)])
        self.assertEqual(save([a],client=Client()).status_code,404)
        self.assertEqual(Client().get("/api/program/").status_code,404)
        a.active=False
        a.save()
        self.assertIn(str(a.pk),self.client.get("/api/program/").json()["unavailable"])
        repeat=self.client.post("/api/recommendations/",{},content_type="application/json").json()
        self.assertNotIn("A",[i["pid"] for i in repeat["items"]])
        self.assertEqual(save([a]).status_code,409)

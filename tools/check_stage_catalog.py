import json
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from curator.criteria import seed_criteria
from curator.models import Assessment, Production, Show, SourceLink, Theatre, Work


class StageCatalog(TestCase):
    def test_preview_respects_age_and_editor_and_allows_selection_outside_top_four(self):
        seed_criteria()
        theatre = Theatre.objects.create(name="Театр")
        now = timezone.now()
        for i in range(7):
            p = Production.objects.create(
                id=f"p{i}", work=Work.objects.create(title=str(i)), theatre=theatre,
                title=str(i), published={"title": str(i), "stage_preview": True} if i != 6 else {},
                age_check="Расхождение" if i == 5 else "Совпадает",
            )
            SourceLink.objects.create(production=p, event_id=p.pk, confirmed=True)
            show = Show.objects.create(
                production=p, external_id=p.pk, checked=now, tickets=10,
                start=now + timedelta(days=i+1), url="https://www.ticketland.ru/",
            )
            if i == 4:
                chosen = str(show.pk)
                signal = Assessment.objects.create(
                    production=p, criterion_id="avant", proposed="Да", reason="Трактовка"
                )

        def post(path, **data):
            response = self.client.post("/api/" + path + "/", json.dumps(data), content_type="application/json")
            self.assertEqual(response.status_code, 200)
            return response.json()

        catalog = self.client.get("/api/afisha/").json()["items"]
        self.assertEqual(len(catalog), 6)
        self.assertFalse(catalog[-1]["dates"])
        self.assertEqual(post("recommendations", register="modern")["items"][0]["pid"], "p4")
        signal.decision = {"status": "Нет"}
        signal.save()
        self.assertNotIn("p4", [i["pid"] for i in post("recommendations", register="modern")["items"]])
        self.assertFalse(post("recommendations", catalog_pids=["p5", "p6"])["items"])
        run = post("recommendations", catalog_pids=["p4"])
        self.assertEqual(run["items"][0]["pid"], "p4")
        self.assertTrue(post("program", run_id=run["run_id"], chosen=[chosen], preview=True)["items"])
        self.assertEqual(post("program", run_id=run["run_id"], chosen=[chosen])["shows"][0]["id"], chosen)

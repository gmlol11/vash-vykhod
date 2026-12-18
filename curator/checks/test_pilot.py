from django.test import TestCase
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import timedelta
from pathlib import Path
import os,json
from curator.catalog_import import import_catalog
from curator.models import Production,Show,Run,Change
from curator.replay import replay


class Pilot(TestCase):
    def test_public_boundary_and_pilot(self):
        path=Path(os.environ["VV_CATALOG"])
        import_catalog(path,apply=True)
        self.assertEqual(Production.objects.count(),554)
        p=Production.objects.get(pk="VV0497")
        p.published={"title":p.title,"minutes":110,"age":16}
        p.details={"note":"непубличное поле"}
        p.save()
        p.shows.update(checked=timezone.now(),start=timezone.now()+timedelta(days=2),tickets=3)
        url="/api/recommendations/"
        data=self.client.post(url,{},content_type="application/json").json()
        self.assertNotIn("непубличное поле",str(data))
        self.assertEqual(replay(data["run_id"]).public_items,data["items"])
        self.assertEqual(len(data["items"]),1)
        original=Change.objects.count()
        self.assertEqual(self.client.post("/desk/catalog/VV0497/",{"revision":0,"title":"Новое"}).status_code,302)
        self.assertEqual(Change.objects.count(),original)
        self.assertEqual(self.client.get("/desk/recommendations/").status_code,302)
        self.assertEqual(self.client.get("/desk/prep/VV0497/").status_code,302)
        self.assertEqual(self.client.get("/api/program/").status_code,404)
        self.assertEqual(self.client.get("/desk/catalog/VV0497/").status_code,302)
        from django.urls import resolve
        self.assertEqual(resolve("/api/recommendations/").func.__name__,"recommendations")
        self.assertTrue(Path("tools/check_curator_browser.cjs").exists())

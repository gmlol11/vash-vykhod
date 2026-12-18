import os
from pathlib import Path
from django.test import TestCase
from django.contrib.auth.models import User
from curator.catalog_import import import_catalog

class Catalog(TestCase):
    @classmethod
    def setUpTestData(cls):
        import_catalog(Path(os.environ["VV_CATALOG"]),apply=True)
        cls.user=User.objects.create_superuser("staff")
    def setUp(self):
        self.client.force_login(self.user)
    def test_filters_keep_productions_distinct(self):
        url="/desk/catalog/"
        a=self.client.get(url,{"q":"Вишневый сад"})
        self.assertEqual(a.status_code,200)
        b=self.client.get(url,{"q":"Вишнёвый сад"})
        self.assertEqual([p.pk for p in a.context["page"]],[p.pk for p in b.context["page"]])
        self.assertGreaterEqual(a.context["page"].paginator.count,2)
        r=self.client.get(url,{"status":"На сверке"})
        ids=[p.pk for p in r.context["page"]]
        self.assertEqual(len(set(ids)),12)
        csv=self.client.get(url+"export/",{"status":"На сверке"}).content.decode()
        self.assertTrue(all(k in csv for k in ids))
        self.client.logout()
        self.assertEqual(self.client.get(url+"export/").status_code,302)

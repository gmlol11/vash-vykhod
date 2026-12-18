import json,os,tempfile
from pathlib import Path
from unittest.mock import patch
from django.test import TestCase
from curator.models import Production, Show, Assessment
from curator.catalog_import import import_catalog

class ImportTest(TestCase):
    def test_snapshot_reimport_preserves_edits(self):
        path=Path(os.environ["VV_CATALOG"])
        self.assertIsNotNone(import_catalog(path,apply=False))
        self.assertFalse(Production.objects.exists())
        r=import_catalog(path,apply=True)
        self.assertEqual((r.productions,r.theatres,r.assessments),(554,19,5540))
        self.assertEqual((r.xml,r.card,r.review,r.missing),(416,72,12,54))
        self.assertEqual((r.shows,r.held_shows),(1224,18))
        self.assertEqual((r.yes,r.no,r.check,r.unknown),(502,165,320,4553))
        self.assertEqual((r.legacy_matches,r.legacy_unlinked),(5,1))
        self.assertEqual(Production.objects.get(pk="lenkom-sad").work_id,Production.objects.get(pk="fomenko-sad").work_id)
        self.assertFalse(Show.objects.filter(production_id="VV0092").exists())
        row=Assessment.objects.get(production_id="VV0497",criterion_id="wow")
        row.decision={"reason":"Решение куратора"}
        row.save()
        repeat=import_catalog(path,apply=True)
        self.assertEqual(repeat.created,0)
        row.refresh_from_db()
        self.assertEqual(row.decision["reason"],"Решение куратора")
        self.assertEqual(Show.objects.count(),1224)
        self.assertEqual(Assessment.objects.count(),5540)

    def test_rollback(self):
        path=Path(os.environ["VV_CATALOG"])
        with tempfile.TemporaryDirectory() as d:
            doc=json.loads(path.read_text())
            doc["productions"]=[p for p in doc["productions"] if p["id"] in {"lenkom-sad","fomenko-sad","VV0497","VV0092"}]
            f=Path(d)/"small.json"
            f.write_text(json.dumps(doc))
            with patch.object(Assessment.objects,"bulk_create",side_effect=ValueError("откат")):
                with self.assertRaises(ValueError):
                    import_catalog(f,apply=True)
            self.assertFalse(Production.objects.exists())
            self.assertEqual(import_catalog(f,apply=True).created,4)
            doc["productions"][0]["criteria"][0]["code"]="?"
            f.write_text(json.dumps(doc))
            with self.assertRaises(ValueError):
                import_catalog(f,apply=True)
            self.assertEqual(Production.objects.count(),4)

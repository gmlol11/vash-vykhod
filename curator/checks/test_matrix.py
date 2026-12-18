from django.test import TestCase
from django.contrib.auth.models import User
from curator.models import Production,Theatre,Work,SourceLink,Assessment
from curator.criteria import CODES,seed_criteria

class Matrix(TestCase):
    def test_matrix_conflict_batch_and_undo(self):
        seed_criteria()
        u=User.objects.create_superuser("pub")
        self.client.force_login(u)
        p=Production.objects.create(id="VV0497",title="Белая уточка",work=Work.objects.create(title="Уточка"),theatre=Theatre.objects.create(name="Т"))
        SourceLink.objects.create(production=p)
        for k in CODES:
            Assessment.objects.create(production=p,criterion_id=k)
        url="/desk/matrix/"
        self.assertEqual(self.client.get(url).status_code,200)
        from curator.matrix import apply_assessments,published_codes,undo_batch
        def row(code,**kw):
            return dict({"pid":p.pk,"code":code,"revision":0,"publish":True,"status":"Да","reason":"деталь","source":"Театр","award":True},**kw)
        apply_assessments([row("avant"),row("wow"),row("mask")],u)
        self.assertEqual(published_codes(p.pk,None),{"avant","wow","mask"})
        op=apply_assessments([row("wow",revision=1,status="Нет")],u)
        self.assertEqual(published_codes(p.pk,None),{"avant","mask"})
        undo_batch(op,u)
        self.assertIn("wow",published_codes(p.pk,None))
        for items,status in [([row("classic")],409),([row("couple"),row("friends",source="")],400)]:
            self.assertEqual(self.client.post(url,{"changes":items},content_type="application/json").status_code,status)
        self.assertNotIn("couple",published_codes(p.pk,None))
        self.assertEqual(self.client.post(url,{"undo":op},content_type="application/json").status_code,409)

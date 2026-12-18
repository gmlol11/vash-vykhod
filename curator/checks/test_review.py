from django.test import TestCase
from django.utils import timezone
from django.contrib.auth.models import User
from .test_eligibility import play
from curator.models import Production,Assessment,Change,Show
from curator.criteria import CODES,seed_criteria
from curator.matrix import apply_assessments,undo_batch
from curator.card import Conflict
from curator.publication import read_prep

class Review(TestCase):
    def setUp(self):
        self.actor=User.objects.create_superuser("release")
        self.client.force_login(self.actor)
        self.s=play("one",timezone.now())
        self.p=self.s.production

    def test_unpublished_link_stays_private(self):
        self.p.details={"official":"https://private.example.org/preview"}
        self.p.save()
        self.assertEqual(read_prep(self.s.pk,"short",[]).links,[])

    def test_change_cast_only_for_right_show(self):
        other=play("two",timezone.now())
        url="/desk/catalog/one/cast/"
        f={"show":self.s.pk,"artist":"Иван","revision":0,"reason":"Театр"}
        self.assertEqual(self.client.post(url,f).status_code,302)
        self.s.refresh_from_db()
        self.assertEqual(self.s.cast,"Иван")
        self.assertEqual(self.client.post(url,f).status_code,409)
        self.assertEqual(self.client.post(url,{**f,"show":other.pk,"revision":1}).status_code,404)

    def test_undo_cannot_publish_conflicting_styles(self):
        seed_criteria()
        for code in CODES:
            Assessment.objects.create(production=self.p,criterion_id=code)
        def mark(k,status,n,actor):
            return apply_assessments([dict(pid="one",code=k,status=status,revision=n,publish=True,reason="Текст",source="Театр")],actor)
        mark("classic","Да",0,self.actor)
        remove=mark("classic","Нет",1,self.actor)
        mark("avant","Да",0,User.objects.create_superuser("other"))
        with self.assertRaises(Conflict):
            undo_batch(remove,self.actor)
        self.assertEqual(Assessment.objects.filter(published__status="Да").count(),1)

    def test_removed_show_keeps_only_the_base_text(self):
        from curator.models import Publication
        show=self.s
        show.cast="Исполнитель"
        show.active=False
        show.save()
        Publication.objects.create(production=self.p,blocks=[
            {"kind":"watch","text":"Сценография"},
            {"kind":"cast","artist":"Исполнитель","show":str(show.pk),"text":"Персональная роль"}
        ])
        self.assertEqual([x["text"] for x in read_prep(show.pk,"full",[]).blocks],["Сценография"])

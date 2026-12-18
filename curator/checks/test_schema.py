from django.test import TestCase
from django.db import IntegrityError, transaction
from curator.criteria import seed_criteria

class Schema(TestCase):
    def test_two_productions_one_work(self):
        self.assertEqual(seed_criteria(),10)
        from curator.models import Work,Production,Theatre,Criterion,Assessment
        seed_criteria()
        self.assertEqual(Criterion.objects.count(),10)
        work=Work.objects.create(title="Вишнёвый сад")
        def make(pid,minutes):
            return Production.objects.create(pk=pid,title=work.title,work=work,minutes=minutes,theatre=Theatre.objects.create(name=pid))
        a,b=make("lenkom-sad",130),make("fomenko-sad",165)
        self.assertEqual(a.work_id,b.work_id)
        self.assertNotEqual(a.pk,b.pk)
        self.assertEqual((a.minutes,b.minutes),(130,165))
        Assessment.objects.create(production=a,criterion_id="wow")
        with self.assertRaises(IntegrityError),transaction.atomic():
            Assessment.objects.create(production=a,criterion_id="wow")

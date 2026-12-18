from django.test import TestCase
from django.utils import timezone
from datetime import timedelta
from curator.models import Production,Theatre,Work,SourceLink,Show
from curator.profile import normalize_profile
from curator.eligibility import eligible

def play(pid,now,work=None,**kwargs):
    p=Production.objects.create(id=pid,title=pid,work=work or Work.objects.create(title=pid),theatre=Theatre.objects.get_or_create(name="Т")[0],published={"title":pid,"age":16,"minutes":120,"fact":"Деталь"})
    SourceLink.objects.create(production=p,confirmed=True)
    data=dict(production=p,external_id=pid,start=now+timedelta(days=1),checked=now,tickets=5,low=900,high=2000,url="https://ticketland.ru/a")
    return Show.objects.create(**{**data,**kwargs})

class EligibilityTest(TestCase):
    def test_hard_filters_and_seen_scope(self):
        now=timezone.now()
        a=play("lenkom-sad",now)
        b=play("fomenko-sad",now,a.production.work)
        missing=play("price",now,low=None)
        old=play("old",now,checked=now-timedelta(hours=25))
        conflict=play("age",now)
        Production.objects.filter(pk="age").update(age_check="Расхождение")
        profile=normalize_profile(dict(seen_work_ids=[a.production.work_id],budget_rub=10000,budget_unit="party",seats=2))
        import curator.eligibility as engine
        self.assertTrue(hasattr(engine,"make_snapshot"))
        snapshot=engine.make_snapshot(now)
        result=eligible(profile,snapshot)
        self.assertEqual(result.matches,[])
        for s,reason in [(a,"seen"),(b,"seen"),(missing,"price_unverified"),(conflict,"age_conflict"),(old,"stale")]:
            self.assertIn(reason,result.excluded[str(s.pk)])
        self.assertEqual(len(eligible(normalize_profile({}),snapshot).matches),3)

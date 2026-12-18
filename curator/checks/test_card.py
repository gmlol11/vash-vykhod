from django.test import TestCase
from django.contrib.auth.models import User
from curator.models import Production,Theatre,Work,SourceLink

class Card(TestCase):
    def test_stale_write_and_review(self):
        u=User.objects.create_superuser("pub")
        self.client.force_login(u)
        p=Production.objects.create(id="play",title="Сад",work=Work.objects.create(title="Сад"),theatre=Theatre.objects.create(name="Т"),minutes=130)
        link=SourceLink.objects.create(production=p,status="На сверке",event_id="44")
        url="/desk/catalog/play/"
        self.assertEqual(self.client.get(url).status_code,200)
        data=dict(revision=0,reason="сверка",title="Сад",minutes=130,note="личное",action="publish")
        self.assertEqual(self.client.post(url,data).status_code,302)
        self.assertEqual(self.client.post(url,{**data,"minutes":110}).status_code,409)
        p.refresh_from_db()
        self.assertEqual(p.minutes,130)
        self.assertNotIn("note",p.published)
        from curator.card import decide_link
        decide_link("play",link.pk,True,u)
        self.assertFalse(SourceLink.objects.filter(status="На сверке").exists())
        self.client.post(url,{"action":"undo","revision":2})
        self.assertTrue(SourceLink.objects.filter(status="На сверке").exists())

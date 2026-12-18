from django.test import TestCase
from .test_catalog import Catalog as Fixture

class Dashboard(TestCase):
    setUpTestData=classmethod(Fixture.setUpTestData.__func__)
    def test_counter_opens_identical_queue(self):
        self.client.force_login(self.user)
        res=self.client.get("/desk/")
        self.assertContains(res,"Сверить Ticketland")
        def cards():
            return {c.label:c for c in self.client.get("/desk/").context["cards"]}
        data=cards()
        review=data["Сверить Ticketland"]
        self.assertEqual((review.value,data["Расхождения возраста"].value,data["Проверить оценки"].value),(12,46,320))
        page=self.client.get(review.href).context["page"]
        self.assertEqual(review.value,page.paginator.count)
        from curator.card import decide_link,undo
        p=next(x for x in page if x.link.event_id)
        decide_link(p.pk,p.link.pk,True,self.user)
        self.assertEqual(cards()[review.label].value,11)
        undo(p.pk,1,self.user)
        self.assertEqual(cards()[review.label].value,12)

from io import BytesIO
from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from curator.models import Production,Theatre,Work,SourceLink,Show
from curator.ticketland import sync_feed,usable

class Feed(TestCase):
    def test_partial_feed_preserves_last_good_snapshot(self):
        p=Production.objects.create(id="lenkom-sad",title="Сад",theatre=Theatre.objects.create(name="Театр"),work=Work.objects.create(title="Сад"))
        SourceLink.objects.create(production=p,event_id="15",confirmed=True,data={"venueId":"5"})
        now=timezone.now()
        def feed(k):
            return BytesIO(f"<events><event><id>{k}</id><event_id>15</event_id><venue_id>5</venue_id><first_date>2032-01-01 20:00:00</first_date><tickets_count>1</tickets_count><min_price>200.00</min_price><url>https://www.ticketland.ru/a</url></event></events>".encode())
        self.assertIsNotNone(sync_feed(feed(8),now))
        self.assertEqual(sync_feed(feed(8),now).created,0)
        self.assertFalse(sync_feed(BytesIO(b"<events>"),now).applied)
        s=Show.objects.get(external_id="8")
        self.assertTrue(usable(s,now,1))
        self.assertFalse(usable(s,now,2))
        self.assertFalse(usable(s,now+timedelta(days=2),1))
        sync_feed(feed(9),now)
        s.refresh_from_db()
        self.assertFalse(s.active)
        sync_feed(feed(8),now)
        s.refresh_from_db()
        self.assertTrue(s.active)
        self.assertEqual(s.production_id,"lenkom-sad")

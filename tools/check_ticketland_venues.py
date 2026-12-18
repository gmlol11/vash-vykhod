from io import BytesIO

from django.test import TestCase

from curator.models import Production, SourceLink, Theatre, Work
from curator.ticketland import parse_feed


class TicketlandVenues(TestCase):
    def test_only_confirmed_venue(self):
        play = Production.objects.create(
            id="p", title="Тест", work=Work.objects.create(title="Тест"),
            theatre=Theatre.objects.create(name="Театр"),
        )
        SourceLink.objects.create(
            production=play, event_id="e", data={"venueId": 10}, confirmed=True,
        )

        def feed(*venues):
            rows = "".join(
                f"<event><id>s{v}</id><event_id>e</event_id><venue_id>{v}</venue_id>"
                "<date>2030-01-02T18:00:00</date><url>https://www.ticketland.ru/</url>"
                "<tickets_count>2</tickets_count></event>" for v in venues
            )
            return BytesIO(f"<events>{rows}</events>".encode())

        for venues in ((11, 10), (10, 11)):
            events, _ = parse_feed(feed(*venues))
            self.assertEqual(list(events), ["s10"])
        with self.assertRaisesRegex(ValueError, "площадка"):
            parse_feed(feed(11))

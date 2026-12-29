from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from curator.models import Production, Show, SourceLink, Theatre, Work


class DeskCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser(username="author")
        cls.p = Production.objects.create(
            pk="garden", title="Сад", work=Work.objects.create(title="Сад"),
            theatre=Theatre.objects.create(name="Сцена"),
            published={"title": "Сад", "age": 12, "minutes": 100},
        )
        SourceLink.objects.create(production=cls.p, event_id="12", confirmed=True)
        cls.show = Show.objects.create(
            production=cls.p, start=timezone.now() + timedelta(days=5),
            checked=timezone.now(), tickets=9, low=500, external_id="123",
            url="https://www.ticketland.ru/show/",
        )


class FeedCases(DeskCase):
    def test_expired_is_not_a_filter_error(self):
        Show.objects.update(checked=timezone.now() - timedelta(days=2))
        data = self.client.get("/api/afisha/").json()
        self.assertTrue(data["stale"])
        self.assertEqual(data["items"][0]["dates"], [])
        reply = self.client.post("/api/recommendations/", {}, content_type="application/json")
        self.assertIn("устарело", reply.json()["message"])

    def test_no_future_dates_keeps_public_card(self):
        Show.objects.update(active=False)
        data = self.client.get("/api/afisha/").json()
        self.assertFalse(data["stale"])
        self.assertEqual(data["items"][0]["hold"], "Новых дат пока нет")
        self.assertFalse(data["items"][0]["dates"])
        SourceLink.objects.update(confirmed=False)
        self.assertEqual(self.client.get("/api/afisha/").json()["items"], [])

    @patch.dict("os.environ", VV_REFRESH_ON_ACCESS="1")
    @patch("curator.ticketland.Thread")
    def test_refresh_on_access_once(self, thread):
        from django.core.cache import cache
        cache.delete("vv-feed-refresh")
        self.addCleanup(cache.delete, "vv-feed-refresh")
        self.client.get("/api/afisha/")
        thread.assert_not_called()
        Show.objects.update(checked=timezone.now() - timedelta(hours=14))
        self.client.get("/api/afisha/")
        self.client.get("/api/afisha/")
        thread.return_value.start.assert_called_once()


class WorksCases(DeskCase):
    def test_only_public_theatres_disambiguate_titles(self):
        Production.objects.create(
            pk="another", title="Сад", work=Work.objects.create(title="Сад"),
            theatre=Theatre.objects.create(name="Театр"), published={"title": "Сад"},
        )
        Production.objects.create(
            pk="private", title="Сад", work=self.p.work,
            theatre=Theatre.objects.create(name="Скрытый"),
        )
        works = self.client.get("/api/works/").json()["items"]
        self.assertCountEqual([w["context"] for w in works], ["Сцена", "Театр"])
        self.assertEqual(len({w["id"] for w in works}), 2)

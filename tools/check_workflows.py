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
    def test_ticketland_seat_check_is_a_link_only_not_a_performance(self):
        self.p.published["stage_preview"] = True
        self.p.link.data = {"venueId": "11", "url": "https://www.ticketland.ru/teatry/test/garden"}
        self.p.link.save()
        self.show.active = False
        self.show.save()
        start = timezone.localtime(self.show.start)
        check = {"start": start.isoformat(), "performance": "9876", "checked": timezone.now().isoformat(),
                 "low": 800, "high": 1000, "adjacent": 2}
        self.p.details = {"schedule_review": {
            "event_id": "12", "venue_id": "11", "checks": [check], "summary": "Для куратора",
        }}
        self.p.save()

        def catalog():
            return self.client.get("/api/afisha/").json()["items"][0]

        def suggested(**profile):
            return self.client.post("/api/recommendations/", profile, content_type="application/json").json()

        item = catalog()
        self.assertEqual(item["dates"], [])
        self.assertNotIn("Для куратора", str(item))
        link = item["checks"][0]
        self.assertEqual(link["url"], f"https://www.ticketland.ru/teatry/test/garden/t_{start:%Y%m%d_%H%M}_p_9876/")
        self.assertNotIn("id", link)
        self.assertNotIn("tickets", link)
        two = suggested(seats=2)
        self.assertFalse(two["items"])
        self.assertEqual(two["check_items"][0]["checks"][0]["url"], link["url"])
        from curator.models import Criterion

        company, _ = Criterion.objects.get_or_create(
            code="mother_daughter", defaults={"name": "Мама и дочь", "order": 1, "group": "test"})
        tag = self.p.assessments.create(criterion=company, published={"status": "Нет"})
        self.assertFalse(suggested(company=company.pk)["check_items"])
        self.assertTrue(catalog()["checks"])
        tag.published = {"status": "Да"}
        tag.save()
        self.assertEqual(suggested(company=company.pk)["check_items"][0]["category"], company.pk)
        for profile in ({"seats": 3}, {"age": 10}, {"minutes": 80}, {"catalog_pids": ["garden"]},
                        {"seats": 2, "budget_rub": 1900, "budget_unit": "party"},
                        {"seen_work_ids": [self.p.work_id]}, {"start": (start.date() + timedelta(days=1)).isoformat()}):
            self.assertFalse(suggested(**profile).get("check_items"), profile)
        self.show.active = True
        self.show.save()
        self.assertTrue(catalog()["dates"])
        self.assertNotIn("checks", catalog())
        self.show.active = False
        self.show.save()
        for change in ({"checked": (timezone.now() - timedelta(days=2)).isoformat()},
                       {"start": timezone.now().isoformat()}, {"performance": "../"}, {"adjacent": 0}):
            self.p.details["schedule_review"]["checks"] = [{**check, **change}]
            self.p.save()
            self.assertNotIn("checks", catalog())
        self.p.details["schedule_review"]["checks"] = [check]
        self.p.save()
        self.p.age_check = "Расхождение"
        self.p.save()
        self.assertNotIn("checks", catalog())
        self.p.age_check = "Проверено"
        self.p.published["stage_preview"] = False
        self.p.save()
        self.assertNotIn("checks", catalog())
        self.p.published["stage_preview"] = True
        self.p.save()
        self.p.link.event_id = "13"
        self.p.link.save()
        self.assertNotIn("checks", catalog())
        self.p.link.event_id = "12"
        self.p.link.data["url"] = "https://www.ticketland.ru.evil.example/show"
        self.p.link.save()
        self.assertNotIn("checks", catalog())

    def test_age_review_survives_repeat_feed_but_not_changed_rating(self):
        from io import BytesIO
        from curator.ticketland import sync_feed
        from curator.eligibility import eligible, make_snapshot
        from curator.profile import normalize_profile

        review = dict(minimum=10, theatre=10, ticketland=6, event_id="12", venue_id="4")
        self.p.details = {"age_review": review}
        self.p.age_check, self.p.age = "Проверено", 10
        self.p.published.update(age=10, age_note="Театр рекомендует с 10 лет.")
        self.p.save()
        SourceLink.objects.update(data={"venueId": 4})

        def sync(rating):
            feed = (f"<events><event><id>123</id><event_id>12</event_id><venue_id>4</venue_id>"
                    f"<date>{self.show.start.isoformat()}</date><age>{rating}</age>"
                    "<url>https://www.ticketland.ru/show/</url><tickets_count>9</tickets_count>"
                    "</event></events>")
            self.assertTrue(sync_feed(BytesIO(feed.encode()), timezone.now()).applied)
            self.p.refresh_from_db()
            return self.client.get("/api/afisha/").json()["items"][0]

        item = sync(6)
        self.assertEqual(self.p.age_check, "Проверено")
        self.assertEqual(item["age"], 10)
        self.assertEqual(item["age_note"], self.p.published["age_note"])
        self.assertNotIn("age_review", item)
        snapshot = make_snapshot(timezone.now())
        for age, count in [(0, 0), (9, 0), (10, 1)]:
            self.assertEqual(len(eligible(normalize_profile({"age": age}), snapshot).matches), count)
        revision = self.p.revision
        for rating in (12, 10, ""):
            Production.objects.filter(pk=self.p.pk).update(age_check="Проверено", revision=revision)
            item = sync(rating)
            self.assertEqual(self.p.age_check, "Расхождение")
            self.assertEqual(self.p.revision, revision + 1)
            self.assertFalse(item["dates"])
            self.assertIsNone(item["age"])
            self.assertFalse(item.get("age_note"))

    def test_zero_age_is_preserved_and_review_is_bound_to_source(self):
        from curator.ticketland import age_conflict
        link = self.p.link
        link.data = {"venueId": 4}
        self.p.age, self.p.age_check = 0, "Проверено"
        self.p.published.update(age=0)
        self.p.details["age_review"] = dict(minimum=0, theatre=0, ticketland=0, event_id="12", venue_id="4")
        self.p.save()
        self.assertFalse(age_conflict(link, 0))
        self.assertEqual(self.client.get("/api/afisha/").json()["items"][0]["age"], 0)
        link.event_id = "13"
        self.assertTrue(age_conflict(link, 0))
        link.event_id = "12"
        link.data["venueId"] = 5
        self.assertTrue(age_conflict(link, 0))
        link.data["venueId"] = 4
        self.p.details["age_review"].pop("theatre")
        self.assertTrue(age_conflict(link, 0))
        self.p.details = {}
        self.assertTrue(age_conflict(link, 6))
        self.assertFalse(age_conflict(link, None))

    def test_schedule_evidence_stays_in_desk_and_bad_source_is_not_linked(self):
        self.p.details = {"schedule_review": {
            "checked": "30.12.2026", "summary": "У театра есть показ 31 января.",
            "url": "javascript:alert(1)",
        }}
        self.p.save()
        self.client.force_login(self.user)
        card = self.client.get("/desk/catalog/garden/")
        self.assertContains(card, "У театра есть показ 31 января.")
        self.assertNotContains(card, "javascript:alert")
        self.assertNotContains(self.client.get("/api/afisha/"), "schedule_review")
        self.p.details["schedule_review"]["url"] = "https://example.org/show/"
        self.p.save()
        self.assertContains(self.client.get("/desk/catalog/garden/"), 'href="https://example.org/show/"')

    def test_detached_show_does_not_break_catalog(self):
        SourceLink.objects.filter(production=self.p).delete()
        self.assertEqual(self.client.get("/api/afisha/").json()["items"], [])

    @patch("curator.program.recommend")
    def test_additions_match_original_show_time(self, recommend):
        from types import SimpleNamespace
        from curator.profile import normalize_profile
        from curator.eligibility import make_snapshot
        from curator.program import choices
        snapshot = make_snapshot(timezone.now())
        first = snapshot.shows[0]
        later = {**first, "id": "B", "work": first["work"] + 1, "start": (self.show.start + timedelta(days=2)).isoformat()}
        changed = {**later, "id": "C"}
        new = {**later, "id": "D"}
        run = SimpleNamespace(snapshot={"shows": [first, later, {**changed, "start": first["start"]}]}, rules=None)
        snapshot.shows += [later, changed, new]
        choices(SimpleNamespace(chosen=[first["id"]], run=run), normalize_profile({}), snapshot)
        self.assertEqual(recommend.call_args.args[1].shows, [later])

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


class QueueCases(DeskCase):
    def setUp(self):
        self.client.force_login(self.user)

    def test_account_links_require_actual_admin_access(self):
        from django.contrib.auth.models import Group

        page = self.client.get("/desk/")
        for path in ("/admin/auth/user/", "/admin/auth/group/"):
            self.assertContains(page, f'href="{path}"')
            self.assertContains(self.client.get(path), 'href="/desk/"')
        self.user.is_superuser = self.user.is_staff = False
        self.user.save()
        self.user.groups.add(Group.objects.get_or_create(name="administrator")[0])
        view = self.client.get("/desk/")
        self.assertNotContains(view, 'href="/admin/')
        self.assertContains(view, "У этой учётной записи нет доступа")
        self.assertEqual(self.client.get("/admin/auth/user/").status_code, 302)

    def test_failed_sync_keeps_diagnostic_in_history_and_does_not_change_schedule(self):
        from curator.ticketland import failed

        report = failed("partial character <xml>")
        with patch("curator.ticketland.refresh", return_value=report):
            page = self.client.post("/desk/sync/", follow=True)
        self.assertContains(page, "Предыдущие данные сохранены", count=1)
        self.assertContains(page, "partial character &lt;xml&gt;", count=1)
        self.assertContains(page, "Технические подробности")
        self.assertContains(page, "/desk/catalog/?pub=yes&amp;shows=none")
        self.assertEqual(self.client.get("/desk/shows/").context["page"].paginator.count, 1)

    def test_closest_show_and_lowest_price_respect_the_same_filter(self):
        later = Show.objects.create(
            production=self.p, start=self.show.start + timedelta(days=2),
            checked=timezone.now(), tickets=9, low=300, external_id="later",
            url="https://www.ticketland.ru/show/later/",
        )
        response = self.client.get("/desk/catalog/")
        row = response.context["page"][0]
        self.assertEqual((row.nearest, row.nearest_price, row.price_from), (self.show.start, 500, 300))
        self.assertContains(response, "500&nbsp;₽ на эту дату")
        row = self.client.get("/desk/catalog/?price=400").context["page"][0]
        self.assertEqual((row.nearest, row.nearest_price, row.price_from), (later.start, 300, 300))

    def test_missing_data_links_do_not_flag_zero_age(self):
        self.p.age = 0
        self.p.save()
        cards = self.client.get("/desk/").context["cards"]
        missing = {c.href.split("missing=")[1].split("&")[0]: c for c in cards if "missing=" in c.href}
        self.assertEqual({k: c.value for k, c in missing.items()}, {"age": 0, "minutes": 1})
        for card in missing.values():
            self.assertEqual(self.client.get(card.href).context["page"].paginator.count, card.value)

    def test_published_without_dates_and_calendar_controls(self):
        self.show.active = False
        self.show.save()
        home = self.client.get("/desk/")
        link = next(c for c in home.context["cards"] if "pub=yes" in c.href and "shows=none" in c.href)
        self.assertEqual(link.value, 1)
        self.assertEqual(self.client.get(link.href).context["page"].paginator.count, 1)
        self.assertContains(self.client.get("/desk/shows/"), 'name="from"')
        self.assertContains(self.client.get("/desk/catalog/?from=2027-01-03&to=2027-01-01"), "Конец периода")

    def test_show_price_status_and_exact_anchor(self):
        card = "/desk/catalog/garden/"
        self.assertContains(self.client.get(card), "Показов с билетами · 1")
        self.show.tickets = 0
        self.show.save()
        self.assertContains(self.client.get(card), "Нет подтверждённых мест")
        self.show.tickets = 9
        self.show.checked = timezone.now() - timedelta(days=4)
        self.show.high = None
        self.show.save()
        result = self.client.get("/desk/shows/?q=Сад")
        self.assertContains(result, "Устарели")
        self.assertContains(result, f"#show-{self.show.pk}")
        self.assertContains(result, "Сцена")
        self.assertNotContains(result, "до  ₽")
        self.assertContains(self.client.get(card), f'id="show-{self.show.pk}"')
        self.assertContains(self.client.get(card), "Пора обновить остатки")
        self.assertEqual(self.client.get("/desk/shows/?shows=fresh").context["page"].paginator.count, 0)

    def test_create_opens_card_and_archive_respects_revision(self):
        url = "/desk/catalog/?q=Сад"
        invalid = self.client.post(url, {"title": "   ", "theatre": "Сцена"})
        self.assertContains(invalid, 'id="create-error"', status_code=400)
        self.assertContains(invalid, 'value="Сцена"', status_code=400)
        result = self.client.post(url, {"title": "Сон", "theatre": "Сцена"})
        added = Production.objects.get(title="Сон")
        self.assertTrue(result.url.startswith(f"/desk/catalog/{added.pk}/"))
        conflict = self.client.post(url, {"pid": self.p.pk, "revision": 8, "archive": 1})
        self.assertContains(conflict, "обновите", status_code=409)
        self.p.refresh_from_db()
        self.assertFalse(self.p.archived)

    def test_quick_filters_keep_search_period_and_repeated_codes(self):
        response = self.client.get("/desk/catalog/?q=garden&code=star&code=parents&from=2027-01-03&pub=yes&page=4")
        self.assertContains(response, 'href="?q=garden&amp;code=star&amp;code=parents&amp;from=2027-01-03&amp;shows=fresh"')

    def test_editor_can_archive_drafts_only(self):
        from django.contrib.auth.models import Group

        self.user.is_superuser = False
        self.user.save()
        self.user.groups.add(Group.objects.get_or_create(name="editor")[0])
        catalog = "/desk/catalog/"
        data = {"pid": self.p.pk, "revision": 0, "archive": 1}
        self.assertNotContains(self.client.get(catalog), 'name="archive" value="1">В архив')
        self.assertEqual(self.client.post(catalog, data).status_code, 403)
        self.p.refresh_from_db()
        self.assertFalse(self.p.archived)
        self.p.published = {}
        self.p.save()
        self.assertEqual(self.client.post(catalog, data).status_code, 302)
        self.assertContains(self.client.get(catalog + "garden/"), "В архиве")

    def test_seller_page_review_does_not_confirm_inventory(self):
        url = "/desk/catalog/garden/"
        link = self.p.link
        link.status, link.confirmed, link.event_id = "На сверке", False, ""
        link.data = {"url": "https://www.ticketland.ru/teatry/test/garden/"}
        link.save()
        self.assertContains(self.client.get(url), "Подтвердить только страницу")
        data = {"action": "page", "candidate": link.pk, "revision": 0}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        link.refresh_from_db()
        self.assertFalse(link.confirmed)
        self.assertEqual(link.status, "Карточка")
        self.assertEqual(self.client.get("/desk/shows/").context["page"].paginator.count, 0)
        self.client.post(url, {"action": "undo", "revision": 1})
        link.refresh_from_db()
        self.assertEqual(link.status, "На сверке")
        link.data = {"url": "https://www.ticketland.ru.example.com/garden/"}
        link.save()
        self.assertNotContains(self.client.get(url), "Подтвердить только страницу")
        self.assertEqual(self.client.post(url, {**data, "revision": 2}).status_code, 409)
        link.refresh_from_db()
        self.assertFalse(link.confirmed)
        self.assertEqual(link.status, "На сверке")

    def test_matrix_queue_counts_cells_and_never_undoes_other_plays_from_card(self):
        from curator.models import Assessment, Change, Criterion
        other = Production.objects.create(pk="field", title="Поле", theatre=self.p.theatre, work=self.p.work)
        cells = []
        for i, code in enumerate(("classic", "avant")):
            c, _ = Criterion.objects.get_or_create(pk=code, defaults={"name": code, "order": i})
            for p in (self.p, other):
                cells.append(Assessment.objects.create(production=p, criterion=c, proposed="Проверить"))
        row = Change.objects.create(actor=self.user, kind="matrix", after={str(a.pk): {} for a in cells})
        page = self.client.get("/desk/matrix/?mark=Проверить")
        self.assertEqual(page.context["matching_cells"], 4)
        self.assertContains(page, 'id="undo"')
        self.assertContains(page, 'data-count="4"')
        self.assertNotContains(self.client.get("/desk/matrix/?pid=garden"), 'id="undo"')
        response = self.client.post("/desk/matrix/?pid=garden", {"undo": row.pk}, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("другие постановки", response.json()["error"])
        self.assertContains(self.client.get("/desk/matrix/?pid=field&archive=1"), "Матрица критериев")


class RecommendationDesk(DeskCase):
    url = "/desk/recommendations/"

    def setUp(self):
        self.client.force_login(self.user)

    def test_replay_distinguishes_extra_fields_from_changed_ranking_and_price(self):
        from curator.replay import preserves_items
        old = [{"pid": "A", "dates": [{"id": "1", "low": 550}]}, {"pid": "B", "dates": []}]
        new = [{"pid": "A", "age_note": "", "dates": [{"id": "1", "low": 550, "category": "parents"}]}, old[1]]
        self.assertTrue(preserves_items(old, new))
        self.assertFalse(preserves_items(old, new[::-1]))
        self.assertFalse(preserves_items(old, new[1:]))
        self.assertFalse(preserves_items(new, old))
        new[0]["dates"][0]["low"] = 700
        self.assertFalse(preserves_items(old, new))

    def test_replay_shows_changed_explanation_without_reporting_different_shows(self):
        run = self.client.post(self.url, {"profile": "A"}).context["run"]
        run.result["message"] = "Историческое пояснение"
        run.save()
        page = self.client.get(self.url, {"run": run.pk})
        self.assertContains(page, "Изменилось пояснение")
        self.assertNotContains(page, "Повтор совпал с исходной выдачей")
        self.assertNotContains(page, "Сравнение весов")

    def test_bad_profile_preserves_manual_inputs(self):
        form = {"profile": "manual", "start": "2027-01-03", "end": "2027-01-01", "age": 0}
        response = self.client.post(self.url, form)
        self.assertContains(response, 'id="scenario"', status_code=400)
        self.assertContains(response, 'value="2027-01-03"', status_code=400)
        self.assertContains(response, "Конец периода раньше начала", status_code=400)
        self.assertContains(self.client.get(self.url + "?run=wrong"), "запрос", status_code=400)

    def test_new_profile_and_zero_weights_after_replay(self):
        first = self.client.post(self.url, {"profile": "A"}).context["run"]
        second = self.client.post(self.url + "?run=" + str(first.pk), {"profile": "B"})
        run = second.context["run"]
        self.assertNotEqual(run.pk, first.pk)
        self.assertEqual(run.profile["interests"], ["space"])
        self.assertNotContains(second, "Сравнение весов")
        self.assertContains(second, 'href="#rules"')
        change = self.client.post(self.url, {"run": str(run.pk), "group": 0, "motive": 6, "interest": 4})
        self.assertContains(change, "Сравнение весов")
        self.assertContains(change, f"run%3D{run.pk}%26group%3D0")
        for field, weight in (("group", 0), ("motive", 6), ("interest", 4)):
            self.assertContains(change, f'name="{field}" value="{weight}"')
        self.assertNotContains(change, self.show.start.isoformat())
        self.assertContains(change, "Показов в снимке")

    def test_exclusions_start_with_upcoming_shows_in_the_saved_snapshot(self):
        from curator.replay import exclusions

        run = self.client.post(self.url, {"profile": "A"}).context["run"]
        row = run.snapshot["shows"][0]
        run.snapshot["shows"].append({**row, "id": "past", "start": (self.show.start - timedelta(days=8)).isoformat()})
        run.result["excluded"] = {row["id"]: ["age"], "past": ["age"]}
        rejected, _ = exclusions(run, {})
        self.assertEqual(rejected[0][2], self.show.start)

    def test_rule_rollback_identifies_time_and_guards_against_other_changes(self):
        from curator.ranking import current_rules
        live = current_rules()
        response = self.client.post(self.url, {"action": "publish", "base": live.pk + 1,
                                                "group": 2, "motive": 4, "interest": 6})
        self.assertContains(response, "версия", status_code=409)
        self.assertEqual(current_rules().pk, live.pk)


class EditingCases(DeskCase):
    card = "/desk/catalog/garden/"
    prep = "/desk/prep/garden/"

    def setUp(self):
        self.client.force_login(self.user)

    def test_publishing_stale_draft_returns_to_the_editor(self):
        from curator.models import Draft

        Draft.objects.create(production=self.p, revision=2)
        url = self.prep + "publish/"
        data = {"revision": 1, "facts": "on", "rights": "on", "spoilers": "on", "back": "/desk/articles/"}
        response = self.client.post(url, data)
        self.assertContains(response, "Черновик изменился", status_code=409)
        self.assertContains(response, self.prep + "?back=%2Fdesk%2Farticles%2F", status_code=409)
        self.assertContains(self.client.post(url, {**data, "revision": "ф"}), "Редакция", status_code=400)
        self.assertFalse(self.p.versions.exists())

    def test_cast_conflict_preserves_both_versions_and_returns_to_exact_show(self):
        self.show.cast = "Новая версия"
        self.show.save()
        data = {"show": self.show.pk, "revision": 8, "artist": "Моя версия", "reason": "Сайт театра",
                "back": "/desk/shows/?page=2"}
        response = self.client.post(self.card + "cast/", data)
        for value in ("Новая версия", "Моя версия", "Сайт театра"):
            self.assertContains(response, value, status_code=409)
        self.show.refresh_from_db()
        self.assertEqual(self.show.cast, "Новая версия")
        data["revision"] = self.p.revision
        response = self.client.post(self.card + "cast/", data)
        self.assertRedirects(response, self.card + f"?back=%2Fdesk%2Fshows%2F%3Fpage%3D2#show-{self.show.pk}")

    def test_republish_preserves_staging_and_prefills_public_traits(self):
        from curator.guides import FIELDS
        self.p.articles.create(category="classic", basis="assigned", block={"text": "Текст"},
                               published={"guide": FIELDS, "text": "Текст", "revision": 1})
        self.p.published.update(stage_preview=True, poster="https://example.org/poster",
                                genre="Мюзикл", interests=["music"], note="Служебное")
        self.p.save()
        form = self.client.get(self.card)
        self.assertContains(form, 'value="Мюзикл"')
        self.assertContains(form, 'value="music" checked')
        self.assertNotContains(form, 'value="Служебное"')
        response = self.client.post(self.card, {"revision": 0, "title": "Сад зимой",
            "action": "publish", "reason": "Уточнение", "note": "Приватная запись"})
        self.assertEqual(response.status_code, 302)
        self.p.refresh_from_db()
        self.assertEqual(self.p.published["title"], "Сад зимой")
        self.assertTrue(self.p.published["stage_preview"])
        self.assertTrue(self.p.published["poster"].endswith("poster"))
        self.assertEqual(self.p.published["interests"], ["music"])
        self.assertNotIn("note", self.p.published)
        self.assertEqual(self.client.get("/visit/play/garden/").status_code, 200)

    def test_history_and_source_zero(self):
        self.p.link.data = {"age": 0}
        self.p.link.save()
        self.p.changes.create(kind="article_publish", reason="classic")
        response = self.client.get(self.card)
        self.assertContains(response, "возраст 0+")
        self.assertContains(response, "Классика")
        self.assertNotContains(response, "· None ·")
        self.assertNotContains(response, "Вернуть предыдущую версию")

    def test_multiple_traits_clear_and_preserve_legacy(self):
        Production.objects.filter(pk=self.p.pk).update(details={"interests": ["legacy"]})
        data = {"revision": 0, "reason": "Сверка", "traits": 1,
                "interests": ["acting", "music", "legacy"], "motives": ["beauty", "feel"]}
        self.assertEqual(self.client.post(self.card, data).status_code, 302)
        self.p.refresh_from_db()
        self.assertEqual(self.p.details["interests"], data["interests"])
        self.assertEqual(self.p.details["motives"], data["motives"])
        self.assertContains(self.client.get(self.card), 'value="legacy" checked')
        self.client.post(self.card, {"revision": 1, "reason": "Снять", "traits": 1})
        self.p.refresh_from_db()
        self.assertEqual(self.p.details, {"interests": [], "motives": []})

    def test_invalid_trait_and_card_conflict_preserve_input(self):
        data = {"revision": 0, "reason": "Сверка", "title": "Сад весной", "interests": "acntig"}
        self.assertContains(self.client.post(self.card, data), 'value="Сад весной"', status_code=409)
        self.assertEqual(Production.objects.get(pk=self.p.pk).details, {})
        data.update(revision=7, interests="acting")
        self.assertContains(self.client.post(self.card, data), 'value="Сад весной"', status_code=409)

    def test_conflict_returns_submitted_text_and_stale_revision(self):
        data = {"action": "draft", "revision": 0, "intro": "Опорная версия"}
        self.client.post(self.prep, data)
        data["intro"] = "Моя правка"
        response = self.client.post(self.prep, data)
        self.assertContains(response, ">Моя правка</textarea>", status_code=409)
        self.assertContains(response, 'name="revision" type="hidden" value="0"', status_code=409)
        self.assertEqual(self.p.draft.blocks[0]["text"], "Опорная версия")

    def test_back_works_across_tabs(self):
        for url in (self.prep, "/desk/matrix/?pid=garden"):
            path = url + ("&" if "?" in url else "?") + "back=%2Fdesk%2Fcatalog%2F%3Fq%3Dsad%23p-garden"
            self.assertContains(self.client.get(path), 'href="/desk/catalog/?q=sad#p-garden"')


class ArticleCases(DeskCase):
    url = "/desk/prep/garden/generate/"
    prep = "/desk/prep/garden/"

    def setUp(self):
        self.client.force_login(self.user)

    def test_only_approved_template_version(self):
        import hashlib
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from zipfile import ZipFile
        from curator.articles import FORMATS, load_prompt
        now = timezone.localdate()
        year = now.year - (now.month < 9)
        lines = ["Название спектакля: [УКАЗАТЬ]", "Театр: [УКАЗАТЬ]", f"Театральный сезон: {year}-{year+1}"]
        xml = ("<doc>" + "".join(f"<p><t>{line}</t></p>" for line in lines) + "</doc>").encode()
        with TemporaryDirectory() as root, patch.dict("os.environ", VV_PROMPT_DIR=root):
            manifest = Path(root) / "versions.json"
            manifest.write_text(json.dumps({"classic": hashlib.sha256(xml).hexdigest()}))
            with ZipFile(Path(root) / "classic.docx", "w") as archive:
                archive.writestr("word/document.xml", xml)
            self.assertIn("Сад", load_prompt(self.p, FORMATS["classic"])[0])
            manifest.write_text(json.dumps({"classic": "unapproved"}))
            with self.assertRaises(ValueError):
                load_prompt(self.p, FORMATS["classic"])

    def test_select_and_expand_templates(self):
        from curator.articles import FORMATS, render_prompt
        self.assertEqual(len(FORMATS), 12)
        self.assertEqual(len({t.file for t in FORMATS.values()}), 8)
        self.assertNotIn("mask", FORMATS)
        self.assertEqual({code for code, fmt in FORMATS.items() if fmt.file == "shared"},
                         {"friends", "mother_daughter", "parents", "couple", "catharsis"})
        for code, spec in FORMATS.items():
            first = "Название спектакля: [УКАЗАТЬ]\nТеатр: [УКАЗАТЬ]"
            original = first + "\nТеатральный сезон: 2026-2027\nТекст"
            if code == "star":
                original = original.replace("[УКАЗАТЬ]", "А.Збруев", 1).replace("[УКАЗАТЬ]", "Ленком")
                original += "\nПример «А. Збруев…» в «Ленкоме»"
            if code == "child_7_11":
                original += "\nНазвание: [УКАЗАТЬ]\nТеатр: [УКАЗАТЬ]"
            out = render_prompt(original, spec, "Сад", "Сцена")
            self.assertNotIn("[УКАЗАТЬ]", out)
            self.assertIn("Название спектакля: Сад\nТеатр: Сцена", out)
            self.assertEqual(out.count("Театр: Сцена"), 2 if code == "child_7_11" else 1)
            if code == "star":
                self.assertIn("Пример «А. Збруев…»", out)
        with self.assertRaises(ValueError):
            render_prompt("неверный файл", FORMATS["classic"], "А", "Б")

    def test_manual_overrides_proposal(self):
        from curator.articles import article_options
        from curator.models import Assessment, Criterion
        for code, status in (("avant", "Нет"), ("parents", "Да"), ("wow", ""), ("mask", "Да")):
            criterion, _ = Criterion.objects.get_or_create(
                code=code, defaults={"name": code, "order": 1, "group": "test"})
            Assessment.objects.create(production=self.p, criterion=criterion, proposed="Да",
                                      decision={"status": status} if status else {})
        suggested = article_options(self.p)["recommended"]
        self.assertEqual({o["code"] for o in suggested}, {"parents", "wow"})
        self.assertTrue(any("Предварительно" in o["basis"] for o in suggested))

    @patch("curator.articles.call_openai")
    def test_denied_or_unsupported_never_sends(self, call):
        from django.test import Client
        from django.core.cache import cache
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.url, {"category": "classic"}).status_code, 403)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        for code in ("mask", "../test", "unknown", ""):
            self.assertEqual(self.client.post(self.url, {"category": code}).status_code, 400)
        with patch.dict("os.environ", OPENAI_API_KEY=""):
            self.assertEqual(self.client.post(self.url, {"category":"wow"}).status_code, 503)
        cache.set("article:garden", True, 60)
        self.addCleanup(cache.delete, "article:garden")
        with patch.dict("os.environ", OPENAI_API_KEY="mock"):
            self.assertEqual(self.client.post(self.url, {"category": "wow"}).status_code, 429)
        self.client.force_login(get_user_model().objects.create_user(username="reader"))
        self.assertEqual(self.client.post(self.url, {"category": "wow"}).status_code, 403)
        call.assert_not_called()

    @patch.dict("os.environ", OPENAI_API_KEY="fake-private")
    @patch("curator.articles.load_prompt", return_value=("PRIVATE TEMPLATE", "version1"))
    @patch("curator.articles.call_openai")
    def test_preview_save_and_publication(self, call, load):
        from curator.publication import publish, read_prep
        from curator.models import Draft, Publication
        text = "А" * 2100
        from tools.check_article_costs import response
        call.return_value = response()
        call.return_value["output"][-1]["content"][0]["text"] = text
        reply = self.client.post(self.url, {"category": "classic", "title": "Чужая карточка"})
        self.assertEqual(reply.status_code, 200)
        for value in (b"fake-private", b"PRIVATE TEMPLATE"):
            self.assertNotIn(value, reply.content)
        self.assertFalse(Draft.objects.exists())
        self.assertFalse(Publication.objects.exists())
        from curator.articles import article_token
        data = {"action": "draft", "revision": 0, "article": text, "article_meta": reply.json()["meta"]}
        self.assertEqual(self.client.post(self.prep, data).status_code, 302)
        draft = Draft.objects.get()
        self.assertEqual(draft.blocks[0]["article"]["category"], "classic")
        with self.assertRaises(ValueError):
            publish(draft,self.user)
        source = self.p.sources.create(url="https://example.com", author="Театр", fact="Сад")
        data["article_meta"] = article_token(self.p.pk, draft.blocks[0]["article"])
        self.client.post(self.prep, {**data, "article": "А\r\n" * 1250 + "А", "revision": 1,
                                     "src_article": source.pk})
        draft.refresh_from_db()
        with self.assertRaises(ValueError):
            publish(draft,self.user)
        text = "А\n" * 1249 + "АА"
        data["article_meta"] = article_token(self.p.pk, draft.blocks[0]["article"])
        self.client.post(self.prep, {**data, "article": text.replace("\n","\r\n"), "revision": 2,
                                     "src_article": source.pk})
        draft.refresh_from_db()
        publish(draft, self.user)
        version = Publication.objects.get()
        draft.blocks = []
        draft.save()
        self.assertContains(self.client.get(self.prep), f'value="{version.pk}" data-audience="Классика"')
        full = read_prep(self.show.pk,"full",[])
        self.assertEqual(full.blocks[0]["text"], text)
        self.assertNotIn("article", full.blocks[0])
        short = read_prep(self.show.pk,"short",[])
        self.assertFalse(short.blocks)
        self.assertTrue(short.has_article)
        self.assertEqual(self.client.post(self.prep, {**data, "revision": 3, "article_meta": "changed"}).status_code, 409)
        draft.refresh_from_db()
        self.assertEqual(draft.revision, 3)

    @patch.dict("os.environ", OPENAI_API_KEY="fixture-value")
    @patch("curator.articles.load_prompt", return_value=("private prompt", "version1"))
    @patch("curator.articles.HTTPSConnection")
    def test_quota_and_timeout_do_not_leak_or_block_retry(self, connection, load):
        response = connection.return_value.getresponse.return_value
        response.status = 429
        response.read.return_value = b'{"error":{"code":"insufficient_quota","message":"fixture-value"}}'
        first = self.client.post(self.url, {"category": "wow"})
        self.assertEqual(first.status_code, 502)
        self.assertIn("баланс", first.json()["error"])
        self.assertNotIn(b"fixture-value", first.content)
        connection.return_value.getresponse.side_effect = TimeoutError("private prompt")
        retry = self.client.post(self.url, {"category": "wow"})
        self.assertEqual(retry.status_code, 504)
        self.assertNotIn(b"private prompt", retry.content)
        self.assertEqual(connection.return_value.close.call_count, 2)

    def test_web_citations_and_incomplete_output(self):
        from curator.articles import extract_article
        link = "([Театр](https://theatre.example/))"
        part = {"type":"output_text", "text":"Сцена. " + link + "\n\nЗал.", "annotations":[
            {"type":"url_citation", "url":"https://theatre.example/", "title":"Театр",
             "start_index":7, "end_index":7+len(link)},
            {"type":"url_citation", "url":"javascript:alert(1)", "title":"чужой"}]}
        answer = {"status":"completed","output":[{"type":"web_search_call","status":"completed"},
                   {"type":"message","content":[part]}]}
        text, refs = extract_article(answer)
        self.assertEqual(text,"Сцена.\n\nЗал.")
        self.assertEqual(len(refs),1)
        self.assertLessEqual(refs[0]["offset"],7)
        for invalid in ({}, {"status":"incomplete"}, {"status":"completed","output":[answer["output"][1]]}):
            with self.assertRaises(ValueError):
                extract_article(invalid)

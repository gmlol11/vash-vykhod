"""Category-specific reading, billing and publication boundaries."""
import json
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.core.management import call_command

from curator.models import ArticleVariant, Generation
from tools.check_workflows import DeskCase


def notes(what="кресло"):
    return {
        "feature": f"Весь дом здесь заменяет одно {what}. На что тогда опирается память?",
        "watch": f"Когда разговор заходит о продаже, проследите, кто занимает {what}, а кто стоит.",
        "detail": f"Можно поспорить, не стало ли это {what} местом главы семьи.",
        "question": f"Кому из домашних вы доверили бы {what} и почему?",
    }


def answer(fields):
    return {"status": "completed", "usage": {"input_tokens": 400, "output_tokens": 250},
            "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(fields)}]}]}


class GuideCase(DeskCase):
    def setUp(self):
        self.p.published["stage_preview"] = True
        self.p.save()
        self.a = self.variant("parents")
        self.client.force_login(self.user)

    def variant(self, code, **kwargs):
        meta = {"category": code, "revision": 1, "model": "private",
                "sources": [{"url": "https://example.org/play", "title": "Сайт театра", "offset": 22}]}
        return ArticleVariant.objects.create(production=self.p, category=code, basis="assigned",
            block={"kind": "article", "text": code + " В доме старое кресло." * 100, "article": meta}, **kwargs)

    def action(self, action, **data):
        return self.client.post(f"/desk/prep/{self.p.pk}/guide/", {
            "category": self.a.category, "stamp": self.a.updated.isoformat(), "action": action, **data})

    @patch.dict("os.environ", {"OPENAI_API_KEY": "fixture"})
    @patch("curator.articles.send_response")
    def test_paid_request_changes_only_draft_then_publisher_takes_snapshot(self, send):
        send.return_value = answer(notes())
        result = self.action("create")
        self.assertEqual(result.status_code, 200)
        payload = send.call_args.args[0]
        self.assertEqual(payload["model"], "gpt-6-luna")
        self.assertNotIn("tools", payload)
        self.assertIn(self.a.block["text"][:24], payload["input"])
        self.assertEqual(self.action("create").status_code, 409)
        self.assertEqual(send.call_count, 1)
        record = Generation.objects.get()
        self.assertEqual((record.usage["guides"], record.hold_usd), (1, 0))
        self.assertGreater(record.cost_usd, 0)
        self.a.refresh_from_db()
        self.assertEqual(self.a.guide, notes())
        self.assertFalse(self.a.published)
        self.assertEqual(self.action("publish").status_code, 200)
        self.a.refresh_from_db()
        published = self.a.published
        self.assertNotIn("private", str(published))
        self.assertNotIn("offset", str(published))
        self.assertEqual(published["guide"], notes())
        self.assertEqual(self.action("save", **notes("письмо")).status_code, 200)
        self.a.refresh_from_db()
        self.assertEqual(self.a.published, published)
        self.assertEqual(self.a.guide, notes("письмо"))

    @patch.dict("os.environ", {"OPENAI_API_KEY": "fixture"})
    @patch("curator.articles.send_response")
    def test_bad_reply_is_billed_but_keeps_guide(self, send):
        self.a.guide = notes()
        self.a.save()
        send.return_value = answer({"watch": "Смотрите."})
        self.assertEqual(self.action("create").status_code, 502)
        self.a.refresh_from_db()
        self.assertEqual(self.a.guide, notes())
        self.assertEqual(Generation.objects.get().state, "invalid")

    def test_no_bulk_side_effects_without_apply_or_incomplete_guide(self):
        from django.core.management.base import CommandError
        self.assertEqual(self.action("publish").status_code, 400)
        self.assertEqual(self.action("save", **dict(notes(), question=" ")).status_code, 400)
        self.a.guide = notes()
        self.a.save()
        call_command("prepare_guides", publish=True)
        self.a.refresh_from_db()
        self.assertFalse(self.a.published)
        self.variant("classic")
        with self.assertRaises(CommandError):
            call_command("prepare_guides", apply=True, publish=True)
        self.a.refresh_from_db()
        self.assertFalse(self.a.published)

    def test_editor_cannot_publish(self):
        self.user.is_superuser = False
        self.user.save()
        self.user.groups.add(Group.objects.get_or_create(name="editor")[0])
        self.assertEqual(self.action("save", **notes()).status_code, 200)
        self.a.refresh_from_db()
        self.assertEqual(self.action("publish").status_code, 403)

    def mark(self, code, production=None):
        from curator.models import Assessment, Criterion
        criterion = Criterion.objects.get_or_create(code=code, defaults={"name": code, "group": "test", "order": 1})[0]
        Assessment.objects.create(production=production or self.p, criterion=criterion, proposed="Да", reason="Факт")

    def publish_both(self):
        self.mark("classic")
        self.mark("parents")
        self.a.guide = notes()
        self.a.save()
        self.variant("classic", guide=notes("письмо"))
        call_command("prepare_guides", publish=True, apply=True)

    def recommend(self, **payload):
        with patch("curator.ranking.refresh_if_due"):
            return self.client.post("/api/recommendations/", payload, content_type="application/json").json()

    def test_selected_category_is_sealed_by_server_for_short_and_full(self):
        from curator.models import Program
        self.publish_both()
        key = str(self.show.pk)
        for company, code, prop in [("parents", "parents", "кресло"), ("friends", "classic", "письмо")]:
            result = self.recommend(company=company, signals=["classic"])
            date = result["items"][0]["dates"][0]
            self.assertEqual(date["category"], code)
            program = self.client.post("/api/program/", {"run_id": result["run_id"], "chosen": [key],
                "categories": {key: "fake"}}, content_type="application/json").json()
            self.assertEqual(program["shows"][0]["category"], code)
            program = Program.objects.get()
            self.assertEqual(program.categories, {key: code})
            url = f"/api/shows/{key}/prep/?category=fake"
            short = self.client.get(url + "&depth=short").json()
            self.assertEqual(short["category"], code)
            self.assertEqual(len(short["guide"]), 4)
            self.assertIn(prop, short["guide"][1]["text"])
            self.assertEqual(short["blocks"], [])
            full = self.client.get(url).json()
            self.assertTrue(full["blocks"][0]["text"].startswith(code))
            self.assertNotIn("private", str(full))
            self.assertNotIn("revision", str(full))
            program.categories = {}
            program.save()
            self.assertEqual(self.client.get(url).json()["category"], code)

    def test_unconfirmed_angle_keeps_the_article_and_leaves_no_new_generation_job(self):
        from curator.library import plan
        from curator.models import Assessment
        self.mark("parents")
        self.mark("avant")
        Assessment.objects.filter(criterion_id="parents").update(published={"status": "Нет"})
        Assessment.objects.filter(criterion_id="avant").update(proposed="Проверить")
        self.a.basis = "general"
        self.a.guide = notes()
        self.a.save()
        call_command("prepare_guides", publish=True, apply=True)
        self.assertEqual(plan(), [(self.p, "parents", "general")])
        for suffix in ("", "?category=parents"):
            result = self.client.get("/api/plays/garden/prep/" + suffix).json()
            self.assertEqual(result["category_label"], "")
            self.assertEqual(len(result["guide"]), 4)
        self.assertEqual(self.client.get("/api/plays/garden/prep/?category=avant").status_code, 404)
        Assessment.objects.filter(criterion_id="parents").update(published={"status": "Да"})
        self.assertTrue(self.client.get("/api/plays/garden/prep/").json()["category_label"])

    def test_review_is_private_specific_to_the_saved_version_and_filterable(self):
        from curator.models import Change
        self.publish_both()
        Change.objects.create(production=self.p, kind="article_review", after={
            "category": "parents", "decision": "Да", "reason": "Семейный разговор",
            "questions": ["Сверить состав"], "edits": ["Уточнили год"],
            "links": [{"title": "Афиша", "url": "https://example.org/cast"},
                      {"title": "Нельзя", "url": "javascript:alert(1)"}],
        })
        for state in ("decisions", "questions", "reviewed"):
            r = self.client.get("/desk/articles/", {"state": state})
            self.assertEqual(r.context["page"].paginator.count, 1)
            for text in ("Семейный разговор", "Сверить состав", "Уточнили год", "https://example.org/cast"):
                self.assertContains(r, text)
            self.assertNotContains(r, "javascript:alert")
        self.assertNotContains(self.client.get("/api/plays/garden/prep/?category=parents"),
                               "example.org/cast")
        self.a.guide = notes("окно")
        self.a.save()
        self.assertNotContains(self.client.get("/desk/articles/"), "Семейный разговор")

    def test_source_count_matches_unique_publishable_links(self):
        manual = self.p.sources.create(url="https://example.org/play", author="Театр", fact="Сад")
        self.a.block["source"] = str(manual.pk)
        self.a.block["article"]["sources"].extend([
            {"url": "http://example.org/insecure"}, {"url": manual.url},
        ])
        self.a.save()
        response = self.client.get("/desk/articles/")
        row = next(r for r in response.context["page"] if r["code"] == "parents")
        self.assertEqual(row["sources"], 1)

    def test_selected_article_and_mobile_menu_have_a_stable_initial_layout(self):
        self.a.guide = notes()
        self.a.save()
        url = "/desk/prep/garden/"
        self.assertContains(self.client.get(url), '<section id="article-result">')
        self.variant("friends")
        self.assertContains(self.client.get(url), '<section id="article-result" hidden>')
        page = self.client.get(url, {"variant": "parents"})
        self.assertContains(page, 'aria-pressed="true" data-variant="parents"')
        self.assertContains(page, 'aria-controls="sections" aria-expanded="false"')
        self.assertContains(page, f'id="result-text" tabindex="-1">{self.a.block["text"]}</div>')
        self.assertContains(page, 'required>' + self.a.guide['watch'] + '</textarea>')

    def test_manual_category_can_use_a_verified_source_from_this_production(self):
        from curator.articles import FORMATS
        url = "/desk/prep/garden/save-article/"
        source = self.p.sources.create(url="https://example.org/stage", author="Театр", fact="Сад")
        form = {"category": "wow", "text": "Я" * FORMATS["wow"].low}
        self.assertEqual(self.client.post(url, {**form, "source": source.pk + 10}).status_code, 400)
        saved = self.client.post(url, {**form, "source": source.pk})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["citations"][0]["url"], source.url)
        item = self.p.articles.get(category="wow")
        item.guide = notes()
        item.save()
        publish = {"action": "publish", "category": "wow", "stamp": item.updated.isoformat()}
        response = self.client.post("/desk/prep/garden/guide/", publish)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["live"])
        self.assertContains(self.client.get("/desk/prep/garden/"), 'id="variant-source"')

    def test_library_tracks_visible_articles_and_yo_search(self):
        self.publish_both()
        self.p.published["title"] = "Чёрная курица"
        self.p.save()
        response = self.client.get("/desk/articles/", {"q": "черная", "state": "live"})
        self.assertEqual(response.context["page"].paginator.count, 2)
        self.assertContains(response, 'id="article-garden-classic"')
        self.p.archived = True
        self.p.save()
        page = self.client.get("/desk/articles/")
        self.assertEqual(page.context["counts"]["live"], 0)
        self.assertEqual(page.context["counts"]["saved"], 2)
        self.assertNotContains(page, "/visit/play/garden/")
        self.assertContains(page, "В архиве")

    def test_editor_identifies_context_and_published_versions(self):
        self.publish_both()
        back = "/desk/articles/?state=live#article-garden-classic"
        result = self.client.get("/desk/prep/garden/", {"back": back, "variant": "classic"})
        self.assertContains(result, "Опубликовано по категориям · 2")
        self.assertContains(result, 'href="/desk/articles/" aria-current="page"')
        self.assertContains(result, "Доступно по лимиту")
        self.assertNotContains(result, "Общая подготовка · Нет текста")

    def test_only_public_versions_visible_without_show(self):
        self.publish_both()
        self.assertEqual(self.client.get("/visit/play/garden/?category=classic").status_code, 200)
        url = "/api/plays/garden/prep/"
        self.assertEqual(len(self.client.get(url).json()["choices"]), 2)
        self.assertEqual(self.client.get(url + "?category=classic").json()["category"], "classic")
        self.a.published = {}
        self.a.save()
        self.assertEqual(self.client.get(url + "?category=parents").status_code, 404)
        self.p.archived = True
        self.p.save()
        self.assertEqual(self.client.get(url + "?category=classic").status_code, 404)

    def test_additional_play_keeps_original_category_when_marks_change(self):
        from datetime import timedelta
        from curator.models import Production, Show, SourceLink, Work
        self.publish_both()
        p = Production.objects.create(pk="guest", title="Другой", theatre=self.p.theatre,
            work=Work.objects.create(title="Другой"), published={"title": "Другой", "age": 12,
            "stage_preview": True, "minutes": 90})
        SourceLink.objects.create(production=p, event_id="90", confirmed=True)
        s = Show.objects.create(production=p, start=self.show.start+timedelta(days=2),
            checked=self.show.checked, tickets=3, low=500, external_id="98", url=self.show.url)
        self.mark("classic", p)
        self.mark("parents", p)
        run = self.recommend(company="parents", signals=["classic"], catalog_pids=["garden"])
        selection = {"run_id": run["run_id"], "chosen": [str(self.show.pk)]}
        def post(**extra):
            return self.client.post("/api/program/", {**selection, **extra}, content_type="application/json").json()
        self.assertEqual(post(preview=True)["items"][0]["dates"][0]["category"], "parents")
        p.assessments.filter(criterion_id="parents").delete()
        self.assertEqual(post(additions=[str(s.pk)])["shows"][1]["category"], "parents")

    @patch.dict("os.environ", {"OPENAI_API_KEY": "fixture"})
    @patch("curator.articles.send_response")
    def test_partial_batch_does_not_repeat_or_lose_success(self, send):
        from django.core.management.base import CommandError
        other = self.variant("classic")
        send.side_effect = [answer({"detail": "Не готово"}), answer(notes()), answer(notes("письмо"))]
        with self.assertRaises(CommandError):
            call_command("prepare_guides", apply=True)
        other.refresh_from_db()
        self.assertEqual(other.guide, notes())
        call_command("prepare_guides", apply=True)
        self.a.refresh_from_db()
        self.assertEqual(self.a.guide, notes("письмо"))
        self.assertEqual(send.call_count, 3)
        self.assertEqual(Generation.objects.filter(usage__guides=1).count(), 3)

    def test_new_text_cannot_publish_previous_notes(self):
        from curator.editor import variant_data
        self.publish_both()
        self.a.refresh_from_db()
        original = self.a.published
        response = self.client.post("/desk/prep/garden/save-article/", {"category": "parents",
            "text": self.a.block["text"] + " В зале гаснет свет.", "meta": variant_data(self.a)["meta"]})
        self.assertEqual(response.status_code, 200)
        self.a.refresh_from_db()
        self.assertEqual(self.a.guide, {})
        self.assertEqual(self.action("publish").status_code, 400)
        self.assertEqual(self.a.published, original)

    @patch.dict("os.environ", {"OPENAI_API_KEY": "fixture"})
    @patch("curator.articles.call_openai")
    def test_curator_shortens_preview_without_changing_existing_text(self, send):
        original = self.a.block["text"]
        long_text = "\n\n".join(["Разговор о доме. " * 18] * 9).strip()
        compact = {f"p{i}": "Разговор о доме. " * 4 for i in range(9)}
        send.return_value = answer(compact)
        def shorten(text):
            return self.client.post("/desk/prep/garden/generate/", {
                "category": "parents", "action": "shorten", "text": text})
        self.assertEqual(shorten(original).status_code, 400)
        send.assert_not_called()
        result = shorten(long_text).json()
        self.assertTrue(2000 <= len(result["text"]) <= 2500)
        self.assertTrue(send.call_args.kwargs["editing"])
        self.assertTrue(send.call_args.kwargs["compact"])
        self.assertIn("₽", result["cost"])
        self.a.refresh_from_db()
        self.assertEqual(self.a.block["text"], original)
        self.assertEqual(Generation.objects.get().usage["edits"], 1)

    def test_catalog_and_dashboard_count_variants_without_mutating_shared_status(self):
        from django.utils.timezone import now
        from curator.catalog import select_catalog
        for summary in [False, True]:
            self.assertFalse(select_catalog({"prep": "Нет текста"}, now(), summary=summary).exists())
            self.assertTrue(select_catalog({"prep": "Черновик"}, now(), summary=summary).exists())
        self.publish_both()
        self.assertEqual(select_catalog({"prep": "Опубликовано"}, now()).get().prep_display, "Опубликовано")
        self.assertEqual(select_catalog({"prep": "Опубликовано"}, now(), summary=True).count(), 1)
        self.p.refresh_from_db()
        self.assertEqual(self.p.prep_status, "Нет текста")
        self.assertContains(self.client.get("/desk/catalog/garden/"), "Подготовка опубликована")

    @patch("curator.ranking.refresh_if_due")
    def test_poster_links_only_published_articles_and_keeps_closed_shows_closed(self, refresh):
        def poster():
            return self.client.get("/api/afisha/").json()["items"][0]
        self.assertNotIn("preparations", poster())
        self.publish_both()
        self.assertEqual(poster()["preparations"], ["classic", "parents"])
        item = self.recommend(company="parents")["items"][0]
        self.assertIn(item["dates"][0]["category"], item["preparations"])
        self.show.active = False
        self.show.save()
        self.assertEqual(poster()["dates"], [])
        self.assertEqual(poster()["preparations"], ["classic", "parents"])
        self.a.published = {}
        self.a.save()
        self.assertEqual(poster()["preparations"], ["classic"])

"""Offline checks for edition storage and the shared spend limit."""
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase

from curator.articles import generate_one
from curator.models import ArticleVariant, Draft, Generation, Publication
from curator.usage import charge, budget, reserve, BudgetStop
from tools.check_workflows import DeskCase


def response(n=2100):
    return {"id": "resp_mock", "model": "gpt-6-luna", "status": "completed",
            "output": [{"type": "web_search_call", "status": "completed", "action": {"type": "search"}},
                       {"type": "web_search_call", "status": "completed", "action": {"type": "open_page"}},
                       {"type": "message", "content": [{"type": "output_text", "text": "Я"*n,
                           "annotations": [{"type": "url_citation", "title": "Сайт",
                               "url": "https://theatre.example/", "start_index": n, "end_index": n}]}]}],
            "usage": {"input_tokens": 10000, "output_tokens": 1200,
                      "input_tokens_details": {"cached_tokens": 1000, "cache_write_tokens": 2000},
                      "output_tokens_details": {"reasoning_tokens": 50}}}


class CostTests(TestCase):
    def test_usage_meters_writes_reads_and_search(self):
        amount, usage = charge(response())
        self.assertEqual(usage["searches"], 1)
        self.assertEqual(amount, Decimal("0.01156"))
        answer = response()
        answer["usage"]["input_tokens"] += 300000
        self.assertEqual(charge(answer)[0], Decimal("0.07282"))
        for bad in (None, {}, {"input_tokens": -1, "output_tokens": 0}):
            with self.assertRaises(ValueError):
                charge({**answer, "usage": bad})


@patch.dict("os.environ", OPENAI_API_KEY="fixture-value")
@patch("curator.articles.load_prompt", return_value=("private template", "test1"))
@patch("curator.articles.call_openai")
class GenerationTests(DeskCase):
    def test_batch_is_unique_and_does_not_publish(self, send, load):
        send.return_value = response()
        for code in ("classic", "wow", "classic"):
            generate_one(self.p, code, basis="assigned")
        self.assertEqual(send.call_count, 2)
        self.assertEqual(ArticleVariant.objects.count(), 2)
        self.assertEqual(Generation.objects.count(), 2)
        self.assertEqual(budget()["spent"], Decimal("0.02312"))
        self.assertEqual(budget()["held"], 0)
        self.assertFalse(Draft.objects.exists() or Publication.objects.exists())

    def test_manual_choice_requires_save_and_checks_revision(self, send, load):
        send.return_value = response()
        preview = generate_one(self.p, "classic")
        self.assertFalse(ArticleVariant.objects.exists())
        self.client.force_login(self.user)
        url = "/desk/prep/garden/"
        data = {"action":"draft", "revision":0,"article":preview["text"],"article_meta":preview["meta"]}
        self.assertEqual(self.client.post(url,data).status_code,302)
        variant = ArticleVariant.objects.get()
        self.assertEqual(variant.block["text"], preview["text"])
        self.assertEqual(self.client.post(url,{**data,"revision":1,"article":"чужая правка"}).status_code,409)
        self.assertEqual(ArticleVariant.objects.get().block,variant.block)
        self.assertEqual(Draft.objects.get().revision,1)

    def test_cap_blocks_both_modes(self, send, load):
        Generation.objects.create(production=self.p, category="wow", model="gpt-6-luna",
                                  state="done", cost_usd=Decimal("22.20"))
        for basis in ("assigned", ""):
            with self.assertRaises(BudgetStop):
                generate_one(self.p,"classic",basis=basis)
        send.assert_not_called()

    def test_lost_reply_keeps_reservation(self, send, load):
        send.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError):
            generate_one(self.p,"classic",basis="assigned")
        self.assertGreater(budget()["held"], 0)
        with self.assertRaises(BudgetStop):
            generate_one(self.p,"classic",basis="assigned")
        self.assertEqual(send.call_count,1)

    def test_incomplete_response_is_charged_but_not_accepted(self, send, load):
        send.return_value={**response(),"status":"incomplete"}
        with self.assertRaises(ValueError):
            generate_one(self.p,"classic",basis="assigned")
        self.assertEqual(budget()["spent"], Decimal("0.01156"))
        self.assertFalse(ArticleVariant.objects.exists())

    def test_plan_and_safe_resume(self, send, load):
        from io import StringIO
        from django.core.management import call_command
        from curator.library import plan
        from curator.models import Assessment, Criterion
        for code, mark in (("avant", "Проверить"), ("classic", "Проверить"), ("mask", "Да")):
            item, _ = Criterion.objects.get_or_create(
                code=code, defaults=dict(name=code, order=1, group="test"))
            Assessment.objects.create(production=self.p, criterion=item, proposed=mark)
        self.assertEqual(plan(), [(self.p, "avant", "candidate")])
        Assessment.objects.filter(production=self.p).update(proposed="Да")
        self.assertEqual({code for _, code, basis in plan() if basis=="assigned"}, {"classic", "avant"})
        send.return_value = response()
        call_command("generate_articles", stdout=StringIO())
        send.assert_not_called()
        for limit in (1, 5, 5):
            call_command("generate_articles", apply=True, limit=limit, stdout=StringIO())
        self.assertEqual(send.call_count, 2)
        self.assertEqual(ArticleVariant.objects.count(), 2)
        self.assertFalse(Draft.objects.exists() or Publication.objects.exists())

    def test_library_access_filters_and_saved_variants(self, send, load):
        send.return_value = response()
        generate_one(self.p, "classic", basis="assigned")
        generate_one(self.p, "wow", basis="candidate")
        self.assertIn(self.client.get("/desk/articles/").status_code, [302, 403])
        self.client.force_login(self.user)
        res = self.client.get("/desk/articles/", {"q": "сад", "category": "wow", "state": "candidate"})
        self.assertContains(res, "variant=wow")
        self.assertNotContains(res, "variant=classic")
        self.assertEqual(res.context["page"].paginator.count, 1)
        self.assertEqual(res.context["budget"]["spent"], Decimal("0.02312"))
        card = self.client.get("/desk/prep/garden/?variant=wow")
        for code in ("classic", "wow"):
            self.assertContains(card, f'data-variant="{code}"')
        self.assertContains(card, "История расходов")
        self.assertContains(card, "Веб-поиск")
        self.assertEqual(len(card.context["charges"]), 2)
        self.assertNotContains(card, "fixture-value")
        self.assertNotContains(card, "private template")
        self.assertFalse(Draft.objects.exists() or Publication.objects.exists())

    def test_near_miss_is_edited_from_its_new_length_and_metered(self, send, load):
        from curator.articles import polish_one
        send.side_effect = [response(3400), response(2599), response(2321)]
        generate_one(self.p, "avant", basis="assigned")
        self.assertTrue(polish_one(self.p, "avant"))
        self.assertEqual(len(send.call_args_list[-1].args[0]), 2599)
        self.assertEqual(list(Generation.objects.order_by("pk").values_list("state", flat=True)),
                         ["done","off_length","done"])
        self.assertEqual(budget()["held"], 0)
        self.assertEqual(len(ArticleVariant.objects.get().block["text"]),2321)

    def test_fit_whole_paragraphs_after_failed_length_request(self, send, load):
        import json
        from curator.articles import fit_paragraphs, FORMATS
        paragraphs = ["Абзац "+str(i)+" "+("театр и сцена " * 31).strip()+"." for i in range(7)]
        text = "Заголовок" + "\n\n" + "\n\n".join(paragraphs)
        short = {"p"+str(2*(i+1)): "Абзац "+str(i)+" "+("театр " * 24).strip()+"." for i in range(7)}
        fitted = fit_paragraphs(text, json.dumps(short, ensure_ascii=False), FORMATS["avant"])
        self.assertTrue(2000 <= len(fitted) <= 2500)
        head, *parts = fitted.split("\n\n")
        self.assertEqual(head, "Заголовок")
        self.assertEqual(len(parts), 7)
        for i, part in enumerate(parts):
            self.assertIn(part, [paragraphs[i], short[f"p{2*i+2}"]])
        self.assertEqual(fit_paragraphs(text, '{}', FORMATS["avant"]), text)
        self.assertEqual(fit_paragraphs(text, '{"p2":"Оборванная фраза"}', FORMATS["avant"]), text)

    def test_no_retry_without_progress(self, send, load):
        from curator.articles import polish_one
        send.side_effect = [response(3100), response(3220)]
        generate_one(self.p, "avant", basis="assigned")
        self.assertFalse(polish_one(self.p, "avant"))
        self.assertEqual(send.call_count, 2)
        self.assertEqual(budget()["held"], 0)
        self.assertEqual(len(ArticleVariant.objects.get().block["text"]),3100)

    def test_identity_uses_confirmed_public_fields_only(self, send, load):
        from curator.articles import identity
        self.p.theatre.name = "ТТД"
        self.p.link.data = dict(venue="Театр Терезы Дуровой", organizer="Театриум",
                                ticketlandTitle="Сад", url="https://www.ticketland.ru/teatry/garden?secret=1",
                                note="PRIVATE", performances=["PRIVATE"])
        theatre, facts = identity(self.p)
        self.assertEqual(theatre, "Театр Терезы Дуровой")
        self.assertIn("Театриум", facts)
        self.assertIn("https://www.ticketland.ru/teatry/garden", facts)
        self.assertNotIn("secret", facts)
        self.assertNotIn("PRIVATE", facts)
        self.p.theatre.name = "Труппа"
        self.assertEqual(identity(self.p)[0], "Труппа")
        self.p.link.confirmed = False
        self.assertEqual(identity(self.p), ("Труппа", ""))

    def test_clarification_is_not_an_article_even_after_search(self, send, load):
        data = response()
        data["output"][-1]["content"][0]["text"] = "Уточните, пожалуйста, о какой постановке идёт речь?"
        send.return_value = data
        with self.assertRaises(ValueError):
            generate_one(self.p, "parents", basis="candidate")
        self.assertFalse(ArticleVariant.objects.exists())
        self.assertEqual(Generation.objects.get().state, "invalid")
        self.assertEqual(budget()["spent"], Decimal("0.01156"))

    def test_edit_locks_revision_and_counts_both_requests(self, send, load):
        from curator.articles import polish_one
        send.return_value = response(3200)
        generate_one(self.p, "classic", basis="assigned")
        rewrite = response(2170)
        rewrite["output"] = rewrite["output"][-1:]
        send.return_value = rewrite
        self.assertTrue(polish_one(self.p, "classic"))
        article = ArticleVariant.objects.get()
        self.assertEqual(len(article.block["text"]), 2170)
        self.assertEqual(article.revision, 2)
        self.assertEqual(len(article.block["article"]["sources"]), 1)
        self.assertFalse(polish_one(self.p, "classic"))
        self.assertEqual(send.call_count, 2)
        self.assertEqual(budget()["spent"], Decimal("0.01312"))
        self.assertEqual(Generation.objects.last().usage["edits"], 1)
        self.assertFalse(Draft.objects.exists())

    def test_cleanup_links_without_spending_or_changing_manual_text(self, send, load):
        from curator.articles import polish_one, clean_text
        text, links = clean_text("**Зал**\n\n[Театр](https://theatre.example/) открылся.\n\n"
                                 "Источники: [Обзор](https://example.com/).", [])
        self.assertEqual(text, "Зал\n\nТеатр открылся.")
        self.assertEqual(len(links), 2)
        self.assertTrue(all(x["url"].startswith("https://") for x in links))
        t, refs = clean_text("Автор.¹\n\nСцена. Обзор\n\n¹ Подробности.", [links[-1]])
        self.assertEqual(t, "Автор.\n\nСцена.")
        self.assertEqual(len(refs), 1)
        item = ArticleVariant.objects.create(production=self.p, category="wow", basis="manual",
                                             block={"text":"Ручная правка"}, actor=self.user)
        self.assertFalse(polish_one(self.p, "wow"))
        item.refresh_from_db()
        self.assertEqual(item.block["text"], "Ручная правка")
        send.assert_not_called()

    def test_edit_preserves_concurrent_changes(self, send, load):
        from curator.articles import polish_one
        send.return_value = response(2900)
        generate_one(self.p, "wow", basis="assigned")

        def concurrent(*args, **kwargs):
            ArticleVariant.objects.update(actor=self.user, revision=2, block={"text":"Сверено"})
            return response(2170)

        send.side_effect = concurrent
        self.assertFalse(polish_one(self.p, "wow"))
        self.assertEqual(ArticleVariant.objects.get().block["text"], "Сверено")
        self.assertEqual(Generation.objects.last().state, "superseded")
        self.assertEqual(budget()["held"], 0)

    def test_edit_only_a_category_and_reject_stale_writes(self, send, load):
        send.return_value = response()
        generate_one(self.p, "classic", basis="assigned")
        generate_one(self.p, "wow", basis="candidate")
        self.client.force_login(self.user)
        prep = "/desk/prep/garden/"
        url = prep + "save-article/"
        variants = self.client.get(prep).context["variants"]
        data = {"category": "wow", "meta": variants["wow"]["meta"], "text": "Первая редакция"}
        first = self.client.post(url, data)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(self.client.post(url, {**data, "category":"classic"}).status_code, 400)
        self.assertEqual(self.client.post(url, {**data, "text":"Устаревший текст"}).status_code, 409)
        self.assertEqual(self.client.post(url, {"category":"wow", "text":"Без версии"}).status_code, 409)
        self.assertEqual(self.client.post(url, {"category":"parents", "text":"Для родителей"}).status_code, 200)
        self.assertEqual(self.client.post(url, {"category":"mask", "text":"Без шаблона"}).status_code, 400)
        self.assertEqual(self.client.post(url, {"category":"avant", "text":"  "}).status_code, 400)
        self.assertEqual(ArticleVariant.objects.get(category="wow").block["text"], "Первая редакция")
        self.assertEqual(ArticleVariant.objects.get(category="classic").block["text"], variants["classic"]["text"])
        self.assertEqual(send.call_count, 2)
        self.assertFalse(Draft.objects.exists() or Publication.objects.exists())
        common = {"action":"draft", "revision":0, "article":"Первая редакция",
                  "article_meta":first.json()["meta"]}
        self.assertEqual(self.client.post(prep, common).status_code, 302)
        latest = self.client.get(prep).context["variants"]["wow"]["meta"]
        new = self.client.post(url, {**data,"meta":latest,"text":"Вторая редакция"})
        self.assertEqual(new.status_code, 200)
        self.assertEqual(self.client.post(prep, {**common,"article_meta":latest,"revision":1,"intro":"Вступление"}).status_code, 302)
        self.assertEqual(ArticleVariant.objects.get(category="wow").block["text"], "Вторая редакция")
        self.assertEqual(next(b["text"] for b in Draft.objects.get().blocks if b["kind"]=="article"), "Первая редакция")


class EditingRequestTests(TestCase):
    @patch.dict("os.environ", OPENAI_API_KEY="fixture-value")
    @patch("curator.articles.HTTPSConnection")
    def test_edit_paragraph_targets_without_search(self, connection):
        import json
        from curator.articles import FORMATS, call_openai
        result = connection.return_value.getresponse.return_value
        result.status = 200
        result.read.return_value = b'{"status":"completed"}'
        original = "Заголовок\n\n" + "\n\n".join(["Сцена и декорации. " * 26] * 7)
        call_openai(original, FORMATS["avant"], editing=True)
        request = json.loads(connection.return_value.request.call_args.args[2])
        self.assertEqual(request["input"], original)
        self.assertEqual(request["model"], "gpt-6-luna")
        self.assertNotIn("tools", request)
        self.assertNotIn("include", request)
        self.assertIn("7 абзац", request["instructions"])
        self.assertIn("2500", request["instructions"])
        self.assertFalse(request["store"])

        compact = {"p1": "Первая мысль.", "p2": "Вторая мысль."}
        call_openai(original, FORMATS["avant"], editing=True, compact=compact)
        request = json.loads(connection.return_value.request.call_args.args[2])
        self.assertNotIn("tools", request)
        schema = request["text"]["format"]["schema"]
        self.assertEqual(list(compact), schema["required"])
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(compact, json.loads(request["input"]))

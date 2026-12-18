from django.test import TestCase
from django.contrib.auth.models import User
from curator.models import Production,Theatre,Work
from unittest.mock import patch

class Editor(TestCase):
    def test_draft_without_ai_and_source_isolation(self):
        u=User.objects.create_superuser("pub")
        self.client.force_login(u)
        for k in ["lenkom-sad","fomenko-sad"]:
            Production.objects.create(id=k,title="Сад",work=Work.objects.create(title="Сад"),theatre=Theatre.objects.create(name=k))
        url="/desk/prep/fomenko-sad/"
        self.assertEqual(self.client.get(url).status_code,200)
        self.assertEqual(self.client.post(url,{"action":"source","url":"javascript:test"}).status_code,400)
        from curator.editor import find_sources,save_draft,suggest
        self.client.post(url,{"action":"source","url":"https://example.org/a","fact":"Факт","author":"Театр"})
        self.assertFalse(find_sources("lenkom-sad","Факт"))
        self.assertEqual(len(find_sources("fomenko-sad","Факт")),1)
        d=save_draft("fomenko-sad",[{"kind":"intro","text":"Текст","source":find_sources("fomenko-sad","Факт")[0].pk}],0,u)
        with patch("curator.editor.ask",side_effect=TimeoutError()):
            self.assertEqual(suggest(d),[])
        d.refresh_from_db()
        self.assertEqual(d.blocks[0]["text"],"Текст")
        self.assertFalse(d.published)

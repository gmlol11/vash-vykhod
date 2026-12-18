from django.test import TestCase
from django.contrib.auth.models import User,Group
from django.utils import timezone
from curator.models import Production,Theatre,Work,Show,SourceLink
from curator.editor import save_draft

class PublicationTest(TestCase):
    def test_published_version_stays_visible_until_release(self):
        u=User.objects.create_superuser("pub")
        p=Production.objects.create(id="play",title="Сад",work=Work.objects.create(title="Сад"),theatre=Theatre.objects.create(name="Т"),published={"title":"Сад"})
        SourceLink.objects.create(production=p,confirmed=True)
        s=Show.objects.create(production=p,start=timezone.now(),checked=timezone.now(),external_id="42",cast="Иван")
        url=f"/api/shows/{s.pk}/prep/"
        self.assertEqual(self.client.get(url).status_code,200)
        self.assertEqual(self.client.get(url).json()["status"],"preparing")
        from curator.publication import publish,restore_publication,read_prep
        src=p.sources.create(url="https://example.org/",fact="Факт",author="Редактор")
        def draft(text,n):
            return save_draft("play",[dict(kind="intro",source=src.pk,text=text),dict(kind="cast",source=src.pk,show=s.pk,artist="Иван",text="Иван играет")],n,u)
        v1=publish(draft("Первая",0),u)
        d=draft("Вторая",1)
        self.assertEqual(read_prep(s.pk,"full",[]).version,v1.pk)
        v2=publish(d,u)
        self.assertEqual(read_prep(s.pk,"full",[]).version,v2.pk)
        restore_publication("play",v1.pk,u)
        self.assertEqual(read_prep(s.pk,"short",[]).blocks[0]["text"],"Первая")
        s.cast="Марк"
        s.save()
        self.assertNotContains(self.client.get(url),"Иван")
        editor=User.objects.create_user("editor")
        editor.groups.add(Group.objects.get_or_create(name="editor")[0])
        self.client.force_login(editor)
        self.assertEqual(self.client.post("/desk/prep/play/publish/",{}).status_code,403)
        self.assertEqual(self.client.post("/desk/prep/play/publish/",{"version":v1.pk}).status_code,403)

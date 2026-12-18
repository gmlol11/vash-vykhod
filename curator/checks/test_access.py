from django.contrib.auth.models import Group, User
from django.test import TestCase, Client
from curator.access import can

class Access(TestCase):
    def test_desk_permissions(self):
        user=User.objects.create_user("editor")
        self.assertEqual(self.client.get("/desk/").status_code,302)
        self.client.force_login(user)
        self.assertEqual(self.client.get("/desk/").status_code,403)
        user.groups.add(Group.objects.get_or_create(name="editor")[0])
        self.assertEqual(self.client.get("/desk/").status_code,200)
        self.assertFalse(can(user,"publish"))
        user.groups.add(Group.objects.get_or_create(name="publisher")[0])
        self.assertTrue(can(user,"publish"))
        csrf=Client(enforce_csrf_checks=True)
        csrf.force_login(user)
        self.assertEqual(csrf.post("/desk/logout/").status_code,403)

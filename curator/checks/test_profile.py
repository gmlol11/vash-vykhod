from django.test import TestCase

class ProfileTest(TestCase):
    def test_profile_omissions_and_budget_unit(self):
        post=lambda d:self.client.post("/api/profile/",d,content_type="application/json")
        self.assertEqual(post({}).status_code,200)
        from curator.profile import normalize_profile
        self.assertIsNone(normalize_profile({}).company)
        self.assertEqual(normalize_profile({"seenWorkIds":[3]}).seen_work_ids,[3])
        self.assertEqual(post({"budget_rub":10000}).status_code,400)
        p=normalize_profile({"budget_rub":10000,"budget_unit":"party","author":"classic"})
        self.assertEqual((p.budget_rub,p.budget_unit),(10000,"party"))
        self.assertNotIn("classic",p.signals)
        self.assertEqual(post({"seats":-2}).status_code,400)
        self.assertEqual(post({"start":"2027-02-01","end":"2027-01-30"}).status_code,400)
        self.assertContains(self.client.get("/"),"service-client")

"""Isolated browser pilot. Run via make check-pilot."""

import os
import secrets
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase

from curator.catalog_import import import_catalog
from curator.models import Event, Production, Program, Run, Show
from curator.replay import replay


class Browser(StaticLiveServerTestCase):
    def test_journey(self):
        now = datetime.fromisoformat("2026-12-17T11:00:00+03:00")
        password = secrets.token_urlsafe()
        User.objects.create_superuser("pilot", password=password)
        path = Path(os.environ["VV_CATALOG"])
        self.assertEqual(import_catalog(path, apply=True).created, 554)
        for i, (pid, code) in enumerate(
            [
                ("fomenko-sad", "classic"),
                ("lenkom-sad", "avant"),
                ("VV0497", "wow"),
                ("fomenko-egipet", "parents"),
            ]
        ):
            p = Production.objects.get(pk=pid)
            p.age_check = "Проверено"
            p.published = {
                "title": p.title,
                "minutes": 110,
                "age": 16,
                "fact": "Наблюдение куратора",
            }
            p.save()
            p.link.confirmed = True
            p.link.save()
            p.shows.update(active=False)
            Show.objects.create(
                external_id=f"pilot-{i}",
                production=p,
                checked=now,
                start=now + timedelta(days=i + 1),
                tickets=8,
                low=1000,
                high=2000,
                url="https://www.ticketland.ru/",
            )
            p.assessments.filter(criterion_id=code).update(
                published={"status": "Да", "reason": "Проверено", "source": "Театр"}
            )
        with patch("django.utils.timezone.now", return_value=now):
            subprocess.run(
                ["node", "tools/check_curator_browser.cjs", self.live_server_url],
                env={**os.environ, "PILOT_PASSWORD": password},
                timeout=100,
                check=True,
            )
            self.assertEqual(import_catalog(path, apply=True).created, 0)
            self.assertTrue(Program.objects.exists())
            self.assertTrue(Event.objects.filter(kind="opened").exists())
            for run in Run.objects.all():
                self.assertEqual(
                    replay(run.pk).public_items, run.result["public_items"]
                )
            self.assertEqual(Production.objects.count(), 554)

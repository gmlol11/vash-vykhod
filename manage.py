#!/usr/bin/env python
import os
import sys

from django.core.management import execute_from_command_line

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "service.settings")
if "test" in sys.argv and os.environ.get("TEST_PGPORT"):
    os.environ["PGPORT"] = os.environ["TEST_PGPORT"]
execute_from_command_line(sys.argv)

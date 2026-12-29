.PHONY: serve check

serve:
	python3 -m http.server 4186 --bind 127.0.0.1 --directory docs

check:
	node tools/check_program.cjs
	python3 tools/check_import.py
	python3 tools/check_prep.py
	python3 tools/refresh_ticketland.py --self-check

.PHONY: desk check-curator
desk:
	python manage.py runserver 127.0.0.1:8765
check-curator:
	python manage.py makemigrations --check --dry-run
	python manage.py test curator.checks tools.check_ticketland_venues tools.check_stage_catalog tools.check_workflows tools.check_article_costs tools.check_category_guide --keepdb

.PHONY: check-pilot
check-pilot:
	python manage.py test tools.check_curator_browser --keepdb

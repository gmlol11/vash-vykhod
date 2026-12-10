.PHONY: serve check

serve:
	python3 -m http.server 4186 --bind 127.0.0.1 --directory docs

check:
	node tools/check_program.cjs
	python3 tools/check_import.py
	python3 tools/check_prep.py
	python3 tools/refresh_ticketland.py --self-check

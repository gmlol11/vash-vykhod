"""Проверка редакторской генерации с локальной заменой модельного API."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from generate_prep import draft, prepare_request, request_completion
from build_preparation import build, load_auto, save_card


class PrepCheck(unittest.TestCase):
    def setUp(self):
        card = {"title": "Постановка", "venue": "Площадка", "sources": [
            {"url": "https://example.org/play", "title": "Страница постановки",
             "facts": ["В спектакле три музыканта.", "Музыканты находятся на сцене."]}
        ]}
        self.card = dict(card, id="ticketland-1")
        self.body, self.facts = prepare_request(card)
        self.result = {"synopsis": "В спектакле участвуют три музыканта.",
                       "paragraphs": ["Трое музыкантов играют на сцене.", "Попробуйте проследить за музыкантами во время сцены."],
                       "evidence": [["s1f1"], ["s1f1", "s1f2"], ["s1f2"]]}

    def test_completion_and_provenance(self):
        with patch("generate_prep.http.client.HTTPSConnection") as transport:
            response = transport.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps({"choices": [
                {"finish_reason": "stop", "message": {"content": json.dumps(self.result)}}
            ]}).encode()
            answer = request_completion(self.body, "https://example.org/v1", "test-token")
            self.assertEqual(transport.return_value.request.call_args.args[:2], ("POST", "/v1/chat/completions"))
        generated = draft("production-id", answer, self.facts)
        self.assertEqual(generated["status"], "draft")
        self.assertEqual(generated["sources"]["s1f2"]["url"], "https://example.org/play")

    def test_auto_catalog_and_generation(self):
        with TemporaryDirectory() as directory:
            path = Path(directory, "auto.js")
            path.write_text("window.prepContent.push(...[]);", encoding="utf-8")
            first = build(self.card, None, sources_only=True)
            self.assertEqual((first["autoStatus"], first["paragraphs"]), ("sources_only", []))
            save_card(path, first, None)
            with patch("generate_prep.request_completion", return_value=self.result):
                generated = build(first, first, False, "example-model", "https://example.org", "test-token")
            self.assertEqual(generated["evidence"], self.result["evidence"])
            self.assertEqual(generated["sources"], self.card["sources"])
            self.assertEqual(generated["autoStatus"], "draft")
            save_card(path, generated, first)
            with self.assertRaises(ValueError):
                save_card(path, first, first)
            self.assertEqual(load_auto(path), [generated])
            self.assertEqual(build(self.card, generated, sources_only=True), generated)
            with self.assertRaises(ValueError):
                build(dict(self.card, sources=[]), generated, sources_only=True)
            with patch("generate_prep.request_completion", return_value={"needs_sources": "Нужны сведения о сцене."}):
                pending = build(generated, generated, False, "example-model", "https://example.org", "test-token")
            self.assertEqual((pending["autoStatus"], pending["paragraphs"]), ("needs_sources", []))
            self.assertNotIn("evidence", pending)

    def test_bad_output(self):
        for change in ({"evidence": [["unknown"], [], []]}, {"paragraphs": ["Один абзац"]},
                       {"paragraphs": ["Как блеснуть знаниями: факт", "Второй абзац"]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                draft("id", {**self.result, **change}, self.facts)

    def test_missing_evidence(self):
        self.assertEqual(draft("id", {"needs_sources": "Нужны подробности именно этой версии."},
                               self.facts)["status"], "needs_sources")
        with self.assertRaises(ValueError):
            prepare_request({"title": "Название", "venue": "Театр", "sources": []})

    def test_insecure_endpoint_and_unfinished_output(self):
        with self.assertRaisesRegex(ValueError, "^Ключ API"):
            request_completion(self.body, "https://example.org/v1", "test-token\n")
        with self.assertRaises(ValueError):
            request_completion(self.body, "http://example.org/v1", "test-token")
        with patch("generate_prep.http.client.HTTPSConnection") as transport:
            response = transport.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"choices":[{"finish_reason":"length"}]}'
            with self.assertRaises(ValueError):
                request_completion(self.body, "https://example.org/v1", "test-token")


if __name__ == "__main__":
    unittest.main()

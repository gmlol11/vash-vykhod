import unittest

from import_production import FomenkiPage, REPERTOIRE, extract_card, find_official


def parse(html):
    page = FomenkiPage()
    page.feed(html)
    page.close()
    return page


class ProductionImport(unittest.TestCase):
    def test_exact_repertoire_match(self):
        links = '<div class="title"><a href="active/" title="Орёл и&nbsp;решка"></a></div>'
        page = parse(links + '<a href="archive/" title="Орёл и решка"></a>')
        self.assertEqual(find_official("Орел и решка", page), REPERTOIRE + "active/")
        with self.assertRaises(ValueError):
            find_official("Орёл", page)
        with self.assertRaises(ValueError):
            find_official("Орёл и решка", parse(links + links.replace("active/", "another/")))

    def test_source_boundaries(self):
        html = ('<h1>Пьеса<div class="place">Большой зал</div></h1><div class="performance main">'
                '<div class="info">Комедия, продолжительность: 2 часа 15 минут<br>Цена билетов 500</div>'
                '<ul class="creators"><li>Художник — Петров</li><li>Музыкальная тема — Иванов</li></ul>'
                '<div class="about">Декорации поворачиваются во время перехода от бала к суду.<br>'
                'Отзывы зрителей доступны на форуме.</div><div class="about quot-only">Рецензия.</div></div>')
        ticket = {"title": "Пьеса", "venue": "Театр", "feedEventId": "123"}
        def extract(value):
            return extract_card(ticket, REPERTOIRE + "show/", parse(value))
        card = extract(html)
        facts = card["sources"][0]["facts"]
        self.assertEqual(card["prepDurationMinutes"], 135)
        self.assertEqual(card["interests"], ["space"])
        ref = int(card["interestEvidence"]["space"].removeprefix("s1f"))
        self.assertIn("Декорации", facts[ref - 1])
        self.assertNotRegex(" ".join(facts), r"Рецензия|форуме|500|Большой зал")
        self.assertNotIn("interests", extract(html.replace("Декорации поворачиваются", "Гости возвращаются")))
        for invalid in [html.replace("Пьеса<div", "Другая пьеса<div"), html.replace('class="about"', 'class="other"')]:
            with self.assertRaises(ValueError):
                extract(invalid)


if __name__ == "__main__":
    unittest.main()

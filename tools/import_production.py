"""Подобрать материалы официального театра по ссылке на постановку в афише."""

import argparse
import json
import re
import sys
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.etree.ElementTree import ParseError
from zoneinfo import ZoneInfo

from refresh_ticketland import FEED_URL, collect, ticketland_url, venue_key


VENUE = "Мастерская Петра Фоменко"
REPERTOIRE = "https://fomenki.ru/performance/"
THEMES = {
    "space": r"\b(сценограф\w*|декораци\w*|сценическ\w+ пространств\w*|перелив\w* света|светов\w+ партитур\w*)\b",
    "music": r"\b(ари[яию]|оперн\w+ парти\w*|звучит оркестр|музыкальн\w+ тем[ауы]|жив[а-я]+ музык[ау])\b",
    "acting": r"\b(импровизаци\w*|акт[её]рск\w+ дуэт\w*|меняются ролями|пластик[ау] акт[её]р\w*)\b",
}


def clean(text):
    return " ".join(text.replace("\xad", "").split())


class FomenkiPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.links = []
        self.heading = []
        self.info = []
        self.creators = []
        self.about = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag in {"br", "p"}:
            self.handle_data("\n")
        if tag in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
            return
        self.stack.append((tag, attributes.get("class", "")))
        if tag == "a" and ("div", "title") in self.stack and attributes.get("title") and attributes.get("href"):
            self.links.append((clean(attributes["title"]), urljoin(REPERTOIRE, attributes["href"])))
        if tag == "li" and ("ul", "creators") in self.stack:
            self.creators.append([])

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if any(tag == "h1" for tag, _ in self.stack) and ("div", "place") not in self.stack:
            self.heading.append(data)
        if ("div", "performance main") not in self.stack:
            return
        if ("div", "info") in self.stack:
            self.info.append(data)
        elif ("ul", "creators") in self.stack and self.creators and any(tag == "li" for tag, _ in self.stack):
            self.creators[-1].append(data)
        elif ("div", "about") in self.stack and not any(tag in {"script", "style", "blockquote"} or css == "quot" for tag, css in self.stack):
            self.about.append(data)


def fetch_page(url):
    with urlopen(Request(url, headers={"Accept": "text/html"}), timeout=40) as response:
        if response.geturl().rstrip("/") != url.rstrip("/"):
            raise ValueError("Официальный сайт перенаправил запрос на другую страницу")
        body = response.read(2_000_001)
        if len(body) > 2_000_000:
            raise ValueError("Страница репертуара превышает допустимый размер")
        encoding = response.headers.get_content_charset() or "utf-8"
    page = FomenkiPage()
    page.feed(body.decode(encoding))
    page.close()
    return page


def find_official(title, repertoire):
    matches = {url for name, url in repertoire.links if venue_key(name) == venue_key(title)
               and re.fullmatch(r"https://fomenki\.ru/performance/[\w-]+/", url)}
    if len(matches) != 1:
        raise ValueError(f"В текущем репертуаре театра найдено {len(matches)} страниц «{title}». Автоматический выбор невозможен.")
    return matches.pop()


def extract_card(ticket, official_url, page):
    title = ticket["title"]
    if venue_key(clean("".join(page.heading))) != venue_key(title):
        raise ValueError("Название на официальной странице отличается от названия Ticketland")
    # Первая строка содержит данные постановки. За ней театр указывает стоимость билетов.
    info = next((clean(line) for line in "".join(page.info).splitlines() if clean(line)), "")
    creators = [clean("".join(parts)) for parts in page.creators if clean("".join(parts))]
    about = [clean(line) for line in "".join(page.about).splitlines()
             if clean(line) and not re.search(r"форум|хэштег|отзывы зрителей|купить билет", line, re.I)]
    if not creators or not about:
        raise ValueError("На официальной странице не найдены авторы и описание этой постановки")
    sentences = [s for s in re.split(r"(?<=[.!?…])\s+(?=[А-ЯЁ«])", " ".join(about)) if 10 <= len(s) <= 420][:3]
    if not sentences:
        raise ValueError("Не удалось извлечь пригодное для подготовки описание спектакля")
    facts = list(dict.fromkeys([s for s in [info, *creators[:10]] if s and len(s) <= 260] + sentences))
    card = {"id": "ticketland-" + ticket["feedEventId"], "title": title, "venue": ticket["venue"],
            "ticketland": ticket, "sources": [{"title": f"{VENUE} · {title}", "url": official_url,
                                                "discoveredFrom": REPERTOIRE, "facts": facts}]}
    evidence = {}
    for theme, pattern in THEMES.items():
        match = next((s for s in sentences if re.search(pattern, s, re.I)), None)
        if match:
            evidence[theme] = f"s1f{1 + facts.index(match)}"
    if evidence:
        card.update(interests=list(evidence), interestEvidence=evidence)
    duration = re.search(r"продолжительность\s*:\s*(?:(\d+)\s*час[а-я]*\s*)?(?:(\d+)\s*мин[а-я]*)?", info, re.I)
    if duration:
        minutes = 60 * int(duration[1] or 0) + int(duration[2] or 0)
        if minutes:
            card.update(prepDurationMinutes=minutes, prepDurationSource=official_url)
    return card


def import_production(event_url, feed_file=None):
    url = ticketland_url(event_url).rstrip("/")
    if not url or not re.fullmatch(r"/teatry/masterskaya-p-fomenko/[\w-]+", urlsplit(url).path):
        raise ValueError(f"Для автоматического поиска пока поддерживается {VENUE}. Нужна ссылка Ticketland на постановку.")
    today = datetime.now(ZoneInfo("Europe/Moscow")).date().isoformat()
    source = Path(feed_file).open("rb") if feed_file else urlopen(Request(FEED_URL, headers={"Accept-Encoding": "identity"}), timeout=150)
    with source:
        rows = collect(source, {url: ("new", venue_key(VENUE), "")}, today, strict=True, include_metadata=True)
    if not rows or not rows[0]["dates"]:
        raise ValueError("В фиде Ticketland нет показов с подтверждённой датой для этой ссылки")
    ticket = rows[0]
    del ticket["id"]
    if not ticket["feedEventId"].isdecimal():
        raise ValueError("Ticketland вернул некорректный ID постановки")
    if not ticket["feedPublishedAt"]:
        raise ValueError("У фида Ticketland отсутствует дата выгрузки")
    ticket["checkedAt"] = min(today, datetime.fromisoformat(ticket["feedPublishedAt"]).date().isoformat())
    official_url = find_official(ticket["title"], fetch_page(REPERTOIRE))
    return extract_card(ticket, official_url, fetch_page(official_url))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticketland_url", help="Ссылка Ticketland на постановку")
    parser.add_argument("--feed-file", type=Path, help="Сохранённый официальный XML Ticketland")
    parser.add_argument("--output", type=Path, help="Путь для новой JSON-выгрузки. По умолчанию вывод в терминал")
    args = parser.parse_args()
    try:
        card = import_production(args.ticketland_url, args.feed_file)
        result = json.dumps(card, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as output:
                output.write(result)
        else:
            print(result, end="")
    except (OSError, ValueError, ParseError) as error:
        parser.exit(1, f"Не удалось импортировать постановку. {error}\n")


if __name__ == "__main__":
    main()

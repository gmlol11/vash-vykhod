"""Refresh ticket metadata for the preparation catalogue. Prints a JSON list of updates."""

import argparse
import json
import os
import sys
from datetime import datetime
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.error import URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo


FEED_URL = "https://csvdata.ticketland.ru/yandex/foraffiliates_all.xml"


def ticketland_url(value):
    parts = urlsplit(value or "")
    host = parts.hostname or ""
    if parts.scheme != "https" or not (host == "ticketland.ru" or host.endswith(".ticketland.ru")):
        return ""
    if parts.username or parts.password or parts.port is not None:
        return ""
    return urlunsplit(("https", host, parts.path, "", ""))


def venue_key(name):
    return " ".join(name.casefold().replace("ё", "е").split())


def parse_catalog(content):
    content = content.strip()
    prefix = "window.prepContent = "
    if not content.startswith(prefix) or not content.endswith(";"):
        raise ValueError("Ожидался window.prepContent с массивом JSON")
    cards = json.loads(content[len(prefix):-1])
    by_url = {}
    seen_ids = set()
    for card in cards:
        source = card["ticketland"]
        url = ticketland_url(source["ticketlandUrl"]).rstrip("/")
        venue = source.get("venue") or card["venue"]
        if not url or url in by_url or card["id"] in seen_ids or not venue.strip():
            raise ValueError(f"Проверьте ссылку, ID и площадку карточки {card['id']}")
        by_url[url] = card["id"], venue_key(venue), str(source.get("feedEventId") or "")
        seen_ids.add(card["id"])
    if not by_url:
        raise ValueError("Каталог пуст")
    return cards, by_url


def collect(stream, catalog, today, strict=False, include_metadata=False):
    updates = {}
    sessions = {}
    events = iter(ET.iterparse(stream, events=("start", "end")))
    _, root = next(events, (None, None))
    if root is None or root.tag != "events":
        raise ValueError("Ожидался XML-фид Ticketland с корневым элементом events")
    published_at = root.get("date", "")

    for action, row in events:
        if action != "end" or row.tag != "event":
            continue
        url = ticketland_url(row.findtext("event_url")).rstrip("/")
        target = catalog.get(url)
        if target:
            card_id, expected_venue, expected_id = target
            provider_id = (row.findtext("event_id") or "").strip()
            venue = (row.findtext("venue") or "").strip()
            if not provider_id or (expected_id and provider_id != expected_id) or venue_key(venue) != expected_venue:
                if strict:
                    raise ValueError(f"У {card_id} по прежней ссылке изменился ID постановки или площадка")
                root.clear()
                continue
            update = updates.setdefault(card_id, {
                "id": card_id, "feedEventId": provider_id, "venue": venue,
                "ticketlandUrl": url + "/", "sourceKind": "feed", "checkedAt": today,
            })
            if update["feedEventId"] != provider_id:
                raise ValueError(f"Одна ссылка ведёт к разным постановкам: {card_id}")
            if include_metadata:
                title = " ".join((row.findtext("title") or "").split())
                if not title or venue_key(update.get("title", title)) != venue_key(title):
                    raise ValueError("Название постановки в строках Ticketland отсутствует или различается")
                update["title"] = title
                update.setdefault("description", (row.findtext("description") or "").strip())
                update.setdefault("tags", [tag.strip() for tag in (row.findtext("tags") or "").split(",") if tag.strip()])
                update.setdefault("feedPublishedAt", published_at)
            picture = ticketland_url(row.findtext("picture"))
            if picture and "imageUrl" not in update:
                update["imageUrl"] = picture
            first = (row.findtext("first_date") or "").strip()
            last = (row.findtext("last_date") or "").strip()
            if len(first) > 10 and first == last and (row.findtext("open_date") or "").lower() in {"false", "0"}:
                try:
                    when = datetime.fromisoformat(first)
                except ValueError:
                    when = None
                if when and when.date().isoformat() >= today:
                    sessions.setdefault(card_id, set()).add(when.isoformat())
        root.clear()

    for card_id, update in updates.items():
        update["dates"] = sorted(sessions.get(card_id, ()))
    return [updates[card_id] for card_id, _, _ in catalog.values() if card_id in updates]


def apply_updates(path, original, cards, updates):
    by_id = {row["id"]: row for row in updates}
    if set(by_id) != {card["id"] for card in cards}:
        raise ValueError("Получена только часть каталога")
    for card in cards:
        row = by_id[card["id"]]
        target = card["ticketland"]
        if str(target.get("feedEventId") or "") != row["feedEventId"] or venue_key(target.get("venue") or card["venue"]) != venue_key(row["venue"]):
            raise ValueError(f"Изменилась привязка постановки {card['id']}")
        for field in ("imageUrl", "feedEventId", "ticketlandUrl", "sourceKind", "checkedAt", "venue"):
            if row.get(field):
                target[field] = row[field]
        # A complete feed can confirm a production even when it lists no future timed sessions.
        target["dates"] = row["dates"]
    new_text = "window.prepContent = " + json.dumps(cards, ensure_ascii=False, indent=2) + ";\n"
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            os.fchmod(temporary.fileno(), path.stat().st_mode & 0o777)
            temporary.write(new_text)
            temporary.flush()
            os.fsync(temporary.fileno())
        if path.read_text(encoding="utf-8") != original:
            raise ValueError("Во время загрузки карточки изменились. Повторите обновление.")
        os.replace(temporary_path, path)
    finally:
        if temporary_path:
            temporary_path.unlink(missing_ok=True)


def self_check():
    url = "https://www.ticketland.ru/teatry/test/production"
    catalog = {url: ("one", venue_key("Театр"), "31")}
    document = ET.Element("events")
    for venue, event_id, start, end, open_date in [
        ("Театр", "31", "2030-01-03", "2030-01-03", "false"),
        ("Театр", "31", "2030-01-03", "2030-01-03", "false"),
        ("Театр", "31", "2030-01-04", "2030-01-05", "false"),
        ("Театр", "31", "2030-01-06", "2030-01-06", "true"),
        ("Другой театр", "31", "2030-01-07", "2030-01-07", "false"),
        ("Театр", "32", "2030-01-08", "2030-01-08", "false"),
        ("Театр", "31", "2029-01-03", "2029-01-03", "false"),
    ]:
        row = ET.SubElement(document, "event")
        for field, value in {"event_url": url, "event_id": event_id, "venue": venue, "open_date": open_date,
                             "first_date": start + " 19:00:00", "last_date": end + " 19:00:00",
                             "picture": "https://unrelated.example/image.png"}.items():
            ET.SubElement(row, field).text = value
    result = collect(BytesIO(ET.tostring(document)), catalog, "2030-01-01")
    assert len(result) == 1 and result[0]["dates"] == ["2030-01-03T19:00:00"]
    assert "imageUrl" not in result[0]
    with TemporaryDirectory() as directory:
        path = Path(directory) / "cards.js"
        card = {"id": "one", "venue": "Театр", "paragraphs": ["Проверенный текст"],
                "ticketland": {"feedEventId": "31", "ticketlandUrl": url, "imageUrl": "обложка"}}
        original = "window.prepContent = " + json.dumps([card], ensure_ascii=False) + ";"
        path.write_text(original, encoding="utf-8")
        try:
            apply_updates(path, original, [card], [])
        except ValueError:
            pass
        assert path.read_text(encoding="utf-8") == original
        apply_updates(path, original, [card], result)
        saved = parse_catalog(path.read_text(encoding="utf-8"))[0][0]
        assert saved["paragraphs"] == ["Проверенный текст"] and saved["ticketland"]["imageUrl"] == "обложка"
        assert saved["ticketland"]["dates"] == result[0]["dates"]


def main():
    parser = argparse.ArgumentParser(description="Сверить билетные поля карточек с XML Ticketland. Результат — JSON в stdout.")
    parser.add_argument("--cards", type=Path, default=Path(__file__).resolve().parents[1] / "docs" / "prep-content.js")
    parser.add_argument("--feed-file", type=Path, help="Сохранённый XML для автономной проверки")
    parser.add_argument("--apply", action="store_true", help="Обновить билетные поля файла --cards после полной сверки")
    parser.add_argument("--self-check", action="store_true", help="Проверить правила сопоставления на встроенном примере")
    args = parser.parse_args()
    if args.self_check:
        self_check()
        print("Проверены площадка, ID постановки, сеансы, диапазоны дат и источник изображения.")
        return 0
    try:
        original = args.cards.read_text(encoding="utf-8")
        cards, catalog = parse_catalog(original)
        if args.apply and any(not expected_id for _, _, expected_id in catalog.values()):
            raise ValueError("Для записи необходим проверенный feedEventId у каждой постановки")
        if args.feed_file:
            source = args.feed_file.open("rb")
        else:
            source = urlopen(Request(FEED_URL, headers={"Accept-Encoding": "identity"}), timeout=45)
        with source:
            updates = collect(source, catalog, datetime.now(ZoneInfo("Europe/Moscow")).date().isoformat(), strict=args.apply)
        found = {row["id"] for row in updates}
        missing = [key for key, _, _ in catalog.values() if key not in found]
        if missing:
            print("Нет подтверждённых записей для: " + ", ".join(missing), file=sys.stderr)
        if args.apply:
            if missing:
                return 2
            apply_updates(args.cards, original, cards, updates)
        print(json.dumps(updates, ensure_ascii=False, indent=2))
        return 2 if missing else 0
    except (OSError, URLError, ValueError, KeyError, TypeError, ET.ParseError) as error:
        print(f"Не удалось обновить афишу: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

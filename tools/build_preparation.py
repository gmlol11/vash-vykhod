"""Собирает постановку для локальной афиши по ссылке Ticketland или генерирует подготовку по её ID."""

import argparse
import fcntl
import getpass
import http.client
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from generate_prep import CATALOG, generate
from refresh_ticketland import parse_catalog

EXPORT = CATALOG.with_name("auto-prep.js")
PREFIX = "window.prepContent.push(..."
SUFFIX = ");"


def load_auto(path):
    source = path.read_text(encoding="utf-8").strip()
    if not source.startswith(PREFIX) or not source.endswith(SUFFIX):
        raise ValueError("Формат автоматического каталога изменился.")
    cards = json.loads(source[len(PREFIX):-len(SUFFIX)])
    if not isinstance(cards, list) or not all(isinstance(c, dict) and c.get("id") for c in cards):
        raise ValueError("Повреждён автоматический каталог.")
    return cards


def save_card(path, card, previous):
    # Блокируем каталог, поскольку файл заменяется целиком и меняет inode.
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        cards = load_auto(path)
        current = next((c for c in cards if c["id"] == card["id"]), None)
        if current != previous:
            raise ValueError("Эту постановку обновил другой запуск. Повторите команду.")
        if current:
            cards[cards.index(current)] = card
        else:
            cards.append(card)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            temp = Path(out.name)
            try:
                # Сохраняем права статического файла и русские названия в читаемом виде.
                os.fchmod(out.fileno(), path.stat().st_mode & 0o777)
                out.write((PREFIX + json.dumps(cards, ensure_ascii=False, indent=2) + SUFFIX + "\n").encode())
                out.flush()
                os.fsync(out.fileno())
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
    finally:
        os.close(directory)


def build(card, previous, sources_only, model=None, base=None, key=None):
    card = dict(card)
    for field in ("autoReason", "evidence", "model"):
        card.pop(field, None)
    card.update(autoStatus="sources_only", synopsis="", paragraphs=[])
    if sources_only:
        if previous and previous.get("autoStatus") in ("draft", "needs_sources"):
            if any(previous.get(k) != card.get(k) for k in ("title", "venue", "sources")):
                raise ValueError("Материалы изменились. Сохранённая генерация привязана к прежним источникам. Повторите с моделью.")
            for field in ("autoStatus", "autoReason", "synopsis", "paragraphs", "evidence", "model"):
                if field in previous:
                    card[field] = previous[field]
        return card
    result = generate(card, model, base, key)
    card.update(autoStatus=result["status"], model=model)
    if result["status"] == "needs_sources":
        card["autoReason"] = result["reason"]
    else:
        card.update({field: result[field] for field in ("synopsis", "paragraphs", "evidence")})
    return card


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("show", help="Ссылка Ticketland или ticketland-ID уже загруженной постановки")
    parser.add_argument("--feed-file", type=Path, help="Снимок фида Ticketland для повторного прогона")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--sources-only", action="store_true", help="Собрать афишу и материалы театра без вызова модели")
    modes.add_argument("--ask-key", action="store_true", help="Ввести ключ в терминале со скрытым вводом")
    parser.add_argument("--model", default=os.environ.get("OPENAI_MODEL"), help="Имя модели у провайдера")
    args = parser.parse_args()
    cards = load_auto(EXPORT)
    if re.fullmatch(r"ticketland-[0-9]+", args.show):
        card = next((c for c in cards if c["id"] == args.show), None)
        if card is None:
            raise ValueError("Постановка ещё не загружена. Передайте ссылку Ticketland.")
        if args.feed_file:
            raise ValueError("Для обновления из фида передайте ссылку Ticketland.")
    else:
        from import_production import import_production
        card = import_production(args.show, args.feed_file)
    previous = next((c for c in cards if c["id"] == card["id"]), None)
    curated_cards, _ = parse_catalog(CATALOG.read_text(encoding="utf-8"))
    if any(str(c["ticketland"]["feedEventId"]) == str(card["ticketland"]["feedEventId"]) for c in curated_cards):
        raise ValueError("Эта постановка уже есть в редакционном каталоге.")
    key = None
    if not args.sources_only:
        if not args.model:
            raise ValueError("Укажите --model или OPENAI_MODEL. Для сборки только материалов укажите --sources-only.")
        if args.ask_key and not sys.stdin.isatty():
            raise ValueError("Скрытый ввод ключа доступен в интерактивном терминале.")
        key = getpass.getpass("Ключ API модели: ") if args.ask_key else os.environ.get("OPENAI_API_KEY")
        if not key:
            raise ValueError("Задайте OPENAI_API_KEY или добавьте --ask-key для скрытого ввода.")
    result = build(card, previous, args.sources_only, args.model, os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"), key)
    save_card(EXPORT, result, previous)
    print(f'{result["title"]} · {result["autoStatus"]} · preparation.html#{result["id"]}')


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, http.client.HTTPException) as exc:
        sys.exit(f"Ошибка сборки: {exc}")

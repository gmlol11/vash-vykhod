# Тестовый стенд «Ваш выход»

- Ветка `staging/curator` обновляет стенд через GitHub Actions. Публикация статической демонстрации из `main` управляется отдельно.
- Оба интерфейса доступны по HTTPS с общим паролем. В `/desk/` нужен ещё и личный вход Django. Для редакторской проверки достаточно группы `publisher`.
- Пароли, ключи, настройки подключения, исходный каталог и дампы хранятся вне Git. Адрес и данные для входа передаются отдельно.

## Обновление

1. Выполнить `make check`, `make check-curator` и `make check-pilot` в локальном окружении из [инструкции пилота](curator-pilot.md).
2. Отправить изменения в `staging/curator`. Проверить запуск **Deploy curator staging** в Actions и соответствие SHA имени текущего релиза на сервере.
3. Проверить, что без пароля и главная, и `/desk/`, и `/api/works/` возвращают 401. После входа открыть каталог и матрицу.
4. На странице `/desk/sync/` запустить обновление Ticketland. Дождаться результата в журнале. У большой выгрузки загрузка может занять несколько минут. Для её обработки на стенде задан `proxy_read_timeout 600s`.
5. Для зрительской выдачи нужны опубликованные карточки со свежими доступными показами. Пробные публикации и проверку восстановления выполнять на отдельной копии базы.

## Эксплуатация

- Тестовые публикации отмечены флагом `stage_preview` в публичной версии карточки. Предварительные оценки используются только до решения куратора. Сведения о наградах и составе не подставляются из таких оценок. При расхождении возраста карточка видна в афише без выбора дат.
- На стенде `VV_POSTER_CACHE=1` включает раздачу сохранённых фотографий через закрытый путь `/posters/`. Путь повторяет часть адреса Ticketland после `/images/420x270/`. Фотографии находятся вне релизов. На новом сервере до заполнения каталога фотографий оставьте эту переменную выключенной.

- Перед переключением релиза создаётся резервная копия. Если запуск или проверка приложения не удались, скрипт пытается вернуть предыдущий релиз. Изменения схемы базы при этом сохраняются. Миграции должны быть совместимы с предыдущей версией.
- Для отмены изменения кода отправить в ту же ветку коммит с отменой и проверить новую выкладку. Изменения системных файлов в `deploy/` устанавливает администратор отдельно.
- Таймер `vvstage-backup.timer` запускает `pg_dump` в 01:15 UTC. Копии в `/var/backups/vvstage/` хранятся на том же сервере 14 дней. Для проверки запустить `systemctl start vvstage-backup.service`, восстановить свежий дамп через `pg_restore --exit-on-error --no-owner --no-acl` в новую пустую БД от имени владельца. Сверить постановки, оценки, показы и опубликованные материалы.

### Автообновление Ticketland

- На тестовом сервере за остатки отвечает `vvstage-ticketland.timer`. Четыре запуска в сутки приходятся на 00:27, 06:27, 12:27 и 18:27 по Москве. После простоя сервер наверстает пропущенный запуск. Выгрузка работает без посетителей.
- При первой установке или изменении файлов таймера выполнить от администратора из корня установленного релиза. При следующем запуске служба загружает код из `app/current`.

```sh
sudo install -m 0644 deploy/vvstage-ticketland.service deploy/vvstage-ticketland.timer /etc/systemd/system/
sudo systemd-analyze verify /etc/systemd/system/vvstage-ticketland.service /etc/systemd/system/vvstage-ticketland.timer
sudo systemctl daemon-reload
sudo systemctl enable vvstage-ticketland.timer
sudo systemctl restart vvstage-ticketland.timer
systemctl list-timers vvstage-ticketland.timer
```

- Обновление запускает `manage.py sync_ticketland` от пользователя `vvstage`. Ошибка приводит к повтору через 15 минут. Лимит составляет три запуска за три часа. Срок одного запуска ограничен 45 минутами. Для проверки служат `systemctl status vvstage-ticketland.service` и `journalctl -u vvstage-ticketland.service -n 40`.
- При сбое загрузки в «Обзоре» и «Подборе» появляются предупреждение и срок действия прежних остатков. При ошибке запуска самой службы или остановке сервера смотрите системный журнал. Подробности загрузок и ручное обновление доступны выпускающему через «Ticketland». Проверяйте время последнего успешного обновления, число показов и новый запрос в «Подборе». Открытие снимка повторяет старый результат.
- После 24 часов неподтверждённые места перестают попадать в предложения. Проверка отражает состояние партнёрской выгрузки на момент загрузки. Наличие мест непосредственно при покупке подтверждает продавец.

### Срок действия расписания

- VV_REFRESH_ON_ACCESS=1 включает фоновую проверку при открытии афиши или запроса рекомендаций после половины срока VV_FEED_TTL_HOURS. По умолчанию это 12 часов. Без обращений фоновая работа не запускается.
- При недоступности поставщика остаются предыдущие данные. После 24 часов зритель может просматривать карточки без выбора просроченных сеансов. Следующая попытка по обращению возможна через 15 минут. Ручная проверка в /desk/sync/ доступна сразу.
- После обновления сверить журнал, число опубликованных карточек и число карточек с активными датами. Защита загрузки и записи через блокировки PostgreSQL.

### Сверка готовности с подбором

- Выполнить при настроенной базе и действующей версии правил. Сверка не записывает запрос зрителя. Она сравнивает доступность каждой постановки со списком всех подходящих показов на одно место. Число предложений ограничено четырьмя.

```sh
.venv/bin/python manage.py shell -v 0 <<'PY'
from django.utils import timezone
from curator.catalog import attach_readiness, with_prep_status
from curator.eligibility import eligible, make_snapshot
from curator.profile import normalize_profile
from curator.ranking import recommend
from curator.ticketland import feed_status
from curator.models import Production, RuleVersion

now = timezone.now()
profile = normalize_profile({})
snapshot = make_snapshot(now)
available = eligible(profile, snapshot).matches
rows = list(with_prep_status(Production.objects.select_related("link")))
attach_readiness(rows, now)
offered = {p.pk for p in rows if p.can_offer}
assert offered == {s["pid"] for s in available}
assert all(len(p.checks) == 5 and (p.ready_count == 5) == (not p.next_check) for p in rows)
assert not feed_status(now)["expired"], "Просрочены остатки Ticketland"
items = recommend(profile, snapshot, RuleVersion.objects.last()).public_items
assert items and all(item["pid"] in offered for item in items)
print("Карточки, доступны, показы, предложения", len(rows), len(offered), len(available), len(items))
PY
```

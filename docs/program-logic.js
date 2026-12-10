(() => {
  const minute = 60_000;
  const day = 24 * 60 * minute;
  const moscowOffset = 3 * 60 * minute;
  const timestamp = /^(\d{4}-\d{2}-\d{2})T(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d{1,6})?)?(Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?$/;

  function showStart(value) {
    const match = typeof value === 'string' && timestamp.exec(value);
    if (!match) return NaN;
    const calendarDay = new Date(match[1] + 'T00:00:00Z');
    if (!Number.isFinite(calendarDay.getTime()) || calendarDay.toISOString().slice(0, 10) !== match[1]) return NaN;
    return Date.parse(match[2] ? value : value + '+03:00');
  }

  function futureShows(cards, nowMs = Date.now()) {
    const shows = new Map();
    if (!Array.isArray(cards) || !Number.isFinite(nowMs)) return [];
    for (const card of cards) {
      if (typeof card?.id !== 'string' || !card.id.trim() || !Array.isArray(card.ticketland?.dates)) continue;
      for (const value of card.ticketland.dates) {
        const start = showStart(value);
        if (!(start > nowMs)) continue;
        const id = card.id + '@' + start;
        const minutes = card.prepDurationMinutes;
        const finish = Number.isSafeInteger(minutes) && minutes > 0 ? start + minutes * minute : null;
        shows.set(id, {
          id, cardId: card.id, start, end: Number.isSafeInteger(finish) ? finish : null,
          date: new Date(start + moscowOffset).toISOString().slice(0, 10)
        });
      }
    }
    return Array.from(shows.values()).sort((a, b) => a.start - b.start || a.cardId.localeCompare(b.cardId));
  }

  function conflict(show, pickedShows) {
    for (const picked of pickedShows) {
      if (show.cardId === picked.cardId) return 'Эта постановка уже в программе. Чтобы выбрать другую дату, уберите прежний показ.';
      if (show.date === picked.date && (show.end === null || picked.end === null)) {
        return 'На этот день уже выбран показ, а длительность одного из спектаклей неизвестна.';
      }
      const [earlier, later] = show.start < picked.start ? [show, picked] : [picked, show];
      if (earlier.start === later.start || (earlier.end !== null && later.start < earlier.end)) {
        return 'Этот показ пересекается по времени с другим в вашей программе.';
      }
    }
    return '';
  }

  function restoreIds(rawIds, shows) {
    if (!Array.isArray(rawIds)) return [];
    const byId = new Map(shows.map(show => [show.id, show]));
    const picked = [];
    for (const id of rawIds) {
      const show = byId.get(id);
      if (show && !conflict(show, picked)) picked.push(show);
    }
    return picked.map(show => show.id);
  }

  function endOfPeriod(days, nowMs = Date.now()) {
    if (days === 'all') return Infinity;
    if (![30, 60, '30', '60'].includes(days) || !Number.isFinite(nowMs)) return NaN;
    const today = Math.floor((nowMs + moscowOffset) / day);
    return (today + Number(days)) * day - moscowOffset;
  }

  function weekOf(date) {
    const monday = new Date(date + 'T00:00:00Z');
    monday.setUTCDate(monday.getUTCDate() - (monday.getUTCDay() + 6) % 7);
    return monday.toISOString().slice(0, 10);
  }

  function workKey(card) {
    return (card.workTitle || card.title).trim().toLocaleLowerCase('ru').replaceAll('ё', 'е');
  }

  const motives = {
    feel: ['За впечатлением', 'Хочется, чтобы спектакль остался с вами и потом, когда уже по дороге домой вдруг вспомнится одна сцена.'],
    understand: ['За кулисы замысла', 'Вам хочется разгадать режиссёрский замысел и поймать момент, когда он становится виден зрителю.'],
    discuss: ['Разговор после занавеса', 'Вам нравится сравнивать впечатления по дороге из театра, особенно когда одна сцена запомнилась вам и спутнику по-разному.']
  };
  const lenses = {
    music: { detail: 'прислушиваться к музыке и голосам', title: 'Театр на слух', feel: 'Послевкусие музыки', understand: 'Как устроен звук', discuss: 'Разговор о музыке' },
    space: { detail: 'следить за игрой света и переменами на сцене', title: 'Взгляд на сцену', feel: 'Образы, которые остаются', understand: 'Как устроена сцена', discuss: 'Одна сцена, два взгляда' },
    acting: { detail: 'ловить паузы и жесты актёров', title: 'Внимание к актёру', feel: 'Вслед за героем', understand: 'Как рождается роль', discuss: 'Разговор о героях' }
  };
  const list = new Intl.ListFormat('ru', { type: 'conjunction' });

  function portrait(profile) {
    const motive = Object.hasOwn(motives, profile?.motive) ? profile.motive : '';
    const selected = Object.keys(lenses).filter(key => Array.isArray(profile?.interests) && profile.interests.includes(key));
    if (!motive && !selected.length) {
      return { title: 'Открытый выбор', description: 'Пока можно присмотреться к разным спектаклям. Если какой-то способ смотреть вам ближе, отметьте его в профиле.' };
    }
    let title = motive ? motives[motive][0] : 'Несколько точек зрения';
    if (selected.length === 1) title = lenses[selected[0]][motive || 'title'];
    const description = motive ? [motives[motive][1]] : [];
    if (selected.length) {
      const details = list.format(selected.map(key => lenses[key].detail));
      description.push('В зале вам интересно ' + details + '.');
    }
    return { title, description: description.join(' ') };
  }

  // Каждая подсказка опирается на заметку к этой постановке в редакционном каталоге.
  const motiveNotes = {
    'novaya-opera-onegin': { feel: 'В арии Гремина послушайте, как меняется его признание, когда вступает хор генералов.' },
    'lenkom-sad': { understand: 'Движущаяся стена усадьбы помогает проследить, как художник вмешивается в семейный спор.', discuss: 'После сцены с Лопахиным можно сравнить, кто услышал в предложении вырубить сад заботу о хозяевах.' },
    'fomenko-sad': { feel: 'В спектакле звучит старая запись романса. Можно поймать момент, когда музыка меняет ваше отношение к героям.' },
    'fomenko-egipet': { understand: 'В подготовке разобрано, как Фоменко соединил пушкинские наброски со строками Брюсова.' },
    'sovremennik-pigmalion': { discuss: 'Сравните со спутником, по какому жесту каждый из вас узнаёт Элизу, даже когда она молчит.' }
  };

  function matchProfile(card, dates, interests, profile) {
    const weekShow = profile?.week ? dates.find(show => weekOf(show.date) === profile.week) : null;
    const themes = interests.filter(theme => profile?.interests?.includes(theme));
    const duration = Number.isSafeInteger(card.prepDurationMinutes) && card.prepDurationMinutes > 0 &&
      card.prepDurationMinutes <= Number(profile?.duration);
    const notes = Object.hasOwn(motiveNotes, card.id) ? motiveNotes[card.id] : null;
    const motiveReason = notes && Object.hasOwn(notes, profile?.motive) ? notes[profile.motive] : '';
    // Тематическое совпадение весит больше мотива, мотив — больше двух бытовых совпадений.
    const score = themes.length * 6 + (motiveReason ? 3 : 0) + Number(Boolean(weekShow)) + Number(duration);
    return { weekShow, themes, duration, motiveReason, score };
  }

  globalThis.programLogic = { futureShows, conflict, restoreIds, endOfPeriod, weekOf, workKey, matchProfile, portrait };
})();

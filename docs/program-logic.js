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
    discuss: ['Разговор после занавеса', 'Вы любите выходить из зала с темой для разговора, особенно когда одна сцена запомнилась спутникам по-разному.'],
    beauty: ['Внимание к деталям', 'За этот вечер вам хочется унести с собой звук, жест или образ, который запомнится.'],
    company: ['Вечер вместе', 'Для вас важен сам повод увидеться. Подберём вечера, которые хочется разделить с кем-то.']
  };
  const lenses = {
    music: { detail: 'прислушиваться к музыке и голосам', title: 'Театр на слух', feel: 'Послевкусие музыки', understand: 'Как устроен звук', discuss: 'Разговор о музыке' },
    space: { detail: 'следить за игрой света и переменами на сцене', title: 'Взгляд на сцену', feel: 'Образы, которые остаются', understand: 'Как устроена сцена', discuss: 'Одна сцена, два взгляда' },
    acting: { detail: 'ловить паузы и жесты актёров', title: 'Внимание к актёру', feel: 'Вслед за героем', understand: 'Как рождается роль', discuss: 'Разговор о героях' }
  };
  const list = new Intl.ListFormat('ru', { type: 'conjunction' });
  const genreLabels = {
    opera: ['Опера', 'опере'], drama: ['Драма', 'драме'], ballet: ['Балет', 'балету'],
    symph: ['Симфоническая музыка', 'симфонической музыке'], art: ['Изобразительное искусство', 'изобразительному искусству']
  };
  const registerLabels = {
    classic: 'В сравнении постановок вам ближе история усадьбы, рассказанная через сценическое пространство.',
    modern: 'В сравнении постановок вас привлекло комедийное прочтение с музыкой Шнитке.'
  };

  function chosenMotives(profile) {
    if (Array.isArray(profile?.motives)) return Object.keys(motives).filter(key => profile.motives.includes(key));
    return Object.hasOwn(motives, profile?.motive) ? [profile.motive] : [];
  }

  function portrait(profile) {
    const selectedMotives = chosenMotives(profile);
    const [motive] = selectedMotives;
    const selected = Object.keys(lenses).filter(key => Array.isArray(profile?.interests) && profile.interests.includes(key));
    const genres = Object.keys(genreLabels).filter(key => ['curious', 'high'].includes(profile?.genres?.[key]));
    const register = Object.hasOwn(registerLabels, profile?.register) ? registerLabels[profile.register] : '';
    if (!motive && !selected.length && !genres.length && !register) {
      return { title: 'Открытый выбор', description: 'Пока можно присмотреться к разным спектаклям. Если какой-то способ смотреть вам ближе, отметьте его в профиле.' };
    }
    let title = motive ? motives[motive][0] : 'Несколько точек зрения';
    if (selectedMotives.includes('discuss') && selectedMotives.includes('company')) title = 'В курсе';
    else if (selected.length === 1) title = lenses[selected[0]][motive] || lenses[selected[0]].title;
    else if (!motive && genres.length === 1) title = genreLabels[genres[0]][0] + ' в программе';
    const description = selectedMotives.slice(0, 2).map(key => motives[key][1]);
    if (genres.length) description.push('Вы открыты к ' + list.format(genres.map(key => genreLabels[key][1])) + '.');
    if (register) description.push(register);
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
    'sovremennik-pigmalion': { discuss: 'Сравните со спутником, по какому жесту каждый из вас узнаёт Элизу, даже когда она молчит.' },
    'ticketland-7452775': { beauty: 'Обратите внимание на переливы света и устройство сценического пространства.' }
  };

  // Разметка сценических акцентов опирается на конкретные постановки из каталога.
  const editorial = {
    'novaya-opera-onegin': { genre: 'opera', detail: 'В редакции Евгения Колобова один куплет арии Гремина поёт мужской хор в образе генералов.' },
    'lenkom-sad': { genre: 'drama', register: 'classic', detail: 'Художник Алексей Кондратьев придумал для этой постановки подвижную стену усадьбы.' },
    'fomenko-sad': { genre: 'drama', register: 'modern', detail: 'У Ивана Поповски комедия Чехова звучит с полькой Шнитке и старой записью романса «Сияла ночь».' },
    'fomenko-egipet': { genre: 'drama', detail: 'Пётр Фоменко соединил пушкинские наброски и стихи со строками Валерия Брюсова.' },
    'sovremennik-pigmalion': { genre: 'drama', detail: 'В спектакле Галины Волчек есть отдельная роль Элизы в юности. По пластике постановку консультировала Илзе Лиепа.' },
    'ticketland-7452775': { genre: 'drama', detail: 'Мастерская обращает внимание на переливы света и то, как устроено пространство на сцене.' }
  };

  function matchProfile(card, dates, interests, profile) {
    const weekShow = profile?.week ? dates.find(show => weekOf(show.date) === profile.week) : null;
    const themes = interests.filter(theme => profile?.interests?.includes(theme));
    const duration = Number.isSafeInteger(card.prepDurationMinutes) && card.prepDurationMinutes > 0 &&
      card.prepDurationMinutes <= Number(profile?.duration);
    const notes = Object.hasOwn(motiveNotes, card.id) ? motiveNotes[card.id] : null;
    const motiveReason = chosenMotives(profile).map(key => notes?.[key]).find(Boolean) || '';
    const featured = Object.hasOwn(editorial, card.id) ? editorial[card.id] : null;
    const genre = profile?.genres?.[featured?.genre];
    const register = Boolean(featured?.register && featured.register === profile?.register);
    const reasons = [];
    if (register) reasons.push('Это прочтение пьесы вы выбрали при знакомстве.');
    if (genre === 'high' || genre === 'curious') reasons.push('Вы отметили интерес к ' + genreLabels[featured.genre][1] + '.');
    if (motiveReason) reasons.push(motiveReason);
    // Вкус и интересы задают порядок выдачи. Удобство даты и длительности уточняет его.
    const score = themes.length * 6 + (motiveReason ? 3 : 0) + (register ? 8 : 0) +
      (genre === 'high' ? 12 : genre === 'curious' ? 4 : 0) + Number(Boolean(weekShow)) + Number(duration);
    return { weekShow, themes, duration, motiveReason, score, reason: reasons.join(' ') };
  }

  function recommendations({cards, shows, profile, hidden, interestsByCard}) {
    const datesByCard = new Map();
    for (const show of shows) {
      if (!datesByCard.has(show.cardId)) datesByCard.set(show.cardId, []);
      datesByCard.get(show.cardId).push(show);
    }
    const eligible = [];
    for (const card of cards) {
      const dates = datesByCard.get(card.id);
      if (!dates?.length || hidden?.includes(card.id) || profile?.seen?.includes(workKey(card))) continue;
      const featured = Object.hasOwn(editorial, card.id) ? editorial[card.id] : null;
      if (['low', 'none'].includes(profile?.genres?.[featured?.genre])) continue;
      const reason = featured?.detail || card.synopsis;
      if (!reason) continue;
      const interests = interestsByCard(card);
      const match = matchProfile(card, dates, interests, profile);
      eligible.push({ card, dates, match, reason, genre: genreLabels[featured?.genre]?.[0] || '' });
    }
    return eligible.sort((a, b) => b.match.score - a.match.score || a.dates[0].start - b.dates[0].start);
  }

  function shortList(options) {
    const used = new Set();
    const selected = [];
    for (const row of recommendations(options)) {
      const key = workKey(row.card);
      if (used.has(key)) continue;
      used.add(key);
      selected.push(row);
      if (selected.length === 4) break;
    }
    return selected;
  }

  // Осмысленные связи опираются на детали обеих постановок в редакционном каталоге.
  const pairNotes = {
    'novaya-opera-onegin': {
      'fomenko-sad': 'К опере с хором в арии Гремина предлагаем драму, где разговоры героев сопровождают полька Шнитке и старый романс.',
      'fomenko-egipet': 'К опере по пушкинскому роману предлагаем спектакль по другой работе Пушкина. Пётр Фоменко дополнил её строками Брюсова.',
      'sovremennik-pigmalion': 'В арии Гремина признание звучит в том числе голосами хора. У Волчек интересно увидеть, как по-другому раскрывают героиню голос и пластика.'
    },
    'lenkom-sad': {
      'ticketland-7452775': 'К подвижной стене усадьбы в Ленкоме предлагаем другое сценическое прочтение усадебного мира. В «Волках и овцах» театр обращает внимание на свет и открытость пространства.',
      'sovremennik-pigmalion': 'В Ленкоме художник рассказывает о переменах через движущуюся стену. У Волчек за тем, как меняется Элиза, интересно следить по её речи и пластике.'
    },
    'fomenko-sad': {
      'novaya-opera-onegin': 'К драме, где звучат полька Шнитке и старый романс, предлагаем оперу. В редакции Колобова к признанию Гремина подключается мужской хор.',
      'ticketland-7452775': 'Обе постановки дают всмотреться в мир усадьбы. У Поповски к нему ведёт музыка, а во второй постановке Мастерская предлагает обратить внимание на свет и пространство.'
    },
    'fomenko-egipet': {
      'novaya-opera-onegin': 'К спектаклю, где текст Пушкина соединён со строками Брюсова, предлагаем другое прочтение Пушкина, теперь в опере Чайковского.',
      'sovremennik-pigmalion': 'У Фоменко итальянец сочиняет стихи перед публикой. У Волчек можно сравнить, какую власть даёт речь Элизе.'
    },
    'sovremennik-pigmalion': {
      'fomenko-egipet': 'У Волчек речь меняет положение Элизы в обществе, а у Фоменко владение словом позволяет итальянцу завладеть вниманием целого салона.',
      'lenkom-sad': 'У Волчек путь Элизы заметен по её голосу и пластике. В Ленкоме о переменах рассказывает в том числе сам дом.'
    },
    'ticketland-7452775': {
      'lenkom-sad': 'К усадебному миру, который Фоменко строит в том числе светом, предлагаем спектакль, где пространство меняет подвижная стена.',
      'fomenko-sad': 'Усадебный мир у Мастерской Фоменко можно увидеть и через другой сценический приём. В постановке Поповски его помогает услышать старая запись романса «Сияла ночь».'
    }
  };

  function curate({chosen, existing = [], ...options}) {
    if (!chosen.length) return [];
    const cardsById = new Map(options.cards.map(card => [card.id, card]));
    const picked = [...chosen, ...existing];
    const used = new Set(picked.map(show => cardsById.get(show.cardId)).filter(Boolean).map(workKey));
    const additions = [];
    for (const row of recommendations(options)) {
      const key = workKey(row.card);
      if (used.has(key)) continue;
      const reason = chosen.map(show => pairNotes[show.cardId]?.[row.card.id]).find(Boolean);
      if (!reason) continue;
      const dates = row.dates.filter(date => !conflict(date, picked));
      if (!dates.length) continue;
      const show = dates.find(date => date.id === row.match.weekShow?.id) || dates[0];
      additions.push({ card: row.card, genre: row.genre, dates, show, reason });
      picked.push(show);
      used.add(key);
      if (additions.length === 2) break;
    }
    return additions;
  }

  globalThis.programLogic = { futureShows, conflict, restoreIds, endOfPeriod, weekOf, workKey, matchProfile, portrait, shortList, curate };
})();

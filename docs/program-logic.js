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

  function matchProfile(card, dates, interests, profile) {
    const weekShow = profile?.week ? dates.find(show => weekOf(show.date) === profile.week) : null;
    const themes = interests.filter(theme => profile?.interests?.includes(theme));
    const duration = Number.isSafeInteger(card.prepDurationMinutes) && card.prepDurationMinutes > 0 &&
      card.prepDurationMinutes <= Number(profile?.duration);
    return { weekShow, themes, duration, score: Number(Boolean(weekShow)) + Number(themes.length > 0) + Number(duration) };
  }

  globalThis.programLogic = { futureShows, conflict, restoreIds, endOfPeriod, weekOf, workKey, matchProfile };
})();

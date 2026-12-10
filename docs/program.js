(() => {
  const { futureShows, conflict, restoreIds, endOfPeriod, weekOf, workKey, matchProfile } = window.programLogic;
  const cards = window.prepContent;
  const catalog = new Map(cards.map(card => [card.id, card]));
  const byId = id => document.getElementById(id);
  const defaultDescription = byId('list-description').textContent;
  const storageKey = 'vash-vykhod.program.v1';
  const dateFormat = new Intl.DateTimeFormat('ru-RU', {
    weekday: 'short', day: 'numeric', month: 'short', year: 'numeric',
    hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow'
  });
  const dateOnly = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'Europe/Moscow' });
  // Редакционная разметка пяти постановок основана на материалах перед визитом.
  const interests = {
    'novaya-opera-onegin': ['music'], 'fomenko-sad': ['music', 'acting'],
    'lenkom-sad': ['space', 'acting'], 'fomenko-egipet': ['acting'], 'sovremennik-pigmalion': ['acting']
  };
  const interestNames = new Map(Array.from(byId('interest').options).filter(option => option.value).map(option => [option.value, option.textContent]));
  const works = new Map(cards.map(card => [workKey(card), card.workTitle || card.title]));
  const cardInterests = card => Array.isArray(card.interests) ? card.interests : interests[card.id] || [];
  const sourceOnly = card => card.autoStatus === 'sources_only' || card.autoStatus === 'needs_sources';
  const weekFormat = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
  const dateChoice = new Map();
  let state = { ids: [], hidden: [], profile: null };
  let persistent = true;
  let shows = [], saved = [];
  let timer, noticeTimer;

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  }
  function button(text, className, action) {
    const node = element('button', text, className);
    node.type = 'button';
    node.addEventListener('click', action);
    return node;
  }
  function say(text) {
    clearTimeout(noticeTimer);
    byId('notice').textContent = text;
    noticeTimer = setTimeout(() => { byId('notice').textContent = ''; }, 6500);
  }
  function load() {
    if (!persistent) return;
    let raw;
    try { raw = localStorage.getItem(storageKey); }
    catch { persistent = false; return; }
    try {
      const data = raw ? JSON.parse(raw) : {};
      state = {
        ids: Array.isArray(data?.ids) ? data.ids : [],
        hidden: Array.isArray(data?.hidden) ? [...new Set(data.hidden.filter(id => catalog.has(id)))] : [],
        profile: cleanProfile(data?.profile)
      };
    } catch { state = { ids: [], hidden: [], profile: null }; }
  }
  function store() {
    try {
      if (persistent) localStorage.setItem(storageKey, JSON.stringify(state));
    } catch { persistent = false; }
  }
  function sync() {
    load();
    shows = futureShows(cards);
    const valid = restoreIds(state.ids, shows);
    if (valid.length !== state.ids.length) {
      state.ids = valid;
      store();
      say('Программа обновлена: часть показов прошла, исчезла из афиши или пересекается по времени.');
    }
    const selected = new Set(state.ids);
    saved = shows.filter(show => selected.has(show.id));
  }
  function selectShow(id) {
    sync();
    const show = shows.find(s => s.id === id);
    if (!show) { render(); say('Этот показ уже недоступен. Выберите другую дату.'); return; }
    if (state.ids.includes(id)) { location.hash = 'program'; return; }
    const previous = saved.find(s => s.cardId === show.cardId);
    const reason = conflict(show, saved.filter(s => s.cardId !== show.cardId));
    if (reason) { render(); say(reason); return; }
    state.ids = state.ids.filter(item => item !== previous?.id);
    state.ids.push(show.id);
    store();
    render();
    say(persistent ? (previous ? 'Дата в программе изменена.' : 'Показ добавлен в «Мою программу».') : 'Показ добавлен на время просмотра. Сохранение в этом браузере недоступно.');
  }
  function removeShow(id) {
    sync();
    state.ids = state.ids.filter(item => item !== id);
    store();
    render();
    say('Показ убран из программы.');
  }
  function hideCard(id, hidden) {
    sync();
    state.hidden = state.hidden.filter(item => item !== id);
    if (hidden) state.hidden.push(id);
    store();
    render();
    say(hidden ? 'Постановка скрыта. Её можно вернуть в конце афиши.' : 'Постановка возвращена в афишу.');
  }

  function cleanProfile(profile) {
    if (!profile || typeof profile !== 'object' || Array.isArray(profile)) return null;
    return {
      interests: Array.isArray(profile.interests) ? [...interestNames.keys()].filter(key => profile.interests.includes(key)) : [],
      seen: Array.isArray(profile.seen) ? [...works.keys()].filter(key => profile.seen.includes(key)) : [],
      duration: ['120', '180'].includes(profile.duration) ? profile.duration : '',
      week: typeof profile.week === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(profile.week) &&
        Number.isFinite(Date.parse(profile.week + 'T00:00:00Z')) && weekOf(profile.week) === profile.week ? profile.week : ''
    };
  }
  function weekLabel(week) {
    const start = new Date(week + 'T00:00:00Z');
    return weekFormat.formatRange(start, new Date(start.getTime() + 6 * 86400000));
  }
  function hasPreferences(profile) {
    return profile && Boolean(profile.interests.length || profile.week || profile.duration || profile.seen.length);
  }
  function profileChoices(id, name, options, selected) {
    byId(id).replaceChildren(...Array.from(options, ([value, title]) => {
      const label = element('label', '', 'choice');
      const input = element('input');
      input.type = 'checkbox';
      input.name = name;
      input.value = value;
      input.checked = selected.includes(value);
      label.append(input, element('span', title));
      return label;
    }));
  }
  function showProfile() {
    const profile = state.profile || cleanProfile({});
    profileChoices('profile-interests', 'interests', interestNames, profile.interests);
    profileChoices('profile-seen', 'seen', works, profile.seen);
    const weeks = [...new Set(shows.map(show => weekOf(show.date)))];
    const week = byId('profile-week');
    week.length = 1;
    for (const value of weeks) week.add(new Option(weekLabel(value), value));
    week.value = weeks.includes(profile.week) ? profile.week : '';
    byId('profile-form').elements.duration.value = profile.duration;
    byId('skip-profile').textContent = state.profile ? 'Вернуться без изменений' : 'Пропустить и открыть афишу';
  }
  function cardView(card, dates, match) {
    const article = element('article', '', 'bill-card');
    const figure = element('figure', '', 'bill-photo');
    const img = element('img');
    img.alt = 'Афиша постановки «' + card.title + '» · ' + card.venue;
    img.loading = 'lazy';
    img.referrerPolicy = 'no-referrer';
    img.addEventListener('error', () => { figure.hidden = true; }, {once: true});
    img.src = card.ticketland.imageUrl;
    figure.append(img);
    const body = element('div', '', 'bill-content');
    const duration = card.prepDurationMinutes ? ' · ' + card.prepDurationMinutes + ' мин' : '';
    body.append(element('p', card.venue + duration, 'bill-venue'), element('h2', card.title));
    if (card.synopsis) body.append(element('p', card.synopsis, 'bill-synopsis'));
    if (sourceOnly(card)) body.append(element('p', 'Перед визитом доступны материалы театра. Текст подготовки пока не готов.', 'bill-synopsis'));
    if (card.autoStatus === 'draft') body.append(element('p', 'Подготовка к визиту · черновик модели', 'bill-venue'));
    const reasons = [];
    if (match.themes.length) reasons.push('Ваша тема — ' + match.themes.map(key => interestNames.get(key).toLocaleLowerCase('ru')).join(', ') + '.');
    if (match.weekShow) reasons.push('Есть показ в выбранную неделю.');
    if (match.duration) reasons.push('Укладывается в ' + (state.profile.duration === '120' ? 'два' : 'три') + ' часа.');
    if (reasons.length) body.append(element('p', reasons.join(' '), 'match-note'));
    const label = element('label', 'Показ · московское время', 'show-chooser');
    const select = element('select');
    select.id = 'date-' + card.id;
    select.setAttribute('aria-label', 'Дата · ' + card.title + ' · ' + card.venue);
    for (const show of dates) select.add(new Option(dateFormat.format(show.start), show.id));
    const previous = saved.find(s => s.cardId === card.id);
    const preferred = dateChoice.get(card.id) || previous?.id || match.weekShow?.id;
    if (dates.some(s => s.id === preferred)) select.value = preferred;
    label.append(select);
    const reason = element('p', '', 'conflict-text');
    reason.id = 'reason-' + card.id;
    const add = button('', 'primary', () => selectShow(select.value));
    add.id = 'add-' + card.id;
    const hide = button('Скрыть постановку', 'quiet', () => hideCard(card.id, true));
    hide.setAttribute('aria-label', 'Скрыть постановку «' + card.title + '» · ' + card.venue);
    function updateButton() {
      const show = dates.find(s => s.id === select.value);
      const problem = conflict(show, saved.filter(s => s.cardId !== card.id));
      reason.textContent = problem;
      reason.hidden = !problem;
      add.disabled = Boolean(problem);
      add.textContent = previous?.id === show.id ? 'Открыть программу' : previous ? 'Заменить дату' : 'Добавить в программу';
      if (problem) select.setAttribute('aria-describedby', reason.id);
      else select.removeAttribute('aria-describedby');
    }
    select.addEventListener('change', () => { dateChoice.set(card.id, select.value); updateButton(); });
    updateButton();
    const actions = element('div', '', 'bill-actions');
    actions.append(add, hide);
    body.append(label, actions, reason);
    article.append(figure, body);
    return article;
  }

  function renderList() {
    const limit = endOfPeriod(byId('period').value);
    const interest = byId('interest').value;
    const grouped = new Map();
    for (const show of shows) {
      if (show.start >= limit || state.hidden.includes(show.cardId)) continue;
      const card = catalog.get(show.cardId);
      if (interest && !cardInterests(card).includes(interest)) continue;
      if (state.profile?.seen.includes(workKey(card))) continue;
      if (!grouped.has(show.cardId)) grouped.set(show.cardId, []);
      grouped.get(show.cardId).push(show);
    }
    byId('result-count').textContent = 'Постановок: ' + grouped.size;
    const ranked = Array.from(grouped, ([id, dates]) => {
      const card = catalog.get(id);
      return { card, dates, match: matchProfile(card, dates, cardInterests(card), state.profile) };
    }).sort((a, b) => b.match.score - a.match.score);
    byId('results').replaceChildren(...ranked.map(({card, dates, match}) => cardView(card, dates, match)));
    const profile = state.profile;
    const tuned = hasPreferences(profile);
    byId('list-title').textContent = tuned ? 'Ваша подборка' : 'Куда пойдём?';
    const summary = [];
    if (profile?.interests.length) summary.push('Вам интересно: ' + profile.interests.map(key => interestNames.get(key).toLocaleLowerCase('ru')).join(', ') + '.');
    if (profile?.week) summary.push('Удобная неделя — ' + weekLabel(profile.week) + '.');
    if (profile?.duration) summary.push('Сначала спектакли до ' + (profile.duration === '120' ? 'двух' : 'трёх') + ' часов.');
    if (profile?.seen.length) summary.push('Убрали виденное: ' + profile.seen.map(key => '«' + works.get(key) + '»').join(', ') + '.');
    byId('list-description').textContent = summary.join(' ') || defaultDescription;
    byId('edit-profile').textContent = tuned ? 'Изменить предпочтения' : 'Настроить подборку';
    byId('no-results').hidden = grouped.size !== 0;
    byId('hidden-shows').hidden = !state.hidden.length;
    byId('hidden-items').replaceChildren(...state.hidden.map(id => {
      const card = catalog.get(id);
      return button('Вернуть «' + card.title + '» · ' + card.venue, 'quiet', () => hideCard(id, false));
    }));
  }
  function renderProgram() {
    byId('empty-program').hidden = saved.length > 0;
    byId('saved-items').replaceChildren(...saved.map(show => {
      const card = catalog.get(show.cardId);
      const article = element('article', '', 'saved-item');
      const text = element('div');
      const link = element('a', sourceOnly(card) ? 'Открыть материалы театра' : 'Открыть подготовку', 'primary');
      link.href = 'preparation.html?from=program&show=' + encodeURIComponent(show.id) + '#' + encodeURIComponent(card.id);
      const actions = element('div', '', 'saved-actions');
      actions.append(link, button('Убрать из программы', 'quiet', () => removeShow(show.id)));
      text.append(element('p', card.venue, 'saved-meta'), element('h2', card.title));
      if (card.synopsis) text.append(element('p', card.synopsis));
      text.append(actions);
      article.append(element('p', dateFormat.format(show.start) + ' мск', 'saved-date'), text);
      return article;
    }));
    byId('program-info').textContent = persistent
      ? 'Выбранные показы сохраняются в этом браузере. Здесь можно открыть материал к каждому визиту. Билеты оформляются отдельно.'
      : 'Сохранение в браузере недоступно. Программа видна, пока открыта эта страница.';
  }
  function render() {
    const focusId = document.activeElement?.id;
    sync();
    const program = location.hash === '#program';
    const profile = location.hash === '#profile' || (!location.hash && !state.profile);
    if (profile && byId('profile').hidden) showProfile();
    byId('profile').hidden = !profile;
    byId('afisha').hidden = program || profile;
    byId('program').hidden = !program;
    byId('nav-count').textContent = saved.length;
    for (const [id, active] of [['nav-saved', program], ['nav-list', !program && !profile]]) {
      if (active) byId(id).setAttribute('aria-current', 'page');
      else byId(id).removeAttribute('aria-current');
    }
    document.title = 'Ваш выход · ' + (program ? 'Моя программа' : profile ? 'Предпочтения' : 'Афиша');
    if (program) renderProgram(); else if (!profile) renderList();
    if (focusId && document.activeElement === document.body) byId(focusId)?.focus({ preventScroll: true });
    clearTimeout(timer);
    if (shows.length) {
      const nextMidnight = endOfPeriod(30) - 29 * 86400000;
      timer = setTimeout(render, Math.max(1000, Math.min(nextMidnight, shows[0].start) - Date.now() + 10));
    }
  }
  byId('profile-form').addEventListener('submit', event => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    sync();
    state.profile = cleanProfile({ interests: form.getAll('interests'), seen: form.getAll('seen'), week: form.get('week'), duration: form.get('duration') });
    store();
    byId('period').value = hasPreferences(state.profile) ? 'all' : '30';
    byId('interest').value = '';
    dateChoice.clear();
    location.hash = 'afisha';
    if (!persistent) say('Предпочтения действуют, пока открыта эта страница.');
  });
  byId('skip-profile').addEventListener('click', () => {
    sync();
    if (!state.profile) { state.profile = cleanProfile({}); store(); }
    location.hash = 'afisha';
  });
  byId('period').addEventListener('change', render);
  byId('interest').addEventListener('change', render);
  byId('reset-filters').addEventListener('click', () => {
    byId('period').value = 'all';
    byId('interest').value = '';
    render();
    if (state.hidden.length) byId('hidden-shows').open = true;
  });
  window.addEventListener('hashchange', () => {
    render();
    byId(location.hash === '#program' ? 'program-title' : !byId('profile').hidden ? 'profile-title' : 'list-title').focus();
    window.scrollTo(0, 0);
  });
  window.addEventListener('storage', event => { if (!event.key || event.key === storageKey) render(); });
  window.addEventListener('pageshow', render);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) render(); });
  const snapshots = cards.map(c => c.ticketland.checkedAt).filter(Boolean).sort();
  if (snapshots.length) byId('feed-date').textContent = 'Данные Ticketland · ' + dateOnly.format(new Date(snapshots[0] + 'T12:00:00+03:00'));
  load();
  if (hasPreferences(state.profile)) byId('period').value = 'all';
  render();
})();

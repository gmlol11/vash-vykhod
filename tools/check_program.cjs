const assert = require('node:assert/strict');
require('../docs/program-logic.js');
const { futureShows, conflict, restoreIds, endOfPeriod } = globalThis.programLogic;
const { weekOf, workKey, matchProfile, portrait, shortList, curate } = globalThis.programLogic;
const now = Date.parse('2026-12-10T18:00:00+03:00');
const card = (id, dates, minutes) => ({ id, ticketland: { dates }, prepDurationMinutes: minutes });
const rows = futureShows([
  card('lenkom-sad', ['2026-12-10T17:00', '2026-12-10T18:00', '2026-12-10T19:00', '2026-12-10T16:00:00Z', '2026-12-11T19:00'], 130),
  card('fomenko-sad', ['2026-12-10T19:00', '2026-12-10T20:10', '2026-12-10T21:10'], 165),
  card('unknown', ['2026-12-10T23:00', '2026-12-11T20:00'], null),
  card('overnight', ['2026-12-10T23:30:00+03:00'], 120),
  card('after-midnight', ['2026-12-10T21:20:00Z'], null),
  card('invalid', ['2027-02-29T19:00', '2027-01-01', '2027-01-01T24:00', 'time', null, {}], 70),
  {}, null
], now);
assert.equal(rows.length, 9);
assert(rows.every((row, i) => row.start > now && (!i || rows[i - 1].start <= row.start)));
const [lenkom, nextLenkom] = rows.filter(row => row.cardId === 'lenkom-sad');
const [fomenko, overlaps, adjacent] = rows.filter(row => row.cardId === 'fomenko-sad');
const [unknown, nextUnknown] = rows.filter(row => row.cardId === 'unknown');
const overnight = rows.find(row => row.cardId === 'overnight');
const afterMidnight = rows.find(row => row.cardId === 'after-midnight');
assert.equal(lenkom.id, 'lenkom-sad@' + Date.parse('2026-12-10T16:00Z'));
assert.equal(lenkom.end, Date.parse('2026-12-10T21:10+03:00'));
assert.equal(unknown.end, null);
assert.equal(afterMidnight.date, '2026-12-11');
assert.match(conflict(fomenko, [lenkom]), /пересекается/);
assert.match(conflict(lenkom, [overlaps]), /пересекается/);
assert.equal(conflict(adjacent, [lenkom]), '');
assert.match(conflict(nextLenkom, [lenkom]), /постановка/);
assert.match(conflict(unknown, [lenkom]), /неизвестна/);
assert.match(conflict(afterMidnight, [overnight]), /пересекается/);
assert.equal(conflict(nextUnknown, [lenkom]), '');
assert.deepEqual(restoreIds(['missing', overlaps.id, lenkom.id, overlaps.id, nextUnknown.id, null], rows), [overlaps.id, nextUnknown.id]);
assert.deepEqual(restoreIds({}, rows), []);

const nearMidnight = Date.parse('2026-12-31T21:15Z'); // В Москве уже 1 января.
assert.equal(endOfPeriod('30', nearMidnight), Date.parse('2027-01-31T00:00+03:00'));
assert.equal(endOfPeriod(60, nearMidnight), Date.parse('2027-03-02T00:00+03:00'));
assert.equal(endOfPeriod('all', nearMidnight), Infinity);
assert(Number.isNaN(endOfPeriod('week', now)));
const edge = futureShows([card('e', ['2027-01-30T23:59:59', '2027-01-31T00:00:00'], 75)], nearMidnight);
assert.deepEqual(edge.filter(show => show.start < endOfPeriod(30, nearMidnight)).map(show => show.date), ['2027-01-30']);
assert.equal(weekOf('2027-01-03'), '2026-12-28');
assert.equal(workKey({ title: 'Вишнёвый сад' }), workKey({ workTitle: 'Вишневый сад', title: 'Сад в Мастерской' }));
const tastes = { interests: ['music'], duration: '180', week: '2026-12-07' };
const staged = { prepDurationMinutes: 165 };
const match = matchProfile(staged, [fomenko], ['music'], tastes);
assert(match.score > matchProfile(staged, [fomenko], [], tastes).score);
assert.equal(match.weekShow.id, fomenko.id);
assert.equal(matchProfile(staged, [fomenko], [], null).score, 0);
assert.equal(matchProfile({}, [], [], tastes).score, 0);
assert.equal(portrait(null).title, 'Открытый выбор');
assert.deepEqual(portrait({ week: tastes.week, duration: '180', seen: ['пьеса'], depth: 'full' }), portrait({}));
assert.equal(portrait(tastes).title, 'Театр на слух');
const musicProfile = { motive: 'feel', interests: ['music'] };
const spaceProfile = { motive: 'understand', interests: ['space'] };
assert.notEqual(portrait(musicProfile).title, portrait(spaceProfile).title);
assert.notEqual(portrait(musicProfile).title, portrait({ ...musicProfile, motive: 'discuss' }).title);
const mixed = portrait({ ...spaceProfile, interests: ['space', 'acting'] });
assert.match(mixed.description, /света/);
assert.match(mixed.description, /жесты/);
const onegin = { id: 'novaya-opera-onegin' };
const cherry = { id: 'lenkom-sad' };
assert(matchProfile(onegin, [], ['music'], musicProfile).score > matchProfile(cherry, [], ['space'], musicProfile).score);
assert(matchProfile(cherry, [], ['space'], spaceProfile).score > matchProfile(onegin, [], ['music'], spaceProfile).score);
assert.match(matchProfile(onegin, [], [], musicProfile).motiveReason, /хор/);
assert.equal(matchProfile({ id: 'unknown' }, [], [], musicProfile).motiveReason, '');
const convenient = matchProfile(staged, [fomenko], [], tastes);
assert(matchProfile(staged, [], ['music'], tastes).score > convenient.score);
assert(matchProfile(cherry, [], [], spaceProfile).score > convenient.score);
const repertoire = [
  { ...card('novaya-opera-onegin', ['2026-12-11T19:00'], 130), title: 'Евгений Онегин' },
  { ...card('lenkom-sad', ['2026-12-10T19:00'], 130), title: 'Вишнёвый сад' },
  { ...card('fomenko-sad', ['2026-12-13T19:00'], 165), title: 'Вишневый сад' },
  { ...card('fomenko-egipet', ['2026-12-11T19:00', '2026-12-12T19:00'], 120), title: 'Египетские ночи' },
  { ...card('sovremennik-pigmalion', ['2026-12-11T19:00'], 180), title: 'Пигмалион' },
  { ...card('ticketland-7452775', ['2026-12-12T19:00'], 180), title: 'Волки и овцы' },
  { ...card('already-started', ['2026-12-10T16:00'], 180), title: 'Прошедший показ', synopsis: 'Описание' }
];
const options = { cards: repertoire, shows: futureShows(repertoire, now), hidden: [], interestsByCard: () => [] };
const musicTaste = { motives: ['feel'], register: 'modern', genres: {opera: 'high'} };
const sceneryTaste = { motives: ['understand', 'beauty'], register: 'classic', genres: {opera: 'low', drama: 'high'} };
const musicList = shortList({ ...options, profile: musicTaste });
const sceneryList = shortList({ ...options, profile: sceneryTaste });
assert.deepEqual(musicList.slice(0, 2).map(row => row.card.id), ['novaya-opera-onegin', 'fomenko-sad']);
assert.equal(sceneryList[0].card.id, 'lenkom-sad');
assert.equal(sceneryList.some(row => row.genre === 'Опера'), false);
assert.equal(musicList.length, 4);
assert.equal(sceneryList.length, 4);
assert.equal(new Set(musicList.map(row => workKey(row.card))).size, 4);
assert(musicList.every(row => row.reason && row.dates.every(date => date.start > now)));
assert.match(musicList[0].reason, /хор/);
assert.match(sceneryList[0].match.reason, /выбрали/);
assert.equal(portrait({ motives: ['discuss', 'company'] }).title, 'В курсе');
assert.match(portrait(musicTaste).description, /опере/);
assert.match(portrait(sceneryTaste).description, /пространство/);
assert.notEqual(portrait(musicTaste).title, portrait(sceneryTaste).title);
const constrained = shortList({
  ...options, profile: { ...sceneryTaste, seen: ['вишневый сад'] }, hidden: ['ticketland-7452775']
});
assert.equal(constrained.length, 2);
assert.deepEqual(shortList({ ...options, profile: { genres: {opera: 'low', drama: 'low'} } }), []);

const chosen = musicList.slice(0, 2).map(row => row.dates[0]);
const additions = curate({ ...options, profile: musicTaste, chosen });
assert.equal(additions.length, 1);
assert.equal(additions[0].card.id, 'fomenko-egipet');
assert.equal(additions[0].show.date, '2026-12-12');
assert.match(additions[0].reason, /Пушкин/);
const stageChosen = [sceneryList[0].dates[0]];
const stageAdditions = curate({ ...options, profile: sceneryTaste, chosen: stageChosen });
assert.equal(stageAdditions.length, 2);
assert.match(stageAdditions.find(row => row.card.id === 'ticketland-7452775').reason, /подвижной стене/);
assert(stageAdditions.every(row => !conflict(row.show, stageChosen)));
assert.deepEqual(curate({ ...options, profile: sceneryTaste, chosen: [] }), []);
const existing = [options.shows.find(show => show.cardId === 'ticketland-7452775')];
assert(!curate({ ...options, profile: sceneryTaste, chosen: stageChosen, existing })
  .some(row => row.card.id === 'ticketland-7452775'));
console.log('Проверены культурный профиль, подбор четырёх, кураторские связи, ограничения и восстановление программы.');

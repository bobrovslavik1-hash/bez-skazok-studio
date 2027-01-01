// Открытая вкладка Студии сама берёт новую версию (01.01, задача 101): когда перезагружаемся и когда ждём — код берём прямо из studio/web/app.js
//   node studio/tests/fresh_check.js      (в браузере — studio/tests/fresh_e2e.py)
const fs = require('fs'), path = require('path');
const js = fs.readFileSync(path.join(__dirname, '..', 'web', 'app.js'), 'utf8');
const src = js.slice(js.indexOf('// >>> сама обновляется'), js.indexOf('// <<< сама обновляется'));
let bad = 0;
const ok = (c, m, x) => { console.log((c ? 'ОК  ' : 'ОШИБКА ') + m + (c || x === undefined ? '' : '  ' + JSON.stringify(x))); if (!c) bad++; };
// вкладка: сколько раз перезагрузилась после ответа сервера с версией v
const tab = (o = {}) => {
  const store = {}, t = { loads: 0, dom: o.dom || [], media: o.media || [] };
  const state = { version: { commit: 'aaa1111' }, sending: o.sending || 0 };
  const env = { state, location: { hash: o.hash || '#/prompter', reload: () => { t.loads++; } },
    document: { activeElement: o.focus ? { tagName: o.focus } : null, querySelector: q => q.split(', ').some(x => t.dom.includes(x)) ? {} : null, querySelectorAll: () => t.media },
    sessionStorage: o.noStore ? { getItem() { throw new Error('нельзя'); } } : { getItem: k => store[k] || null, setItem: (k, v) => { store[k] = v; } }, setTimeout: f => f() };
  const f = new Function(...Object.keys(env), src + ';return { seenVersion, freshen };')(...Object.values(env));
  return Object.assign(t, f, { state, env });
};
const once = (o, v = 'bbb2222') => { const t = tab(o); t.seenVersion(v); return t.loads; };
ok(src.length > 500 && once({}, 'aaa1111') === 0 && once({}, null) === 0 && once({}, '') === 0, 'версия та же или сервер её не назвал — ничего не делаем');
ok(['#/prompter', '#/prompter/view?s=news-1', '#/', '', '#/stats?tab=twenty', '#/episodes'].every(hash => once({ hash }) === 1), 'новая версия, страница «посмотреть» — перезагрузка');
ok(['#/prompter/edit?draft=1', '#/remote', '#/settings', '#/directions/edit?id=news', '#/sources', '#/connections'].every(hash => once({ hash }) === 0), 'набор текста, пульт, настройки — не трогаем');
ok(once({ dom: ['.pp'] }) === 0 && once({ dom: ['.drawer'] }) === 0 && once({ dom: ['.sheet'] }) === 0 && once({ dom: ['.pal'] }) === 0 && once({ focus: 'TEXTAREA' }) === 0 && once({ focus: 'INPUT' }) === 0, 'идёт суфлёр, открыта карточка, курсор в поле — ждём');
ok(once({ sending: 1 }) === 0 && once({ media: [{ paused: false }] }) === 0 && once({ media: [{ paused: true }] }) === 1, 'идёт сохранение или играет ролик — ждём; на паузе — можно');
const t = tab({ dom: ['.pp'], hash: '#/prompter/view?s=news-1' });
t.seenVersion('bbb2222'); t.seenVersion('bbb2222'); const during = t.loads; t.dom = []; t.seenVersion('bbb2222'); const after = t.loads; t.seenVersion('bbb2222');
ok(during === 0 && after === 1 && t.loads === 1, 'суфлёр закрыли — обновилась на следующем ответе, один раз на версию', [during, after, t.loads]);
t.seenVersion('ccc3333'); ok(t.loads === 2, 'следующая версия — снова один раз');
const e = tab({ hash: '#/directions/edit?id=news' }); e.seenVersion('bbb2222'); const stay = e.loads; e.env.location.hash = '#/directions';
ok(stay === 0 && e.freshen(true) === true && e.loads === 1, 'ушёл со страницы правки сам — новая страница откроется уже новой');
const p = tab({ dom: ['.pp'] }); p.seenVersion('bbb2222'); ok(p.freshen(true) === false && p.loads === 0, 'во время суфлёра не перезагружаемся ни в каком случае');
ok(once({ noStore: true }) === 0, 'память вкладки недоступна — не рискуем ходить по кругу');
const r = tab({}); r.seenVersion('bbb2222'); r.seenVersion('aaa1111'); ok(r.state.stale === null, 'вернули прежний код — ничего не ждём');
const main = fs.readFileSync(path.join(__dirname, '..', 'app', 'main.py'), 'utf8');
ok(/setdefault\('X-Studio-Version', BUILD\)/.test(main) && /seenVersion\(r\.headers\.get\('x-studio-version'\)\)/.test(js) && /!state\.user \|\| freshen\(true\)/.test(js), 'сервер называет версию в каждом ответе, страница её смотрит');
console.log(bad ? 'ЕСТЬ ОШИБКИ' : 'ИТОГ: всё прошло');
process.exit(bad ? 1 : 0);

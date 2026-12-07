// Оформление Студии ставится до отрисовки страницы, чтобы не мигало.
// Тема: «Ex Libris» (тёплая тёмная, по умолчанию с 07.12), «Ex Libris · день» (светлая «бумага»), «Ex Libris · по часам»
// (днём светлая, вечером тёмная), старые «Студия» (тёмная), «День» (светлая), «Котики» и «Авто» — как в системе.
// Тема своя на каждом устройстве. Обои (коты, лапки, своё фото, без обоев) общие: их присылает сервер,
// а здесь берём последние известные из памяти браузера — до ответа сервера. В «Ex Libris» обоев нет: тёплый свет и зерно.
(function () {
  var THEMES = { dark: '#0f1117', light: '#f3f5f9', cats: '#f1efff', libris: '#15130f', 'libris-day': '#f4efe4' };
  var pref = 'libris';
  try {
    // (07.12) новая тема «Ex Libris» — один раз включаем всем устройствам; вернуть старую — «Оформление» → «Студия»
    if (!localStorage.getItem('studio-theme-v2')) {
      localStorage.setItem('studio-theme', 'libris');
      localStorage.setItem('studio-theme-v2', '1');
      localStorage.setItem('studio.desk', '0');  // открываемся на «Пульте», а не на чистом экране (вернуть — «Оформление»)
    }
    pref = localStorage.getItem('studio-theme') || 'libris';
  } catch (e) { /* хранилище недоступно — «Ex Libris» */ }
  var mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: light)') : null;
  var root = document.documentElement;
  function resolve() {
    if (pref === 'auto') return mq && mq.matches ? 'light' : 'dark';
    if (pref === 'libris-auto') { var h = new Date().getHours(); return h >= 8 && h < 19 ? 'libris-day' : 'libris'; }
    return THEMES[pref] ? pref : 'libris';
  }
  function apply() {
    var t = resolve();
    root.setAttribute('data-theme', t);
    root.setAttribute('data-family', t.indexOf('libris') === 0 ? 'libris' : 'classic');
    var m = document.querySelector('meta[name="theme-color"]');
    if (m) m.setAttribute('content', THEMES[t]);
  }
  function look(a) {
    a = a || {};
    var wall = ['cats', 'paws', 'photo', 'none'].indexOf(a.wall) >= 0 ? a.wall : 'cats';
    if (wall === 'photo' && !a.photo_v) wall = 'cats';
    root.setAttribute('data-wall', wall);
    root.setAttribute('data-mascot', a.mascot === false ? 'off' : 'on');
    if (wall === 'photo') root.style.setProperty('--wall-photo', 'url("/api/appearance/photo?v=' + encodeURIComponent(a.photo_v) + '")');
    else root.style.removeProperty('--wall-photo');
  }
  window.studioTheme = {
    get: function () { return pref; },
    set: function (p) {
      pref = (THEMES[p] || p === 'auto' || p === 'libris-auto') ? p : 'libris';
      try { localStorage.setItem('studio-theme', pref); } catch (e) { /* не запомним — не страшно */ }
      apply();
    },
  };
  window.studioLook = {
    apply: function (a) {
      look(a);
      try { localStorage.setItem('studio-look', JSON.stringify(a || {})); } catch (e) { /* не запомним */ }
    },
  };
  if (mq && mq.addEventListener) mq.addEventListener('change', function () { if (pref === 'auto') apply(); });
  setInterval(function () { if (pref === 'libris-auto') apply(); }, 300000);  // «по часам»: проверяем раз в 5 минут
  apply();
  var saved = null;
  try { saved = JSON.parse(localStorage.getItem('studio-look') || 'null'); } catch (e) { /* по умолчанию */ }
  look(saved);
})();

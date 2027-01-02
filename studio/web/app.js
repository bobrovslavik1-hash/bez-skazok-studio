/* Студия «Без сказок» — веб-интерфейс без сборки: одна страница, разделы по адресу #/… */
(() => {
  'use strict';

  // ---------- мелочи ----------
  const $ = (s, el = document) => el.querySelector(s);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const TZ = 'Europe/Sofia';
  const fDT = new Intl.DateTimeFormat('ru-RU', { timeZone: TZ, day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  const fDay = new Intl.DateTimeFormat('ru-RU', { timeZone: TZ, day: 'numeric', month: 'short' });
  const fYMD = new Intl.DateTimeFormat('en-CA', { timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit' });
  const dt = iso => (iso ? fDT.format(new Date(iso)) : '—');
  function when(iso) {
    if (!iso) return '—';
    const s = (Date.now() - new Date(iso)) / 1000;
    if (s < 50) return 'только что';
    if (s < 3600) return Math.round(s / 60) + ' мин назад';
    if (s < 86400) return Math.round(s / 3600) + ' ч назад';
    return dt(iso);
  }
  function dur(sec) {
    if (sec == null) return '—';
    if (sec < 60) return (Math.round(sec * 10) / 10) + ' с';
    const m = Math.floor(sec / 60), s = Math.round(sec % 60);
    return m + ' мин' + (s ? ' ' + s + ' с' : '');
  }
  function money(v, digits = 2) {
    if (v == null || isNaN(v)) return '—';
    v = Number(v);
    if (v > 0 && v < 0.01) return '<$0.01';
    return '$' + v.toFixed(digits);
  }
  const plural = (n, a, b, c) => { const m10 = n % 10, m100 = n % 100; return m10 === 1 && m100 !== 11 ? a : m10 >= 2 && m10 <= 4 && (m100 < 10 || m100 >= 20) ? b : c; };

  const I = {
    bolt: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M13 3 5 13.5h6L10.5 21 19 10.5h-6L13 3z"/></svg>',
    copy: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a1 1 0 0 1 1-1h10"/></svg>',
    plug: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 7V3M15 7V3"/><path d="M6 7h12v4a6 6 0 0 1-12 0V7z"/><path d="M12 17v4"/></svg>',
    fb: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M14 8h3V4h-3c-2.8 0-4.5 1.8-4.5 4.6V11H7v4h2.5v8h4v-8h3l.5-4h-3.5V8.8c0-.5.3-.8.5-.8z"/></svg>',
    tg: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M21.4 4.3 2.9 11.4c-1.3.5-1.2 1.2-.2 1.5l4.7 1.5 1.8 5.6c.2.6.4.8.9.8.4 0 .6-.2.9-.4l2.3-2.2 4.7 3.5c.9.5 1.5.2 1.7-.8l3.1-14.6c.3-1.3-.5-1.9-1.4-1.5zM9.9 14.2l-.4 4.2-1.4-4.6 10-6.3-8.2 6.7z"/></svg>',
    instagram: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><rect x="3.5" y="3.5" width="17" height="17" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.2" cy="6.8" r=".6" fill="currentColor"/></svg>',
    threads: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><path d="M16.5 11.2c-.3-2.6-1.9-3.9-4.3-3.9-2.6 0-4.2 1.9-4.2 4.7s1.6 4.8 4.4 4.8c2 0 3.6-1.1 3.6-3 0-2.4-2.6-3-4.6-2.6"/><path d="M19.5 8.5C18.3 5.2 15.6 3.5 12 3.5c-5 0-8 3.4-8 8.5s3 8.5 8 8.5c3.9 0 6.6-2 7.4-5.2"/></svg>',
    dirs: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 3 7.5l9 4.5 9-4.5L12 3z"/><path d="m3 12 9 4.5 9-4.5"/><path d="m3 16.5 9 4.5 9-4.5"/></svg>',
    play: '<svg viewBox="0 0 16 16" fill="#fff"><path d="M3 1.8v12.4c0 .6.7 1 1.2.7l10-6.2c.5-.3.5-1.1 0-1.4l-10-6.2C3.7.8 3 1.2 3 1.8z"/></svg>',
    home: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7.5" height="9" rx="1.6"/><rect x="13.5" y="3" width="7.5" height="5.5" rx="1.6"/><rect x="13.5" y="11.5" width="7.5" height="9.5" rx="1.6"/><rect x="3" y="15" width="7.5" height="6" rx="1.6"/></svg>',
    prompter: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3.5" width="18" height="17" rx="2.5"/><path d="M7 8.5h10M7 12h10M7 15.5h6"/><path d="M3 12h1.6" stroke-width="2.4"/></svg>',
    film: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7.5 4v16M16.5 4v16M3 9h4.5M3 15h4.5M16.5 9H21M16.5 15H21"/></svg>',
    log: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6h3M4 12h3M4 18h3M10 6h10M10 12h10M10 18h7"/></svg>',
    coin: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.5"/><path d="M14.8 9.2c-.5-.9-1.5-1.4-2.8-1.4-1.7 0-2.8.8-2.8 2.1 0 2.9 5.8 1.4 5.8 4.3 0 1.3-1.2 2.1-3 2.1-1.4 0-2.5-.6-3-1.6M12 6.2v1.6M12 16.3v1.5"/></svg>',
    rss: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 11a8 8 0 0 1 8 8M5 5a14 14 0 0 1 14 14"/><circle cx="6" cy="18" r="1.4" fill="currentColor"/></svg>',
    gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
    download: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11M7 10.5l5 5 5-5M5 20h14"/></svg>',
    refresh: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 0 0-14.3-4.9L4 8M4 4v4h4M4 13a8 8 0 0 0 14.3 4.9L20 16M20 20v-4h-4"/></svg>',
    ext: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>',
    plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
    pencil: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4zM13.5 6.5l4 4"/></svg>',
    trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/></svg>',
    globe: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z"/></svg>',
    tg: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M20.7 4.3 2.9 11.2c-1.2.5-1.2 1.2-.2 1.5l4.6 1.4 1.7 5.4c.2.6.4.8.9.8.4 0 .6-.2.9-.4l2.2-2.1 4.6 3.4c.8.5 1.4.2 1.6-.8l3-14.2c.3-1.3-.5-1.9-1.5-1.5zM8.3 13.8l9.4-5.9c.5-.3.9-.1.5.2l-8 7.2-.3 3.3-1.6-4.8z"/></svg>',
    yt: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M21.6 7.2a2.6 2.6 0 0 0-1.8-1.8C18.2 5 12 5 12 5s-6.2 0-7.8.4a2.6 2.6 0 0 0-1.8 1.8C2 8.8 2 12 2 12s0 3.2.4 4.8a2.6 2.6 0 0 0 1.8 1.8C5.8 19 12 19 12 19s6.2 0 7.8-.4a2.6 2.6 0 0 0 1.8-1.8c.4-1.6.4-4.8.4-4.8s0-3.2-.4-4.8zM10 15.1V8.9l5.2 3.1L10 15.1z"/></svg>',
    more: '<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>',
    search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/></svg>',
    folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H9l2 2.5h7.5A2.5 2.5 0 0 1 21 10v7.5a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 17.5v-10z"/><path d="M12 11v5M9.5 13.5 12 16l2.5-2.5"/></svg>',
    cal: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M8 3v4M16 3v4M3.5 10h17M12 13.5v3l2 1"/></svg>',
    clock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',
    phone: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M10.5 18.5h3"/></svg>',
    palette: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a9 9 0 1 0 0 18c1.4 0 2-1 1.6-2.1-.5-1.3.2-2.4 1.6-2.4H17a4 4 0 0 0 4-4c0-5-4-9.5-9-9.5z"/><circle cx="7.5" cy="11" r="1.2" fill="currentColor"/><circle cx="10.5" cy="7" r="1.2" fill="currentColor"/><circle cx="15.5" cy="7.5" r="1.2" fill="currentColor"/></svg>',
    upload: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4M7 8.5l5-5 5 5M5 20h14"/></svg>',
    stats: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20V11M10 20V5M16 20v-6M3.5 20h17"/></svg>',
    layers: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 3 8l9 5 9-5-9-5Z"/><path d="m3 13 9 5 9-5"/><path d="m3 17.5 9 5 9-5" opacity=".55"/></svg>',
    eye: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7z"/><circle cx="12" cy="12" r="2.8"/></svg>',
    heart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20s-7-4.5-9.2-9C1.3 8 2.8 4.8 6 4.8c2 0 3.2 1.2 4 2.4.8-1.2 2-2.4 4-2.4 3.2 0 4.7 3.2 3.2 6.2C19 15.5 12 20 12 20z"/></svg>',
    chat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5h16a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5H9l-4 3v-3H4A1.5 1.5 0 0 1 2.5 15V7A1.5 1.5 0 0 1 4 5.5z"/></svg>',
  };
  // коты Студии — свои рисунки: рыжий талисман сидит в меню, спит там, где пусто, выглядывает на входе
  const CAT = {
    sit: '<svg viewBox="0 0 120 120"> <path class="tail" d="M84 104c22-2 30-22 18-38" fill="none" stroke="#ea7f22" stroke-width="10" stroke-linecap="round"/> <path d="M32 116c-4-26 8-48 28-48s32 22 28 48z" fill="#ff9a3d"/> <path d="M46 116c-1-18 5-30 14-30s15 12 14 30z" fill="#fff4e8"/> <path d="M40 76c4 4 4 10 2 14M80 76c-4 4-4 10-2 14" stroke="#ea7f22" stroke-width="3.2" stroke-linecap="round" fill="none"/> <ellipse cx="49" cy="115" rx="9" ry="5.5" fill="#fff4e8"/><ellipse cx="71" cy="115" rx="9" ry="5.5" fill="#fff4e8"/> <path d="M26 40c-1-12 1-26 6-32 7 4 14 10 18 16 6-2 14-2 20 0 4-6 11-12 18-16 5 6 7 20 6 32 3 8 2 17-3 23-7 9-17 13-31 13S36 72 29 63c-5-6-6-15-3-23z" fill="#ff9a3d"/> <path d="M33 26c0-6 1-11 3-14 4 3 8 7 10 10zM87 26c0-6-1-11-3-14-4 3-8 7-10 10z" fill="#ffb3c1"/> <path d="M60 20v9M52 22l2 7M68 22l-2 7" stroke="#ea7f22" stroke-width="3.2" stroke-linecap="round"/> <path d="M27 46c4 0 8 1 11 3M93 46c-4 0-8 1-11 3" stroke="#ea7f22" stroke-width="3" stroke-linecap="round"/> <ellipse cx="60" cy="58" rx="15" ry="11" fill="#fff4e8"/> <g class="eyes"><ellipse cx="46" cy="45" rx="5.2" ry="6.4" fill="#2b2018"/><ellipse cx="74" cy="45" rx="5.2" ry="6.4" fill="#2b2018"/> <circle cx="48" cy="42.6" r="2" fill="#fff"/><circle cx="76" cy="42.6" r="2" fill="#fff"/></g> <path d="M55.5 53.5h9l-4.5 4.2z" fill="#ff7d95"/> <path d="M60 57.6c-1 4-5 5.6-8 3.4M60 57.6c1 4 5 5.6 8 3.4" fill="none" stroke="#2b2018" stroke-width="1.7" stroke-linecap="round"/> <path d="M43 57h-15M43 61l-14 4M77 57h15M77 61l14 4" stroke="#2b2018" stroke-width="1.2" stroke-linecap="round" opacity=".55"/> <ellipse cx="40" cy="54" rx="4" ry="2.4" fill="#ff8fa6" opacity=".55"/><ellipse cx="80" cy="54" rx="4" ry="2.4" fill="#ff8fa6" opacity=".55"/> </svg>',
    sleep: '<svg viewBox="0 0 150 84"> <ellipse cx="76" cy="78" rx="62" ry="5" fill="#000" opacity=".08"/> <path d="M128 70c12-3 17-13 10-23" fill="none" stroke="#ea7f22" stroke-width="9" stroke-linecap="round"/> <path d="M22 66c-4-20 10-36 38-39 24-3 50 1 64 12 10 8 12 19 6 30-3 6-9 8-16 8H34c-6 0-11-4-12-11z" fill="#ff9a3d"/> <path d="M70 34c5 4 5 11 2 16M86 32c5 4 5 11 2 16M102 37c4 4 4 10 1 14" stroke="#ea7f22" stroke-width="3" stroke-linecap="round" fill="none"/> <path d="M12 58c-3-10 0-21 8-27 2-7 5-12 8-15 4 3 7 7 9 11 6-1 11-1 16 1 3-4 7-7 11-9 3 5 4 11 3 17 4 7 4 16-1 22-6 8-16 10-27 10-11 0-22-2-27-10z" fill="#ff9a3d"/> <path d="M24 29c0-4 1-8 3-10 2 2 5 5 6 8zM61 29c0-4-1-8-3-10-2 2-5 4-6 7z" fill="#ffb3c1"/> <path d="M38 16v6M32 18l1.5 5M44 18l-1.5 5" stroke="#ea7f22" stroke-width="2.6" stroke-linecap="round"/> <ellipse cx="38" cy="57" rx="12" ry="8" fill="#fff4e8"/> <path d="M25 46c3 2.4 6.5 2.4 9.5 0M42 46c3 2.4 6.5 2.4 9.5 0" fill="none" stroke="#2b2018" stroke-width="2" stroke-linecap="round"/> <path d="M35 52h6l-3 3z" fill="#ff7d95"/> <ellipse cx="30" cy="74" rx="9" ry="5" fill="#fff4e8"/><ellipse cx="47" cy="75" rx="9" ry="5" fill="#fff4e8"/> <ellipse cx="25" cy="54" rx="3.4" ry="2" fill="#ff8fa6" opacity=".5"/><ellipse cx="51" cy="54" rx="3.4" ry="2" fill="#ff8fa6" opacity=".5"/> <path d="M78 16c3-1 6-1 8 0l-7 7c3-1 6-1 8 0" fill="none" stroke="#9a92c4" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/> <path d="M92 6c2-.6 4-.6 5.6 0l-4.8 4.8c2-.6 4-.6 5.6 0" fill="none" stroke="#9a92c4" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/> </svg>',
    peek: '<svg viewBox="0 0 120 64"> <path d="M22 64c-3-8-3-18 1-27-1-12 1-25 6-31 7 4 13 9 17 15 9-3 19-3 28 0 4-6 10-11 17-15 5 6 7 19 6 31 4 9 4 19 1 27z" fill="#ff9a3d"/> <path d="M30 22c0-6 1-10 3-13 4 3 7 6 9 9zM90 22c0-6-1-10-3-13-4 3-7 6-9 9z" fill="#ffb3c1"/> <path d="M60 16v8M53 18l2 6M67 18l-2 6" stroke="#ea7f22" stroke-width="3" stroke-linecap="round"/> <ellipse cx="60" cy="52" rx="14" ry="10" fill="#fff4e8"/> <ellipse cx="46" cy="40" rx="5" ry="6.2" fill="#2b2018"/><ellipse cx="74" cy="40" rx="5" ry="6.2" fill="#2b2018"/> <circle cx="48" cy="37.8" r="1.9" fill="#fff"/><circle cx="76" cy="37.8" r="1.9" fill="#fff"/> <path d="M56 48h8l-4 3.8z" fill="#ff7d95"/> <path d="M43 52h-14M77 52h14" stroke="#2b2018" stroke-width="1.1" stroke-linecap="round" opacity=".55"/> </svg>',
  };

  const NAV = [
    ['#/', 'Пульт', I.home], ['#/episodes', 'Длинные новости', I.film], ['#/prompter', 'Суфлёр', I.prompter], ['#/shorts', 'Короткие новости', I.phone], ['#/avto', 'Автоматизация', I.bolt], ['#/logs', 'Журнал', I.log],
    ['#/costs', 'Расходы', I.coin], ['#/directions', 'Направления', I.dirs], ['#/connections', 'Подключения', I.plug], ['#/sources', 'Источники', I.rss],
    ['#/stats', 'Статистика', I.stats], ['#/month', 'Месяц · отчёт', I.cal], ['#/versions', 'Версии', I.layers], ['#/settings', 'Общие настройки', I.gear],
  ];
  const EP_TONE = {
    preview_ready: 'ok', published: 'ok', used: 'ok', partial: 'warn', recording: 'warn live', rendering: 'warn live',
    publishing: 'warn live', redo: 'warn live', script_ready: 'info', inserts_ready: 'info', error: 'err', superseded: '', cancelled: '',
    publish_requested: 'warn live',
  };
  // действия с выпуском из Студии — те же, что кнопки бота под превью
  const EP_ACT = {
    publish: { label: 'Опубликовать', tone: 'primary', ask: 'Опубликовать выпуск и шортсы на YouTube? Доступ к видео — как указано в настройках направления.', done: 'Отправил на публикацию — начнётся в течение минуты' },
    redo: { label: 'Пересобрать', tone: '', ask: 'Пересобрать выпуск? Запись заново пройдёт монтаж под новым номером (старт в течение 2 минут).', done: 'Пересборка поставлена' },
    cancel: { label: 'Отменить', tone: '', ask: 'Отменить выпуск? Он не будет опубликован; файлы на сервере удалятся сами через 7 дней.', askScript: 'Отменить сценарий? Запись к нему больше не привяжется.', done: 'Отменено' },
  };
  const tc = ms => { const s = Math.max(0, Math.round((ms || 0) / 1000)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
  // длительность этапа: 45 с · 14 мин · 1 ч 05 мин · 2 дн 3 ч
  const took = sec => {
    if (sec == null) return '—';
    if (sec < 60) return sec + ' с';
    const m = Math.round(sec / 60);
    if (m < 60) return m + ' мин';
    const h = Math.floor(m / 60);
    if (h < 48) return h + ' ч' + (m % 60 ? ' ' + String(m % 60).padStart(2, '0') + ' мин' : '');
    return Math.floor(h / 24) + ' дн' + (h % 24 ? ' ' + (h % 24) + ' ч' : '');
  };
  const DELIVERY_T = { opinion: 'С моим мнением', facts: 'Только новости' };
  // «Как прошёл выпуск»: этапы со временем и сколько что длилось (учёт ведёт база с 28.11)
  const reportSection = rp => {
    if (!rp || !(rp.steps || []).length) return '';
    const kv = [];
    if (rp.delivery) kv.push(['Подача', esc(DELIVERY_T[rp.delivery] || rp.delivery)]);
    rp.steps.forEach(s => kv.push([esc(s.label), dt(s.at)]));
    if (rp.montage_s != null) kv.push(['Монтаж занял', took(rp.montage_s)]);
    if (rp.review_s != null) kv.push(['Проверка заняла', took(rp.review_s)]);
    if (rp.publish_s != null) kv.push(['Публикация заняла', took(rp.publish_s)]);
    if (rp.total_s != null) kv.push(['От сценария до эфира', took(rp.total_s)]);
    if (rp.shorts_ready != null && rp.shorts_planned) kv.push(['Шортсы', rp.shorts_ready + ' из ' + rp.shorts_planned]);
    return `<div class="section-t">Как прошёл выпуск</div><dl class="kv">${kv.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>`;
  };
  // «Память выпусков» (08.12, fx_memory): у сценария — что решил отбор (новое / коротко о вчерашнем / повтор), у записи — её паспорт
  const MEM_CLS = { new: ['ok', 'новое'], hold: ['ok', 'держим'], devp: ['ok', 'развитие+'], dev: ['warn', 'коротко'], rep: ['err', 'повтор'] };
  const MEM_RUB = { z: 'Z-каналы', resonance: 'Резонанс Украины', promise: 'Обещали — проверили', fake: 'Фейк дня', number: 'Цифра дня', brief: 'Коротко о вчерашнем' };
  const memorySection = mm => {
    if (!mm || (!mm.decision && !mm.passport)) return '';
    let h = '';
    const d = mm.decision;
    if (d) {
      const c = d.counts || {}, pl = d.plan || {};
      h += `<dl class="kv"><dt>Окно отбора</dt><dd>${d.hours ? '~' + esc(d.hours) + ' ч' : '—'}${d.since ? ' · с ' + dt(d.since) : ''}</dd>
        <dt>Сравнил с выпусками</dt><dd>${(d.passports || []).map(p => esc(p.date)).join(', ') || 'паспортов ещё не было'}</dd>
        <dt>Склейки материалов</dt><dd>новых ${c.new || 0} · развитие ${(c.dev || 0) + (c.devp || 0)} · повторов ${c.rep || 0}</dd>
        ${(d.fatigue || []).length ? `<dt>Устала тема</dt><dd>${d.fatigue.map(esc).join('; ')} — не первой и не на обложку</dd>` : ''}
        ${(d.holds || []).length ? `<dt>Держим</dt><dd>${d.holds.map(esc).join(', ')}</dd>` : ''}
        ${(pl.rubrics || []).length ? `<dt>Второй эшелон</dt><dd>${pl.rubrics.map(r => esc(MEM_RUB[r] || r)).join(' · ')}</dd>` : ''}
        ${d.z_quotes && d.z_quotes.used ? `<dt>Цитаты Z-каналов</dt><dd>дословно ${d.z_quotes.exact} из ${d.z_quotes.used}</dd>` : ''}</dl>`;
      const st = d.stories || [];
      if (st.length) h += `<div class="card"><ul class="rows">${st.map(x => { const [tone, lab] = MEM_CLS[x.cls] || MEM_CLS.new; return `<li><span class="dot ${tone}"></span><div class="grow">
        <div class="title">${esc(x.n)}. ${esc(x.title)}</div><div class="meta">${esc(lab)}${x.past ? ` · было ${esc(x.past.date)} «${esc(x.past.title)}»` : ''}${x.fat ? ' · не первой' : ''}${x.rubric ? ' · ' + esc(MEM_RUB[x.rubric] || x.rubric) : ''}</div></div></li>`; }).join('')}</ul></div>`;
      if ((pl.dropped || []).length) h += `<div class="faint" style="margin:6px 0 0">Не взял: ${pl.dropped.map(x => esc(x.t) + (x.past ? ` (было ${esc(x.past.date)})` : '')).join('; ')}</div>`;
    }
    const p = mm.passport;
    if (p && (p.stories || []).length) {
      h += `<details class="mt"><summary class="section-t">Паспорт выпуска · что память запомнила${p.status && p.status !== 'aired' ? ' (ещё не вышел)' : ''}</summary>
        <div class="card"><ul class="rows">${p.stories.map(x => `<li><div class="grow"><div class="title">${esc(x.n)}. ${esc(x.title)}${x.opening ? ' · начало' : ''}${x.cover ? ' · обложка' : ''}${x.sec ? ' · ' + took(x.sec) : ''}</div>
          <div class="meta">${esc((x.names || []).join(', '))}${(x.numbers || []).length ? ' · ' + esc(x.numbers.join(', ')) : ''}</div></div></li>`).join('')}</ul></div></details>`;
    }
    return `<div class="section-t">Память выпусков</div>${h}`;
  };
  // удалить выпуск или сценарий целиком (база, вставки, файлы на сервере); пока идёт монтаж или публикация — нельзя
  const EP_BUSY = ['recording', 'rendering', 'publishing', 'publish_requested', 'redo'];
  const mbText = mb => mb >= 1024 ? (mb / 1024).toFixed(1).replace('.', ',') + ' ГБ' : mb + ' МБ';
  async function deleteEpisode(id, title, isScript) {
    if (!confirm(`Удалить ${isScript ? 'сценарий' : 'выпуск'} «${title}»?\n\nУдалятся вставки и файлы на сервере — вернуть будет нельзя. ` +
      'Расходы останутся в истории, исходник на Google Диске не трогаем.')) return false;
    try {
      const r = await api('/api/episodes/' + encodeURIComponent(id), { method: 'DELETE' });
      toast(r.files_left_mb ? `Удалено. Остаток файлов (${mbText(r.files_left_mb)}) сервер уберёт сам в течение недели`
        : 'Удалено' + (r.freed_mb ? ' · освобождено ' + mbText(r.freed_mb) : ''));
      return true;
    } catch (e) { toast(e.message, true); return false; }
  }
  const INS_KIND = { screenshot: 'скрин', source_media: 'медиа из источника', card: 'карточка', quote: 'цитата', post: 'пост канала', number: 'цифра', map: 'карта',
    stock: 'сток', wikimedia: 'Wikimedia', diagram: 'схема', ai_image: 'ИИ-картинка', icon: 'карточка с иконкой', chapter: 'заставка главы',
    lower: 'плашка с названием', callout: 'крупная надпись' };
  const RUN_TONE = { success: ['ok', 'Успешно'], error: ['err', 'Ошибка'], crashed: ['err', 'Сбой'], running: ['warn live', 'Идёт'],
    waiting: ['warn', 'Ждёт'], new: ['warn', 'В очереди'], canceled: ['', 'Отменён'] };

  const state = { user: null, version: null, errors24: 0, counts: {}, navEps: [], timer: null, now: { state: 'idle', ep: null }, tallyTimer: null, clockT: null, clockI: null, stale: null, sending: 0 };

  // ---------- связь с сервером ----------
  // >>> сама обновляется
  // 01.01: открытая вкладка сама берёт новую версию Студии. Раньше она жила на старом коде, пока её не закроют: 30.12 новый вид суфлёра вышел в 11:31,
  // а Алекс весь день видел прежний. Версию сообщает каждый ответ сервера (X-Studio-Version); перезагрузка — только когда ничего не пропадёт, одна на версию
  const FRESH_KEY = 'studio.fresh';
  const FRESH_PAGES = ['/', '/home', '/overview', '/episodes', '/prompter', '/prompter/view', '/shorts', '/stats', '/logs', '/costs', '/month', '/versions'];   // страницы «посмотреть»: набирать тут нечего
  function seenVersion(v) {
    const mine = (state.version || {}).commit;
    state.stale = v && mine && v !== mine ? v : null;
    if (state.stale) setTimeout(() => freshen(), 50);      // не время — попробуем при следующем ответе: «живая» строка спрашивает сервер раз в несколько секунд
  }
  // leaving — человек сам перешёл в другой раздел: на прежней странице терять уже нечего
  function freshen(leaving) {
    const v = state.stale, a = document.activeElement;
    if (!v || state.sending > 0 || document.querySelector('.pp')) return false;                       // идёт суфлёр или сохранение — ждём
    if (!leaving) {
      if (!FRESH_PAGES.includes((location.hash.replace(/^#/, '') || '/').split('?')[0])) return false;
      if (document.querySelector('.drawer, .sheet, .pal') || (a && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName))) return false;      // открыта карточка или набирает текст
      if ([...document.querySelectorAll('video, audio')].some(m => !m.paused)) return false;           // смотрит ролик
    }
    try { if (sessionStorage.getItem(FRESH_KEY) === v) return false; sessionStorage.setItem(FRESH_KEY, v); } catch (e) { return false; }
    location.reload();
    return true;
  }
  // <<< сама обновляется

  async function api(path, opts = {}) {
    const o = { credentials: 'same-origin', headers: { accept: 'application/json' } };
    const method = opts.method || (opts.body !== undefined ? 'POST' : 'GET');
    if (method !== 'GET') {
      o.method = method;
      o.headers['x-studio'] = '1';
    }
    if (opts.body !== undefined) { o.headers['content-type'] = 'application/json'; o.body = JSON.stringify(opts.body); }
    const send = method !== 'GET' ? 1 : 0;
    state.sending += send;
    let r;
    try { r = await fetch(path, o); } finally { state.sending -= send; }
    seenVersion(r.headers.get('x-studio-version'));
    if (r.status === 401 && !opts.noAuthRedirect) { showLogin(); throw new Error('Нужно войти'); }
    let data = null;
    try { data = await r.json(); } catch (e) { /* пустой ответ */ }
    if (!r.ok) throw new Error((data && data.detail) || 'Ошибка ' + r.status);
    return data;
  }

  function toast(msg, isErr) {
    const t = document.createElement('div');
    t.className = 'toast' + (isErr ? ' err' : '');
    t.textContent = msg;
    document.body.appendChild(t);
    setTimeout(() => t.remove(), isErr ? 5000 : 2600);
  }

  // ---------- студия: табло «ЭФИР», часы, тема ----------
  // какое состояние у конвейера сейчас — по самому важному выпуску: публикуется → монтаж → ждёт решения → ждёт записи
  const NOW_RULES = [['live', ['publish_requested', 'publishing']], ['busy', ['recording', 'rendering', 'redo']],
    ['ready', ['preview_ready', 'partial']], ['cue', ['inserts_ready', 'script_ready']]];
  const TALLY = {
    live: { plate: 'В ЭФИРЕ', label: 'Публикуется' }, busy: { plate: 'МОНТАЖ', label: 'Идёт монтаж' },
    ready: { plate: 'ПРОВЕРКА', label: 'Готов, ждёт решения' }, cue: { plate: 'ЗАПИСЬ', label: 'Ждёт записи' },
    done: { plate: 'ЭФИР', label: 'Опубликован' }, idle: { plate: 'ЭФИР', label: 'Тихо' },
  };
  function pickNow(list) {
    const eps = (list || []).filter(e => !['superseded', 'cancelled'].includes(e.status));
    for (const [st, codes] of NOW_RULES) {
      const e = eps.find(x => codes.includes(x.status) && !isV(x)) || eps.find(x => codes.includes(x.status));   // 22.12: длинный — раньше короткого
      if (e) return { state: st, ep: e };
    }
    const pub = eps.find(x => x.status === 'published');
    return pub ? { state: 'done', ep: pub } : { state: 'idle', ep: null };
  }
  const lampState = st => (st === 'done' ? 'idle' : st);
  function tallyInner(now) {
    const lv = liveTop();
    if (lv && lv.state !== 'done') {   // «Ход выпуска»: на табло — что именно сейчас и сколько
      const err = lv.state === 'err';
      return `<span class="tally-plate">${lvTag(lv)}</span><span class="tally-txt"><b>${esc(err ? 'Остановился — нажми, чтобы посмотреть' : lv.head || TALLY.busy.label)}</b>
        <small>${esc((lv.pct != null && !err ? lvPct(lv.pct) + ' · ' : '') + lv.title)}</small></span>${!err && lv.pct != null
        ? `<span class="tally-prog"><i style="width:${Math.max(2, lv.pct)}%"></i></span>` : ''}`;
    }
    const t = TALLY[now.state] || TALLY.idle;
    return `<span class="tally-plate">${t.plate}</span><span class="tally-txt"><b>${esc(t.label)}</b>
      <small>${esc(now.ep ? now.ep.title || now.ep.id : 'новых выпусков нет')}</small></span>`;
  }
  // табло и лампа на телефоне: сбой — красная, идёт — янтарная, иначе — как по статусам выпусков
  function paintTally() {
    const lv = liveTop();
    const st = lv && lv.state === 'err' ? 'err' : lv && lv.state === 'run' ? (lv.kind === 'script' ? 'cue' : 'busy') : lampState(state.now.state);
    const b = $('#tally');
    if (b) { b.dataset.state = st; b.innerHTML = tallyInner(state.now); }
    const m = $('#mlamp');
    if (m) m.dataset.state = st;
  }
  async function refreshTally(list) {
    let eps = list;
    if (!eps) {
      // счётчики меню, «Линия» и табло — одним запросом раз в минуту
      try {
        const n = await api('/api/nav', { noAuthRedirect: true });
        eps = n.episodes || [];
        state.counts = n;
        state.navEps = eps;
        state.errors24 = n.errors || 0;
        markNav();
      } catch (e) { return; }
    }
    state.now = pickNow(eps);
    paintTally();
  }
  const openNow = () => { const lv = liveTop(); if (lv && lv.kind === 'wait') location.hash = '#/episodes'; else if (lv) openEpisode(lv.id); else if (state.now.ep) openEpisode(state.now.ep.id); else location.hash = '#/episodes'; };

  // ---------- «Ход выпуска» (05.12): что сервер делает прямо сейчас ----------
  // Полоса сверху (на любой странице), карточки в «Обзоре» и «Выпусках», блок в карточке выпуска, табло с процентами.
  // /api/live — раз в 2 с, пока что-то идёт, иначе раз в 15 с; вкладка спрятана — не спрашиваем. Готовое и сбои Студия прячет сама.
  const LV_TAG = { rec: 'МОНТАЖ', table: 'ПЕРЕСБОРКА', redo: 'ПЕРЕСБОРКА', wait: 'ДИСК' };
  const lvPct = p => (p == null ? '' : Math.floor(p) + '%');
  const lvEta = sec => {
    if (sec == null) return '';
    const m = Math.round(sec / 60);
    return m < 1 ? 'меньше минуты' : '≈ ' + (m < 60 ? m + ' мин' : Math.floor(m / 60) + ' ч ' + String(m % 60).padStart(2, '0') + ' мин');
  };
  const lvGb = b => (b == null ? '' : b >= 1073741824 ? (b / 1073741824).toFixed(1).replace('.', ',') + ' ГБ' : Math.round(b / 1048576) + ' МБ');
  const lvTag = it => (it.state === 'err' ? 'СБОЙ' : it.state === 'done' ? 'ГОТОВО' : it.kind === 'script' ? (it.state === 'ready' ? 'ЗАПИСЬ' : 'ВСТАВКИ') : LV_TAG[it.kind] || 'МОНТАЖ');
  // самый важный процесс для полосы и табло: сбой → монтаж → вставки → готово (сценарий, который просто ждёт записи, — нет)
  function liveTop() {
    const its = ((state.live || {}).items || []).filter(x => !(x.kind === 'script' && x.state === 'ready'));
    return its.find(x => x.state === 'err') || its.find(x => x.state === 'run' && x.kind !== 'script') || its.find(x => x.state === 'run')
      || its.find(x => x.state === 'done') || null;
  }
  function liveStripHTML() {
    const it = liveTop();
    if (!it) return '';
    const more = ((state.live || {}).items || []).filter(x => x !== it && x.state !== 'ready').length;
    const run = it.state === 'run';
    return `<span class="lv-tag">${lvTag(it)}</span><span class="lv-t">${fmtTile(it)}<b>${esc(it.head || '')}</b><span> · ${esc(it.title)}</span></span>
      ${run && it.pct != null ? `<span class="lv-p">${lvPct(it.pct)}</span>` : ''}${run && it.eta ? `<span class="lv-e">${lvEta(it.eta)}</span>` : ''}
      ${more ? `<span class="lv-more" title="ещё в работе">+${more}</span>` : ''}<span class="lv-line" style="width:${run ? Math.max(2, it.pct || 0) : 100}%"></span>`;
  }
  function lvBar(b) {   // полоска части этапа: скачивание (сколько из скольких, скорость) или лёгкая копия (во сколько раз быстрее записи)
    const note = b.k === 'dl' ? [b.total_b ? lvGb(b.done_b) + ' из ' + lvGb(b.total_b) : '', b.rate_bps ? Math.round(b.rate_bps / 1048576) + ' МБ/с' : ''].filter(Boolean).join(' · ')
      : b.speed_x ? '×' + String(b.speed_x).replace('.', ',') : '';
    return `<div class="lv-sbar"><span>${esc(b.label || '')}</span><span class="lv-r">${lvPct(b.pct)}${note ? ' · ' + esc(note) : ''}${b.eta && b.pct < 100 ? ' · ' + lvEta(b.eta) : ''}</span>
      <span class="lv-bar sm run"><i style="width:${Math.max(1, b.pct || 0)}%"></i></span></div>`;
  }
  function lvStage(s, it) {
    const ico = { done: '✓', err: '!', skip: '–' }[s.st] || '';
    const right = s.st === 'done' ? (s.took ? took(Math.round(s.took)) : s.at ? fHM.format(new Date(s.at)) : '') : s.st === 'run' && s.pct != null ? lvPct(s.pct) : '';
    const parts = [];
    if (s.st === 'run' && s.label) parts.push(`<div class="lv-meta">${esc(s.label)}${s.eta && !(s.bars || []).length ? ' · ' + lvEta(s.eta) : ''}</div>`);
    if (s.st === 'wait' && s.label) parts.push(`<div class="lv-meta">${esc(s.label)}</div>`);
    if (s.st === 'run') (s.bars || []).forEach(b => parts.push(lvBar(b)));
    if (s.st === 'run' && !(s.bars || []).length && s.pct != null) parts.push(`<span class="lv-bar sm run"><i style="width:${Math.max(1, s.pct)}%"></i></span>`);
    if (s.note) parts.push(`<div class="lv-meta">${esc(s.note)}</div>`);
    (s.warn || []).forEach(w => parts.push(`<div class="lv-warn">⚠ ${esc(w)}</div>`));
    const hint = s.hint || (it.err && it.err.stage === s.k ? it.err.hint : '');
    if (s.st === 'err') parts.push(`<div class="lv-err"><b>${esc(s.err || 'ошибка')}</b>${hint ? `<div class="hint">${esc(hint)}</div>` : ''}</div>`);
    return `<li class="lv-step" data-st="${esc(s.st)}"><span class="lv-ico">${ico}</span><span class="lv-name">${esc(s.t)}</span><span class="lv-r">${right}</span>
      ${parts.length ? `<div class="lv-detail">${parts.join('')}</div>` : ''}</li>`;
  }
  function liveCardHTML(it, inDrawer) {
    const run = it.state === 'run';
    const acts = [];
    (it.acts || []).forEach(a => {
      if (a === 'redo') acts.push(`<button class="btn small primary" type="button" data-live-act="redo" data-id="${esc(it.id)}">Пересобрать</button>`);
      if (a === 'inserts_redo') acts.push(`<button class="btn small" type="button" data-live-act="inserts_redo" data-id="${esc(it.id)}">Переделать ${(it.failed || []).length}</button>`);
    });
    if (!inDrawer && it.kind !== 'wait') acts.push(`<button class="btn small" type="button" data-live-act="open" data-id="${esc(it.id)}">Открыть ${it.kind === 'script' ? 'сценарий' : 'выпуск'}</button>`);
    if (it.kind === 'script' && !inDrawer) acts.push(`<a class="btn small" href="#/prompter/view?s=${encodeURIComponent(it.id)}">Суфлёр</a>`);
    if ((it.acts || []).includes('hide')) acts.push(`<button class="btn small" type="button" data-live-act="hide" data-id="${esc(it.id)}">Скрыть</button>`);
    const sub = [];
    if (it.since && run) sub.push(`<span>идёт <b class="led" data-since="${esc(it.since)}" data-ghost="88:88">00:00</b></span>`);
    if (it.eta && run) sub.push(`<span>осталось ${lvEta(it.eta)}</span>`);
    if (it.dir_name) sub.push(`<span>${esc(it.dir_name)}</span>`);
    if (it.redo_running) sub.push('<span class="warntxt">переделываю вставки — итог придёт в Telegram</span>');
    if (it.note) sub.push(`<span class="warntxt">${esc(it.note)}</span>`);
    return `<article class="lv-card" data-state="${esc(it.state)}" data-kind="${esc(it.kind)}" style="--dc:${esc(it.color || 'var(--accent-fill)')}">
      <div class="lv-top"><span class="lv-tag">${lvTag(it)}</span><div class="lv-title">${fmtTile(it)}${esc(it.title)}</div>${run && it.pct != null ? `<div class="lv-big">${lvPct(it.pct)}</div>` : ''}</div>
      <div class="lv-head">${esc(it.head || '')}</div>
      ${run && it.pct != null ? `<div class="lv-bar run"><i style="width:${Math.max(1, it.pct)}%"></i></div>` : ''}
      ${sub.length ? `<div class="lv-sub">${sub.join('')}</div>` : ''}
      <ol class="lv-steps">${(it.stages || []).map(s => lvStage(s, it)).join('')}</ol>
      ${acts.length ? `<div class="lv-acts">${acts.join('')}</div>` : ''}</article>`;
  }
  // нарисовать всё, что видно: полосу сверху, карточки на странице, блок в открытом выпуске (только то, что изменилось)
  function liveMount(root) {
    const items = (state.live || {}).items || [];
    const strip = liveStripHTML(), top = liveTop();
    ['#livebar', '#livebar-m'].forEach(sel => {
      const el = $(sel);
      if (!el) return;
      if (el._h !== strip) { el._h = strip; el.innerHTML = strip; }
      el.classList.toggle('hidden', !strip);
      el.dataset.state = top ? top.state : '';
      el.dataset.id = top ? top.id : '';
    });
    (root || document).querySelectorAll('[data-live-panel]').forEach(el => {
      const items = ((state.live || {}).items || []).filter(it => el.dataset.livePanel !== 'long' || !isV(it));   // «Длинные новости» — без коротких
      const html = items.length ? `<div class="section-t lv-sec">Сейчас в работе</div><div class="live-panel">${items.map(it => liveCardHTML(it)).join('')}</div>` : '';
      if (el._h !== html) { el._h = html; el.innerHTML = html; }
    });
    (root || document).querySelectorAll('[data-live-for]').forEach(el => {
      const it = items.find(x => x.id === el.dataset.liveFor);
      const html = it ? liveCardHTML(it, true) : '';
      if (el._h !== html) { el._h = html; el.innerHTML = html; }
    });
  }
  function liveApply(d) {
    const prev = state.live;
    state.live = d;
    const was = {};
    ((prev || {}).items || []).forEach(x => { was[x.id] = x.state; });
    let flip = !prev;
    (d.items || []).forEach(x => {
      if (was[x.id] === x.state) return;
      flip = true;   // этап выпуска сменился: монтаж закончился или упал — открытый выпуск перерисовать (появится видео или кнопки)
      const open = document.querySelector('.drawer [data-live-for="' + CSS.escape(x.id) + '"]');
      if (open && was[x.id] && ['done', 'err', 'ready'].includes(x.state)) openEpisode(x.id);
    });
    if (Object.keys(was).some(id => !(d.items || []).some(x => x.id === id))) flip = true;
    liveMount(document);
    pultLive();
    paintTally();
    if (flip && prev) refreshTally();
  }
  async function liveLoop() {
    clearTimeout(state.liveT);
    const my = state.liveN = (state.liveN || 0) + 1;
    if (!state.user) return;
    if (document.hidden) { state.liveT = setTimeout(liveLoop, 5000); return; }
    let d = null;
    try { d = await api('/api/live', { noAuthRedirect: true }); } catch (e) { /* сеть моргнула — спросим ещё раз */ }
    if (my !== state.liveN) return;   // уже идёт новый круг
    if (d && Array.isArray(d.items)) liveApply(d);
    state.liveT = setTimeout(liveLoop, ((d && d.poll) || 10) * 1000);
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden && state.user) { liveLoop(); freshen(); } });
  document.addEventListener('click', async ev => {
    const strip = ev.target.closest('#livebar, #livebar-m');
    if (strip) { if (strip.dataset.id) openEpisode(strip.dataset.id); return; }
    const b = ev.target.closest('[data-live-act]');
    if (!b) return;
    const id = b.dataset.id, a = b.dataset.liveAct;
    if (a === 'open') { openEpisode(id); return; }
    if (a === 'redo' && !confirm('Пересобрать выпуск заново?\n\nЗапись возьмётся с сервера (без скачивания), монтаж начнётся в течение 2 минут — ход будет виден здесь.')) return;
    b.disabled = true;
    try {
      if (a === 'redo') {
        await api('/api/episodes/' + encodeURIComponent(id) + '/action', { body: { action: 'redo' } });
        toast('Пересборка заказана — ход появится здесь через 1–2 минуты');
      } else if (a === 'hide') {
        await api('/api/live/hide', { body: { id } });
      } else if (a === 'inserts_redo') {
        await api('/api/episodes/' + encodeURIComponent(id) + '/inserts/redo', { body: {} });
        toast('Переделываю неудавшиеся вставки — итог придёт в Telegram');
      }
      liveLoop();
    } catch (e) { toast(e.message, true); b.disabled = false; }
  });

  // часы: 60 огней секунд по кругу и цифры как на табло; «Хронометр» — секундомер для записи (помнит себя после обновления страницы)
  const pad2 = n => String(n).padStart(2, '0');
  const sclk = { mode: 'time', start: 0, acc: 0, run: false };
  try { Object.assign(sclk, JSON.parse(localStorage.getItem('studio-chrono') || '{}')); } catch (e) { /* без памяти — с нуля */ }
  const saveClock = () => { try { localStorage.setItem('studio-chrono', JSON.stringify(sclk)); } catch (e) { /* не запомним */ } };
  function clockSVG() {
    const pt = (i, n, r) => { const a = i / n * 2 * Math.PI - Math.PI / 2; return `cx="${(100 + r * Math.cos(a)).toFixed(2)}" cy="${(100 + r * Math.sin(a)).toFixed(2)}"`; };
    let dots = '', hours = '';
    for (let i = 0; i < 60; i++) dots += `<circle ${pt(i, 60, 92)} r="${i % 5 ? 2.3 : 3.2}"/>`;
    for (let i = 0; i < 12; i++) hours += `<circle class="h" ${pt(i, 12, 79)} r="2.4"/>`;
    return `<svg viewBox="0 0 200 200" aria-hidden="true"><g class="ring">${dots}</g><g>${hours}</g></svg>`;
  }
  const elapsed = ms => { const t = Math.max(0, Math.floor(ms / 1000)), h = Math.floor(t / 3600);
    return (h ? h + ':' : '') + pad2(Math.floor(t / 60) % 60) + ':' + pad2(t % 60); };
  const ghost = txt => txt.replace(/\d/g, '8');
  let litUpTo = -1;
  function tick() {
    const now = new Date();
    const chrono = sclk.mode === 'chrono';
    const ms = sclk.acc + (sclk.run ? Date.now() - sclk.start : 0);
    const sec = chrono ? Math.floor(ms / 1000) % 60 : now.getSeconds();
    const box = $('#sclock');
    if (box) {
      if (box.dataset.mode !== sclk.mode) box.dataset.mode = sclk.mode;
      const dots = box.querySelectorAll('.ring circle');
      if (sec < litUpTo || litUpTo < 0) { dots.forEach(c => c.classList.remove('on')); litUpTo = -1; }
      for (let i = litUpTo + 1; i <= sec && i < dots.length; i++) dots[i].classList.add('on');
      litUpTo = sec;
      box.querySelectorAll('.sclock-run i').forEach((d, i) => d.classList.toggle('on', i <= sec));
      box.style.setProperty('--sec', sec);
      const main = chrono ? elapsed(ms) : pad2(now.getHours()) + ':' + pad2(now.getMinutes());
      const hm = $('#shm'), ss = $('#ss');
      if (hm.textContent !== main) { hm.textContent = main; hm.dataset.ghost = ghost(main); hm.style.fontSize = main.length > 5 ? '23px' : ''; }
      ss.textContent = chrono ? '' : pad2(sec);
      ss.classList.toggle('hidden', chrono);
      $('#sdate').textContent = chrono ? (sclk.run ? 'хронометр идёт — нажми на часы, чтобы остановить' : ms ? 'хронометр на паузе' : 'нажми на часы, чтобы пустить')
        : now.toLocaleDateString('ru-RU', { weekday: 'long', day: 'numeric', month: 'long' });
      box.querySelectorAll('[data-cm]').forEach(b => b.classList.toggle('on', b.dataset.cm === sclk.mode));
      const go = box.querySelector('[data-cc="go"]');
      if (go) go.textContent = sclk.run ? 'Стоп' : ms ? 'Дальше' : 'Старт';
    }
    const mh = $('#mhm');
    if (mh) { const t = pad2(now.getHours()) + ':' + pad2(now.getMinutes()) + ':' + pad2(now.getSeconds()); mh.textContent = t; }
    document.querySelectorAll('[data-countdown]').forEach(el => {  // «Пульт»: сколько до публикации по расписанию
      const t = Math.max(0, Math.floor((Date.parse(el.dataset.countdown) - Date.now()) / 1000));
      const s = pad2(Math.floor(t / 3600)) + ':' + pad2(Math.floor(t / 60) % 60) + ':' + pad2(t % 60);
      if (el.textContent !== s) el.textContent = s;
      el.classList.toggle('soon', t > 0 && t < 3600);
    });
    document.querySelectorAll('[data-since]').forEach(el => {
      const t = elapsed(Date.now() - Date.parse(el.dataset.since));
      el.textContent = t; el.dataset.ghost = ghost(t);
    });
  }
  function startClock() {
    clearTimeout(state.clockT); clearInterval(state.clockI);
    litUpTo = -1; tick();
    state.clockT = setTimeout(() => { tick(); state.clockI = setInterval(tick, 1000); }, 1005 - (Date.now() % 1000));
  }
  function chronoToggle() {
    if (sclk.run) { sclk.acc += Date.now() - sclk.start; sclk.run = false; }
    else { sclk.start = Date.now(); sclk.run = true; }
    saveClock(); tick();
  }
  function bindStudio() {
    const box = $('#sclock');
    if (box) {
      box.querySelectorAll('[data-cm]').forEach(b => b.addEventListener('click', () => { sclk.mode = b.dataset.cm; saveClock(); litUpTo = -1; tick(); }));
      box.querySelector('[data-cc="go"]').addEventListener('click', chronoToggle);
      box.querySelector('[data-cc="reset"]').addEventListener('click', () => { sclk.acc = 0; sclk.start = 0; sclk.run = false; saveClock(); litUpTo = -1; tick(); });
      $('#sdial').addEventListener('click', () => { if (sclk.mode === 'chrono') chronoToggle(); });
    }
    const tb = $('#tally');
    if (tb) tb.addEventListener('click', openNow);
    const mc = $('#mclock');
    if (mc) mc.addEventListener('click', openNow);
    document.querySelectorAll('[data-theme-set]').forEach(b => b.addEventListener('click', () => {
      if (window.studioTheme) window.studioTheme.set(b.dataset.themeSet);
      document.querySelectorAll('[data-theme-set]').forEach(x => x.classList.toggle('on', x === b));
    }));
    clearInterval(state.tallyTimer);
    state.tallyTimer = setInterval(() => { if (!document.hidden) refreshTally(); }, 60000);
    refreshTally();
    startClock();
  }

  // ---------- вход ----------
  function showLogin() {
    if (typeof roam !== 'undefined') roam.stop();
    clearInterval(state.timer); clearInterval(state.tallyTimer); clearTimeout(state.clockT); clearInterval(state.clockI); clearTimeout(state.liveT);
    state.live = null;
    $('#root').innerHTML = `
      <div class="login"><form class="card" id="lf" autocomplete="on">
        <div class="login-cat" aria-hidden="true">${CAT.peek}</div>
        <div class="tally-plate" aria-hidden="true">ЭФИР</div>
        <div class="logo" style="padding:0"><div class="mark">${I.play}</div><div><b>Студия</b><span>Без сказок</span></div></div>
        <h1>Вход в студию</h1><p>Пульт конвейера: выпуски, запись, публикация.</p>
        <input class="input" name="login" placeholder="Логин" autocomplete="username" required>
        <input class="input" name="password" type="password" placeholder="Пароль" autocomplete="current-password" required>
        <button class="btn primary" type="submit">Войти</button>
        <div class="error" id="lerr"></div>
        <p class="login-legal"><a href="/privacy" target="_blank" rel="noopener">Политика конфиденциальности</a> · <a href="/terms" target="_blank" rel="noopener">Условия</a></p>
      </form></div>`;
    $('#lf').addEventListener('submit', async ev => {
      ev.preventDefault();
      const f = new FormData(ev.target);
      $('#lerr').textContent = '';
      try {
        await api('/api/login', { body: { login: f.get('login'), password: f.get('password') }, noAuthRedirect: true });
        const plate = $('#lf .tally-plate');  // табло загорается — и мы в студии
        if (plate) { plate.textContent = 'В ЭФИРЕ'; plate.dataset.state = 'live'; }
        setTimeout(boot, plate && !matchMedia('(prefers-reduced-motion: reduce)').matches ? 650 : 0);
      } catch (e) { $('#lerr').textContent = e.message; }
    });
  }

  // ---------- каркас ----------
  // меню (25.12, Алекс): Пульт, Длинные новости, Суфлёр, Короткие новости, ниже — Статистика и Месяц; всё, что настраивают раз в неделю,
  // — одной строкой «Настройки» (внутри вкладки HUB). «Выпуски» отдельно не нужны: длинные — в «Длинных», короткие — в «Коротких»; адреса страниц прежние
  const MAIN = ['#/', '#/episodes', '#/prompter', '#/shorts', '#/avto', '#/stats', '#/month', '#/hub'];
  const NAV_GAP = ['#/stats', '#/hub'];   // перед ними в меню — черта
  const HUB = [['#/directions', 'Направления'], ['#/sources', 'Источники'], ['#/connections', 'Подключения'], ['#/costs', 'Расходы'],
    ['#/logs', 'Журнал'], ['#/flows', 'Процессы'], ['#/versions', 'Версии'], ['#/settings', 'Общие']];
  const HUB_PATHS = HUB.map(x => x[0]);
  const inHub = h => HUB_PATHS.some(x => h === x || h.startsWith(x + '/'));
  // счётчик у пункта меню: новые выпуски на проверке и новые сценарии на запись (янтарь) — с тех пор, как ты открыл раздел;
  // открыл раздел или сам выпуск — цифра гаснет (Студия помнит это по логину, на всех устройствах). Ошибки (красный) — пока не разобраны.
  const NAV_CNT = { '#/episodes': 'review_new', '#/shorts': 'review_short_new', '#/avto': 'review_avto_new', '#/prompter': 'script_new', '#/hub': 'errors', '#/logs': 'errors' };
  const NAV_CNT_T = { review_new: 'новые выпуски на проверке', review_short_new: 'новые короткие на проверке', review_avto_new: 'новые ролики на проверке', script_new: 'новые сценарии ждут записи', errors: 'ошибки не разобраны' };
  const NAV_SEEN = { '#/episodes': 'review', '#/shorts': 'review_short', '#/avto': 'review_avto', '#/prompter': 'script' };
  const REVIEW_ST = ['preview_ready', 'partial'], SCRIPT_ST = ['script_ready', 'inserts_ready'];
  // отметить «видел»: весь раздел (id пустой) или один выпуск; цифра гаснет сразу, Студия запоминает
  function navSeen(stage, id) {
    const c = state.counts;
    if (!c || !c[stage + '_new']) return;
    if (!id) c[stage + '_new'] = 0;
    api('/api/nav/seen', { body: id ? { stage, id } : { stage } }).then(n => {
      if (n && state.counts) { Object.assign(state.counts, n); markNav(true); }
    }).catch(() => {});
  }
  const TABS = ['#/', '#/episodes', '#/prompter', '#/shorts', '#/stats'];  // на телефоне пять вкладок, «Месяц» и настройки — в «Ещё»
  const TAB_T = { '#/episodes': 'Длинные', '#/shorts': 'Короткие' };   // в узкой вкладке — коротко
  const navItem = h => {
    const [, t, ic] = h === '#/hub' ? ['#/hub', 'Настройки', I.gear] : NAV.find(n => n[0] === h);
    if (h === '#/hub') return `<a href="#/directions" data-nav="#/hub" class="nav-gap">${ic}<span>${t}</span><i class="count hidden" data-cnt="errors" data-errcount title="${NAV_CNT_T.errors}"></i></a>`;
    const c = NAV_CNT[h];
    return `<a href="${h}" data-nav="${h}"${NAV_GAP.includes(h) ? ' class="nav-gap"' : ''}>${ic}<span>${t}</span>${c ? `<i class="count hidden ${c === 'errors' ? '' : 'go'}" data-cnt="${c}"
      ${c === 'errors' ? 'data-errcount' : ''} title="${NAV_CNT_T[c]}"></i>` : ''}</a>`;
  };
  const CLK = 'studio.clock.big';
  function shell() {
    const nav = MAIN.map(navItem).join('');
    const tabs = TABS.map(h => TAB_T[h] ? navItem(h).replace(/<span>[^<]*<\/span>/, `<span>${TAB_T[h]}</span>`) : navItem(h)).join('') + `<button type="button" class="tab-more" data-more>${I.more}<span>Ещё</span></button>`;
    const v = state.version || {};
    $('#root').innerHTML = `
      <div class="app">
        <aside class="side">
          <div class="side-top"><div class="logo"><div class="mark">${I.play}</div><div><b>Студия</b><span>Без сказок</span></div></div>
            <button class="btn small icon" type="button" data-palette title="Быстрый переход: Ctrl+K" aria-label="Быстрый переход">${I.search}</button></div>
          <button class="tally" id="tally" type="button" data-state="idle" title="Открыть выпуск, который сейчас в работе">${tallyInner(state.now)}</button>
          <nav class="nav">${nav}</nav>
          <div class="mascot-spot"><button class="mascot" type="button" data-mascot-btn title="Кот-талисман: нажми — скажет, что ждёт твоего хода" aria-label="Кот-талисман">${CAT.sit}</button>
            <div class="mascot-say" role="status" aria-live="polite"></div></div>
          <div class="side-foot">
            <button class="demo-btn" type="button" data-demo-btn title="Режим показа (Ctrl+Shift+D): почты и деньги скрыты — для демонстрации экрана">${I.eye}<span>Режим показа</span><i class="demo-sw" aria-hidden="true"></i></button>
            <div class="who"><span>${esc(state.user.name || state.user.login)}</span><button class="linkbtn" id="logout">Выйти</button></div>
            <button class="btn small look-btn" type="button" data-look>${I.palette}Оформление<span class="look-dots" aria-hidden="true"><i></i><i></i><i></i></span></button>
            <div class="faint">версия ${esc(v.commit || 'dev')}</div>
          </div>
        </aside>
        <div class="main">
          <header class="top"><div class="logo"><div class="mark">${I.play}</div><div><b>Студия</b></div></div>
            <button class="mclock" id="mclock" type="button" title="Открыть выпуск, который сейчас в работе"><span class="mlamp" id="mlamp"></span><span class="led" id="mhm" data-ghost="88:88:88">--:--:--</span></button>
            <button class="btn small icon" type="button" data-palette aria-label="Быстрый переход">${I.search}</button>
            <button class="livebar m hidden" id="livebar-m" type="button" title="Что сервер делает прямо сейчас — нажми, чтобы открыть выпуск"></button></header>
          <header class="dtop">
            <button class="livebar hidden" id="livebar" type="button" title="Что сервер делает прямо сейчас — нажми, чтобы открыть выпуск"></button>
            <div class="sclock" id="sclock" data-mode="${sclk.mode}" data-size="bar">
              <span class="sclock-dial" id="sdial" title="В режиме хронометра — нажми, чтобы пустить или остановить"><span class="sclock-read">
                <span class="led" id="shm" data-ghost="88:88">--:--</span><span class="led s" id="ss" data-ghost="88">--</span></span></span>
              <span class="sclock-run" aria-hidden="true">${'<i></i>'.repeat(60)}</span>
              <span class="sclock-date" id="sdate"></span>
              <span class="sclock-tabs"><button type="button" data-cm="time">Время</button><button type="button" data-cm="chrono">Хронометр</button></span>
              <span class="sclock-ctl"><button type="button" class="go" data-cc="go">Старт</button><button type="button" data-cc="reset">Сброс</button></span>
            </div>
          </header>
          <div class="wrap"><nav class="subnav hidden" id="subnav" aria-label="Настройки"></nav><div id="view"></div></div>
        </div>
      </div>
      <nav class="tabbar">${tabs}</nav>`;
    $('#logout').addEventListener('click', async () => { await api('/api/logout', { method: 'POST' }).catch(() => {}); showLogin(); });
    document.querySelectorAll('[data-palette]').forEach(b => b.addEventListener('click', openPalette));
    document.querySelectorAll('[data-demo-btn]').forEach(b => b.addEventListener('click', toggleDemo));
    applyDemo();
    document.querySelectorAll('[data-look]').forEach(b => b.addEventListener('click', openLook));
    const mb = document.querySelector('[data-mascot-btn]');
    if (mb) mb.addEventListener('click', catSay);
    document.querySelector('[data-more]').addEventListener('click', openMore);
    document.querySelectorAll('.side .logo, .top .logo').forEach(l => { l.style.cursor = 'pointer'; l.title = 'Чистый экран'; l.addEventListener('click', () => { location.hash = deskOn() ? '#/home' : '#/'; }); });
    document.querySelectorAll('.side .nav a, .tabbar a').forEach(a => a.addEventListener('click', ev => {
      if (deskOn() && a.classList.contains('on')) { ev.preventDefault(); location.hash = '#/home'; }  // нажал открытый раздел ещё раз — он уезжает
    }));
    const cs = document.querySelector('[data-csize]');
    if (cs) cs.addEventListener('click', () => {
      const box = $('#sclock');
      const nb = box.dataset.size !== 'big';
      box.dataset.size = nb ? 'big' : 'small';
      cs.textContent = nb ? 'Меньше' : 'Больше';
      try { localStorage.setItem(CLK, nb ? '1' : '0'); } catch (e) { /* не запомним */ }
      litUpTo = -1; tick();
    });
    bindStudio();
  }

  function markNav(noSeen) {
    const h = '#' + (location.hash.replace(/^#/, '').split('?')[0] || '/');
    document.querySelectorAll('[data-nav]').forEach(a => a.classList.toggle('on', a.dataset.nav === '#/hub' ? inHub(h)
      : (a.dataset.nav === h || (a.dataset.nav !== '#/' && h.startsWith(a.dataset.nav + '/')))));
    const sub = $('#subnav');
    if (sub) {
      const on = inHub(h);
      sub.classList.toggle('hidden', !on);
      if (on) sub.innerHTML = HUB.map(([x, t]) => `<a href="${x}" class="${h === x || h.startsWith(x + '/') ? 'on' : ''}">${t}${x === '#/logs'
        ? '<i class="count hidden" data-cnt="errors"></i>' : ''}</a>`).join('');
    }
    if (!noSeen) {  // ты в разделе — значит, видишь всё новое в нём (и то, что пришло, пока ты здесь)
      const sec = Object.keys(NAV_SEEN).find(k => h === k || h.startsWith(k + '/'));
      if (sec) navSeen(NAV_SEEN[sec]);
    }
    const cnt = Object.assign({}, state.counts || {}, { errors: state.errors24 });
    document.querySelectorAll('[data-cnt]').forEach(el => { const n = cnt[el.dataset.cnt] || 0; el.textContent = n; el.classList.toggle('hidden', !n); });
    const more = document.querySelector('[data-more]');
    if (more) more.classList.toggle('on', inHub(h));
  }

  // ---------- оформление: тема (на этом устройстве), обои и кот (на всех устройствах) ----------
  const LOOK_THEMES = [['libris', 'Ex Libris', 'тёплая тёмная — вечером и в студии'], ['libris-day', 'Ex Libris · день', 'светлая «бумага» — днём'],
    ['libris-auto', 'Ex Libris · по часам', 'днём светлая, с 19:00 тёмная'], ['dark', 'Студия', 'тёмная, чёткая'], ['light', 'День', 'светлая, чистая'], ['cats', 'Котики', 'весёлая, с рыжим котом'], ['auto', 'Авто', 'как в системе']];
  const LOOK_WALLS = [['cats', 'Коты'], ['paws', 'Лапки'], ['photo', 'Своё фото'], ['none', 'Без обоев']];
  function applyLook(a) {
    state.look = a;
    if (window.studioLook) window.studioLook.apply(a);
  }
  async function loadLook() {
    try { applyLook(await api('/api/appearance', { noAuthRedirect: true })); } catch (e) { /* остаются последние известные */ }
  }
  // своё фото: браузер уменьшает до 1920 точек и пересохраняет в JPEG — так из снимка уходят и данные камеры, и место съёмки
  // (03.12) раньше картинка открывалась через blob:-адрес, а защита сайта (CSP img-src) его не пускает — фото не грузилось вовсе.
  // Теперь: createImageBitmap прямо из файла, запасной ход — чтение в data:-адрес (его CSP разрешает)
  function readAsData(file) {
    return new Promise((ok, fail) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => fail(r.error); r.readAsDataURL(file); });
  }
  async function decodePhoto(file) {
    if (window.createImageBitmap) { try { return await createImageBitmap(file); } catch (e) { /* запасной ход ниже */ } }
    const src = await readAsData(file);
    return await new Promise((ok, fail) => { const img = new Image(); img.onload = () => ok(img); img.onerror = fail; img.src = src; });
  }
  async function shrinkPhoto(file) {
    const name = (file.name || '').toLowerCase();
    if (/heic|heif/.test(file.type || '') || /\.(heic|heif)$/.test(name)) throw new Error('Это фото с айфона (HEIC) — браузер его не открывает. Сохрани как JPEG или сделай скриншот и загрузи его');
    if (!/^image\//.test(file.type || '') && !/\.(jpe?g|png|webp|gif|bmp|avif)$/.test(name)) throw new Error('Нужна картинка: JPEG, PNG или WebP');
    let img;
    try { img = await decodePhoto(file); } catch (e) { throw new Error('Не получилось открыть картинку — попробуй JPEG или PNG'); }
    const w = img.naturalWidth || img.width, h = img.naturalHeight || img.height;
    const k = Math.min(1, 1920 / Math.max(w, h));
    const c = document.createElement('canvas');
    c.width = Math.max(1, Math.round(w * k)); c.height = Math.max(1, Math.round(h * k));
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
    if (img.close) img.close();
    return c.toDataURL('image/jpeg', 0.84);
  }
  function openLook() {
    const a = state.look || { wall: 'cats', mascot: true };
    const cur = window.studioTheme ? window.studioTheme.get() : 'dark';
    const d = drawer('Оформление', 'Тема — на этом устройстве. Обои и кот — на всех твоих устройствах', `
      <div class="section-t" style="margin-top:0">Тема</div>
      <div class="look-themes">${LOOK_THEMES.map(([k, t, sub]) => `<button type="button" class="look-th${cur === k ? ' on' : ''}" data-theme-set="${k}">
        <span class="look-prev" data-prev="${k}"><i></i><i></i><i></i></span><b>${t}</b><span>${sub}</span></button>`).join('')}</div>
      <div class="section-t">Обои</div>
      <div class="look-walls">${LOOK_WALLS.map(([k, t]) => `<button type="button" class="look-wl${a.wall === k ? ' on' : ''}" data-wall-set="${k}"
        ${k === 'photo' && !a.photo_v ? 'data-need-photo="1"' : ''}><span class="look-wprev" data-wprev="${k}"${k === 'photo' && a.photo_v
          ? ` style="background-image:url('/api/appearance/photo?v=${encodeURIComponent(a.photo_v)}')"` : ''}></span><b>${t}</b></button>`).join('')}</div>
      <div class="look-photo"><label class="btn">${I.upload}${a.photo_v ? 'Заменить фото' : 'Загрузить своё фото'}<input type="file" accept="image/*" hidden data-photo-in></label>
        ${a.photo_v ? `<button class="btn" data-photo-del>${I.trash}Убрать фото</button>` : ''}
        <span class="faint">например, твоего кота. Картинку Студия уменьшит и сохранит без данных камеры</span></div>
      <div class="section-t">Начальный экран</div>
      <label class="look-row"><span class="switch"><input type="checkbox" data-desk-set${deskOn() ? ' checked' : ''}><i></i></span>
        <span>Чистый экран: только обои, часы и «Скачать отчёт JSON». Раздел выезжает, когда нажмёшь его в меню; нажмёшь ещё раз или на «Студию» — уедет. Выключишь — Студия открывается «Обзором», как раньше</span></label>
      <div class="section-t">Живой экран</div>
      <label class="look-row"><span class="switch"><input type="checkbox" data-roam-set${optOn(ROAM_KEY) ? ' checked' : ''}><i></i></span>
        <span>Кот гуляет по чистому экрану: бегает, умывается, спит, носится. Поводишь мышкой — гоняется за лазерной точкой. Нажмёшь на кота — скажет, что в конвейере</span></label>
      <label class="look-row"><span class="switch"><input type="checkbox" data-roamall-set${optOn(ROAM_ALL) ? ' checked' : ''}><i></i></span>
        <span>Кот гуляет и по разделам и шалит: сидит у часов и бьёт лапой по цифрам, ходит по краю карточек и оставляет следы, спит на «Пульте», роняет значки. Ничего не нажимает. В Суфлёре его нет</span></label>
      <label class="look-row"><span class="switch"><input type="checkbox" data-live-set${optOn(LIVE_KEY) ? ' checked' : ''}><i></i></span>
        <span>Живое фото: на чистом экране чуть плывёт за мышкой, а когда открыт раздел — мягко размывается за карточками</span></label>
      <div class="section-t">Кот в меню</div>
      <label class="look-row"><span class="switch"><input type="checkbox" data-mascot-set${a.mascot !== false ? ' checked' : ''}><i></i></span>
        <span>Рыжий кот внизу меню: моргает, а если нажать — скажет, что ждёт твоего хода</span></label>`);
    d.querySelectorAll('[data-theme-set]').forEach(b => b.addEventListener('click', () => {
      if (window.studioTheme) window.studioTheme.set(b.dataset.themeSet);
      d.querySelectorAll('[data-theme-set]').forEach(x => x.classList.toggle('on', x === b));
    }));
    const saveLook = async body => {
      try { applyLook(await api('/api/appearance', { method: 'PUT', body })); return true; }
      catch (e) { toast(e.message, true); return false; }
    };
    d.querySelectorAll('[data-wall-set]').forEach(b => b.addEventListener('click', async () => {
      if (b.dataset.needPhoto) { d.querySelector('[data-photo-in]').click(); return; }
      if (await saveLook({ wall: b.dataset.wallSet })) d.querySelectorAll('[data-wall-set]').forEach(x => x.classList.toggle('on', x === b));
    }));
    d.querySelector('[data-photo-in]').addEventListener('change', async ev => {
      const f = ev.target.files && ev.target.files[0];
      if (!f) return;
      try {
        const data = await shrinkPhoto(f);
        applyLook(await api('/api/appearance/photo', { body: { data } }));
        toast('Фото стоит на обоях');
        openLook();
      } catch (e) { toast(e.message, true); }
    });
    const del = d.querySelector('[data-photo-del]');
    if (del) del.addEventListener('click', async () => {
      if (!confirm('Убрать своё фото с обоев?')) return;
      try { applyLook(await api('/api/appearance/photo', { method: 'DELETE' })); toast('Фото убрано'); openLook(); }
      catch (e) { toast(e.message, true); }
    });
    d.querySelector('[data-mascot-set]').addEventListener('change', ev => saveLook({ mascot: ev.target.checked }));
    d.querySelector('[data-roam-set]').addEventListener('change', ev => { try { localStorage.setItem(ROAM_KEY, ev.target.checked ? '1' : '0'); } catch (e) { /* не запомним */ }
      roam.sync(document.documentElement.classList.contains('is-desk')); });
    d.querySelector('[data-roamall-set]').addEventListener('change', ev => { try { localStorage.setItem(ROAM_ALL, ev.target.checked ? '1' : '0'); } catch (e) { /* не запомним */ }
      roam.sync(document.documentElement.classList.contains('is-desk')); });
    d.querySelector('[data-live-set]').addEventListener('change', ev => { try { localStorage.setItem(LIVE_KEY, ev.target.checked ? '1' : '0'); } catch (e) { /* не запомним */ } applyLive(); });
    d.querySelector('[data-desk-set]').addEventListener('change', ev => { try { localStorage.setItem(DESK, ev.target.checked ? '1' : '0'); } catch (e) { /* не запомним */ }
      if (!ev.target.checked && location.hash.startsWith('#/home')) location.hash = '#/'; });
  }

  // кот говорит, что ждёт твоего хода (или просто мурлычет)
  function catLine() {
    const c = state.counts || {};
    const n = (x, a, b, cc) => x + ' ' + plural(x, a, b, cc);
    const idle = ['Мур. Всё спокойно', 'Мур-мур. Я слежу за монтажом', 'Мяу! Хороший день для выпуска', 'Мур… Конвейер тихо урчит'];
    return c.review ? `Мяу! ${n(c.review, 'выпуск ждёт', 'выпуска ждут', 'выпусков ждут')} проверки`
      : c.script ? `Мур! ${n(c.script, 'сценарий ждёт', 'сценария ждут', 'сценариев ждут')} записи`
      : state.errors24 ? `Фыр! В журнале ${n(state.errors24, 'ошибка', 'ошибки', 'ошибок')}`
      : c.montage ? 'Мур, монтаж идёт — подожду превью' : idle[Math.floor(Math.random() * idle.length)];
  }
  function catSay() {
    const box = document.querySelector('.mascot-say');
    if (!box) return;
    const c = state.counts || {};
    const n = (x, a, b, cc) => x + ' ' + plural(x, a, b, cc);
    const idle = ['Мур. Всё спокойно', 'Мур-мур. Я слежу за монтажом', 'Мяу! Хороший день для выпуска', 'Мур… Конвейер тихо урчит'];
    const t = c.review ? `Мяу! ${n(c.review, 'выпуск ждёт', 'выпуска ждут', 'выпусков ждут')} проверки`
      : c.script ? `Мур! ${n(c.script, 'сценарий ждёт', 'сценария ждут', 'сценариев ждут')} записи`
      : state.errors24 ? `Фыр! В журнале ${n(state.errors24, 'ошибка', 'ошибки', 'ошибок')}`
      : c.montage ? 'Мур, монтаж идёт — подожду превью' : idle[Math.floor(Math.random() * idle.length)];
    box.textContent = t;
    box.classList.add('on');
    const cat = document.querySelector('.mascot');
    if (cat) { cat.classList.remove('hop'); void cat.offsetWidth; cat.classList.add('hop'); }
    clearTimeout(catSay.t);
    catSay.t = setTimeout(() => box.classList.remove('on'), 4200);
  }

  // «Ещё» на телефоне: остальные разделы, тема и выход — листом снизу
  function openMore() {
    closeDrawer();
    const rest = ['#/avto', '#/month', ...HUB.map(([x]) => x)].map(x => NAV.find(n => n[0] === x)).filter(Boolean);
    const shade = document.createElement('div');
    shade.className = 'shade';
    const s = document.createElement('div');
    s.className = 'sheet';
    s.innerHTML = `<div class="sheet-grip"></div><div class="sheet-grid">${rest.map(([h, t, ic]) => `<a href="${h}" data-nav="${h}">${ic}<span>${t}</span></a>`).join('')}
      <a href="#/remote">${I.phone}<span>Пульт суфлёра</span></a></div>
      <div class="sheet-foot"><button class="btn look-btn" type="button" data-look-m>${I.palette}Оформление</button>
        <button class="linkbtn" data-out>Выйти</button></div>`;
    document.body.append(shade, s);
    const close = () => { shade.remove(); s.remove(); };
    shade.addEventListener('click', close);
    s.querySelectorAll('a').forEach(a => a.addEventListener('click', close));
    s.querySelector('[data-look-m]').addEventListener('click', () => { close(); openLook(); });
    s.querySelector('[data-out]').addEventListener('click', async () => { close(); await api('/api/logout', { method: 'POST' }).catch(() => {}); showLogin(); });
    markNav();
  }

  // быстрый переход (Ctrl+K или «/»), как командная строка у Linear и Superdesk: разделы, действия и свежие выпуски — набери пару букв
  function openPalette() {
    closeDrawer();
    document.querySelectorAll('.pal,.pal-shade').forEach(e => e.remove());
    const acts = [
      ...NAV.map(([h, t, ic]) => ({ t, k: 'раздел', ic, go: h })),
      { t: 'Все выпуски: длинные, короткие, уроки', k: 'вид', ic: I.film, go: '#/episodes?all=1' },
      { t: 'Выпуски по этапам', k: 'вид', ic: I.film, go: '#/episodes?view=board' },
      { t: 'Ошибки в журнале', k: 'вид', ic: I.log, go: '#/logs?view=errors' },
      { t: 'Новое направление', k: 'действие', ic: I.plus, go: '#/directions/edit?new=1' },
      { t: 'Свой текст в суфлёр', k: 'действие', ic: I.plus, go: '#/prompter/edit' },
      { t: 'Пульт суфлёра с телефона', k: 'действие', ic: I.phone, go: '#/remote' },
      { t: 'Оформление: тема, обои, кот', k: 'действие', ic: I.palette, fn: openLook },
      ...((state.navEps || []).filter(e => !['superseded', 'cancelled'].includes(e.status)).slice(0, 12).map(e => ({
        t: e.title || e.id, k: (e.status_label || e.status || '').toLowerCase(), ic: e.kind === 'script' ? I.prompter : I.film, ep: e.id }))),
    ];
    const shade = document.createElement('div');
    shade.className = 'pal-shade';
    const p = document.createElement('div');
    p.className = 'pal';
    p.setAttribute('role', 'dialog');
    p.innerHTML = `<div class="pal-in">${I.search}<input class="pal-q" placeholder="Куда перейти? Выпуск, раздел, действие…" aria-label="Поиск"></div><ul class="pal-list"></ul>
      <div class="pal-foot faint">↑ ↓ — выбрать · Enter — открыть · Esc — закрыть</div>`;
    document.body.append(shade, p);
    const q = p.querySelector('.pal-q'), ul = p.querySelector('.pal-list');
    let found = [], cur = 0;
    const norm = s => String(s || '').toLowerCase().replace(/ё/g, 'е');
    const draw = () => {
      const w = norm(q.value).split(/\s+/).filter(Boolean);
      found = acts.filter(a => w.every(x => norm(a.t + ' ' + a.k).includes(x))).slice(0, 12);
      cur = Math.min(cur, Math.max(0, found.length - 1));
      ul.innerHTML = found.length ? found.map((a, i) => `<li class="${i === cur ? 'on' : ''}" data-i="${i}">${a.ic}<span class="pal-t">${esc(a.t)}</span><span class="pal-k">${esc(a.k)}</span></li>`).join('')
        : '<li class="pal-none">Ничего не нашлось</li>';
    };
    const close = () => { shade.remove(); p.remove(); };
    const pick = i => {
      const a = found[i];
      if (!a) return;
      close();
      if (a.ep) openEpisode(a.ep); else if (a.fn) a.fn(); else location.hash = a.go;
    };
    q.addEventListener('input', () => { cur = 0; draw(); });
    q.addEventListener('keydown', ev => {
      if (ev.key === 'ArrowDown') { ev.preventDefault(); cur = Math.min(found.length - 1, cur + 1); draw(); }
      else if (ev.key === 'ArrowUp') { ev.preventDefault(); cur = Math.max(0, cur - 1); draw(); }
      else if (ev.key === 'Enter') { ev.preventDefault(); pick(cur); }
      else if (ev.key === 'Escape') { ev.preventDefault(); close(); }
    });
    ul.addEventListener('click', ev => { const li = ev.target.closest('[data-i]'); if (li) pick(Number(li.dataset.i)); });
    shade.addEventListener('click', close);
    draw();
    q.focus();
  }
  document.addEventListener('keydown', ev => {
    if (!state.user || document.querySelector('.pp') || document.querySelector('.pal')) return;
    const typing = ev.target.closest && ev.target.closest('input,textarea,select,[contenteditable]');
    if ((ev.key === 'k' || ev.key === 'K' || ev.key === 'л' || ev.key === 'Л') && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); openPalette(); }
    else if (ev.key === '/' && !typing && !ev.ctrlKey && !ev.metaKey && !ev.altKey) { ev.preventDefault(); openPalette(); }
  });

  const head = (title, sub, actions = '') => {
    const n = NAV.find(x => x[1] === title);
    return `<div class="head"><div><h1>${n ? `<span class="h-ic" data-sec="${n[0]}">${n[2]}</span>` : ''}${title}</h1>${sub ? `<p>${sub}</p>` : ''}</div><div class="actions">${actions}</div></div>`;
  };
  const badge = (text, tone = '') => `<span class="badge ${tone}">${esc(text)}</span>`;
  const loading = () => `<div class="card"><div class="card-b"><div class="skel" style="width:40%"></div><br><div class="skel"></div><br><div class="skel" style="width:70%"></div></div></div>`;
  const failBox = msg => `<div class="card"><div class="empty"><b>Не получилось загрузить</b>${esc(msg)}</div></div>`;
  const reportBtn = `<a class="btn" href="/api/report/download?hours=24" download>${I.download}Скачать отчёт JSON</a>`;

  // ---------- боковая панель ----------
  function drawer(title, sub, body) {
    closeDrawer();
    const shade = document.createElement('div');
    shade.className = 'shade';
    const d = document.createElement('aside');
    d.className = 'drawer';
    d.innerHTML = `<div class="d-h"><div><h2>${title}</h2>${sub ? `<div class="muted" style="margin-top:4px">${sub}</div>` : ''}</div><button class="close" aria-label="Закрыть">×</button></div><div class="d-b">${body}</div>`;
    document.body.append(shade, d);
    shade.addEventListener('click', closeDrawer);
    d.querySelector('.close').addEventListener('click', closeDrawer);
    return d;
  }
  function closeDrawer() { document.querySelectorAll('.drawer,.shade').forEach(e => e.remove()); }
  document.addEventListener('keydown', e => { if (e.key === 'Escape') closeDrawer(); });

  // ---------- «Сейчас в студии»: монитор и следующий шаг для самого важного выпуска ----------
  function onairHTML(list) {
    const now = pickNow(list);
    const e = now.ep;
    if (!e) {
      return `<div class="card onair"><div class="onair-mon" data-state="idle"><div class="onair-slate"><span class="led" data-ghost="88:88">00:00</span>
        <span>новых выпусков нет</span></div><span class="onair-tag"><i></i>Тихо</span></div>
        <div class="onair-info"><div class="onair-when">Сейчас в студии</div><h2>Тихо</h2>
        <p class="onair-next">Новый сценарий появится, когда бот получит /news или /topic. Новости из источников собираются сами каждые 30 минут.</p></div></div>`;
    }
    const thumb = e.preview_url && /\/final\.mp4(\?|$)/.test(e.preview_url) ? e.preview_url.replace(/final\.mp4(\?.*)?$/, 'thumb.jpg') : '';
    const plan = (e.minutes ? pad2(e.minutes) : '00') + ':00';
    const slate = (led, cap) => `<div class="onair-slate">${led}<span>${esc(cap)}</span></div>`;
    const planLed = `<span class="led" data-ghost="${ghost(plan)}">${plan}</span>`;
    const picture = cap => thumb ? `<img src="${esc(thumb)}" alt="" loading="lazy"><span class="onair-play">${I.play}</span>` : slate(planLed, cap);
    const more = `<button class="btn" type="button" data-onair="${esc(e.id)}">Подробнее</button>`;
    let screen, next, acts;
    if (now.state === 'cue') {
      screen = slate(planLed, `${isV(e) ? 'короткий' : 'длинный'} на ${e.minutes || '—'} мин, ${isV(e) ? 'вертикально' : 'горизонтально'}` + (e.inserts_total ? `, вставки ${e.inserts_ok} из ${e.inserts_total}` : ''));
      next = isV(e) ? 'Это короткий: 3 минуты, снимай вертикально. Файл положи в папку коротких на Google Диске — ролик соберётся сам.'
        : 'Это длинный выпуск, снимай горизонтально. Сценарий готов, вставки собраны. Файл положи в папку направления на Google Диске — монтаж начнётся сам.';
      acts = `<a class="btn primary" href="#/prompter/view?s=${encodeURIComponent(e.id)}">Открыть суфлёр ${isV(e) ? 'короткого' : 'длинного'}</a>${more}`;
    } else if (now.state === 'busy') {
      screen = slate(`<span class="led" data-since="${esc(e.updated_at || e.created_at)}" data-ghost="88:88">00:00</span>`, 'идёт монтаж');
      next = 'Запись собирается: паузы, вставки, субтитры и шортсы. Превью придёт сюда и в Telegram.';
      acts = more;
    } else if (now.state === 'ready') {
      screen = picture('готов к проверке');
      next = 'Посмотри выпуск, проверь отмеченные места и опубликуй — у каждой площадки своя кнопка.';
      acts = `<button class="btn primary" type="button" data-onair="${esc(e.id)}">Проверить и опубликовать</button>`;
    } else if (now.state === 'live') {
      screen = picture('публикуется');
      next = 'Загружаем на площадки. Итог придёт в Telegram и появится в карточке выпуска.';
      acts = more;
    } else {
      screen = picture('опубликован');
      next = e.youtube_id ? 'Выпуск на площадках. На YouTube длинный открывается сам через несколько минут; не открылся — придёт сообщение. Нарезки открываешь ты в YouTube Studio.' : 'Выпуск опубликован.';
      acts = (e.youtube_id ? `<a class="btn" href="https://youtu.be/${esc(e.youtube_id)}" target="_blank" rel="noopener">${I.yt}YouTube</a>` : '') + more;
    }
    return `<div class="card onair"><div class="onair-mon" data-state="${now.state}" data-onair="${esc(e.id)}">${screen}
        <span class="onair-tag"><i></i>${esc(TALLY[now.state].label)}</span></div>
      <div class="onair-info"><div class="onair-when">Сейчас в студии</div><h2>${fmtTile(e)} ${esc(e.title || e.id)}</h2>
        <p class="onair-next">${next}</p><div class="actions">${acts}</div></div></div>`;
  }

  // ---------- Обзор ----------
  // «Что сделать сейчас»: короткий список дел из того, что видно на «Обзоре» — как входящие у больших сервисов
  function todoHTML(eps, errs, bal) {
    const items = [];
    const seen = new Set();
    for (const e of eps.slice().sort((a, b) => isV(a) - isV(b))) {   // длинный — раньше короткого
      if (seen.has(e.id)) continue;
      seen.add(e.id);
      if (['inserts_ready', 'script_ready'].includes(e.status)) items.push([fmtTile(e), `Записать ${isV(e) ? 'короткий — вертикально' : 'длинный — горизонтально'}`, e.title,
        `<a class="btn small primary" href="#/prompter/view?s=${encodeURIComponent(e.id)}">Суфлёр</a>`]);
      else if (['preview_ready', 'partial'].includes(e.status)) items.push([I.film, 'Проверить и опубликовать', e.title,
        `<button class="btn small primary" data-todo-ep="${esc(e.id)}">Открыть</button>`]);
      else if (e.status === 'error') items.push([I.log, 'Выпуск с ошибкой', e.title, `<button class="btn small" data-todo-ep="${esc(e.id)}">Открыть</button>`]);
    }
    if (errs.length) items.push([I.log, 'Разобрать ошибки конвейера', `${errs.length} за сутки — в журнале видно, где и что сломалось`,
      `<a class="btn small" href="#/logs?view=errors">Журнал</a>`]);
    if (bal && bal.known && bal.low) items.push([I.coin, 'Пополнить баланс Claude', `осталось около ${money(bal.estimate)}`, `<a class="btn small" href="#/costs">Расходы</a>`]);
    return `<div class="card todo"><div class="card-h"><h2>Что сделать сейчас</h2>${items.length ? `<span class="faint">${items.length}</span>` : ''}</div>
      <div class="card-b flush">${items.length ? `<ul class="rows">${items.slice(0, 6).map(([ic, what, title, btn]) =>
        `<li><span class="todo-ic">${ic}</span><div class="grow"><div class="title">${esc(what)}</div><div class="meta">${esc(title || '')}</div></div>${btn}</li>`).join('')}</ul>`
        : `<div class="empty"><b>Дел нет</b>Новых выпусков на проверку нет, ошибок нет. Конвейер ждёт новостей.</div>`}</div></div>`;
  }

  // «Линия» на «Обзоре»: конвейер по станциям, как в аппаратной. Янтарь — ждут тебя, мигает — работает машина, зелёный — вышло.
  const LINE = {
    script: { you: true, hint: n => n ? 'ждут записи' : 'сценариев нет', go: '#/prompter' },
    montage: { machine: true, hint: n => n ? 'сервер собирает' : 'монтаж свободен', go: '#/episodes?view=board' },
    review: { you: true, hint: n => n ? 'посмотри и реши' : 'проверять нечего', go: '#/episodes?view=board' },
    publish: { machine: true, hint: n => n ? 'уходит на площадки' : 'очередь пуста', go: '#/episodes?view=board' },
    aired: { done: true, hint: () => 'за неделю', go: '#/episodes?view=board' },
  };
  function lineHTML(n) {
    const st = (n && n.stages) || [];
    if (!st.length) return '';
    const up = (n.upcoming || [])[0];
    return `<section class="line" aria-label="Конвейер по станциям">${st.map(s => {
      const L = LINE[s.id] || { hint: () => '', go: '#/episodes' };
      const tone = !s.n ? 'idle' : L.you ? 'you' : L.machine ? 'run' : 'done';
      return `<a class="st st-${tone}" href="${L.go}" data-st="${s.id}"><span class="st-top"><span class="st-lamp"></span><span class="st-t">${esc(s.label)}</span></span>
        <span class="st-n num">${s.n}</span><span class="st-h">${esc(L.hint(s.n))}</span></a>`;
    }).join('')}</section>
    ${up ? `<a class="line-sched" href="#/episodes?view=board">${I.cal}<span>По расписанию: «${esc(up.title)}» — ${esc(up.at_text)}${n.scheduled > 1 ? ` · и ещё ${n.scheduled - 1}` : ''}</span></a>` : ''}`;
  }

  async function pageOverview(view) {
    const repOv = reportBtn.replace('class="btn"', 'class="btn hide-phone"');  // на телефоне отчёт — в «Журнале»
    view.innerHTML = head('Сервер и ошибки', 'Подробно: сервер, ошибки за сутки, деньги — то, что раньше было «Обзором»', repOv) + loading();
    let d, nv = null;
    try {
      [d, nv] = await Promise.all([api('/api/overview'), api('/api/nav').catch(() => null)]);
    } catch (e) { view.innerHTML = head('Сервер и ошибки', '', reportBtn) + failBox(e.message); return; }
    if (nv) { state.counts = nv; state.navEps = nv.episodes || []; }
    state.errors24 = (d.errors_24h || []).filter(e => !e.ack).length;
    markNav();
    const b = d.balance || {};
    const pct = b.known && b.baseline_usd > 0 ? Math.max(0, Math.min(100, b.estimate / b.baseline_usd * 100)) : 0;
    const balance = b.known
      ? `<div class="kpi card ${b.low ? 'bad' : ''}"><div class="label">Баланс Claude · оценка</div><div class="value num">${money(b.estimate)}</div>
          <div class="sub">предупрежу при ${money(b.threshold, 0)} · записано ${money(b.baseline_usd)} ${when(b.baseline_at)}</div>
          <div class="bar ${b.low ? 'low' : ''}"><i style="width:${pct}%"></i></div></div>`
      : `<div class="kpi card"><div class="label">Баланс Claude</div><div class="value" style="font-size:20px">не указан</div>
          <div class="sub"><a href="#/costs">Указать остаток</a> — и я предупрежу при $5</div></div>`;
    const c = d.costs || {};
    const allErrs = d.errors_24h || [];
    const errs = allErrs.filter(e => !e.ack);
    const acked = allErrs.length - errs.length;
    const last = errs[0];
    const s = d.server || {};
    const ok = (v, yes, no, warn) => v === true ? badge(yes, 'ok') : v === false ? badge(no, 'err') : badge(warn || 'нет данных', 'warn');
    // сторож сервера: запас памяти, процессора и диска (пики — за неделю замеров)
    const h = s.host || {}, wk = h.week || {}, vd = h.verdict || {};
    const nf = (x) => x == null ? '—' : String(x).replace('.', ',');
    const pc = (x) => x == null ? '—' : Math.round(x) + '%';
    const hostRows = h.ram_total_gb || h.cpu_cores ? `
            <dt>Запас</dt><dd>${badge({ tight: 'тесно', watch: 'следим' }[vd.level] || 'есть', { tight: 'err', watch: 'warn' }[vd.level] || 'ok')}
              ${vd.text && vd.text !== 'запас есть' ? `<span class="muted"> ${esc(vd.text)}</span>` : ''}</dd>
            <dt>Память</dt><dd class="num">${h.ram_total_gb ? `занято ${pc(h.ram_used_pct)} из ${nf(h.ram_total_gb)} ГБ${wk.ram_max != null ? ` · пик ${pc(wk.ram_max)}` : ''}${h.swap_used_gb ? ` · своп ${nf(h.swap_used_gb)} ГБ` : ''}` : '—'}</dd>
            <dt>Процессор</dt><dd class="num">${h.cpu_cores ? `${h.cpu_cores} ${plural(h.cpu_cores, 'ядро', 'ядра', 'ядер')} · сейчас ${pc(h.cpu_pct)}${wk.cpu_max != null ? ` · пик ${pc(wk.cpu_max)}` : ''}` : '—'}</dd>` : '';
    const diskLeft = h.disk_days_left != null ? ` · хватит на ~${h.disk_days_left} ${plural(h.disk_days_left, 'день', 'дня', 'дней')}` : '';
    refreshTally(d.episodes || []);
    // сервер одной строкой лампочек; подробности — по нажатию
    const lamp = (v, t) => `<span class="srv-l ${v === true ? 'ok' : v === false ? 'err' : 'warn'}"><i></i>${t}</span>`;
    const srvLine = [lamp(s.montage_busy ? null : true, s.montage_busy ? 'монтаж занят' : 'монтаж свободен'), lamp(s.n8n, 'n8n'),
      lamp(s.worker, 'сервер монтажа'), lamp(s.google_key, 'ключ Google'), lamp(vd.level === 'tight' ? false : vd.level === 'watch' ? null : true, 'запас')].join('');
    view.innerHTML = head('Сервер и ошибки', 'Подробно: сервер, ошибки за сутки, деньги — то, что раньше было «Обзором»', repOv) + '<div data-live-panel></div>' + lineHTML(nv) +
      `<div class="grid ov-top">${todoHTML(d.episodes || [], errs, b)}${onairHTML(d.episodes || [])}</div>` + `
      <div class="grid kpis three">
        ${balance}
        <div class="kpi card"><div class="label">Расходы за 30 дней</div><div class="value num">${money(c.d30)}</div>
          <div class="sub">сегодня ${money(c.today)} · за 7 дней ${money(c.d7)}</div></div>
        <div class="kpi card ${errs.length ? 'bad' : 'good'}"><div class="label">Ошибки за сутки</div><div class="value num">${d.errors_note ? '—' : errs.length}</div>
          <div class="sub">${d.errors_note ? esc(d.errors_note) : last ? esc(last.workflow) + ' · ' + when(last.started_at) : 'всё спокойно'}${acked ? ` · ещё ${acked} разобрано` : ''}</div></div>
      </div>
      <div class="grid two">
        <div class="card"><div class="card-h"><h2>Последние выпуски</h2><a href="#/episodes">Все</a></div>
          <div class="card-b flush">${epRows(d.episodes || [])}</div></div>
        <div class="grid">
          <details class="card srv"><summary class="card-h"><h2>Сервер</h2><span class="srv-line">${srvLine}</span></summary><div class="card-b"><dl class="kv">
            <dt>Монтаж</dt><dd>${s.montage_busy ? badge('занят', 'warn live') : badge('свободен', 'ok')}</dd>${hostRows}
            <dt>Диск</dt><dd class="num">${s.disk_free_gb != null ? nf(s.disk_free_gb) + ' ГБ свободно из ' + nf(s.disk_total_gb) + diskLeft : '—'}</dd>
            <dt>n8n</dt><dd>${ok(s.n8n, 'на связи', 'нет связи', 'нет ключа API')}</dd>
            <dt>Сервер монтажа</dt><dd>${ok(s.worker, 'на связи', 'нет связи')}</dd>
            <dt>Ключ Google</dt><dd>${ok(s.google_key, 'есть', 'нет')}</dd>
            <dt>Версия Студии</dt><dd class="mono">${esc((d.version || {}).commit || 'dev')}</dd>
          </dl></div></details>
          <div class="card"><div class="card-h"><h2>Ошибки</h2><a href="#/logs?view=errors">Журнал</a></div>
            <div class="card-b flush">${errs.length ? `<ul class="rows">${errs.slice(0, 4).map(r => runRow(r)).join('')}</ul>`
              : `<div class="empty"><b>Ошибок нет</b>за последние 24 часа</div>`}</div></div>
        </div>
      </div>`;
    bindRuns(view);
    bindEps(view);
    liveMount(view);
    view.querySelectorAll('[data-onair]').forEach(el => el.addEventListener('click', () => openEpisode(el.dataset.onair)));
    view.querySelectorAll('[data-todo-ep]').forEach(el => el.addEventListener('click', () => openEpisode(el.dataset.todoEp)));
    tick();
  }

  // ---------- Выпуски ----------
  function epTags(e) {
    return `${badge(e.status_label || e.status, EP_TONE[e.status] || '')}${badge(e.kind === 'script' ? 'Сценарий' : 'Запись', 'plain')}${e.direction ? badge(e.direction_name || e.direction, 'plain') : ''}`;
  }
  function epMeta(e) {
    const parts = [e.kind === 'script' ? 'сценарий' : 'запись', when(e.created_at)];
    if (e.inserts_total) parts.push(`вставки ${e.inserts_ok}/${e.inserts_total}`);
    if (e.cost_usd) parts.push(money(e.cost_usd));
    return parts.map(p => `<span>${esc(p)}</span>`).join('');
  }
  function epRows(list) {
    if (!list.length) return `<div class="empty"><b>Выпусков пока нет</b>Отправь боту /topic или /news — сценарий появится здесь</div>`;
    return `<ul class="rows">${list.map(e => `<li class="click" data-ep="${esc(e.id)}">${fmtTile(e)}<div class="grow"><div class="title">${esc(e.title)}</div>
      <div class="meta">${epMeta(e)}</div></div><div>${badge(e.status_label || e.status, EP_TONE[e.status] || '')}</div></li>`).join('')}</ul>`;
  }
  function bindEps(root) {
    root.querySelectorAll('[data-ep]').forEach(el => el.addEventListener('click', ev => {
      if (ev.target.closest('a') || ev.target.closest('[data-del]')) return;
      openEpisode(el.dataset.ep);
    }));
  }

  // доска по этапам — как у досок задач: где сейчас каждый выпуск и что с ним сделать
  const BOARD = [
    { t: 'Сценарии', st: ['script_ready', 'inserts_ready'], hint: 'ждут записи' },
    { t: 'Монтаж', st: ['recording', 'rendering', 'redo'], hint: 'сервер собирает' },
    { t: 'Проверка', st: ['preview_ready', 'partial'], hint: 'посмотри и реши' },
    { t: 'Публикация', st: ['publish_requested', 'publishing'], hint: 'уходит на площадки' },
    { t: 'Вышли', st: ['published'], hint: 'последние', max: 8 },
    { t: 'Ошибки', st: ['error'], hint: 'нужна помощь', hideEmpty: true },
  ];
  const EVIEW = 'studio.episodes.view';
  function boardCard(e, many) {
    const next = ['script_ready', 'inserts_ready'].includes(e.status) ? `<a class="btn small primary" href="#/prompter/view?s=${encodeURIComponent(e.id)}">Суфлёр</a>`
      : ['preview_ready', 'partial'].includes(e.status) ? `<button class="btn small primary">Проверить</button>`  // клик дойдёт до карточки
      : e.youtube_url ? `<a class="btn small" href="${esc(e.youtube_url)}" target="_blank" rel="noopener">YouTube</a>` : '';
    const th = thumbOf(e);
    return `<div class="bd-card${EP_BUSY.includes(e.status) ? ' busy' : ''}" data-ep="${esc(e.id)}" style="--dc:${esc(e.direction_color || 'transparent')}">
      ${th && ['preview_ready', 'partial', 'publish_requested', 'publishing'].includes(e.status) ? `<img class="bd-img" src="${esc(th)}" alt="" loading="lazy">` : ''}
      <div class="bd-t">${fmtTile(e)}${esc(e.title || e.id)}</div>
      ${e.publish_at ? `<div class="bd-sched">${I.cal}${esc(schedText(e.publish_at))}</div>` : ''}
      <div class="bd-m">${many && e.direction_name ? `<span>${esc(e.direction_name)}</span>` : ''}<span>${when(e.updated_at || e.created_at)}</span>
        ${EP_BUSY.includes(e.status) ? `<span class="bd-live">${esc(e.status_label)}</span>` : ''}</div>
      ${next || !EP_BUSY.includes(e.status) ? `<div class="bd-f">${next}${EP_BUSY.includes(e.status) ? '' : `<button class="btn small icon ep-del" data-del="${esc(e.id)}" title="Удалить" aria-label="Удалить">${I.trash}</button>`}</div>` : ''}</div>`;
  }

  // время по расписанию: «сегодня в 19:00», «завтра в 09:30», «05.12 в 19:00» — по времени Студии
  const fHM = new Intl.DateTimeFormat('ru-RU', { timeZone: TZ, hour: '2-digit', minute: '2-digit' });
  function schedText(iso) {
    if (!iso) return '';
    const d = new Date(iso), day = fYMD.format(d), today = fYMD.format(new Date()), tmr = fYMD.format(new Date(Date.now() + 864e5));
    return (day === today ? 'сегодня' : day === tmr ? 'завтра' : fDay.format(d)) + ' в ' + fHM.format(d);
  }
  const thumbOf = e => e.preview_url && /\/final\.mp4(\?|$)/.test(e.preview_url) ? e.preview_url.replace(/final\.mp4(\?.*)?$/, 'thumb.jpg') : '';
  // главное действие выпуска — одна янтарная кнопка: записать, проверить, посмотреть на YouTube
  function epNext(e, small = true) {
    const sz = small ? ' small' : '';
    if (['script_ready', 'inserts_ready'].includes(e.status)) return `<a class="btn${sz} primary" href="#/prompter/view?s=${encodeURIComponent(e.id)}">${I.prompter}Записать ${isV(e) ? 'короткий' : 'длинный'}</a>`;
    if (['preview_ready', 'partial'].includes(e.status)) return `<button class="btn${sz} primary" data-ep="${esc(e.id)}">Проверить</button>`;
    if (e.youtube_url) return `<a class="btn${sz}" href="${esc(e.youtube_url)}" target="_blank" rel="noopener">${I.yt}YouTube</a>`;
    return '';
  }
  function epSlate(e) {
    if (e.kind === 'script' && e.minutes) return `<span class="ep-slate"><span class="led" data-ghost="88:88">${pad2(e.minutes)}:00</span><span>${isV(e) ? 'короткий сценарий' : 'длинный сценарий'}</span></span>`;
    const t = EP_BUSY.includes(e.status) ? 'идёт монтаж' : e.kind === 'script' ? 'сценарий' : e.status === 'error' ? 'ошибка монтажа' : 'кадра нет';
    if (t === 'кадра нет') return `<span class="ep-slate cat">${CAT.sleep}<span>${t}</span></span>`;
    return `<span class="ep-slate icon">${e.kind === 'script' ? I.prompter : I.film}<span>${t}</span></span>`;
  }
  // кадр не загрузился (файл уже убран с сервера) — показываем заставку
  function fixThumbs(root) {
    root.querySelectorAll('.ep-pic img, .bd-img').forEach(img => img.addEventListener('error', () => {
      const pic = img.closest('.ep-pic');
      if (pic) { const e = (state.lastEps || []).find(x => x.id === pic.dataset.ep); pic.classList.add('noimg'); img.outerHTML = epSlate(e || { kind: 'recording', status: '' }); }
      else img.remove();
    }, { once: true }));
  }
  function epCard(e) {
    const th = thumbOf(e);
    const slate = epSlate(e);
    return `<div class="card ep${EP_BUSY.includes(e.status) ? ' busy' : ''}" style="--dc:${esc(e.direction_color || 'var(--faint)')}">
      <button class="ep-pic${th ? '' : ' noimg'}" type="button" data-ep="${esc(e.id)}" aria-label="Открыть выпуск">${th ? `<img src="${esc(th)}" alt="" loading="lazy">` : slate}
        <span class="ep-st">${badge(e.status_label || e.status, EP_TONE[e.status] || '')}</span>
        ${e.publish_at ? `<span class="ep-sched">${I.cal}${esc(schedText(e.publish_at))}</span>` : ''}</button>
      <div class="ep-body">
        ${e.direction_name ? `<div class="ep-dir"><i></i>${esc(e.direction_name)}</div>` : ''}
        <h3>${fmtTile(e)}${esc(e.title)}</h3>
        <div class="meta">${epMeta(e)}</div>
        <div class="foot">${epNext(e)}
          <button class="btn small" data-ep="${esc(e.id)}">Подробнее</button>
          ${EP_BUSY.includes(e.status) ? '' : `<button class="btn small icon ep-del" data-del="${esc(e.id)}" title="Удалить" aria-label="Удалить">${I.trash}</button>`}</div>
      </div></div>`;
  }

  async function pageEpisodes(view, params) {
    const kind = params.get('kind') || '';
    const dir = params.get('dir') || '';
    let vmode = params.get('view');
    if (!['list', 'board'].includes(vmode)) { try { vmode = localStorage.getItem(EVIEW) || 'list'; } catch (e) { vmode = 'list'; } }
    try { localStorage.setItem(EVIEW, vmode); } catch (e) { /* без памяти — по умолчанию списком */ }
    const all = params.get('all') || '';   // «Все выпуски» — и короткие тоже (быстрый переход, Ctrl+K)
    const url = o => '#/episodes?' + new URLSearchParams(Object.entries(Object.assign({ kind, dir, view: vmode, all }, o)).filter(([, v]) => v)).toString();
    const seg = `<div class="seg">${[['', 'Все'], ['recording', 'Записи'], ['script', 'Сценарии']].map(([k, t]) =>
      `<button data-go="${esc(url({ kind: k }))}" class="${k === kind ? 'on' : ''}">${t}</button>`).join('')}</div>
      <div class="seg">${[['list', 'Списком'], ['board', 'По этапам']].map(([k, t]) => `<button data-go="${esc(url({ view: k }))}" class="${k === vmode ? 'on' : ''}">${t}</button>`).join('')}</div>`;
    view.innerHTML = head(all ? 'Все выпуски' : 'Длинные новости', all ? 'Длинные, короткие и уроки вместе' : 'Горизонтальные выпуски: сценарии, записи и готовые видео', seg) + `<div data-live-panel="${all ? '' : 'long'}"></div>` + loading();
    liveMount(view);
    view.querySelectorAll('[data-go]').forEach(b => b.addEventListener('click', () => { location.hash = b.dataset.go; }));
    const epq = params.get('ep') || params.get('id');  // ссылка из Telegram: #/episodes?ep=ID&check=1 — открыть выпуск на сомнительных вставках; id — ссылки «Коротких новостей»
    if (epq) setTimeout(() => openEpisode(epq).then(() => {
      const x = params.get('check') != null && document.getElementById('ep-doubts');
      if (x) x.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }).catch(() => {}), 0);
    let d;
    try { d = await api('/api/episodes?limit=100' + (kind ? '&kind=' + kind : '') + (dir ? '&direction=' + encodeURIComponent(dir) : '')); }
    catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const list = (d.episodes || []).filter(e => all || !(isV(e) || e.mode === 'arec'));   // ролики с телефона — в «Автоматизации»
    const vert = new Set((d.episodes || []).filter(isV).map(e => e.direction));
    const dirs = (d.directions || []).filter(x => all || !(x.format === 'vertical' || vert.has(x.id)));
    const many = dirs.length > 1 && !dir;
    const chips = dirs.length > 1 ? `<div class="dir-chips">${[{ id: '', name: 'Все направления', n: dirs.reduce((a, x) => a + x.n, 0) }, ...dirs].map(x =>
      `<a class="chip${x.id === dir ? ' on' : ''}" href="${esc(url({ dir: x.id }))}">${esc(x.name)}<span>${x.n}</span></a>`).join('')}</div>` : '';
    let body;
    if (!list.length) body = `<div class="card"><div class="empty"><b>Пусто</b>Здесь появятся сценарии и выпуски${dir ? ' этого направления' : ''}${all ? '' : '. Короткие — в разделе <a href="#/shorts">«Короткие новости»</a>'}</div></div>`;
    else if (vmode === 'board') {
      const cols = BOARD.map(c => {
        const items = list.filter(e => c.st.includes(e.status));
        if (!items.length && c.hideEmpty) return '';
        return `<section class="bd-col"><div class="bd-h"><b>${c.t}</b><span class="faint">${items.length}</span></div><div class="bd-hint faint">${c.hint}</div>
          ${items.slice(0, c.max || 50).map(e => boardCard(e, many)).join('') || '<div class="bd-empty faint">пусто</div>'}</section>`;
      }).join('');
      const rest = list.filter(e => !BOARD.some(c => c.st.includes(e.status))).length;
      body = `<div class="board">${cols}</div>${rest ? `<div class="faint" style="margin-top:10px;font-size:12.5px">Не на доске: ${rest} — заменённые, отменённые и записанные сценарии. Они есть в виде «Списком».</div>` : ''}`;
    } else {
      body = `<div class="grid eps">${list.map(epCard).join('')}</div>`;
    }
    view.lastElementChild.outerHTML = chips + body;
    state.lastEps = list;
    fixThumbs(view);
    bindEps(view);
    view.querySelectorAll('[data-del]').forEach(b => b.addEventListener('click', async () => {
      const e = list.find(x => x.id === b.dataset.del);
      if (e && await deleteEpisode(e.id, e.title, e.kind === 'script')) route();
    }));
  }

  // ---------- публикация: тексты для площадок и кнопки «Опубликовать» (тексты пишет Claude, правишь здесь) ----------
  const pubCnt = (n, lim) => lim ? `<span class="pub-cnt${n > lim ? ' over' : ''}">${n} / ${lim}</span>` : '';
  const pubFld = (path, label, val, o = {}) => `<label class="pub-f"><span><span class="pub-lbl">${label}</span>${pubCnt((val || '').length, o.lim)}</span>${o.area
    ? `<textarea class="input" rows="${o.rows || 3}" data-f="${esc(path)}"${o.lim ? ` data-lim="${o.lim}"` : ''}>${esc(val || '')}</textarea>`
    : `<input class="input" data-f="${esc(path)}"${o.lim ? ` data-lim="${o.lim}"` : ''} value="${esc(val || '')}">`}</label>`;
  const pubPost = (i, val, lim) => `<div class="pub-post">${pubFld('threads.' + i, 'Пост ' + (i + 1), val, { area: true, rows: 3, lim })}
    <button class="btn small icon" data-thdel title="Убрать пост" aria-label="Убрать пост">×</button></div>`;
  function pubSection(e) {
    const p = e.pub;
    if (!p || (!p.texts && !p.can_write)) return '';
    const head = `<div class="section-t">Публикация</div>`;
    if (!p.texts) return head + `<div class="note">${p.video_ready ? 'Тексты для площадок Claude пишет сам сразу после монтажа. Если их долго нет — нажми кнопку.'
      : 'Тексты для площадок появятся сами после монтажа. Можно написать уже сейчас — по сценарию.'}
      <div style="margin-top:10px"><button class="btn primary" data-pubgen>Написать тексты</button></div></div>`;
    const t = p.texts, L = p.limits || {}, pd = p.published || {}, soc = (e.video && e.video.social) || {};
    const ctags = (p.channel_tags || []).join(' ');
    const tagStr = a => (a || []).join(' ');
    const card = (part, title, body, foot) => `<div class="pub-card" data-part="${part}"><div class="pub-h"><b>${title}</b>
      <button class="btn small" data-regen="${part}" title="Claude перепишет только эту часть">${I.refresh}Переписать</button></div>${body}${foot ? `<div class="pub-foot">${foot}</div>` : ''}</div>`;
    const yt = t.youtube || {};
    let ytFoot;
    if (pd.youtube && pd.youtube.url) ytFoot = `<span class="dot ok"></span><a href="${esc(pd.youtube.url)}" target="_blank" rel="noopener">Выпуск на YouTube</a>
      <span class="faint">длинный открывается сам; нарезки — в YouTube Studio</span>`;
    else if (e.status === 'publish_requested' || e.status === 'publishing') ytFoot = `<span class="faint">Загружается на YouTube — итог придёт в Telegram…</span>`;
    else if ((e.actions || []).includes('publish')) {
      const sch = e.schedule || {};
      if (sch.at) ytFoot = `<span class="pub-sched">${I.cal}Выйдет <b>${esc(schedText(sch.at))}</b></span>
        <button class="btn" data-sched-off>Отменить расписание</button><button class="btn" data-pubto="youtube">Опубликовать сейчас</button>`;
      else ytFoot = `<button class="btn primary" data-pubto="youtube">Опубликовать на YouTube</button>
        ${sch.next ? `<button class="btn" data-sched="next" title="Окна публикации задаются в «Направлениях»">${I.cal}В окно: ${esc(schedText(sch.next))}</button>` : ''}
        <button class="btn" data-sched-pick>${I.clock}${sch.next ? 'Другое время' : 'По расписанию'}</button>
        <span class="pub-pick hidden"><input class="input" type="datetime-local" data-sched-at><button class="btn primary" data-sched-go>Запланировать</button></span>
        <span class="faint">выпуск и шортсы, доступ — как в направлении</span>`;
    }
    else ytFoot = `<span class="faint">${p.video_ready ? 'Опубликовать можно, когда выпуск ждёт проверки' : 'Кнопка появится после монтажа'}</span>`;
    const ytCard = card('youtube', 'YouTube · выпуск',
      pubFld('youtube.title', 'Заголовок', yt.title, { lim: L.yt_title }) +
      pubFld('youtube.description', 'Описание', yt.description, { area: true, rows: 5, lim: L.yt_desc }) +
      pubFld('youtube.hashtags', 'Хэштеги по темам', tagStr(yt.hashtags)) +
      `<div class="faint pub-hint">Всегда добавятся: ${esc(ctags || '— задай в «Направлениях»')}. Главы, источники и авторы вставок допишутся сами.</div>`, ytFoot);
    const shs = p.shorts || [];
    const shBody = shs.length ? shs.map(s => {
      const x = (t.shorts || {})[s.name] || {};
      const link = pd.youtube && pd.youtube.shorts && pd.youtube.shorts[s.name];
      const tgLink = ((pd.telegram || {}).shorts || {})[s.name];
      const tgOn = (p.telegram || {}).connected && s.file && p.video_ready;
      return `<div class="pub-short"><div class="pub-h"><b>${esc(x.title || s.title || s.name)}</b><span class="pub-btns">
        ${s.file ? `<a class="btn small" href="/api/episodes/${encodeURIComponent(e.id)}/file/${encodeURIComponent(s.name)}" download>${I.download}Скачать</a>` : ''}
        ${tgLink ? `<a class="btn small" href="${esc(tgLink)}" target="_blank" rel="noopener">${I.tg}В Telegram ✓</a>`
          : tgOn ? `<button class="btn small" data-tgshort="${esc(s.name)}" data-tgtitle="${esc(x.title || s.title || s.name)}">${I.tg}В Telegram</button>` : ''}
        <button class="btn small" data-copytt="${esc(s.name)}">${I.copy}Подпись для TikTok</button></span></div>
        ${s.main ? '<div class="faint pub-hint">О главной новости дня</div>' : ''}
        ${pubFld(`shorts.${s.name}.title`, 'Заголовок на YouTube', x.title, { lim: L.short_title })}
        ${pubFld(`shorts.${s.name}.description`, 'Описание на YouTube', x.description, { area: true, rows: 2 })}
        ${pubFld(`shorts.${s.name}.tiktok`, 'Подпись для TikTok', x.tiktok, { area: true, rows: 2 })}
        ${pubFld(`shorts.${s.name}.hashtags`, 'Хэштеги', tagStr(x.hashtags))}
        ${link ? `<div class="pub-foot"><span class="dot ok"></span><a href="${esc(link)}" target="_blank" rel="noopener">Шортс на YouTube</a></div>` : ''}</div>`;
    }).join('') : `<div class="faint">Шортсов в этом выпуске нет.</div>`;
    const shCard = card('shorts', 'Шортсы — YouTube и TikTok', `<div class="faint pub-hint">На YouTube шортсы уходят вместе с выпуском, в описание добавится ссылка на полный выпуск.
      В TikTok выкладываешь сам: «Скачать» и «Подпись для TikTok» (текст с хэштегами — в буфер обмена).</div>` + shBody);
    const fb = pd.facebook || {};
    const fbErr = soc.facebook && !soc.facebook.ok ? soc.facebook.error : '';
    let fbFoot;
    if (fb.url) fbFoot = `<span class="dot ok"></span><a href="${esc(fb.url)}" target="_blank" rel="noopener">Опубликовано в Facebook</a>`;
    else if (soc.pending) fbFoot = `<span class="faint">Публикуется в фоне — длинное видео грузится несколько минут…</span>`;
    else if (p.video_ready) fbFoot = `<button class="btn primary" data-pubto="facebook">${fbErr ? 'Повторить' : 'Опубликовать в Facebook'}</button>`
      + (fbErr ? `<span class="pub-err">${esc(fbErr)}</span>` : `<span class="faint">выйдет сразу, для всех</span>`);
    else fbFoot = `<span class="faint">Кнопка появится после монтажа</span>`;
    const fbCard = card('facebook', 'Facebook · видео на страницу',
      pubFld('facebook.text', 'Текст над видео', (t.facebook || {}).text, { area: true, rows: 3 }) +
      `<div class="faint pub-hint">Заголовок — как у YouTube. Допишутся главы, источники и хэштеги: ${esc([ctags, tagStr(yt.hashtags)].filter(Boolean).join(' '))}.</div>`, fbFoot);
    const th = pd.threads || {};
    const posts = t.threads || [];
    const thErr = soc.threads && !soc.threads.ok ? soc.threads.error : '';
    let thFoot;
    if (th.id && th.posted >= posts.length) thFoot = `<span class="dot ok"></span>${th.url ? `<a href="${esc(th.url)}" target="_blank" rel="noopener">Опубликовано в Threads</a>` : 'Опубликовано в Threads'}`;
    else if (soc.pending) thFoot = `<span class="faint">Публикуется…</span>`;
    else if (!p.video_ready) thFoot = `<span class="faint">Кнопка появится после монтажа</span>`;
    else thFoot = `<button class="btn primary" data-pubto="threads">${th.posted ? 'Продолжить цепочку' : thErr ? 'Повторить' : 'Опубликовать в Threads'}</button>`
      + (thErr ? `<span class="pub-err">${esc(thErr)}</span>`
        : `<span class="faint">${th.posted ? `вышло ${th.posted} из ${posts.length} — продолжу с места`
          : fb.url ? 'к первому посту прикрепится ссылка на видео в Facebook' : 'ссылка на видео прикрепится, если выпуск уже в Facebook — опубликуй его первым'}</span>`);
    const thCard = card('threads', 'Threads · цепочка постов', `<div class="pub-posts">${posts.map((x, i) => pubPost(i, x, L.th_post)).join('')}</div>
      <div><button class="btn small" data-thadd>+ пост</button></div>`, thFoot);
    const tgS = p.telegram || {}, tgPd = pd.telegram || {};
    const tgT = t.telegram || { text: (t.facebook || {}).text || '', link: 'auto', fallback: true };
    const tgErr = soc.telegram && !soc.telegram.ok ? soc.telegram.error : '';
    const LNK = { youtube: 'YouTube', facebook: 'Facebook', none: 'без ссылки' };
    const lk = tgS.links || {};
    let tgFoot;
    if (tgPd.url) tgFoot = `<span class="dot ok"></span><a href="${esc(tgPd.url)}" target="_blank" rel="noopener">Опубликовано в Telegram</a>`;
    else if (!tgS.connected) tgFoot = `<span class="faint">Сначала подключи канал: <a href="#/connections">«Подключения»</a> → Telegram</span>`;
    else if (!p.video_ready) tgFoot = `<span class="faint">Кнопка появится после монтажа</span>`;
    else tgFoot = `<button class="btn primary" data-pubto="telegram">${tgErr ? 'Повторить' : 'Опубликовать в Telegram'}</button>`
      + (tgErr ? `<span class="pub-err">${esc(tgErr)}</span>` : `<span class="faint">выйдет сразу в канал${tgS.chat ? ' «' + esc(tgS.chat) + '»' : ''}</span>`);
    const tgCard = card('telegram', 'Telegram · пост в канал',
      pubFld('telegram.text', 'Текст поста', tgT.text, { area: true, rows: 4, lim: L.tg }) +
      `<label class="pub-f"><span><span class="pub-lbl">Ссылка в посте</span></span><select class="input" data-f="telegram.link">${[
        ['auto', 'сама: ' + LNK[tgS.auto || 'none']], ['youtube', 'YouTube' + (lk.youtube ? (lk.youtube_open ? '' : ' (сейчас доступ ограниченный)') : ' — выпуска там ещё нет')],
        ['facebook', 'Facebook' + (lk.facebook ? '' : ' — выпуска там ещё нет')], ['none', 'без ссылки']].map(([k, v]) =>
        `<option value="${k}"${(tgT.link || 'auto') === k ? ' selected' : ''}>${esc(v)}</option>`).join('')}</select></label>` +
      `<div class="faint pub-hint">В посте: обложка выпуска, заголовок как у YouTube, этот текст, ссылка и хэштеги: ${esc([ctags, tagStr(yt.hashtags)].filter(Boolean).join(' '))}.
        ${tgT.fallback ? 'Текст пока взят из Facebook — поправь под Telegram и сохрани.' : ''}</div>`, tgFoot);
    const cs = p.cover || {}, cv = t.cover || {};
    let cvCard = '';
    if (cs.enabled) {
      const img = cs.at && e.video && e.video.thumb_url ? e.video.thumb_url.replace(/thumb\.jpg(\?.*)?$/, 'cover.jpg') + '?v=' + encodeURIComponent(cs.at) : '';
      const ytc = cs.yt || {};
      // 08.12, этап 2: «Обложка: разные шаблоны» — 8 шаблонов и ротация «не как вчера»; «Другой шаблон» — следующий по ротации,
      // «Варианты для теста» — ещё 2 шаблона картинками для «Проверки и сравнения» в YouTube Studio
      const rot = cs.rotation && cs.at;
      let cvFoot = p.video_ready ? `<button class="btn" data-cover="render">${I.refresh}Пересобрать</button>`
        + (rot && cs.n > 1 ? `<button class="btn" data-cover="template">Другой шаблон</button>` : '')
        + (cs.candidates > 2 && (!rot || cs.uses_photos) ? `<button class="btn" data-cover="photos">${rot && cs.template === 'face' ? 'Другой кадр' : 'Другие фото'}</button>` : '')
        + (rot && cs.n > 1 ? `<button class="btn" data-cover="alts">Варианты для теста</button>` : '') : `<span class="faint">Обложка появится после монтажа</span>`;
      if (pd.youtube && pd.youtube.id && cs.at) cvFoot += ytc.ok && ytc.cover_at === cs.at ? `<span class="dot ok"></span><span>Стоит на YouTube</span>`
        : `<button class="btn primary" data-cover="youtube">Поставить на YouTube</button>` + (ytc.error ? `<span class="pub-err">${esc(ytc.error)}</span>` : '');
      else if (cs.at) cvFoot += `<span class="faint">на YouTube встанет сама после загрузки выпуска</span>`;
      const alts = rot && (cs.alts || []).length && img ? `<div class="pub-alts">${cs.alts.map(a => `<a href="${esc(img.replace(/cover\.jpg(\?.*)?$/, a.file) + '?v=' + encodeURIComponent(a.at))}" target="_blank" rel="noopener">`
        + `<img src="${esc(img.replace(/cover\.jpg(\?.*)?$/, a.file) + '?v=' + encodeURIComponent(a.at))}" alt="${esc(a.name)}" loading="lazy"><span>${esc(a.name)}</span></a>`).join('')}</div>`
        + `<div class="faint pub-hint">Варианты для теста: открой картинку, сохрани и на компьютере в Творческой студии YouTube → видео → «Значок» → «A/B-тестирование» добавь вместе с обложкой выше. Победит та, с которой смотрят дольше.</div>` : '';
      const fields = rot
        ? `<div class="pub-tpl"><b>Шаблон: «${esc(cs.template_name)}»</b>${cs.color_name ? ` · ${esc(cs.color_name)}` : ''}${cs.n > 1 ? ` · в запасе ещё ${cs.n - 1}` : ''}</div>`
          + (cs.labels || []).map((lb, i) => pubFld('cover.l' + i, esc(lb), (cs.lines || [])[i], { lim: cs.template === 'quote' && i === 1 ? 110 : (cs.template === 'post' && i === 1 ? 160 : 44) })).join('')
          + (cs.template === 'two_photos' ? pubFld('cover.quote', 'Цитата сверху — можно пусто', cv.quote, { lim: L.cover_quote }) : '')
          + `<input type="hidden" data-f="cover.template" value="${esc(cs.template)}">`
          + `<div class="faint pub-hint">Заглавными обложка сделает сама. Сохранишь правки — обложка перерисуется в этом же шаблоне.</div>`
        : pubFld('cover.line1', 'Строка на красной ленте', (cv.lines || [])[0], { lim: L.cover_line })
          + pubFld('cover.line2', 'Вторая строка', (cv.lines || [])[1], { lim: L.cover_line })
          + pubFld('cover.quote', 'Цитата сверху — можно пусто', cv.quote, { lim: L.cover_quote })
          + `<div class="faint pub-hint">Заглавными обложка сделает сама. Сохранишь правки — обложка перерисуется.</div>`;
      const seen = (cs.shots || []).filter(x => x.what).map(x => esc(x.what) + (x.arch ? ' (архив)' : x.name ? ` (${esc(x.name)})` : ''));      // 29.12: снимки — из новостей этих строк
      cvCard = card('cover', 'Обложка YouTube', (img ? `<img class="pub-cover" src="${esc(img)}" alt="Обложка выпуска" loading="lazy">` : '')
        + (img && seen.length ? `<div class="faint pub-hint">На снимках: ${seen.join(' · ')}</div>` : '') + fields + alts, cvFoot);
    }
    const who = [t.generated_at ? `написал Claude ${dt(t.generated_at)}` : '', t.edited_at ? `правил ${esc(t.edited_by || '')} ${dt(t.edited_at)}` : ''].filter(Boolean).join(' · ');
    return head + `<div class="pub" data-pub>${cvCard}${ytCard}${shCard}${fbCard}${thCard}${tgCard}
      <div class="pub-save"><button class="btn primary" data-pubsave disabled>Сохранить правки</button>
        <button class="btn" data-pubgen>Переписать всё</button><span class="faint">${who}</span></div></div>`;
  }
  function bindPub(box, e, id) {
    const base = '/api/episodes/' + encodeURIComponent(id);
    const root = box.querySelector('[data-pub]');
    box.querySelectorAll('[data-pubgen]').forEach(b => b.addEventListener('click', async () => {
      if (root && !confirm(root.dataset.dirty ? 'Несохранённые правки пропадут. Переписать все тексты?' : 'Claude перепишет все тексты заново — твои правки пропадут. Переписать?')) return;
      const was = b.innerHTML;
      b.disabled = true; b.textContent = 'Claude пишет… до минуты';
      try { await api(base + '/pub/generate', { body: {} }); toast('Тексты готовы'); openEpisode(id); }
      catch (err) { toast(err.message, true); b.disabled = false; b.innerHTML = was; }
    }));
    if (!root) return;
    const saveBtn = root.querySelector('[data-pubsave]');
    const mark = () => { root.dataset.dirty = '1'; saveBtn.disabled = false; };
    const count = el => {
      const c = el.closest('.pub-f').querySelector('.pub-cnt'), lim = +el.dataset.lim;
      if (c && lim) { c.textContent = el.value.length + ' / ' + lim; c.classList.toggle('over', el.value.length > lim); }
    };
    const renum = () => root.querySelectorAll('.pub-post').forEach((el, i) => { el.querySelector('.pub-lbl').textContent = 'Пост ' + (i + 1); });
    root.addEventListener('input', ev => { if (ev.target.matches('[data-f]')) { mark(); count(ev.target); } });
    root.addEventListener('click', ev => {
      const del = ev.target.closest('[data-thdel]');
      if (del) { del.closest('.pub-post').remove(); renum(); mark(); }
    });
    root.querySelector('[data-thadd]').addEventListener('click', () => {
      const wrap = root.querySelector('.pub-posts');
      wrap.insertAdjacentHTML('beforeend', pubPost(wrap.children.length, '', (e.pub.limits || {}).th_post));
      wrap.lastElementChild.querySelector('textarea').focus();
      mark();
    });
    const collect = () => {
      const out = { youtube: {}, shorts: {}, facebook: {}, threads: [], telegram: {} };
      root.querySelectorAll('[data-f]').forEach(el => {
        const [a, b, c] = el.dataset.f.split('.');
        if (a === 'cover') {
          out.cover = out.cover || { lines: ['', ''], quote: '' };
          if (b === 'quote') out.cover.quote = el.value;
          else if (b === 'template') out.cover.template = el.value;
          else if (/^l\d$/.test(b)) out.cover.lines[+b.slice(1)] = el.value;   // ротация: строки шаблона, что сейчас на обложке
          else out.cover.lines[b === 'line2' ? 1 : 0] = el.value;
        }
        else if (a === 'threads') { if (el.value.trim()) out.threads.push(el.value); }
        else if (a === 'shorts') (out.shorts[b] = out.shorts[b] || {})[c] = el.value;
        else out[a][b] = el.value;
      });
      return out;
    };
    const save = async () => { await api(base + '/pub', { method: 'PUT', body: collect() }); delete root.dataset.dirty; saveBtn.disabled = true; };
    saveBtn.addEventListener('click', async () => {
      saveBtn.disabled = true;
      try { await save(); toast('Сохранено'); } catch (err) { toast(err.message, true); saveBtn.disabled = false; }
    });
    root.querySelectorAll('[data-regen]').forEach(b => b.addEventListener('click', async () => {
      if (root.dataset.dirty && !confirm('Несохранённые правки пропадут. Переписать эту часть?')) return;
      b.disabled = true; b.textContent = 'пишет…';
      try { await api(base + '/pub/generate', { body: { part: b.dataset.regen } }); toast('Переписано'); openEpisode(id); }
      catch (err) { toast(err.message, true); b.disabled = false; b.innerHTML = I.refresh + 'Переписать'; }
    }));
    root.querySelectorAll('[data-cover]').forEach(b => b.addEventListener('click', async () => {
      const act = b.dataset.cover;
      if (act === 'youtube' && !confirm('Поставить эту обложку выпуску на YouTube? Её сразу увидят все.')) return;
      const was = b.innerHTML;
      b.disabled = true; b.textContent = act === 'youtube' ? 'ставлю…' : 'рисую…';
      try {
        if (root.dataset.dirty && act !== 'template') await save();
        await api(base + '/cover', { body: { action: act } });
        toast(act === 'youtube' ? 'Обложка отправлена на YouTube' : act === 'alts' ? 'Варианты для теста готовы' : 'Обложка готова');
        openEpisode(id);
      } catch (err) { toast(err.message, true); b.disabled = false; b.innerHTML = was; }
    }));
    root.querySelectorAll('[data-copytt]').forEach(b => b.addEventListener('click', () => {
      const n = b.dataset.copytt;
      const v = f => ((root.querySelector(`[data-f="shorts.${n}.${f}"]`) || {}).value || '').trim();
      const own = v('hashtags').split(/[\s,;]+/).filter(Boolean).map(x => x.startsWith('#') ? x : '#' + x);
      const tags = [...new Set([...(e.pub.channel_tags || []), ...own])];
      copyText([v('tiktok'), tags.join(' ')].filter(Boolean).join('\n\n'));
    }));
    const ASK = {
      youtube: 'Загрузить выпуск и шортсы на YouTube? Длинный откроется для всех сам через несколько минут, если в направлении включён «Длинный открывается сам». Шортсы — с доступом направления (сейчас закрытые: какие открыть, выбираешь ты в YouTube Studio).',
      facebook: 'Опубликовать выпуск в Facebook? Видео выйдет сразу, для всех.',
      threads: 'Опубликовать цепочку в Threads? Посты выйдут сразу, для всех.',
      telegram: 'Опубликовать пост о выпуске в Telegram-канал? Он выйдет сразу — его увидят подписчики.',
    };
    root.querySelectorAll('[data-pubto]').forEach(b => b.addEventListener('click', async () => {
      const pl = b.dataset.pubto;
      if (!confirm(ASK[pl])) return;
      b.disabled = true;
      try {
        if (root.dataset.dirty) await save();
        const r = await api(base + '/publish/' + pl, { body: {} });
        toast(pl === 'youtube' ? 'Отправил на YouTube — начнётся в течение минуты'
          : pl === 'telegram' ? (r && r.again ? 'Этот пост уже в канале' : 'Опубликовано в Telegram') : 'Публикую — итог придёт в Telegram и появится здесь');
        openEpisode(id);
      } catch (err) { toast(err.message, true); b.disabled = false; if (pl === 'telegram') openEpisode(id); }
    }));
    const paBtn = box.querySelector('[data-pub-all]');
    if (paBtn) paBtn.addEventListener('click', async () => {
      if (!confirm(paBtn.dataset.ask)) return;
      paBtn.disabled = true;
      try {
        if (root.dataset.dirty) await save();
        const r = await api(base + '/publish_all', { body: {} });
        toast(r.youtube === 'загружается' ? 'Отправил: сначала YouTube, потом остальное — итог придёт в Telegram' : 'Публикую остальное — итог придёт в Telegram');
        openEpisode(id);
      } catch (err) { toast(err.message, true); paBtn.disabled = false; }
    });
    const sched = async (body, btn) => {
      if (btn) btn.disabled = true;
      try {
        if (root.dataset.dirty) await save();
        const r = body ? await api(base + '/schedule', { body }) : await api(base + '/schedule', { method: 'DELETE' });
        toast(body ? 'Запланировано: выйдет ' + schedText(r.at) + ' — итог придёт в Telegram' : 'Расписание снято');
        openEpisode(id);
      } catch (err) { toast(err.message, true); if (btn) btn.disabled = false; }
    };
    const sNext = root.querySelector('[data-sched="next"]');
    if (sNext) sNext.addEventListener('click', () => { if (confirm('Опубликовать на YouTube по расписанию — ' + sNext.textContent.replace('В окно: ', '') + '?\nДо этого времени можно отменить.')) sched({ at: 'next' }, sNext); });
    const sPick = root.querySelector('[data-sched-pick]');
    if (sPick) sPick.addEventListener('click', () => {
      const box = root.querySelector('.pub-pick');
      box.classList.toggle('hidden');
      const inp = box.querySelector('[data-sched-at]');
      if (!inp.value) {  // по умолчанию — через час, ровно по минутам; время — как на часах Студии
        const d = new Date(Date.now() + 3600e3);
        const p = Object.fromEntries(new Intl.DateTimeFormat('en-CA', { timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
          .formatToParts(d).map(x => [x.type, x.value]));
        inp.value = `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;
      }
      inp.focus();
    });
    const sGo = root.querySelector('[data-sched-go]');
    if (sGo) sGo.addEventListener('click', () => {
      const v = root.querySelector('[data-sched-at]').value;
      if (!v) { toast('Выбери дату и время', true); return; }
      if (confirm('Опубликовать на YouTube ' + v.replace('T', ' в ') + ' (по времени Студии)?\nДо этого времени можно отменить.')) sched({ at: v }, sGo);
    });
    const sOff = root.querySelector('[data-sched-off]');
    if (sOff) sOff.addEventListener('click', () => sched(null, sOff));
    root.querySelectorAll('[data-tgshort]').forEach(b => b.addEventListener('click', async () => {
      if (!confirm(`Отправить шортс «${b.dataset.tgtitle}» в Telegram-канал? Он выйдет сразу — его увидят подписчики.`)) return;
      b.disabled = true;
      const was = b.innerHTML;
      b.textContent = 'отправляю…';
      try {
        if (root.dataset.dirty) await save();
        const r = await api(base + '/publish/telegram', { body: { short: b.dataset.tgshort } });
        toast(r && r.again ? 'Этот шортс уже в канале' : 'Шортс в Telegram'); openEpisode(id);
      } catch (err) { toast(err.message, true); b.disabled = false; b.innerHTML = was; }
    }));
  }

  // ---------- экран сомнительных вставок (fx_doubts): посмотреть место, «Норм» ----------
  function playSpan(vid, fromMs, toMs) {  // видео с 2 с до вставки до секунды после неё — и пауза
    if (!vid) return;
    if (vid._spanStop) vid.removeEventListener('timeupdate', vid._spanStop);
    const end = Number(toMs) / 1000;
    const stop = () => { if (vid.currentTime >= end) { vid.pause(); vid.removeEventListener('timeupdate', stop); vid._spanStop = null; } };
    vid._spanStop = stop;
    vid.addEventListener('timeupdate', stop);
    vid.currentTime = Math.max(0, Number(fromMs) / 1000);
    vid.play().catch(() => {});
    vid.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }
  const doubtOk = (id, marker, ok) => api('/api/episodes/' + encodeURIComponent(id) + '/montage/ok', { body: { marker: String(marker), ok } });

  // ---------- монтажный стол: поправить вставки и пересобрать без пересъёмки ----------
  const MT_KIND = { screenshot: 'Скриншот', source_media: 'Медиа из источника', card: 'Карточка', quote: 'Цитата', number: 'Цифра',
    map: 'Карта', diagram: 'Схема', stock: 'Сток', wikimedia: 'Архивное фото', ai_image: 'Картинка ИИ', icon: 'Карточка с иконкой',
    chapter: 'Заставка главы', lower: 'Плашка с названием', callout: 'Крупная надпись' };
  function bindMontage(box, id, vid) {
    const det = Array.from(box.querySelectorAll('details.mt')).find(x => x.querySelector('.mt-b'));   // у короткого стола здесь нет — только «Паспорт выпуска» с тем же классом
    if (!det) return null;
    const b = det.querySelector('.mt-b');
    let ready = null, d = null;
    const load = () => ready || (ready = api('/api/episodes/' + encodeURIComponent(id) + '/montage')
      .then(x => { d = x; renderMontage(det, b, d, id, vid); return d; })
      .catch(err => { ready = null; b.innerHTML = failBox(err.message); throw err; }));
    det.addEventListener('toggle', () => { if (det.open) load().catch(() => {}); });
    if (det.open) load().catch(() => {});
    const onScreen = ms => (d.inserts || []).find(it => ms >= it.at_ms && ms < it.at_ms + it.dur_ms);
    const show = async pick => {  // открыть стол и подсветить нужную строку
      det.open = true;
      try { await load(); } catch (x) { return; }
      const it = pick();
      const li = it && b.querySelector(`.mt-row[data-i="${it.i}"]`);
      if (!li) { toast('Этой вставки в монтаже нет — возможно, она не встала', true); return; }
      if (li.hidden) { const all = b.querySelector('[data-mt-only="0"]'); if (all) all.click(); }
      li.scrollIntoView({ behavior: 'smooth', block: 'center' });
      li.classList.remove('flash');
      void li.offsetWidth;
      li.classList.add('flash');
    };
    if (vid) {  // пауза на вставке — под плеером кнопка «Поправить»
      const hint = document.createElement('div');
      hint.className = 'mt-now';
      hint.hidden = true;
      vid.after(hint);
      const onPause = async () => {
        if (!vid.paused) return;
        try { await load(); } catch (x) { return; }
        const it = vid.paused && onScreen(vid.currentTime * 1000);
        if (!it) { hint.hidden = true; return; }
        hint.innerHTML = `<span>На экране вставка ${it.marker ? '№' + esc(it.marker) + ' · ' : ''}${esc(it.badge || MT_KIND[it.kind] || 'вставка')}</span>
          <button class="btn small" data-mt-fix="${it.i}">Поправить</button>`;
        hint.hidden = false;
      };
      vid.addEventListener('pause', onPause);
      vid.addEventListener('seeked', onPause);
      vid.addEventListener('play', () => { hint.hidden = true; });
      hint.addEventListener('click', ev => {
        const btn = ev.target.closest('[data-mt-fix]');
        if (btn) show(() => d.inserts.find(it => it.i === Number(btn.dataset.mtFix)));
      });
    }
    const toggleRemove = async marker => {  // 15.12: «Убрать» в списке сомнительных — та же правка, что в столе
      try { await load(); } catch (x) { return null; }
      if (!d.can_edit) { toast(d.reason || 'Сейчас править нельзя', true); return null; }
      const it = d.inserts.find(x => String(x.marker) === String(marker));
      if (!it) { toast('Этой вставки в монтаже нет — возможно, она не встала', true); return null; }
      return det._mt ? det._mt.toggleRemove(it.i) : null;
    };
    return { toggleRemove, go: () => det._mt && det._mt.go(),
      focus: (marker, ms) => show(() => d.inserts.find(it => String(it.marker) === String(marker)) || onScreen(ms)),
      open: () => { det.open = true; load().then(() => det.scrollIntoView({ behavior: 'smooth', block: 'start' })).catch(() => {}); },
      reload: () => { ready = null; if (det.open) load().catch(() => {}); } };
  }

  function renderMontage(det, b, d, id, vid) {
    const edKey = `${(d.job || {}).done_at || ''}|${(d.inserts || []).length}`;   // монтаж тот же — несохранённые правки остаются
    if (det._edKey !== edKey) { det._edKey = edKey; det._ed = {}; det._subs = []; }
    const ed = det._ed;  // правки: номер вставки → что поменяли
    const byI = {};
    (d.inserts || []).forEach(it => { byI[it.i] = it; });
    const cur = it => Object.assign({}, it, ed[it.i] || {});
    const maxAt = c => (d.total_ms ? Math.max(0, d.total_ms - c.dur_ms) : Infinity);
    const host = u => { try { return new URL(u).hostname.replace(/^www\./, ''); } catch (x) { return u; } };
    const sec = ms => (Math.round(ms / 100) / 10).toString().replace('.', ',') + ' с';
    const job = d.job || {};
    const running = d.status === 'rendering' && job.status === 'running';
    const can = d.can_edit;
    const dOn = !!d.doubts_on;
    const isDoubt = it => dOn && (it.doubt || []).length > 0;
    const nDoubt = (d.inserts || []).filter(isDoubt).length;
    const nLeft = () => (d.inserts || []).filter(it => isDoubt(it) && !it.doubt_ok).length;
    if (det._only === undefined) det._only = nLeft() > 0;  // есть что смотреть — сразу только сомнительные
    const doubtHTML = it => !isDoubt(it) ? '' : `<div class="mt-doubt${it.doubt_ok ? ' seen' : ''}">${it.doubt.map(w => `<div>${it.doubt_ok ? '✓' : '🧐'} ${esc(w)}</div>`).join('')}
      <div class="mt-doubt-act"><button class="btn small" data-mt-span="${it.i}">▶ Посмотреть место</button>
      <button class="btn small${it.doubt_ok ? '' : ' primary'}" data-mt-ok="${it.i}">${it.doubt_ok ? 'Вернуть в проверку' : 'Норм'}</button></div></div>`;
    const row = it => {
      const c = cur(it);
      const thumb = it.asset ? (it.video ? `<video src="${esc(it.asset)}#t=0.5" muted preload="metadata" playsinline></video>`
        : `<img src="${esc(it.asset)}" alt="" loading="lazy">`) : '<span class="mt-nofile">файла нет</span>';
      const rep = c.replace ? (c.replace.url ? 'скрин ' + host(c.replace.url) : 'файл ' + c.replace.fname) : '';
      const unsure = !dOn && it.conf != null && it.conf < 0.8 && !ed[it.i];
      const own = ed[it.i] && ed[it.i].badge !== undefined;  // подпись поменяли руками
      const badge = own ? ed[it.i].badge : c.replace ? '' : it.badge || '';
      const label = badge ? esc(badge) : own ? '<i>без подписи</i>'
        : c.replace ? (c.replace.url ? '<i>подпись со скрина</i>' : '<i>без подписи</i>') : esc(MT_KIND[it.kind] || it.kind || 'вставка');
      return `<li class="mt-row${c.remove ? ' rm' : ''}${ed[it.i] ? ' chg' : ''}${isDoubt(it) ? ' doubt' : ''}" data-i="${it.i}"${det._only && !isDoubt(it) ? ' hidden' : ''}>
        <button class="mt-thumb" data-mt-seek="${c.at_ms}" title="Перемотать к вставке">${thumb}</button>
        <div class="mt-info">
          <div class="title">${it.marker ? '№' + esc(it.marker) + ' · ' : ''}<button class="mt-tc" data-mt-seek="${c.at_ms}">${tc(c.at_ms)}</button> · ${sec(c.dur_ms)}${c.layout === 'full' ? ' · без ведущего' : ''}</div>
          <div class="meta">${can ? `<button class="mt-badge" data-mt="badge" title="Поправить подпись на кадре">${label}</button>` : label}${rep ? ' → <b>' + esc(rep) + '</b>' : it.replaced && !ed[it.i] ? ' · заменена' : it.edited && !ed[it.i] ? ' · правлена' : ''}${c.remove ? ' · <b>уберу</b>' : ''}${unsure ? ' · <span class="warntxt">проверь место</span>' : ''}</div>
          ${doubtHTML(it)}
        </div>
        ${can ? `<div class="mt-act">
          <button class="btn small" data-mt="earlier" title="На секунду раньше">−1 с</button><button class="btn small" data-mt="later" title="На секунду позже">+1 с</button>
          <button class="btn small" data-mt="shorter" title="На секунду короче">короче</button><button class="btn small" data-mt="longer" title="На секунду длиннее">длиннее</button>
          <button class="btn small" data-mt="pip" title="Ведущий в углу поверх вставки">${c.layout === 'full' ? 'ведущий: нет' : 'ведущий: в углу'}</button>
          <button class="btn small" data-mt="replace">Заменить</button>
          <button class="btn small${c.remove ? '' : ' danger'}" data-mt="remove">${c.remove ? 'Вернуть' : 'Убрать'}</button></div>
        <div class="mt-rep" hidden>
          <label class="mt-field">Подпись на кадре<input class="input" data-mt-badge maxlength="90" value="${esc(badge)}"
            placeholder="${c.replace && c.replace.url ? 'подпись со скрина: ' + esc(host(c.replace.url)) : 'без подписи'}"></label>
          <div class="mt-rep-row">
            <input class="input" data-mt-url placeholder="Ссылка на страницу — сделаю её скрин" value="${esc(c.replace && c.replace.url || '')}">
            <button class="btn small" data-mt="rep-url">Скрин страницы</button>
            <label class="btn small">Свой файл<input type="file" data-mt-file hidden accept="image/png,image/jpeg,image/webp,video/mp4,video/quicktime,video/webm"></label>
            ${c.replace ? '<button class="btn small" data-mt="rep-undo">Не заменять</button>' : ''}</div></div>` : ''}
      </li>`;
    };
    const changes = () => Object.entries(ed).map(([i, x]) => (x.remove ? { i: Number(i), remove: true } : { i: Number(i), ...x }));
    const head = running ? `<div class="note">Пересобираю${job.revert ? ' как было' : job.only_shorts ? ` шортсы с исправленными субтитрами (${job.changes || 0})` : ` с правками (${job.changes || 0})`} — начато ${dt(job.at)}. ${job.only_shorts ? 'Шортсы заменятся сами' : 'Видео заменится само'}, итог придёт в Telegram.</div>`
      : !can ? `<div class="note">${esc(d.reason)}</div>`
      : job.status === 'error' ? `<div class="note warnnote">${job.partial ? 'Видео пересобрано, но шортсы или обложка могли остаться старыми' : 'Последняя пересборка не удалась'}: ${esc(job.error || '')}.${job.partial ? '' : ' Прежний вариант на месте.'}</div>`
      : `<div class="faint mt-help">Нажми на картинку или время — видео перемотается к вставке. Поставь видео на паузу на неудачной вставке — под плеером появится «Поправить». Правки копятся, пересборка одна на все.${job.status === 'done' ? ` Последняя пересборка: ${dt(job.done_at)}${job.chunks_note ? ' — ' + esc(job.chunks_note) : ''}.` : ''}</div>`;
    const subsOn = can && d.subs && (d.subs.shorts || d.subs.srt);
    b.innerHTML = `${head}
      ${subsOn ? `<div class="mt-subs">
        <div class="mt-subs-h">Исправить слово в субтитрах <span class="faint">${d.subs.shorts ? 'шортсов (они вшиты в видео) и выпуска' : 'выпуска'}</span></div>
        <div class="mt-subs-f"><input class="input" data-mt-sf maxlength="60" placeholder="Как сейчас: Ефримов">
          <span class="mt-arrow" aria-hidden="true">→</span>
          <input class="input" data-mt-st maxlength="60" placeholder="Как надо: Ефремов">
          <button class="btn small" data-mt-sfind>Найти</button></div>
        <div class="mt-subs-res" hidden></div><ul class="mt-subs-list"></ul></div>` : ''}
      ${nDoubt ? `<div class="mt-filter"><div class="seg"><button data-mt-only="1" class="${det._only ? 'on' : ''}">Только сомнительные · <span class="mt-left">${nLeft()}</span> из ${nDoubt}</button>
        <button data-mt-only="0" class="${det._only ? '' : 'on'}">Все вставки · ${(d.inserts || []).length}</button></div>
        <div class="faint">Посмотри место: в порядке — «Норм»; нет — поправь здесь же (убрать, сдвинуть, заменить), пересборка одна на все.</div></div>`
        : dOn && (d.inserts || []).length ? '<div class="faint mt-help">✅ Сомнительных вставок нет — смотреть отдельно нечего.</div>' : ''}
      ${(d.inserts || []).length ? `<ul class="mt-list">${d.inserts.map(row).join('')}</ul>` : '<div class="faint">Вставок в этом монтаже нет.</div>'}
      ${can ? `<div class="mt-foot"><span class="mt-count faint">Правок нет</span>
        <button class="btn" data-mt-reset hidden>Сбросить</button>
        ${d.edited ? '<button class="btn" data-mt-revert>Вернуть как было</button>' : ''}
        <button class="btn primary" data-mt-go disabled>Пересобрать с правками</button></div>` : ''}`;   // текст с «≈ N мин» — foot()
    const list = b.querySelector('.mt-list');
    const subsEd = det._subs;  // исправления субтитров: {from, to}
    const etaMin = () => {  // 15.12: ≈ сколько минут пересборка — заново только куски с правками (d.eta от Студии)
      const ch = changes();
      if (!ch.length) return null;
      const E = d.eta || {}, cm = Math.max(1, E.chunk_ms || 200000);
      const all = Math.max(1, Math.ceil((d.total_ms || 0) / cm));
      let k = all;
      if (E.cache !== false) {
        const z = new Set();
        ch.forEach(x => { z.add(Math.floor(byI[x.i].at_ms / cm)); if (x.at_ms != null) z.add(Math.floor(x.at_ms / cm)); });
        k = Math.min(z.size, all);
      }
      const shots = ch.filter(x => x.replace && x.replace.url).length ? 60 : 0;
      return Math.max(1, Math.round(((E.base_s || 170) + k * (E.per_chunk_s || 150) + shots) / 60));
    };
    const goText = () => { const m = etaMin(); return 'Пересобрать с правками' + (m ? ` · ≈ ${m} мин` : ''); };
    const foot = () => {
      const n = Object.keys(ed).length + subsEd.length;
      const rm = Object.keys(ed).filter(k => ed[k].remove).map(k => String(byI[k].marker || ''));
      det.dispatchEvent(new CustomEvent('mt-edits', { bubbles: true, detail: { n, removed: rm, go: goText() } }));
      const cnt = b.querySelector('.mt-count');
      if (!cnt) return;
      cnt.textContent = n ? `Правок: ${n}` : 'Правок нет';
      const g = b.querySelector('[data-mt-go]');
      g.disabled = !n;
      g.textContent = goText();
      b.querySelector('[data-mt-reset]').hidden = !n;
    };
    const redraw = i => {
      const li = list.querySelector(`.mt-row[data-i="${i}"]`);
      const rep = li && li.querySelector('.mt-rep');
      const open = !!rep && !rep.hidden;
      li.outerHTML = row(byI[i]);
      if (open) list.querySelector(`.mt-row[data-i="${i}"] .mt-rep`).hidden = false;
      foot();
    };
    const setEd = (i, x) => {  // правка, совпадающая с исходным, — не правка
      const it = byI[i];
      if (x.at_ms === it.at_ms) delete x.at_ms;
      if (x.dur_ms === it.dur_ms) delete x.dur_ms;
      if (x.layout === it.layout) delete x.layout;
      if (x.badge !== undefined && x.badge === (it.badge || '') && !x.replace) delete x.badge;
      if (!x.remove) delete x.remove;
      if (Object.keys(x).length) ed[i] = x; else delete ed[i];
    };
    const seek = ms => {
      if (!vid) return;
      vid.currentTime = Math.max(0, Number(ms) / 1000 - 1);
      vid.play().catch(() => {});
      vid.scrollIntoView({ behavior: 'smooth', block: 'center' });
    };
    b.querySelectorAll('[data-mt-only]').forEach(x => x.addEventListener('click', () => {
      det._only = x.dataset.mtOnly === '1';
      b.querySelectorAll('[data-mt-only]').forEach(y => y.classList.toggle('on', y === x));
      list.querySelectorAll('.mt-row').forEach(li => { li.hidden = det._only && !li.classList.contains('doubt'); });
    }));
    if (list) {
      list.addEventListener('click', async ev => {
        const sk = ev.target.closest('[data-mt-seek]');
        if (sk) { seek(sk.dataset.mtSeek); return; }
        const sp = ev.target.closest('[data-mt-span]');
        if (sp) { const c = cur(byI[Number(sp.dataset.mtSpan)]); playSpan(vid, c.at_ms - 2000, c.at_ms + c.dur_ms + 1000); return; }
        const okb = ev.target.closest('[data-mt-ok]');
        if (okb) {
          const it = byI[Number(okb.dataset.mtOk)];
          okb.disabled = true;
          try {
            await doubtOk(id, it.marker, !it.doubt_ok);
            it.doubt_ok = !it.doubt_ok;
            redraw(it.i);
            det.dispatchEvent(new CustomEvent('doubt-ok', { bubbles: true, detail: { marker: String(it.marker), ok: it.doubt_ok } }));
            const l = b.querySelector('.mt-left');
            if (l) l.textContent = nLeft();
          } catch (err) { toast(err.message, true); okb.disabled = false; }
          return;
        }
        const btn = ev.target.closest('[data-mt]');
        if (!btn) return;
        const i = Number(btn.closest('.mt-row').dataset.i);
        const it = byI[i], c = cur(it), x = Object.assign({}, ed[i] || {});
        switch (btn.dataset.mt) {
          case 'earlier': x.at_ms = Math.max(0, c.at_ms - 1000); break;
          case 'later': x.at_ms = Math.min(maxAt(c), c.at_ms + 1000); break;
          case 'shorter': x.dur_ms = Math.max(d.limits.dur_min, c.dur_ms - 1000); break;
          case 'longer': x.dur_ms = Math.min(d.limits.dur_max, c.dur_ms + 1000); break;
          case 'pip': x.layout = c.layout === 'full' ? 'full_pip' : 'full'; break;
          case 'remove': x.remove = !c.remove; break;
          case 'replace': case 'badge': {
            const r = btn.closest('.mt-row').querySelector('.mt-rep');
            r.hidden = btn.dataset.mt === 'replace' ? !r.hidden : false;
            if (!r.hidden) r.querySelector(btn.dataset.mt === 'badge' ? '[data-mt-badge]' : '[data-mt-url]').focus();
            return;
          }
          case 'rep-url': {
            const u = btn.closest('.mt-row').querySelector('[data-mt-url]').value.trim();
            if (!/^https?:\/\//i.test(u)) { toast('Нужна ссылка на страницу — начинается с https://', true); return; }
            x.replace = { url: u };
            break;
          }
          case 'rep-undo': delete x.replace; break;
          default: return;
        }
        setEd(i, x);
        redraw(i);
      });
      list.addEventListener('change', ev => {
        const bd = ev.target.closest('[data-mt-badge]');
        if (bd) {
          const i = Number(bd.closest('.mt-row').dataset.i), x = Object.assign({}, ed[i] || {});
          x.badge = bd.value.replace(/\s+/g, ' ').trim();
          setEd(i, x);
          redraw(i);
          return;
        }
        const inp = ev.target.closest('[data-mt-file]');
        if (!inp || !inp.files || !inp.files[0]) return;
        const f = inp.files[0], i = Number(inp.closest('.mt-row').dataset.i);
        if (f.size > d.limits.upload_mb * 1048576) { toast(`Файл больше ${d.limits.upload_mb} МБ — возьми поменьше`, true); return; }
        const ext = (f.name.split('.').pop() || '').toLowerCase();
        const rd = new FileReader();
        rd.onload = () => { const x = Object.assign({}, ed[i] || {}); x.replace = { b64: String(rd.result), ext, fname: f.name }; setEd(i, x); redraw(i); };
        rd.onerror = () => toast('Файл не прочитался', true);
        rd.readAsDataURL(f);
      });
    }
    const sb = b.querySelector('.mt-subs');
    if (sb) {
      const sf = sb.querySelector('[data-mt-sf]'), st = sb.querySelector('[data-mt-st]'), res = sb.querySelector('.mt-subs-res');
      const ul = sb.querySelector('.mt-subs-list');
      const chips = () => {
        ul.innerHTML = subsEd.map((x, k) => `<li><b>${esc(x.from)}</b> → ${x.to ? `<b>${esc(x.to)}</b>` : 'убрать'}
          <button class="btn small" data-mt-sdel="${k}">Не исправлять</button></li>`).join('');
        foot();
      };
      let found = null;
      const find = async () => {
        const q = sf.value.replace(/\s+/g, ' ').trim();
        if (!q) { sf.focus(); return; }
        res.hidden = false;
        res.innerHTML = '<span class="faint">Ищу…</span>';
        try { found = await api('/api/episodes/' + encodeURIComponent(id) + '/montage/subs?q=' + encodeURIComponent(q)); }
        catch (err) { res.innerHTML = `<span class="warntxt">${esc(err.message)}</span>`; return; }
        const to = st.value.replace(/\s+/g, ' ').trim();
        if (!found.total) { res.innerHTML = `Не нашёл «${esc(found.q)}». Проверь, как слово написано в субтитрах.`; return; }
        res.innerHTML = `<div>Нашёл: ${found.total}</div><ul>
          ${(found.shorts || []).map(x => `<li>шортс «${esc(x.title)}» — ${x.n}: <span class="faint">${esc(x.example)}</span></li>`).join('')}
          ${found.srt ? `<li>субтитры выпуска — ${found.srt}${found.srt_examples.length ? `: <span class="faint">${esc(found.srt_examples[0])}</span>` : ''}</li>` : ''}</ul>
          <button class="btn small primary" data-mt-sadd>${to ? `Заменить на «${esc(to)}»` : 'Убрать это слово'}</button>`;
      };
      sb.addEventListener('keydown', ev => { if (ev.key === 'Enter' && ev.target.matches('input')) { ev.preventDefault(); find(); } });
      sb.addEventListener('input', ev => { if (ev.target === sf) { found = null; res.hidden = true; } });
      sb.addEventListener('click', ev => {
        if (ev.target.closest('[data-mt-sfind]')) { find(); return; }
        if (ev.target.closest('[data-mt-sadd]') && found) {
          const x = { from: found.q, to: st.value.replace(/\s+/g, ' ').trim() };
          const k = subsEd.findIndex(y => y.from.toLowerCase() === x.from.toLowerCase());
          if (k >= 0) subsEd[k] = x; else subsEd.push(x);
          sf.value = ''; st.value = ''; res.hidden = true; found = null;
          chips();
          return;
        }
        const del = ev.target.closest('[data-mt-sdel]');
        if (del) { subsEd.splice(Number(del.dataset.mtSdel), 1); chips(); }
      });
      sb.chips = chips;
    }
    const go = b.querySelector('[data-mt-go]');
    if (go) go.addEventListener('click', async () => {
      const ch = changes();
      if (!ch.length && !subsEd.length) return;
      const shots = ch.filter(x => x.replace && x.replace.url).length;
      const ask = !ch.length ? `Пересобрать шортсы с исправленными субтитрами (${subsEd.length})?\nВидео выпуска останется как есть, итог придёт в Telegram.`
        : `Пересобрать выпуск с правками (${ch.length + subsEd.length})?${shots ? `\nСначала сделаю скрины страниц (${shots}) — это до минуты.` : ''}\n` +
          `Займёт примерно ${etaMin()} мин: заново соберу только куски с правками, остальное возьму готовым.\nВидео заменится, когда сервер закончит, — итог придёт в Telegram.`;
      if (!confirm(ask)) return;
      go.disabled = true;
      go.textContent = shots ? 'Делаю скрины…' : 'Отправляю…';
      try {
        await api('/api/episodes/' + encodeURIComponent(id) + '/montage', { body: { subs: subsEd,
          changes: ch.map(x => (x.replace ? { ...x, replace: { url: x.replace.url, b64: x.replace.b64, ext: x.replace.ext } } : x)) } });
        toast('Пересобираю — итог придёт в Telegram');
        openEpisode(id);
      } catch (err) { toast(err.message, true); go.disabled = false; go.textContent = goText(); }
    });
    det._mt = {
      toggleRemove: i => {
        const x = Object.assign({}, ed[i] || {});
        x.remove = !cur(byI[i]).remove;
        setEd(i, x);
        if (list && list.querySelector(`.mt-row[data-i="${i}"]`)) redraw(i); else foot();
        return !!(ed[i] && ed[i].remove);
      },
      go: () => { if (go && !go.disabled) go.click(); },
    };
    if (sb && subsEd.length) sb.chips(); else foot();
    const reset = b.querySelector('[data-mt-reset]');
    if (reset) reset.addEventListener('click', () => {
      Object.keys(ed).forEach(k => delete ed[k]);
      subsEd.length = 0;
      if (list) list.innerHTML = d.inserts.map(row).join('');
      if (sb) sb.chips(); else foot();
    });
    const back = b.querySelector('[data-mt-revert]');
    if (back) back.addEventListener('click', async () => {
      if (!confirm('Вернуть выпуск как был собран автоматически? Все правки монтажного стола пропадут, выпуск пересоберётся.')) return;
      back.disabled = true;
      try { await api('/api/episodes/' + encodeURIComponent(id) + '/montage/revert', { body: {} }); toast('Возвращаю как было — итог придёт в Telegram'); openEpisode(id); }
      catch (err) { toast(err.message, true); back.disabled = false; }
    });
    if (running) {  // пока сервер собирает — раз в 15 секунд проверяем, не готово ли
      const t = setInterval(async () => {
        if (!document.body.contains(det)) { clearInterval(t); return; }
        try {
          const n = await api('/api/episodes/' + encodeURIComponent(id) + '/montage');
          if (!(n.status === 'rendering' && n.job && n.job.status === 'running')) { clearInterval(t); openEpisode(id); }
        } catch (x) { /* сеть моргнула — спросим ещё раз */ }
      }, 15000);
    }
  }

  // где выпуск сейчас: Сценарий → Запись → Монтаж → Проверка → Эфир (время — из учёта этапов в базе)
  const STEPS = [['Сценарий', ['script_ready', 'inserts_ready']], ['Запись', ['recording']], ['Монтаж', ['preview_ready', 'partial']],
    ['Проверка', ['publish_requested']], ['Эфир', ['published']]];
  function stepperHTML(e) {
    const st = e.status;
    if (['superseded', 'cancelled'].includes(st)) return '';
    const seen = {};
    ((e.report || {}).steps || []).forEach(x => { if (!seen[x.status]) seen[x.status] = x.at; });
    const isScript = e.kind === 'script';
    let cur;
    if (isScript) cur = st === 'used' ? 2 : 1;
    else if (['recording', 'rendering', 'redo'].includes(st)) cur = 2;
    else if (['preview_ready', 'partial'].includes(st)) cur = 3;
    else if (['publish_requested', 'publishing'].includes(st)) cur = 4;
    else if (st === 'published') cur = 5;
    else if (st === 'error') cur = seen.publish_requested ? 4 : 2;
    else cur = 2;
    const hint = { 1: 'ждёт записи', 2: isScript ? 'записан' : 'сервер собирает', 3: 'посмотри и реши', 4: st === 'error' ? 'не вышло' : 'уходит на площадки' };
    return `<ol class="stepper">${STEPS.map(([t, codes], i) => {
      const at = codes.map(c => seen[c]).find(Boolean);
      let cls = i < cur ? 'done' : i === cur ? 'now' : '';
      if (i === cur && st === 'error') cls = 'err';
      if (isScript && i >= 2) cls = '';
      const sub = i === 0 && !isScript && !e.script_id ? 'своё видео' : at && cls === 'done' ? dt(at) : cls === 'now' || cls === 'err' ? (hint[i] || '') : '';
      return `<li class="${cls}"><i></i><b>${t}</b><span>${esc(sub)}</span></li>`;
    }).join('')}</ol>`;
  }

  // «Переделать неудавшиеся вставки»: К4 заново делает только вставки без файла (остальные не трогает).
  // Что не встало по другой причине (фраза не нашлась в записи, файла тогда не было) — ставит «Пересобрать».
  const markList = a => a.slice(0, 14).join(', ') + (a.length > 14 ? '…' : '');
  function insRedoHTML(ir) {
    if (!ir) return '';
    const n = (ir.failed || []).length, out = [];
    if (ir.running) {
      const k = (ir.running.markers || []).length;
      out.push(`<div class="note">Переделываю ${k} ${plural(k, 'вставку', 'вставки', 'вставок')} (с ${dt(ir.running.at)}) — обычно 2–10 минут.
        Итог придёт в Telegram и появится здесь. <button class="btn small" data-ins-reload>Обновить</button></div>`);
    } else if (n) {
      out.push(`<div class="note warnnote">Не получились вставки: ${n} (№ ${esc(markList(ir.failed))}).
        ${ir.stale ? '<div class="faint">Прошлая переделка не дошла до конца — можно запустить ещё раз.</div>' : ''}
        <div style="margin-top:8px">${ir.can ? `<button class="btn small primary" data-ins-redo>${I.refresh}Переделать неудавшиеся вставки (${n})</button>
          <span class="faint">остальные вставки не тронет</span>` : '<span class="faint">переделать можно, когда выпуск выйдет из работы</span>'}</div></div>`);
    }
    if (ir.last && !ir.running) {
      const ok = ir.last.ok ?? 0, k = ir.last.n ?? (ir.last.markers || []).length;
      out.push(`<div class="note">Переделка вставок ${dt(ir.last.at)}: получилось ${ok} из ${k}.${ir.has_video && ok ? ' В ролик они встанут после «Пересобрать».' : ''}</div>`);
    }
    if (ir.has_video && (ir.ready_missed || []).length) {
      const k = ir.ready_missed.length;
      out.push(`<div class="note">Ещё ${k} ${plural(k, 'вставка готова', 'вставки готовы', 'вставок готовы')}, но в ролике ${k === 1 ? 'её' : 'их'} нет — при монтаже не было файла
        (№ ${esc(markList(ir.ready_missed))}). Их поставит «Пересобрать».</div>`);
    }
    if (ir.has_video && (ir.phrase_missed || []).length) {
      const k = ir.phrase_missed.length;
      out.push(`<div class="note">${k} ${plural(k, 'вставка не встала', 'вставки не встали', 'вставок не встали')}: фраза не нашлась в записи (№ ${esc(markList(ir.phrase_missed))}).
        Файлы есть — при «Пересобрать» монтаж поставит их по словам ведущего (переключатель «Вставки по смыслу речи» у направления).</div>`);
    }
    return out.length ? `<div class="ins-redo">${out.join('')}</div>` : '';
  }

  // (10.12, Аналитик шаг 2) «Против ровесников»: просмотры в 1 / 3 / 6 / 24 ч и 7 дн против медианы прошлых выпусков того же возраста
  function peersHTML(pr) {
    if (!pr || !pr.platforms || !Object.keys(pr.platforms).length) return '';
    const AG = [['h1', '1 ч'], ['h3', '3 ч'], ['h6', '6 ч'], ['h24', '24 ч'], ['d7', '7 дн']];
    const cell = c => {
      if (!c) return '<span class="faint">—</span>';
      const x = c.ratio == null ? '' : ` <b class="${c.ratio >= 1.8 ? 'oktxt' : c.ratio <= 0.55 ? 'warntxt' : ''}">×${String(c.ratio).replace('.', ',')}</b>`;
      return `<span class="num">${fmtN(Math.round(c.x))}</span>${x}${c.n ? ` <span class="faint">из ${c.n}</span>` : ''}`;
    };
    const rows = Object.values(pr.platforms).map(p => `<dt>${esc(p.label)}</dt><dd>${AG.filter(([k]) => p.ages[k]).map(([k, t]) => `${t}: ${cell(p.ages[k])}`).join(' · ')}</dd>`).join('');
    return `<div class="section-t">Против ровесников</div><dl class="kv">${rows}</dl>
      <div class="faint" style="margin:-4px 0 10px">× — во сколько раз больше медианы прошлых выпусков в том же возрасте («из N» — сколько выпусков в базе; честно — от ${pr.peers_min})</div>`;
  }

  async function openEpisode(id) {
    if (/^auto-\d/.test(id)) { closeDrawer(); if (location.hash !== '#/avto') location.hash = '#/avto'; return; }   // ролик с телефона — на своей странице (02.01, задача 102)
    const d0 = drawer('Выпуск', esc(id), loading());
    let e;
    try { e = await api('/api/episodes/' + encodeURIComponent(id)); } catch (err) { d0.querySelector('.d-b').innerHTML = failBox(err.message); return; }
    if (['preview_ready', 'partial'].includes(e.status)) e.schedule = await api('/api/episodes/' + encodeURIComponent(id) + '/schedule').catch(() => null);
    const hd = d0.querySelector('.d-h h2');
    if (hd && e.title) { hd.textContent = e.title; hd.nextElementSibling && (hd.nextElementSibling.textContent = (e.direction_name ? e.direction_name + ' · ' : '') + id); }
    if (REVIEW_ST.includes(e.status)) navSeen('review', e.id);
    else if (SCRIPT_ST.includes(e.status)) navSeen('script', e.id);
    const sc = e.script;
    const fails = (e.inserts || []).filter(i => i.status !== 'ok');
    const v = e.video;
    const soc = (v && v.social) || {};
    const socLink = (k, t) => soc[k] && soc[k].ok && soc[k].url ? `<a class="btn" href="${esc(soc[k].url)}" target="_blank" rel="noopener">${t}</a>` : '';
    const socErr = [['facebook', 'Facebook'], ['threads', 'Threads']].filter(([k]) => soc[k] && !soc[k].ok).map(([k, t]) => `${t}: ${esc(soc[k].error)}`);
    // (22.12, задача 74) короткий: свои тексты («📋 Тексты») и своя публикация (КН4 — YouTube Shorts, Facebook, Telegram); кнопки длинных ему не подходят
    const short9 = e.mode === 'vrec';
    const newPub = !!(e.pub && e.pub.texts) && !short9;  // есть тексты публикации — публикуем кнопками у площадок
    const acts = (e.actions || []).filter(a => EP_ACT[a] && !(newPub && a === 'publish'));
    const rev = v && v.rev ? '?v=' + v.rev : '';  // метка пересборки с монтажного стола
    // «Опубликовать везде» (04.12): одна кнопка под видео — YouTube, потом Facebook, Threads, Instagram, Telegram (что подключено)
    const pa = (newPub && e.pub.all) || null, paLeft = (pa && pa.left) || [];
    const PLN = { youtube: 'YouTube', facebook: 'Facebook', threads: 'Threads', instagram: 'Instagram', telegram: 'Telegram' };
    const paOn = v && pa && paLeft.length && !pa.busy && ((e.actions || []).includes('publish') || e.youtube_id);
    const paAsk = paOn ? stopAsk((v.file_check || {}).stop) + (paLeft.includes('youtube')
      ? `Опубликовать везде: ${paLeft.map(k => PLN[k]).join(', ')}?\nСначала YouTube (доступ — как в направлении), сразу после него остальное — для всех. Итог придёт в Telegram.`
      : `Опубликовать: ${paLeft.map(k => PLN[k]).join(', ')}?\nВыйдет сразу, для всех. Итог придёт в Telegram.`) : '';
    const paAll = paOn && paLeft.length === (pa.targets || []).length;   // ещё ничего не вышло — «везде», иначе «остальное»
    const paHTML = paOn ? `<div class="pub-all"><button class="btn primary pub-all-btn" data-pub-all data-ask="${esc(paAsk)}">🚀 ${paAll ? 'Опубликовать везде' : 'Опубликовать остальное'}</button>
      <span class="faint">${(pa.targets || []).map(k => paLeft.includes(k) ? PLN[k] : PLN[k] + ' ✓').join(' → ')}</span></div>` : '';
    const mj = (e.meta && e.meta.montage_job) || {};
    const fck = (v && v.file_check) || {};
    const review = v ? [
      ...(fck.stop || []).map(x => `<li><span class="dot err"></span><div class="grow"><div class="title">Файл: ${esc(x)}</div>
        <div class="meta">проверка готового файла — по расписанию не выйдет; посмотри ролик: в порядке — «Опубликовать», нет — «Пересобрать»</div></div></li>`),
      ...(fck.warn || []).map(x => `<li><span class="dot warn"></span><div class="grow"><div class="title">Файл: ${esc(x)}</div>
        <div class="meta">проверка готового файла — посмотри это место</div></div></li>`),
      ...(v.doubts ? [] : v.review || []).map(x => `<li><button class="btn small" data-seek="${x.at_ms || 0}">${tc(x.at_ms)}</button><div class="grow">
        <div class="title">Вставка ${esc(x.marker)} — проверь место</div><div class="meta">уверенность ${Math.round((x.conf || 0) * 100)}%</div></div>
        <button class="btn small" data-mt-fixm="${esc(x.marker)}" data-ms="${x.at_ms || 0}">Поправить</button></li>`),
      ...(v.missed || []).map(x => `<li><span class="dot err"></span><div class="grow"><div class="title">Вставка ${esc(x.marker)} не встала</div>
        <div class="meta">${esc(x.why)}</div></div></li>`)] : [];
    const dbt = v && v.doubts;  // экран сомнительных вставок (fx_doubts); null — выключен
    const canFix = ['preview_ready', 'partial'].includes(e.status);   // 15.12: «Убрать» — пока выпуск не ушёл на публикацию
    const dbtRow = x => `<li class="dbt-row${x.ok ? ' seen' : ''}${x.rm ? ' rm' : ''}" data-dbt="${esc(x.marker)}"><button class="btn small" data-dbt-span="${x.at_ms}" data-dur="${x.dur_ms}">▶ ${tc(x.at_ms)}</button>
        <div class="grow"><div class="title">Вставка №${esc(x.marker)}${x.rm ? ' · <b class="warntxt">уберу</b>' : x.ok ? ' · <span class="oktxt">посмотрел ✓</span>' : ''}</div>${x.why.map(w => `<div class="meta">${esc(w)}</div>`).join('')}</div>
        <div class="dbt-act">${x.rm ? '' : `<button class="btn small${x.ok ? '' : ' primary'}" data-dbt-ok>${x.ok ? 'Вернуть' : 'Норм'}</button>`}
        ${canFix ? `<button class="btn small${x.rm ? '' : ' danger'}" data-dbt-rm>${x.rm ? 'Не убирать' : 'Убрать'}</button>` : ''}
        <button class="btn small" data-mt-fixm="${esc(x.marker)}" data-ms="${x.at_ms}">Поправить</button></div></li>`;
    const dbtHTML = dbt && dbt.items.length ? `<div class="section-t" id="ep-doubts">Сомнительные вставки · <span data-dbt-left>${dbt.left}</span> из ${dbt.items.length}</div>
      <div class="faint" style="margin-bottom:8px">Смотреть весь ролик не нужно — только эти места. «▶» — видео с 2 секунд до вставки, само встанет на паузу. В порядке — «Норм»; лишняя — «Убрать»; не на месте — «Поправить» (сдвинуть, заменить). Пересборка одна на все правки.</div>
      <div class="card"><ul class="rows">${dbt.items.map(dbtRow).join('')}</ul>
        <div class="dbt-go" hidden><span class="faint" data-dbt-gotxt></span><button class="btn primary" data-dbt-go>Пересобрать с правками</button></div></div>`
      : dbt ? '<div class="note okn" style="margin:10px 0">✅ Сомнительных вставок нет — проверка мест и кадров замечаний не оставила.</div>' : '';
    const pubShortHTML = `<div class="section-t">Публикация</div><div class="note">${['published', 'partial'].includes(e.status) ? '' : 'Кнопка «Опубликовать везде» выше отправит ролик на YouTube Shorts, в Facebook Reels и в Telegram — с подписью и хэштегами из «Текстов». '}
      На YouTube ролик загружается закрытым — открой его в Творческой студии, как длинный.</div>
      <div class="actions" style="margin:10px 0"><button class="btn" data-tx="${esc(e.id)}" aria-expanded="false">Тексты под площадки</button></div><div class="sh-tx" data-txbox="${esc(e.id)}" hidden></div>`;
    const body = `
      <div data-live-for="${esc(e.id)}"></div>
      ${stepperHTML(e)}
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:14px">${epTags(e)}</div>
      ${v ? `<video class="ep-video" controls preload="metadata" playsinline poster="${esc(v.thumb_url + rev)}" src="${esc(v.final_url + rev)}"></video>` : ''}
      ${paHTML}
      <div class="actions" style="margin:12px 0 6px">
        ${acts.map(a => `<button class="btn ${EP_ACT[a].tone}" data-act="${a}">${short9 && a === 'publish' ? (e.status === 'partial' ? 'Опубликовать остальное' : '🚀 Опубликовать везде') : EP_ACT[a].label}</button>`).join('')}
        ${v ? `<a class="btn" href="${esc(v.final_url)}" target="_blank" rel="noopener">Открыть видео</a>`
          : e.preview_url ? `<a class="btn primary" href="${esc(e.preview_url)}" target="_blank" rel="noopener">Смотреть превью</a>` : ''}
        ${e.youtube_url ? `<a class="btn" href="${esc(e.youtube_url)}" target="_blank" rel="noopener">YouTube</a>` : ''}
        ${socLink('facebook', 'Facebook')}${socLink('threads', 'Threads')}
        ${!newPub && (e.social_todo || []).length && !socErr.length ? `<button class="btn" data-social>В ${e.social_todo.map(k =>
          ({ facebook: 'Facebook', threads: 'Threads', telegram: 'Telegram' })[k] || k).join(' и ')}</button>` : ''}
        ${e.kind === 'script' ? `<a class="btn" href="#/prompter/view?s=${encodeURIComponent(e.id)}">Открыть в суфлёре</a>` : ''}
        ${EP_BUSY.includes(e.status) ? '' : `<button class="btn danger" data-delep>${I.trash}Удалить</button>`}
      </div>
      ${insRedoHTML(e.inserts_redo)}
      ${e.status === 'publish_requested' ? `<div class="note">Публикация начнётся в течение минуты — итог придёт в Telegram и появится здесь.</div>` : ''}
      ${peersHTML(e.peers)}
      ${soc.pending ? `<div class="note">Соцсети публикуются в фоне — длинное видео в Facebook грузится несколько минут, итог придёт в Telegram.</div>` : ''}
      ${!newPub && socErr.length && !soc.pending ? `<div class="note warnnote">Не опубликовано — ${socErr.join(' · ')}.
        <div style="margin-top:8px"><button class="btn small" data-social>Повторить Facebook и Threads</button> <span class="faint">уже выложенное второй раз не пойдёт</span></div></div>` : ''}
      ${v ? `
        ${dbtHTML}
        ${review.length ? `<div class="section-t">Проверь перед публикацией</div><div class="card"><ul class="rows">${review.join('')}</ul></div>` : ''}
        ${(v.shorts || []).length ? `<div class="section-t">Шортсы · ${v.shorts.length}</div><div class="ep-shorts">${v.shorts.map(s => `<figure>
          <video controls preload="none" playsinline src="${esc(s.url + rev)}"></video><figcaption>${esc(s.title)}</figcaption></figure>`).join('')}</div>` : ''}
        ${short9 ? `<div class="section-t">Монтажный стол</div><a class="btn" href="#/shorts?tab=desk&ep=${encodeURIComponent(e.id)}">🎛 Открыть стол коротких</a>` : `<details class="mt"${mj.status === 'running' && e.status === 'rendering' ? ' open' : ''}><summary class="section-t">Монтажный стол
          ${mj.status === 'running' && e.status === 'rendering' ? '<span class="mt-sum">пересобираю…</span>'
            : mj.status === 'error' ? `<span class="mt-sum warntxt">${mj.partial ? 'пересобрано не до конца' : 'последняя пересборка не удалась'}</span>`
            : '<span class="mt-sum">поправить вставки без пересъёмки</span>'}</summary>
          <div class="mt-b"><div class="faint">Загружаю вставки…</div></div></details>`}
        ${short9 ? pubShortHTML : pubSection(e)}
        <div class="section-t">Монтаж</div><dl class="kv">
          <dt>Вставки</dt><dd>${v.inserts_placed ?? '—'}${(v.missed || []).length ? ` · не встали: ${v.missed.length}` : ''}</dd>
          <dt>Вырезано пауз и дублей</dt><dd>${v.cuts ?? 0}${v.cut_ms ? ` · ${tc(v.cut_ms)}` : ''}</dd>
          <dt>Субтитры</dt><dd><a href="${esc(v.subs_url)}" target="_blank" rel="noopener">subs.srt</a></dd></dl>
        ${v.chapters_text ? `<div class="section-t">Главы для описания</div><pre class="json">${esc(v.chapters_text)}</pre>` : ''}` : ''}
      ${v || short9 ? '' : pubSection(e)}
      ${reportSection(e.report)}
      <div class="section-t">Главное</div>
      <dl class="kv"><dt>Создан</dt><dd>${dt(e.created_at)}</dd><dt>Обновлён</dt><dd>${dt(e.updated_at)}</dd>
        ${e.script_id ? `<dt>Сценарий</dt><dd class="mono">${esc(e.script_id)}</dd>` : ''}
        <dt>Вставки</dt><dd>${e.inserts_total ? `${e.inserts_ok} из ${e.inserts_total}` : '—'}</dd>
        <dt>Стоимость (Claude)</dt><dd class="num">${money(e.cost_usd, 3)}</dd></dl>
      ${sc ? `<div class="section-t">Сценарий</div><dl class="kv"><dt>Заголовок</dt><dd>${esc(sc.yt_title || sc.title || '—')}</dd>
        <dt>Части / главы</dt><dd>${sc.segments} / ${sc.chapters}</dd><dt>Факты</dt><dd>${sc.claims}</dd><dt>Источники</dt><dd>${sc.sources}</dd><dt>Шортсы</dt><dd>${sc.shorts}</dd></dl>` : ''}
      ${memorySection(e.memory)}
      ${(e.inserts || []).length ? `<div class="section-t">Вставки${fails.length ? ` · не получилось: ${fails.length}` : ''}</div>
        <div class="card"><ul class="rows">${e.inserts.map(i => `<li><span class="dot ${i.status === 'ok' ? 'ok' : 'err'}"></span><div class="grow">
          <div class="title">${esc(i.marker)} · ${esc(INS_KIND[i.kind] || i.kind)}</div><div class="meta">${esc(i.query || i.source || '')}</div>
          ${i.note ? `<div class="${i.status === 'ok' ? 'meta' : 'errtxt'}">${esc(i.note)}</div>` : ''}</div></li>`).join('')}</ul></div>` : ''}
      ${(e.costs || []).length ? `<div class="section-t">Вызовы Claude</div><div class="card scroll-x"><table class="table"><tr><th>Шаг</th><th>Модель</th><th class="r">Токены</th><th class="r">$</th></tr>
        ${e.costs.map(c => `<tr><td>${esc(c.node)}<div class="faint">${esc(c.workflow_name || '')}</div></td><td class="mono">${esc(c.model)}</td>
          <td class="r num">${(c.input_tokens || 0).toLocaleString('ru-RU')} / ${(c.output_tokens || 0).toLocaleString('ru-RU')}</td><td class="r num">${money(c.usd, 3)}</td></tr>`).join('')}</table></div>` : ''}
      <details class="ep-raw"><summary class="section-t">Данные монтажа (для разбора)</summary><pre class="json">${esc(JSON.stringify(e.meta || {}, null, 2))}</pre></details>`;
    const box = d0.querySelector('.d-b');
    box.innerHTML = body;
    liveMount(box);
    const vid = box.querySelector('.ep-video');
    box.querySelectorAll('[data-seek]').forEach(b => b.addEventListener('click', () => {
      if (!vid) return;
      vid.currentTime = Math.max(0, Number(b.dataset.seek) / 1000 - 2);
      vid.play().catch(() => {});
      vid.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }));
    bindPub(box, e, id);
    if (short9) bindShActs(box);
    const mt = bindMontage(box, id, vid);
    box.querySelectorAll('[data-mt-fixm]').forEach(b => { if (!b.closest('.dbt-row')) b.addEventListener('click', () => mt && mt.focus(b.dataset.mtFixm, Number(b.dataset.ms))); });
    const dbtList = box.querySelector('#ep-doubts') && box.querySelector('#ep-doubts').nextElementSibling.nextElementSibling;
    if (dbtList) box.addEventListener('doubt-ok', ev => {  // «Норм» нажали в монтажном столе — обновить список в карточке
      const x = dbt.items.find(y => y.marker === ev.detail.marker), li = x && dbtList.querySelector(`.dbt-row[data-dbt="${CSS.escape(x.marker)}"]`);
      if (!li) return;
      x.ok = ev.detail.ok;
      dbt.left = dbt.items.filter(y => !y.ok).length;
      li.outerHTML = dbtRow(x);
      box.querySelector('[data-dbt-left]').textContent = dbt.left;
    });
    const dbtGo = box.querySelector('.dbt-go');
    if (dbtList) box.addEventListener('mt-edits', ev => {  // 15.12: правки стола → «уберу» в списке и полоса «Пересобрать» под ним
      const rm = ev.detail.removed || [];
      dbt.items.forEach(x => {
        const v_ = rm.includes(String(x.marker));
        if (!!x.rm === v_) return;
        x.rm = v_;
        const li = dbtList.querySelector(`.dbt-row[data-dbt="${CSS.escape(x.marker)}"]`);
        if (li) li.outerHTML = dbtRow(x);
      });
      if (!dbtGo) return;
      dbtGo.hidden = !ev.detail.n;
      const mk = rm.filter(Boolean);
      dbtGo.querySelector('[data-dbt-gotxt]').textContent = mk.length
        ? `Уберу ${mk.map(m => '№' + m).join(', ')}${ev.detail.n > mk.length ? ` и ещё правок: ${ev.detail.n - mk.length}` : ''}`
        : `Правок: ${ev.detail.n}`;
      dbtGo.querySelector('[data-dbt-go]').textContent = ev.detail.go;
    });
    if (dbtGo) dbtGo.querySelector('[data-dbt-go]').addEventListener('click', () => { if (mt) mt.go(); });
    if (dbtList) dbtList.addEventListener('click', async ev => {
      const rmb = ev.target.closest('[data-dbt-rm]');
      if (rmb) {
        if (!mt) return;
        rmb.disabled = true;
        await mt.toggleRemove(rmb.closest('.dbt-row').dataset.dbt);
        rmb.disabled = false;
        return;
      }
      const sp = ev.target.closest('[data-dbt-span]');
      if (sp) { const at = Number(sp.dataset.dbtSpan); playSpan(vid, at - 2000, at + Number(sp.dataset.dur || 6000) + 1000); return; }
      const fx = ev.target.closest('[data-mt-fixm]');
      if (fx) { if (mt) mt.focus(fx.dataset.mtFixm, Number(fx.dataset.ms)); return; }
      const okb = ev.target.closest('[data-dbt-ok]');
      if (!okb) return;
      const li = okb.closest('.dbt-row'), x = dbt.items.find(y => y.marker === li.dataset.dbt);
      okb.disabled = true;
      try {
        await doubtOk(id, x.marker, !x.ok);
        x.ok = !x.ok;
        dbt.left = dbt.items.filter(y => !y.ok).length;
        li.outerHTML = dbtRow(x);
        box.querySelector('[data-dbt-left]').textContent = dbt.left;
        if (mt) mt.reload();
      } catch (err) { toast(err.message, true); okb.disabled = false; }
    });
    const irBtn = box.querySelector('[data-ins-redo]');
    if (irBtn) irBtn.addEventListener('click', async () => {
      const ir = e.inserts_redo || {}, k = (ir.failed || []).length;
      if (!confirm(`Переделать ${k} ${plural(k, 'вставку', 'вставки', 'вставок')} (№ ${markList(ir.failed || [])})?\n` +
        'Остальные вставки не изменятся. Обычно это 2–10 минут, итог придёт в Telegram.' +
        (ir.has_video ? '\nВ готовый ролик новые вставки встанут после «Пересобрать».' : ''))) return;
      irBtn.disabled = true;
      try {
        await api('/api/episodes/' + encodeURIComponent(id) + '/inserts/redo', { body: {} });
        toast('Переделываю вставки — итог придёт в Telegram'); openEpisode(id);
      } catch (err) { toast(err.message, true); irBtn.disabled = false; }
    });
    const irRe = box.querySelector('[data-ins-reload]');
    if (irRe) irRe.addEventListener('click', () => openEpisode(id));
    const socBtn = box.querySelector('[data-social]');
    if (socBtn) socBtn.addEventListener('click', async () => {
      socBtn.disabled = true;
      try {
        await api('/api/episodes/' + encodeURIComponent(id) + '/social', { body: {} });
        toast('Поставил в очередь — итог придёт в Telegram'); openEpisode(id);
      } catch (err) { toast(err.message, true); socBtn.disabled = false; }
    });
    const delBtn = box.querySelector('[data-delep]');
    if (delBtn) delBtn.addEventListener('click', async () => {
      if (!await deleteEpisode(e.id, e.title, e.kind === 'script')) return;
      if (location.hash.startsWith('#/episodes') || location.hash === '#/' || location.hash === '' || location.hash.startsWith('#/prompter')) route(); else closeDrawer();
    });
    box.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', async () => {
      const a = EP_ACT[b.dataset.act];
      const askShort = short9 && b.dataset.act === 'publish' && stopAsk(((v || {}).file_check || {}).stop) + shAsk(shTo().join(', '));
      if (!confirm(e.kind === 'script' && a.askScript ? a.askScript : askShort || a.ask)) return;
      box.querySelectorAll('[data-act]').forEach(x => { x.disabled = true; });
      try {
        await api('/api/episodes/' + encodeURIComponent(id) + '/action', { body: { action: b.dataset.act } });
        toast(a.done);
        // перерисовать список (route сам закрывает выдвижную панель), затем открыть выпуск с новым статусом
        if (location.hash.startsWith('#/episodes') || location.hash === '#/' || location.hash === '') route(); else closeDrawer();
        openEpisode(id);
      } catch (err) {
        toast(err.message, true);
        box.querySelectorAll('[data-act]').forEach(x => { x.disabled = false; });
      }
    }));
  }

  // ---------- Подключения ----------
  // Каналы и аккаунты, куда публикует конвейер. YouTube входит через n8n (Credentials) — Студия секретов не видит.
  // Facebook и Threads подключаются здесь же кнопкой (вход Meta): ключи доступа Студия хранит зашифрованными и не показывает.
  const PLAT_ICON = { youtube: () => I.yt, facebook: () => I.fb, threads: () => I.threads, instagram: () => I.instagram, telegram: () => I.tg };
  // Telegram-канал: бот — администратор канала; токен вписывается только сюда
  const HOWTO_TG = ['В Telegram открой @BotFather → /mybots → бот конвейера (или новый: /newbot) → «API Token» → скопируй токен.',
    'Открой свой канал → «Управление каналом» → «Администраторы» → «Добавить администратора» → найди бота → оставь право «Публикация сообщений» → «Сохранить».',
    'Здесь нажми «Подключить», вставь токен и адрес канала — Студия проверит, что бот может публиковать.',
    'Токен — как пароль: вписывай только сюда, не в чат. Он хранится зашифрованным и назад не показывается.'];
  // (11.12, «Аналитик» шаг 7) вход Telegram только для статистики канала (MTProto): бот её не видит
  const HOWTO_TGS = ['Открой my.telegram.org (сайт Telegram, на английском) → впиши свой номер в международном виде → «Next».',
    'Код придёт в приложение Telegram (сообщение от «Telegram») → впиши его в поле «Confirmation code» → «Sign In».',
    'Нажми «API development tools». Если приложения ещё нет — заполни «App title» (например Studio), «Short name» (например studiostats, только латиница), «Platform» — «Desktop» → «Create application».',
    'На странице будут «App api_id» (число) и «App api_hash» (32 знака). Скопируй их сюда, впиши свой номер → «Прислать код».',
    'Код придёт в Telegram ещё раз — впиши его здесь → «Войти». Если включён облачный пароль — Студия попросит и его.',
    'Вход только читает статистику твоих каналов. Студия от него ничего не пишет и не публикует; выйти — кнопкой «Выйти» (сеанс исчезнет и в «Устройствах» Telegram).'];
  function tgStatsHtml(s) {
    const L = s.login || {}, st = s.status || {};
    if (L.connected) {
      const u = L.user || {};
      return `<div class="conn-acc"><div class="conn-acc-t"><span class="dot ${st.ok === false ? 'err' : 'ok'}"></span><b>Статистика канала: вход ${esc(u.name || '')}${u.username ? ' @' + esc(u.username) : ''}</b></div>
        <div class="${st.ok === false ? 'conn-warn' : 'faint'}">${esc(st.text || 'первый сбор — в течение минуты после входа, дальше раз в сутки после 05:00')}</div>
        <div class="faint">вход ${when(L.connected_at)}${L.collected_at ? ' · собрано ' + when(L.collected_at) : ''}${s.flag_on ? '' : ' · у этого направления переключатель «Telegram подробно и воронка» выключен'}</div>
        <div class="actions"><button class="btn small" data-tgs-collect>Собрать сейчас</button>${s.here ? '' : `<a class="btn small" href="#/stats?tg=1&dir=${encodeURIComponent(s.dir || '')}">Открыть статистику</a>`}
          <button class="btn small danger" data-tgs-off>Выйти</button></div></div>`;
    }
    const dead = L.dead ? `<div class="conn-warn">${esc(L.dead)}</div>` : '';
    const pend = L.pending ? `<div class="faint">код отправлен на номер …${esc(L.pending_phone_last4 || '')}${L.pending === 'password' ? ' · нужен облачный пароль' : ''}</div>` : '';
    return `<div class="note"><b>Статистика канала (по желанию)</b><div class="faint">Бот видит только просмотры. Пересылки, реакции, рост подписчиков и откуда они пришли — через вход Telegram для статистики. Один раз, на 5 минут.</div>${dead}${pend}
      <div class="actions"><button class="btn small${L.pending ? ' primary' : ''}" data-tgs-login>${L.pending ? 'Ввести код' : 'Войти для статистики'}</button></div></div>`;
  }
  function bindTgStats(root, s, reload) {
    root.querySelectorAll('[data-tgs-collect]').forEach(b => b.addEventListener('click', async () => {
      b.disabled = true;
      try { const r = await api('/api/tgstats/collect', { body: {} }); toast(r.skipped || r.error || 'Собрано', !!(r.skipped || r.error)); reload(); } catch (e) { toast(e.message, true); b.disabled = false; }
    }));
    root.querySelectorAll('[data-tgs-off]').forEach(b => b.addEventListener('click', async () => {
      if (!confirm('Выйти из входа Telegram для статистики? Сеанс закроется, статистика канала перестанет собираться (просмотры со страницы канала останутся).')) return;
      try { await api('/api/tgstats', { method: 'DELETE' }); toast('Вышел'); reload(); } catch (e) { toast(e.message, true); }
    }));
    root.querySelectorAll('[data-tgs-login]').forEach(b => b.addEventListener('click', () => {
      const L = s.login || {};
      const dlg = drawer('Telegram: вход для статистики', 'только чтение статистики твоих каналов', `<div class="conn-form">
          <ol class="conn-steps">${HOWTO_TGS.map(x => `<li>${esc(x)}</li>`).join('')}</ol>
          <div id="tgs-s1"${L.pending ? ' hidden' : ''}>
            <label>App api_id<input class="input" id="tgs-id" inputmode="numeric" autocomplete="off" maxlength="12" value="${esc(L.api_id || '')}" placeholder="число"></label>
            <label>App api_hash<input class="input" id="tgs-hash" type="password" autocomplete="new-password" spellcheck="false" maxlength="40" placeholder="${L.api_id ? 'сохранён — впиши, только если меняешь' : '32 знака'}"></label>
            <label>Номер телефона<input class="input" id="tgs-ph" inputmode="tel" autocomplete="off" maxlength="20" placeholder="+359…"></label>
            <div class="actions"><button class="btn primary" id="tgs-send">Прислать код</button></div></div>
          <div id="tgs-s2"${L.pending ? '' : ' hidden'}>
            <label>Код из Telegram<input class="input" id="tgs-code" inputmode="numeric" autocomplete="one-time-code" maxlength="8"></label>
            <label id="tgs-pwl"${L.pending === 'password' ? '' : ' hidden'}>Облачный пароль Telegram<input class="input" id="tgs-pw" type="password" autocomplete="current-password"></label>
            <div class="actions"><button class="btn primary" id="tgs-go">Войти</button><button class="btn small" id="tgs-again">Прислать код снова</button></div></div>
          <div class="faint">api_hash и сеанс сразу шифруются на сервере и назад не показываются — ни здесь, ни в чате. Пароль Студия не хранит.</div></div>`);
      const show = (two, pw) => { dlg.querySelector('#tgs-s1').hidden = two; dlg.querySelector('#tgs-s2').hidden = !two; dlg.querySelector('#tgs-pwl').hidden = !pw; };
      dlg.querySelector('#tgs-again').addEventListener('click', () => show(false, false));
      dlg.querySelector('#tgs-send').addEventListener('click', async (ev) => {
        ev.target.disabled = true;
        try {
          await api('/api/tgstats/code', { body: { api_id: dlg.querySelector('#tgs-id').value, api_hash: dlg.querySelector('#tgs-hash').value, phone: dlg.querySelector('#tgs-ph').value } });
          dlg.querySelector('#tgs-hash').value = '';
          toast('Код отправлен в Telegram'); show(true, false);
        } catch (e) { toast(e.message, true); }
        ev.target.disabled = false;
      });
      dlg.querySelector('#tgs-go').addEventListener('click', async (ev) => {
        ev.target.disabled = true;
        try {
          const r = await api('/api/tgstats/login', { body: { code: dlg.querySelector('#tgs-code').value, password: dlg.querySelector('#tgs-pw').value } });
          dlg.querySelector('#tgs-pw').value = '';
          if (r.pending === 'password') { toast('Нужен облачный пароль Telegram'); show(true, true); }
          else { toast('Вошёл — первый сбор уже идёт'); closeDrawer(); reload(); }
        } catch (e) { toast(e.message, true); }
        ev.target.disabled = false;
      });
    }));
  }
  const HOWTO_YT = ['В n8n открой Credentials → Add credential → «YouTube OAuth2 API».', 'Нажми «Sign in with Google» и войди той почтой, на которой канал.',
    'Назови вход «YouTube — канал …» и сохрани — он сам появится здесь.'];
  // запись входа в n8n есть, но вход в Google не выполнен (или устарел) — что сделать
  const HOWTO_YT_LOGIN = ['Открой n8n → слева «Credentials» (учётные данные) → запись этого входа.',
    'Нажми «Sign in with Google» и войди почтой, на которой канал «Без сказок».',
    'Если Google спросит, какой аккаунт или канал, — выбери канал «Без сказок», затем «Разрешить» (Allow).',
    'Если n8n просит Client ID и Client Secret — остановись и напиши мне.',
    'Вернись сюда и нажми «Проверить вход» — появится имя канала.'];
  const YT_STATE = { ok: ['ok', 'вход выполнен'], no_login: ['warn', 'вход в Google не выполнен — публиковать на YouTube нельзя'],
    expired: ['err', 'вход устарел — войди в Google ещё раз'], no_channel: ['warn', 'у этой почты нет канала YouTube — войди почтой, где канал'],
    error: ['err', 'проверка не прошла'], unknown: ['', 'вход не проверен'] };
  // один раз на developers.facebook.com: одно приложение, в нём два сценария — страница и Threads
  const META_HOWTO = {
    facebook: ['Открой developers.facebook.com → «Мои приложения» → «Создать приложение». Выбери только два сценария: «Управлять всем на своей Странице» и «Доступ к Threads API». С лишними сценариями Meta не даст опубликовать приложение без подтверждения компании.',
      '«Настройки приложения» → «Основное»: домен Студии в «Домены приложений», адрес политики и «URL инструкций для удаления данных» (ниже), категория «Бизнес и Страницы» → «Сохранить изменения». Потом слева «Опубликовать» → «Опубликовать» — иначе публикации видишь только ты.',
      'Сценарии → «Управлять всем на своей Странице» → «Настроить»: добавь pages_manage_posts и pages_read_engagement.',
      '«Вход через Facebook для бизнеса» → «Настройки»: адрес возврата (ниже) вставь в «Действительные URI перенаправления для OAuth» и нажми Enter; адрес деавторизации и удаления данных — в поля ниже; «Сохранить изменения».',
      '«Вход через Facebook для бизнеса» → «Конфигурации» → «Создать конфигурацию»: «Общий», «Маркер доступа пользователя», разрешения pages_show_list, pages_read_engagement, pages_manage_posts, business_management.',
      'Кнопкой ниже впиши номер приложения, секрет («Основное» → «Показать») и номер конфигурации — не в чат. Потом «Подключить».'],
    threads: ['В том же приложении сценарий «Доступ к Threads API» → «Настроить»: добавь threads_content_publish и threads_manage_replies (ответы — для цепочки постов).',
      'Там же «Настройки»: адрес возврата (ниже) — в поле перенаправления, Enter; адреса Uninstall и Delete — в свои поля; «Сохранить». «Идентификатор приложения Threads» и «Секрет приложения Threads» — свои, не как у Facebook.',
      '«Роли в приложении» → «Роли» → «Добавить людей» → «Тестировщик Threads» → твой аккаунт Threads. Приглашение прими на threads.com: Настройки → «Ещё настройки» → «Разрешения для сайтов» → «Приглашения».',
      'Впиши номер и секрет Threads сюда кнопкой ниже и нажми «Подключить».'],
    instagram: ['Сначала в Instagram: аккаунт должен быть профессиональным — ☰ → «Тип аккаунта и инструменты» → «Переключиться на профессиональный» → «Автор» или «Бизнес».',
      'Приложение Meta — то же, что у Facebook (приложение должно быть в бизнес-портфолио). developers.facebook.com → «Сценарии использования» → «Добавить сценарии использования» → «Управление сообщениями и контентом в Instagram» → «Настроить» → «API setup with Unified login».',
      'Там «Создать новую конфигурацию» → «Создать из шаблона»; «Редактировать разрешения» → отметь instagram_content_publish и instagram_manage_insights. В «URL переадресации» зарегистрируй адрес возврата (ниже) и выбери его.',
      'Пока приложение в разработке: «Роли в приложении» → «Роли» → «Добавить людей» → «Тестировщик Instagram» → твой Instagram; приглашение прими на instagram.com: Настройки → «Приложения и сайты» → «Приглашения тестировщиков».',
      'Нажми «Подключить», войди через Facebook и отметь нужный Instagram. Ключ бессрочный. Публикуются Reels из шортсов выпуска — включается в «Направлениях» → «Instagram вместе с YouTube».'],
  };
  async function copyText(t) {
    try { await navigator.clipboard.writeText(t); toast('Скопировано'); } catch (e) { window.prompt('Скопируй адрес:', t); }
  }
  // ---------- Статистика ----------
  const fmtN = n => n == null ? null : n >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : n >= 1e4 ? Math.round(n / 1e3) + 'K' : n >= 1e3 ? (n / 1e3).toFixed(1) + 'K' : String(n);
  const statNum = (ic, n) => `<span class="st-num${n == null ? ' none' : ''}" title="${n == null ? 'ещё не собрано' : n}">${ic}${n == null ? '—' : fmtN(n)}</span>`;
  // (14.12) просмотры направления: все площадки, кроме Threads | Threads отдельно (Threads даёт много просмотров, а толку мало)
  const viewsOther = g => (g.views || 0) - (g.views_threads || 0);
  const statViews = g => !g.has_counts ? statNum(I.eye, null) : !g.views_threads ? statNum(I.eye, g.views)
    : `<span class="st-num" title="все площадки, кроме Threads: ${viewsOther(g)}">${I.eye}${fmtN(viewsOther(g))}</span><span class="st-num st-th" title="Threads отдельно: ${g.views_threads}"><i class="v-bar">|</i>${I.threads}${fmtN(g.views_threads)}</span>`;
  function bindRefresh(view) {
    const b = view.querySelector('[data-refresh]');
    if (b) b.addEventListener('click', async () => {
      b.disabled = true;
      try { const r = await api('/api/stats/refresh', { method: 'POST' }); toast(`Обновил: Facebook ${r.facebook || 0}, Threads ${r.threads || 0}`); route(); }
      catch (e) { toast(e.message, true); b.disabled = false; }
    });
  }
  const refreshBtn = `<button class="btn" data-refresh>${I.refresh}Обновить числа</button>`;
  const emptyStats = () => `<div class="card"><div class="empty"><b>Пока нет опубликованных выпусков</b>Статистика появится после первой публикации: куда ушёл выпуск и сколько набрал — просмотры, лайки, комментарии</div></div>`;

  function statDirCard(g) {
    return `<a class="card stat-dir" href="#/stats?dir=${encodeURIComponent(g.id)}" style="--dc:${esc(g.color || 'var(--faint)')}">
      <div class="sd-top"><span class="sd-mark"></span><h3>${esc(g.name)}</h3></div>
      <div class="faint">${g.episodes_n} ${plural(g.episodes_n, 'выпуск', 'выпуска', 'выпусков')}${g.last ? ' · последний ' + dt(g.last) : ''}</div>
      <div class="stat-nums">${statViews(g)}${statNum(I.heart, g.has_counts ? g.likes : null)}${statNum(I.chat, g.has_counts ? g.comments : null)}</div>
      <span class="sd-go">Выпуски ${I.chevR || '→'}</span></a>`;
  }

  // две половины статистики: площадки (просмотры) и моя речь (как говоришь на записи)
  // (09.12) третья половина — «YouTube подробно»: CTR обложки, удержание, откуда пришли зрители (этап 3 плана)
  // (25.12, задача 85) «Главное» — первая: восемь чисел; на телефоне вкладки — одной строкой, листаются вбок
  const STAT_TABS = [['main', '', 'Главное'], ['twenty', 'twenty=1', '20 выпусков'], ['plat', 'plat=1', 'По выпускам'], ['yt', 'yt=1', 'YouTube подробно'], ['cmp', 'cmp=1', 'Длинные и короткие'], ['month', 'month=1', 'Месяц'],
    ['speech', 'speech=1', 'Моя речь'], ['tg', 'tg=1', 'Telegram'], ['comp', 'comp=1', 'Конкуренты']];
  const statModes = (cur, did) => `<nav class="seg-tabs st-mode" aria-label="Разделы статистики">${STAT_TABS.map(([k, key, t]) => {
    const h = [key, did && k !== 'cmp' ? 'dir=' + encodeURIComponent(did) : ''].filter(Boolean).join('&');
    return `<a href="#/stats${h ? '?' + h : ''}" class="${k === cur ? 'on' : ''}"${k === cur ? ' aria-current="page"' : ''}>${t}</a>`; }).join('')}</nav>`;
  // открытая вкладка видна сразу, даже если она в конце строки
  const showTab = () => document.querySelectorAll('.st-mode, .sh-tabs').forEach(n => { const a = n.querySelector('a.on'); if (a) n.scrollLeft = a.offsetLeft - (n.clientWidth - a.offsetWidth) / 2; });
  // статистика (дизайн v2, 03.12): сразу числа — итоги направления и таблица «выпуск × площадка»; направления — вкладками
  // ---------- «Главное» (25.12, задача 85; Главный план 9.3): восемь чисел, выводы, лучшие и худшие — одинаково для длинных и коротких ----------
  const ruN = n => n == null ? '—' : n >= 1e6 ? (n / 1e6).toFixed(1).replace('.', ',') + ' млн' : n >= 1e4 ? Math.round(n / 1e3) + ' тыс.' : Math.round(n).toLocaleString('ru-RU');
  const ru1 = n => String(Math.round(n * 10) / 10).replace('.', ',');
  const msVal = m => m.v == null ? '—' : m.unit === 'text' ? esc(m.v) : m.unit === 'sec' ? mmss(m.v) : m.unit === 'pct' ? `${m.v < 10 ? ru1(m.v) : Math.round(m.v)} %` : m.unit === 'x1000' ? ru1(m.v) : ruN(m.v);
  const msChg = m => m.chg == null ? '' : !m.chg ? '<span class="ms-chg">как было</span>'
    : `<span class="ms-chg ${m.chg > 0 ? 'up' : 'dn'}" title="было ${esc(msVal({ ...m, v: m.was }))}">${m.chg > 0 ? '▲' : '▼'} ${ru1(Math.abs(m.chg))}${m.pp ? ' п. п.' : ' %'}</span>`;
  const msGrid = ms => `<div class="ms-grid">${ms.map(m => `<div class="card ms-m${m.unit === 'text' && String(m.v || '').length > 9 ? ' tx' : ''}" data-m="${m.key}"><span class="ms-l">${esc(m.label)}</span>
      <div class="ms-v"><b class="num">${msVal(m)}</b>${msChg(m)}</div>${m.sub ? `<small class="faint">${esc(m.sub)}</small>` : ''}</div>`).join('')}</div>`;
  const msDay = iso => String(iso || '').split('-').reverse().slice(0, 2).join('.');
  const msList = (xs, cls = '') => `<ol class="ms-list ${cls}">${xs.map(x => `<li><a ${x.deleted ? '' : `href="#/episodes?id=${encodeURIComponent(x.id)}"`}><span class="ms-t">${esc(x.title)}</span>
      <span class="faint">${msDay(x.day)}</span></a><b class="num">${ruN(x.v)}</b></li>`).join('')}</ol>`;
  const msTop = d => (d.best || []).length ? `<div class="ms-two"><section class="card"><div class="card-h"><h2>Лучшие</h2></div><div class="card-b">${msList(d.best, 'best')}</div></section>
      <section class="card"><div class="card-h"><h2>Слабые</h2></div><div class="card-b">${msList(d.worst, 'worst')}</div></section></div>`
    : (d.all || []).length ? `<section class="card"><div class="card-h"><h2>Выпуски</h2></div><div class="card-b">${msList(d.all)}</div></section>` : '';
  const dirShort = x => x.id === 'news' ? 'Длинные' : x.id === 'short_day' ? 'Короткие' : x.name;
  // (29.12) длинные, короткие и нарезки вместе: одна таблица и по дням; «Что заходит» — отдельным запросом, чтобы страница не ждала
  const tgRow = (x, t) => `<tr class="${x.key === 'all' ? 'tg-all' : ''}"><td>${esc(x.name)} <small class="faint">${ruN(x.n)}${x.key === 'cuts' && t && t.closed ? `, закрыто ${t.closed}` : ''}</small></td>
      <td class="num"><b>${ruN(x.views)}</b></td><td class="num">${ruN(x.comments)}</td><td class="num">${ruN(x.subs)}</td></tr>`;
  const tgHead = '<thead><tr><th></th><th>Просмотры</th><th>Коммент.</th><th>Подписки</th></tr></thead>';
  function msTogether(t) {
    const rows = ((t || {}).rows || []).filter(x => x.n);
    if (rows.length < 3) return '';
    const day = r => { const k = ['long', 'short', 'cuts'].filter(x => r[x].n); const nm = { long: 'длинный', short: 'короткий', cuts: 'нарезки' };
      return `<li><span class="tg-d">${msDay(r.day)}</span><span class="faint">${k.map(x => `${nm[x]} ${ruN(r[x].views)}`).join(' · ')}</span><b class="num">${ruN(r.all.views)}</b></li>`; };
    return `<section class="card tg-card"><div class="card-h"><h2>Всё вместе</h2><span class="faint">набрали к этой минуте</span></div><div class="card-b">
        <table class="tg-tbl">${tgHead}<tbody>${rows.map(x => tgRow(x, t)).join('')}</tbody></table>
        ${(t.say || []).map(x => `<p class="tg-say">${esc(x)}</p>`).join('')}
        <details class="tg-days"><summary>По дням</summary><ol class="tg-list">${(t.days || []).map(day).join('')}</ol>${t.threads ? `<small class="faint">Threads — отдельно: ${ruN(t.threads)} просмотров постов.</small>` : ''}</details></div></section>`;
  }
  const wwLevel = x => `<span class="ww-lv ${x.level === 'уверенно' ? 'ok' : x.level === 'похоже' ? 'may' : 'no'}">${esc(x.level)}</span>`;
  function wwHtml(d) {
    const L = d.links || {}, S = (d.screen || {}).rows || [], sure = S.filter(x => x.level !== 'пока непонятно'), dim = S.filter(x => x.level === 'пока непонятно');
    const T = (d.titles || {}).rows || [], tSure = T.filter(x => x.level !== 'пока непонятно'), tDim = T.filter(x => x.level === 'пока непонятно');
    const ttl = x => `<li><span>${esc(x.name[0].toUpperCase() + x.name.slice(1))} — ${ruN(Math.round(x.with))} за сутки, без этого — ${ruN(Math.round(x.without))}</span>${wwLevel(x)}</li>`;
    const line = x => `<li><span>${esc(x.name[0].toUpperCase() + x.name.slice(1))}: уходят ${x.pct < 0 ? `на ${-x.pct} % реже` : `на ${x.pct} % чаще`}, чем когда ты один в кадре</span>${wwLevel(x)}</li>`;
    if (!(L.found || []).length && !sure.length && !(L.none || []).length && !T.length) return '<p class="faint">Выпусков пока мало: первые связи — примерно с двенадцатого.</p>';
    return `${(L.found || []).length ? `<ul class="ww-list">${L.found.map(x => `<li><span>${esc(x.text)}</span>${wwLevel(x)}</li>`).join('')}</ul>` : ''}
      ${sure.length ? `<h3 class="ww-h">На экране</h3><ul class="ww-list">${sure.map(line).join('')}</ul>` : ''}
      ${tSure.length ? `<h3 class="ww-h">Заголовки нарезок</h3><ul class="ww-list">${tSure.map(ttl).join('')}</ul>` : ''}
      ${(L.none || []).length || dim.length || tDim.length ? `<details class="tg-days"><summary>Где разницы пока не видно</summary><p class="faint">${esc([...(L.none || []), ...dim.map(x => 'вставки: ' + x.name), ...tDim.map(x => 'заголовок нарезки: ' + x.name)].join(', '))}.</p></details>` : ''}
      ${(d.see || []).length ? `<details class="tg-days"><summary>Какую перемену видно за 20 дней</summary><p class="faint">Выпуск по-новому, выпуск по-старому, по семь. Меньшая разница — случайность:</p>
        <ul class="ww-list">${d.see.map(x => `<li><span>${esc(x.name[0].toUpperCase() + x.name.slice(1))}</span><b class="num">${x.unit === 'x' ? `в ${ruN(x.see)} раза` : `${ruN(x.see)} пункта`}</b></li>`).join('')}</ul></details>` : ''}
      <p class="faint ww-note">«Похоже» — это подозреваемый, а не причина: проверяем через выпуск, по одной перемене.</p>`;
  }
  async function wwFill(did) {
    const box = document.querySelector('[data-ww]');
    if (!box) return;
    try { const d = await api('/api/whatworks?direction=' + encodeURIComponent(did)); if (box.isConnected) box.innerHTML = wwHtml(d); }
    catch (e) { if (box.isConnected) box.innerHTML = `<p class="faint">Не посчиталось: ${esc(e.message)}</p>`; }
  }
  async function pageStatsMain(view, params) {
    const did = params.get('dir') || 'news', days = params.get('d') === '7' ? 7 : 30, q = encodeURIComponent;
    const url = (x, n) => `#/stats?dir=${q(x)}${n === 7 ? '&d=7' : ''}`;
    view.innerHTML = head('Статистика', '', statModes('main', did)) + loading();
    let d;
    try { d = await api(`/api/mainstats?direction=${q(did)}&days=${days}`); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const pick = `<div class="ms-pick"><nav class="seg-tabs ms-dirs" aria-label="Какие выпуски">${(d.dirs || []).map(x => `<a href="${url(x.id, days)}" class="${x.id === did ? 'on' : ''}">${esc(dirShort(x))}</a>`).join('')}</nav>
      <nav class="seg-tabs ms-win" aria-label="За сколько дней">${[7, 30].map(n => `<a href="${url(did, n)}" class="${n === days ? 'on' : ''}">${n} дней</a>`).join('')}</nav></div>`;
    if (!d.episodes) {
      const nx = d.next;
      view.lastElementChild.outerHTML = pick + `<div class="card"><div class="empty"><b>${d.vertical ? 'Короткие ещё не выходили' : `За ${days} дней выпусков не было`}</b>${d.vertical
        ? (nx ? `Сегодняшний готов: «${esc(nx.title)}». Сними вертикально, около трёх минут — числа появятся здесь.` : 'Сценарий короткого приходит сам через 5–10 минут после длинного.')
        : 'Как выйдет новый — числа появятся здесь.'}<div class="actions ms-act">${nx ? `<a class="btn primary" href="#/prompter/view?s=${q(nx.id)}">${I.prompter}Записать короткий</a>` : ''}${d.vertical ? '<a class="btn" href="#/shorts">Короткие новости</a>' : ''}</div></div></div>`;
      return;
    }
    const cmp = d.metrics.some(m => m.chg != null);
    view.lastElementChild.outerHTML = pick + `<p class="ms-cap faint">${msDay(d.from)} – ${msDay(d.to)}, выпусков: ${d.episodes}${cmp ? `. Стрелки — против ${days} дней до этого` : ''}</p>` + msGrid(d.metrics) + msTogether(d.together)
      + ((d.say || []).length ? `<section class="card ms-say"><div class="card-h"><h2>Что видно</h2></div><div class="card-b"><ul>${d.say.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div></section>` : '')
      + `<section class="card ww-card"><div class="card-h"><h2>Что заходит</h2><span class="faint">за 60 дней</span></div><div class="card-b" data-ww><p class="faint">Считаю…</p></div></section>`
      + msTop(d) + `<div class="actions ms-more"><a class="btn" href="#/stats?plat=1&dir=${q(did)}">Все выпуски по площадкам</a>${d.vertical ? '<a class="btn" href="#/stats?cmp=1">Сравнить с длинными</a>' : `<a class="btn" href="#/stats?month=1&dir=${q(did)}">Отчёт за месяц</a>`}</div>`;
    wwFill(did);
  }

  // ---------- «20 выпусков» (29.12, задача 99): длинные двадцатками — выводы обычным языком, под ними числа ----------
  const twVal = (v, u) => v == null ? '—' : u === 'text' ? esc(v) : u === 'usd' ? '$' + Number(v).toFixed(2).replace('.', ',') : u === 'pct' ? `${v < 10 ? ru1(v) : Math.round(v)} %` : u === 'sec' ? mmss(v) : ruN(v);
  const twBars = (xs, cls = '') => { const mx = Math.max(1, ...xs.map(x => x.v || 0));
    return `<ul class="tw-bars ${cls}">${xs.map(x => `<li class="${x.dim ? 'dim' : ''}"><span>${x.html || esc(x.name)}</span><div><i style="width:${Math.max(.6, 78 * (x.v || 0) / mx).toFixed(1)}%"></i><b class="num">${ruN(x.v)}</b></div></li>`).join('')}</ul>`; };
  const twCard = (title, sub, body) => `<section class="card tw-card"><div class="card-h"><h2>${title}</h2>${sub ? `<span class="faint">${sub}</span>` : ''}</div><div class="card-b">${body}</div></section>`;
  function twText(t) {
    if (!t) return '';
    // вывод — строка, по которой жмут: на телефоне все выводы видны разом, подробности — под каждым
    const item = (x, i) => `<li><details${i ? '' : ' open'}><summary><b>${esc(x.fact)}</b>${x.level ? wwLevel(x) : ''}</summary><div class="tw-in">${x.means ? `<p>${esc(x.means)}</p>` : ''}${x.do ? `<p class="tw-do"><b>Что делаем:</b> ${esc(x.do)}</p>` : ''}</div></details></li>`;
    const plan = (t.now || []).length || (t.test || []).length;
    return twCard('Главное', t.at ? 'числа на ' + msDay(t.at) : '', `<ol class="tw-items">${t.items.map(item).join('')}</ol>`)
      + (plan ? twCard('Что меняем', '', `${(t.now || []).length ? `<h3 class="ww-h">Со следующей двадцатки</h3><ul class="ww-list">${t.now.map(x => `<li><span>${esc(x.text)}</span>${x.who ? `<span class="ww-lv">${esc(x.who)}</span>` : ''}</li>`).join('')}</ul>` : ''}
        ${(t.test || []).length ? `<h3 class="ww-h">Проверяем опытом</h3><ul class="ww-list">${t.test.map(x => `<li><span>${esc(x)}</span></li>`).join('')}</ul>` : ''}`) : '')
      + (t.unknown ? twCard('Чего пока не видно', '', `<p class="tw-p">${esc(t.unknown)}</p>`) : '');
  }
  async function pageTwenty(view, params) {
    const did = params.get('dir') || 'news', n = params.get('n') || '', q = encodeURIComponent;
    view.innerHTML = head('Статистика', '', statModes('twenty', did)) + loading();
    let d;
    try { d = await api(`/api/twenty?direction=${q(did)}${n ? '&n=' + q(n) : ''}`); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    if (!(d.eps || []).length) { view.lastElementChild.outerHTML = '<div class="card"><div class="empty"><b>Длинные выпуски ещё не выходили</b>После первого здесь появятся числа, после двадцатого — выводы.</div></div>'; return; }
    const pick = d.blocks.length > 1 ? `<div class="ms-pick"><nav class="seg-tabs ms-win" aria-label="Какие двадцать">${d.blocks.map(b => `<a href="#/stats?twenty=1&dir=${q(did)}&n=${b.no}" class="${b.no === d.no ? 'on' : ''}">${b.a}–${b.b}</a>`).join('')}</nav></div>` : '';
    const cap = `${msDay(d.from)} – ${msDay(d.to)}. ${d.full ? 'Все двадцать вышли' : `Вышло ${d.n} из 20`}${d.metrics.some(m => m.chg != null) ? '. Стрелки — против прошлых двадцати' : ''}`;
    const W = d.who || [], M = d.minute, O = d.open, H = d.halves || [], C = d.cuts;
    const who = W.length ? twCard('Кто что принёс', 'набрали к этой минуте', `<table class="tw-tbl"><thead><tr><th></th><th>Просмотры</th><th>Часы</th><th>Подписки на 1000</th></tr></thead><tbody>${W.map(x =>
      `<tr><td>${esc(x.name)}</td><td class="num"><b>${ruN(x.views)}</b></td><td class="num">${ruN(x.hours)}</td><td class="num">${x.per1000 == null ? '—' : ru1(x.per1000)}</td></tr>`).join('')}</tbody></table>`) : '';
    const minute = M ? twCard('Первая минута и просмотры', 'YouTube, за неделю', twBars(M.rows.map((x, i) => ({ name: i ? `Остались ${x.lo}–${x.hi}` : `Через минуту остались ${x.lo}–${x.hi} из 100`, v: x.v })))
      + `<p class="tw-p tw-note"><span>${M.level === 'пока непонятно' ? 'Связи пока не видно.' : 'Это связь, а не доказательство: сильная тема сама и держит, и разлетается.'}</span>${wwLevel(M)}</p>`) : '';
    const open = O ? twCard('С чего начинался выпуск', 'YouTube, за неделю', twBars([{ name: `С события, ${O.n_event} ${plural(O.n_event, 'выпуск', 'выпуска', 'выпусков')}`, v: O.event }, { name: `Со сводки ударов, ${O.n_strike}`, v: O.strike, dim: true }])) : '';
    const arrow = x => x.dir == null ? '' : x.dir > 0 ? '<i class="up" title="выросло">▲</i>' : x.dir < 0 ? '<i class="dn" title="упало">▼</i>' : '<i title="так же">=</i>';
    const halves = H.length ? twCard('Первые десять и вторые десять', '', `<table class="tw-tbl tw-half"><thead><tr><th></th><th>1–10</th><th>11–${d.n}</th><th></th></tr></thead><tbody>${H.map(x =>
      `<tr><td>${esc(x.name)}</td><td class="num">${twVal(x.a, x.unit)}</td><td class="num"><b>${twVal(x.b, x.unit)}</b></td><td>${arrow(x)}</td></tr>`).join('')}</tbody></table>`) : '';
    const cut = x => ({ html: `<a href="https://youtu.be/${q(x.video_id)}" target="_blank" rel="noopener">${esc(x.title)}</a>`, v: x.v });
    const cuts = C ? twCard('Шортсы из длинных', `открыто ${C.open} из ${C.n}`, `<p class="tw-p">Обычный открытый набирает ${ruN(C.median)} ${plural(C.median, 'просмотр', 'просмотра', 'просмотров')}${C.pct ? `, досматривают ${Math.round(C.pct)}&nbsp;% ролика` : ''}.</p>
      ${twBars([...C.best.map(cut), ...C.low.map(x => ({ ...cut(x), dim: true }))], 'cuts')}${C.low.length ? '<p class="tw-p faint">Серым — самые слабые.</p>' : ''}`) : '';
    const top = k => new Set([...d.eps].filter(e => e[k]).sort((a, b) => b[k] - a[k]).slice(0, d.eps.length > 5 ? 3 : 0).map(e => e.id));
    const T = { yt: top('yt'), fb: top('fb'), th: top('th') }, cell = (e, k) => `<td class="num">${T[k].has(e.id) ? `<b>${ruN(e[k])}</b>` : ruN(e[k])}</td>`;
    const eps = twCard('Все выпуски', 'жирным — три лучших', `<table class="tw-tbl tw-eps"><thead><tr><th>Выпуск</th><th>YouTube</th><th>Face&shy;book</th><th>Threads</th><th>Через минуту</th></tr></thead><tbody>${d.eps.map(e =>
      `<tr><td><a ${e.deleted ? '' : `href="#/episodes?id=${q(e.id)}"`}><span class="faint num">${msDay(e.day)}</span><span class="tw-t">${esc(e.title)}</span></a></td>${cell(e, 'yt')}${cell(e, 'fb')}${cell(e, 'th')}<td class="num">${e.at60 == null ? '—' : Math.round(e.at60 * 100)}</td></tr>`).join('')}</tbody></table>
      <p class="tw-p faint">«Через минуту» — сколько зрителей YouTube из 100 ещё смотрят. Свежим выпускам YouTube отдаёт это через день-два.</p>`);
    const wait = !d.text && d.full ? '<p class="tw-p faint tw-wait">Выводы словами к этой двадцатке ещё не написаны.</p>' : '';
    view.lastElementChild.outerHTML = pick + `<p class="ms-cap faint">${cap}</p>` + twText(d.text) + wait + msGrid(d.metrics) + who + minute + open + halves + cuts + eps;
  }

  async function pageStats(view, params) {
    if (params.get('speech') != null) return pageSpeech(view, params);
    if (params.get('twenty') != null) return pageTwenty(view, params);   // (29.12) длинные двадцатками: выводы и числа
    if (params.get('yt') != null) return pageYtDeep(view, params);
    if (params.get('month') != null) return pageMonth(view, params);   // (10.12, этап 4) месячный пакет и журнал экспериментов
    if (params.get('tg') != null) return pageTgFunnel(view, params);   // (11.12, Аналитик шаг 7) Telegram-канал подробно и воронка
    if (params.get('comp') != null) return pageComp(view, params);   // (11.12, Аналитик шаг 8) чужие каналы
    if (params.get('cmp') != null) return pageStatsCmp(view);   // (19.12) новости: длинный и короткий выпуск того же дня рядом
    if (params.get('plat') == null && params.get('fol') == null) return pageStatsMain(view, params);   // (25.12) «Главное»; таблица «выпуск × площадка» — вкладка «По выпускам»
    view.innerHTML = head('Статистика', 'Куда ушли выпуски и сколько набрали', statModes('plat', params.get('dir')) + refreshBtn) + loading();
    let d;
    let spP = null;  // разбор речи — строкой у каждого выпуска (если есть), по направлению вкладки
    try { d = await api('/api/stats'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    // (19.12) короткие (вертикаль) — рядом с длинными: «Новости · длинные», «📱 Новости · короткие»
    const hasV = (d.directions || []).some(x => x.format === 'vertical');
    const dirs = (d.directions || []).filter(x => x.format !== 'vertical').reduce((a, x) => a.concat([x], x.id === 'news' ? (d.directions || []).filter(y => y.format === 'vertical') : []), [])
      .concat((d.directions || []).filter(x => x.format === 'vertical' && !(d.directions || []).some(y => y.id === 'news')));
    const dname = x => x.format === 'vertical' ? '📱 ' + (x.id === 'short_day' ? 'Новости · короткие' : x.name) : (x.id === 'news' && hasV ? 'Новости · длинные' : x.name);
    bindRefresh(view);
    if (!dirs.length) { view.lastElementChild.outerHTML = emptyStats(); return; }
    const did = params.get('dir') && dirs.some(g => g.id === params.get('dir')) ? params.get('dir') : dirs[0].id;
    spP = api('/api/speech?direction=' + encodeURIComponent(did)).catch(() => null);
    const g = dirs.find(x => x.id === did);
    const tabs = `<div class="st-bar"><nav class="seg-tabs">${dirs.map(x => `<a href="#/stats?plat=1&dir=${encodeURIComponent(x.id)}" class="${x.id === did ? 'on' : ''}"
        style="--dc:${esc(x.color || 'var(--faint)')}"><i class="sd-dot"></i>${esc(dname(x))}</a>`).join('')}</nav>
</div>`;
    const kpi = (lbl, v, sub) => `<div class="card st-kpi"><span class="faint">${lbl}</span><b class="num">${v == null ? '—' : fmtN(v)}</b>${sub ? `<small class="faint">${sub}</small>` : ''}</div>`;
    view.lastElementChild.outerHTML = tabs + `<div class="st-kpis">${kpi('Выпусков', g.episodes_n, g.last ? 'последний ' + dt(g.last) : '')}
        ${g.has_counts && g.views_threads ? `<div class="card st-kpi"><span class="faint">Просмотры</span><b class="num">${fmtN(viewsOther(g))}</b><span class="v-split"><i class="v-bar">|</i>Threads ${fmtN(g.views_threads)}</span><small class="faint">слева — все площадки, кроме Threads</small></div>`
          : kpi('Просмотры', g.has_counts ? g.views : null, 'все площадки')}${kpi('Лайки', g.has_counts ? g.likes : null)}${kpi('Комментарии', g.has_counts ? g.comments : null)}${kpi('Репосты', g.has_counts ? (g.shares || 0) : null)}
        <a class="card st-kpi st-kpi-link${params.get('fol') != null ? ' on' : ''}" id="st-fol-kpi" href="#/stats?plat=1&dir=${encodeURIComponent(did)}${params.get('fol') != null ? '' : '&fol=1'}"
          title="${params.get('fol') != null ? 'Назад к выпускам' : 'Подписчики по дням'}"><span class="faint">Подписчики</span><b class="num">—</b><small class="faint"></small></a></div>
      <div id="st-eps">${loading()}</div>
      <div class="note" style="margin-top:14px">В ячейке площадки: большое число — просмотры, ниже ♥ лайки · 💬 комментарии · ↻ репосты. Числа обновляются сами: YouTube — каждый час, Facebook, Threads и Telegram — Студия: свежие выпуски каждый час, остальные раз в 6 часов. «—» — площадка ещё не отдала числа.</div>`;
    let e;
    try { e = await api('/api/stats/' + encodeURIComponent(did)); } catch (err) { $('#st-eps', view).outerHTML = failBox(err.message); return; }
    const eps = e.episodes || [];
    const PL = ['youtube', 'facebook', 'threads', 'instagram', 'telegram'];
    const used = PL.filter(pl => eps.some(x => (x.platforms || []).some(p => p.platform === pl)));
    const LBL = { youtube: 'YouTube', facebook: 'Facebook', threads: 'Threads', instagram: 'Instagram', telegram: 'Telegram' };
    const cell = (x, pl) => {
      const p = (x.platforms || []).find(q => q.platform === pl);
      if (!p) return `<td class="st-c st-none" data-pl="${LBL[pl]}"><span class="faint">не публиковали</span></td>`;
      const ex = p.extra || {};
      if (ex.err && p.views == null && p.likes == null) {  // площадка не отдала числа — пишем почему, а не «—»
        const perm = /permission|scope|insights|OAuthException|#10\b|#200\b/i.test(ex.err);
        return `<td class="st-c" data-pl="${LBL[pl]}"><a href="#/connections" title="${esc(ex.err)}"><span class="st-err">${perm ? 'нет доступа к цифрам' : 'не ответила'}</span><small class="faint">${perm ? 'переподключи ' + LBL[pl] : 'подробнее — наведи'}</small></a></td>`;
      }
      // (05.12) под просмотрами — всё, что даёт площадка: ♥ лайки · 💬 комментарии · ↻ репосты (с нулями — чтобы было видно, что посчитано)
      const rep = ['shares', 'reposts', 'quotes'].reduce((a, k) => (typeof ex[k] === 'number' ? (a || 0) + ex[k] : a), null);
      const bits = [p.likes == null ? '' : `<span title="лайки">♥ ${fmtN(p.likes)}</span>`, p.comments == null ? (ex.comments_err ? `<span title="Facebook не отдаёт число комментариев зрителей: нужно право pages_read_user_content">💬 ?</span>` : '') : `<span title="комментарии">💬 ${fmtN(p.comments)}</span>`,
        rep == null ? '' : `<span title="репосты">↻ ${fmtN(rep)}</span>`].filter(Boolean);
      const nums = p.no_counts ? '<span class="faint">опубликовано</span>'
        : `<b class="num" title="просмотры">${p.views == null ? '—' : fmtN(p.views)}</b><small class="faint st-sub">${bits.join(' · ')}</small>`;
      return `<td class="st-c" data-pl="${LBL[pl]}">${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener" title="Открыть на площадке">${nums}</a>` : nums}</td>`;
    };
    const yt = x => { const p = (x.platforms || []).find(q => q.platform === 'youtube'); return p ? statExtra(p) : ''; };
    const sp = await spP, SP = {};
    for (const r of ((sp && sp.episodes) || [])) if (!r.error) SP[r.id] = r;
    const spLine = x => {
      const r = SP[x.id]; if (!r) return '';
      const top = (r.fillers_top || [])[0];
      const bits = [r.fillers_per_min != null ? `паразиты ${String(r.fillers_per_min).replace('.', ',')}/мин${top ? ` («${esc(top.w)}» ×${top.n})` : ''}` : '',
        r.stops_n != null ? `остановок ${r.stops_n}` : '', r.facts_pct != null ? `по тексту ${String(r.facts_pct).replace('.', ',')}%` : ''].filter(Boolean);
      return bits.length ? `<a class="st-sp" href="#/stats?speech=1&ep=${encodeURIComponent(r.id)}">🎙 ${bits.join(' · ')} →</a>` : '';
    };
    // (09.12) у выпуска на YouTube — ссылка на «YouTube подробно» (CTR обложки, удержание, откуда пришли)
    const ydLine = x => (x.platforms || []).some(p => p.platform === 'youtube' && !p.no_counts)
      ? `<a class="st-sp" href="#/stats?yt=1&dir=${encodeURIComponent(did)}&ep=${encodeURIComponent(x.id)}">📈 CTR обложки, удержание, откуда пришли →</a>` : '';
    // (05.12) подписчики: пятая карточка сверху (сумма и по площадкам); нажал — подробно по дням вместо таблицы выпусков
    const FL = e.followers || {}, fp = FL.platforms || [];
    const sign = n => n == null ? '' : (n > 0 ? '+' : n < 0 ? '−' : '±') + fmtN(Math.abs(n));
    const fk = $('#st-fol-kpi', view);
    if (fk) {
      const have = fp.filter(p => p.n != null);
      fk.querySelector('b').textContent = have.length ? fmtN(have.reduce((a, p) => a + p.n, 0)) : '—';
      fk.querySelector('small').textContent = have.length ? have.map(p => `${LBL[p.platform] || p.platform} ${fmtN(p.n)}`).join(' · ') : 'появятся после первого сбора';
    }
    if (params.get('fol') != null) {
      const dayOf = iso => { try { return new Date(iso).toLocaleDateString('sv-SE', { timeZone: 'Europe/Sofia' }); } catch (_) { return (iso || '').slice(0, 10); } };
      const byDay = {};
      for (const x of eps) { const k = dayOf(x.rec || x.at); (byDay[k] = byDay[k] || []).push(x); }
      const plIc = pl => `<span class="conn-ic ${pl}">${(PLAT_ICON[pl] || (() => ''))()}</span>`;
      $('#st-eps', view).outerHTML = fp.length ? `<div class="card st-table-wrap"><table class="st-table">
          <thead><tr><th>День</th>${fp.map(p => `<th class="st-c">${plIc(p.platform)}${LBL[p.platform] || p.platform}</th>`).join('')}<th>Выпуск этого дня</th></tr></thead>
          <tbody><tr class="st-fol-sum"><td><b>Сейчас</b></td>${fp.map(p => `<td class="st-c" data-pl="${LBL[p.platform] || p.platform}"><b class="num">${p.n == null ? '—' : fmtN(p.n)}</b>
            <small class="faint">${p.err ? 'не ответила' : [p.d1 != null ? sign(p.d1) + ' за сутки' : '', p.d7 != null ? sign(p.d7) + ' за 7 дней' : ''].filter(Boolean).join(' · ')}</small></td>`).join('')}<td></td></tr>
          ${(FL.days || []).map(d => `<tr><td>${esc(d.day.split('-').reverse().join('.'))}</td>${fp.map(p => { const v = (d.v || {})[p.platform] || {};
            return `<td class="st-c" data-pl="${LBL[p.platform] || p.platform}">${v.n == null ? '—' : `<b class="num">${fmtN(v.n)}</b>`}${v.delta ? ` <small class="${v.delta > 0 ? 'st-up' : 'st-down'}">${sign(v.delta)}</small>` : ''}</td>`; }).join('')}
            <td>${(byDay[d.day] || []).map(x => esc(x.title)).join('<br>') || '<span class="faint">—</span>'}</td></tr>`).join('')}</tbody></table></div>
          <div class="note" style="margin-top:10px">Подписчики считаются раз в час, история — с 05.12. YouTube: сколько подписались с выпуска — в таблице выпусков («+N подписчиков»).</div>`
        : `<div class="card"><div class="empty"><b>Подписчиков пока нет</b>Появятся после первого сбора (раз в час) — Facebook, Threads, Instagram, Telegram</div></div>`;
      return;
    }
    $('#st-eps', view).outerHTML = (eps.length ? `<div class="card st-table-wrap"><table class="st-table">
        <thead><tr><th>Выпуск</th>${used.map(pl => `<th class="st-c"><span class="conn-ic ${pl}">${(PLAT_ICON[pl] || (() => ''))()}</span>${LBL[pl]}</th>`).join('')}</tr></thead>
        <tbody>${eps.map(x => `<tr><td class="st-t"><b>${esc(x.title)}</b><span class="faint">${dt(x.at)}${x.status === 'deleted' ? ' · выпуск удалён из Студии, числа ведутся дальше' : ''}</span>${yt(x)}${ydLine(x)}${spLine(x)}</td>${used.map(pl => cell(x, pl)).join('')}</tr>`).join('')}</tbody>
      </table></div>`
      : `<div class="card"><div class="empty"><b>У направления «${esc(g.name)}» пока нет опубликованных выпусков</b>Как опубликуешь — появятся числа по площадкам</div></div>`);
  }

  // YouTube Analytics (К8, с 03.12): средний просмотр и % досмотра, часы просмотра, подписки, репосты; когда обновлено
  const mmss = sec => { sec = Math.round(sec || 0); return Math.floor(sec / 60) + ':' + String(sec % 60).padStart(2, '0'); };
  function statExtra(p) {
    if (p.no_counts) return '';
    const x = p.extra || {}, parts = [];
    if (x.impr != null) parts.push(`показы ${fmtN(x.impr)}${x.ctr != null ? ` · CTR <b>${String(Math.round(x.ctr * 10) / 10).replace('.', ',')}%</b>` : ''}`);
    if (x.avg_s != null) parts.push(`средний просмотр <b>${mmss(x.avg_s)}</b>${x.avg_pct != null ? ` (${Math.round(x.avg_pct)}% ролика)` : ''}`);
    if (x.watch_min != null) parts.push(`${x.watch_min >= 60 ? (x.watch_min / 60).toFixed(1).replace('.', ',') + ' ч' : Math.round(x.watch_min) + ' мин'} просмотра`);
    if (x.subs != null) parts.push(`+${x.subs} ${plural(x.subs, 'подписчик', 'подписчика', 'подписчиков')}`);
    if (x.shares != null && x.shares > 0) parts.push(`${x.shares} ${plural(x.shares, 'репост', 'репоста', 'репостов')}`);
    if (x.reposts != null && x.reposts > 0) parts.push(`${x.reposts} ${plural(x.reposts, 'репост', 'репоста', 'репостов')}`);
    if (x.shorts_views != null) parts.push(`шортсы: ${fmtN(x.shorts_views)} ${plural(x.shorts_views, 'просмотр', 'просмотра', 'просмотров')}`);
    const off = p.platform === 'youtube' && x.an_err && x.avg_s == null;
    const hint = off ? (/not been used|disabled|SERVICE_DISABLED|accessNotConfigured/i.test(x.an_err)
      ? 'время просмотра и % досмотра появятся, когда включим YouTube Analytics API'
      : 'аналитика YouTube не ответила: ' + x.an_err) : '';
    const when = p.checked_at ? 'обновлено ' + dt(p.checked_at) : '';
    if (!parts.length && !hint && !when) return '';
    return `<div class="se-x">${parts.join(' · ')}${hint ? `<span class="faint">${esc(hint)}</span>` : ''}${when ? `<span class="faint se-when">${esc(when)}</span>` : ''}</div>`;
  }

  async function statsDirection(view, did) {
    view.innerHTML = head('Статистика', '', `<a class="btn" href="#/stats">${I.back || '←'} Все направления</a>`) + loading();
    let d;
    try { d = await api('/api/stats/' + encodeURIComponent(did)); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const dir = d.direction || {}, eps = d.episodes || [];
    const row = e => `<div class="card stat-ep">
      <div class="se-h"><h3>${esc(e.title)}</h3><span class="faint">${dt(e.at)}</span></div>
      <div class="se-plats">${(e.platforms || []).map(p => `<div class="se-plat">
        <span class="se-pl"><span class="conn-ic ${p.platform}">${(PLAT_ICON[p.platform] || (() => ''))()}</span>${esc(p.label)}</span>
        ${p.no_counts
          ? `<span class="se-pub">опубликовано</span>`
          : `<span class="se-nums">${statNum(I.eye, p.views)}${statNum(I.heart, p.likes)}${statNum(I.chat, p.comments)}</span>`}
        ${p.url ? `<a class="btn small icon" href="${esc(p.url)}" target="_blank" rel="noopener" aria-label="Открыть" title="Открыть">${I.ext}</a>` : ''}
      </div>${statExtra(p)}`).join('')}</div></div>`;
    view.lastElementChild.outerHTML = `<div class="stat-dir-head" style="--dc:${esc(dir.color || 'var(--faint)')}"><span class="sd-mark"></span><h2>${esc(dir.name || did)}</h2></div>` + (eps.length
      ? `<div class="grid stat-eps">${eps.map(row).join('')}</div>`
      : `<div class="card"><div class="empty"><b>У направления «${esc(dir.name || did)}» пока нет опубликованных выпусков</b>Как опубликуешь — появятся числа по площадкам</div></div>`);
  }

  // ---------- YouTube подробно (09.12, этап 3 плана PDF 8.12): CTR обложки, удержание, откуда пришли, снимки на 1/7/30 день ----------
  // Собирает n8n «К8-Р» (удержание и трафик — раз в сутки, CTR — отчётами YouTube), считает код Студии (ytdeep.py), без Claude.
  const ydPct = v => v == null ? '—' : String(Math.round(v * 1000) / 10).replace('.', ',') + '%';
  const ydDay = iso => iso ? String(iso).slice(8, 10) + '.' + String(iso).slice(5, 7) : '—';
  const YD_WD = ['пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'вс'];
  function ydCurve(r) {   // кривая удержания: доля зрителей в каждой точке ролика; отметка «30 с»; наведи — минута и доля
    const c = (r && r.curve) || [];
    if (c.length < 2) return '<div class="sp-nochart faint">кривой удержания пока нет: YouTube отдаёт её на 2-й день</div>';
    const narrow = window.matchMedia && matchMedia('(max-width: 700px)').matches;   // на телефоне — крупнее подписи
    const W = narrow ? 360 : 600, H = narrow ? 200 : 190, L = 38, R = 12, T = 12, B = 24, top = Math.max(1, ...c.map(p => p[1]));
    const X = x => L + x * (W - L - R), Y = v => T + (1 - Math.min(v, top) / top) * (H - T - B);
    const dur = r.duration || 0, tl = x => dur ? mmss(x * dur) : Math.round(x * 100) + '%';
    const line = c.map((p, i) => (i ? 'L' : 'M') + X(p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1)).join(' ');
    const area = `${line} L${X(c[c.length - 1][0]).toFixed(1)} ${Y(0).toFixed(1)} L${X(c[0][0]).toFixed(1)} ${Y(0).toFixed(1)} Z`;
    const grid = [0, .25, .5, .75, 1].map(v => `<line x1="${L}" x2="${W - R}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" class="yd-gl"/>` +
      `<text x="${L - 6}" y="${(Y(v) + 3).toFixed(1)}" class="sp-ax" text-anchor="end">${Math.round(v * 100)}%</text>`).join('');
    const xt = [0, .25, .5, .75, 1].map(x => `<text x="${X(x).toFixed(1)}" y="${H - 6}" class="sp-ax" text-anchor="${x === 0 ? 'start' : x === 1 ? 'end' : 'middle'}">${tl(x)}</text>`).join('');
    const s30 = dur > 60 ? `<line x1="${X(30 / dur).toFixed(1)}" x2="${X(30 / dur).toFixed(1)}" y1="${T}" y2="${Y(0).toFixed(1)}" class="yd-mk"/>` +
      `<text x="${(X(30 / dur) + 4).toFixed(1)}" y="${T + 9}" class="sp-ax yd-mkt">30 с</text>` : '';
    const hits = c.filter((_, i) => i % 3 === 0 || i === c.length - 1).map(p => `<g class="sp-pt"><circle cx="${X(p[0]).toFixed(1)}" cy="${Y(p[1]).toFixed(1)}" r="8" class="sp-hit"/>` +
      `<circle cx="${X(p[0]).toFixed(1)}" cy="${Y(p[1]).toFixed(1)}" r="3.5" class="sp-dot yd-dot"/><title>${esc(tl(p[0]))} — смотрят ${ydPct(p[1])}</title></g>`).join('');
    return `<svg class="sp-chart yd-chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Кривая удержания">${grid}${xt}${s30}<path d="${area}" class="yd-area"/><path d="${line}" class="sp-line"/>${hits}</svg>`;
  }
  // (10.12, «Аналитик», шаг 4) «Удержание подробно»: все 100 точек с секундами (у 30-минутного — каждые 18 с), главы, «голые» куски,
  // речь и горячие места на кривой; наведи на точку — глава, что на экране, фраза. Считает код Студии (retplus.py), без Claude.
  const YDH = { drop: ['резкий уход', 'err'], rise: ['пересматривают', 'ok'], stopped: ['здесь бросают', 'warn'], started: ['сюда перематывают', ''] };
  function ydCurvePlus(d) {
    const pts = (d && d.points) || [];
    if (pts.length < 2 || !d.duration) return '';
    const narrow = window.matchMedia && matchMedia('(max-width: 700px)').matches;
    const W = narrow ? 360 : 760, H = narrow ? 230 : 250, L = 38, R = 12, T = 18, B = 34, dur = d.duration, top = Math.max(1, ...pts.map(p => p.r));
    const X = s => L + Math.max(0, Math.min(1, s / dur)) * (W - L - R), Y = v => T + (1 - Math.min(v, top) / top) * (H - T - B);
    const line = pts.map((p, i) => (i ? 'L' : 'M') + X(p.sec).toFixed(1) + ' ' + Y(p.r).toFixed(1)).join(' ');
    const org = pts.filter(p => p.org != null);
    const orgLine = org.length > 1 ? `<path d="${org.map((p, i) => (i ? 'L' : 'M') + X(p.sec).toFixed(1) + ' ' + Y(p.org).toFixed(1)).join(' ')}" class="yd-org"/>` : '';
    const area = `${line} L${X(pts[pts.length - 1].sec).toFixed(1)} ${Y(0).toFixed(1)} L${X(pts[0].sec).toFixed(1)} ${Y(0).toFixed(1)} Z`;
    const grid = [0, .25, .5, .75, 1].map(v => `<line x1="${L}" x2="${W - R}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" class="yd-gl"/>` +
      `<text x="${L - 6}" y="${(Y(v) + 3).toFixed(1)}" class="sp-ax" text-anchor="end">${Math.round(v * 100)}%</text>`).join('');
    const xt = [0, .25, .5, .75, 1].map(x => `<text x="${X(x * dur).toFixed(1)}" y="${H - 18}" class="sp-ax" text-anchor="${x === 0 ? 'start' : x === 1 ? 'end' : 'middle'}">${mmss(x * dur)}</text>`).join('');
    const bare = (d.bare || []).map(b => `<rect x="${X(b.sec).toFixed(1)}" y="${T}" width="${Math.max(1, X(b.end) - X(b.sec)).toFixed(1)}" height="${(Y(0) - T).toFixed(1)}" class="yd-bare"><title>Ведущий без вставок ${b.t}, ${b.len_s} с${b.loss_rel_min != null ? ' — теряем ' + String(b.loss_rel_min).replace('.', ',') + '% зрителей в минуту' : ''}</title></rect>`).join('');
    const chs = (d.chapter_marks || []).map((c, i) => `<line x1="${X(c.sec).toFixed(1)}" x2="${X(c.sec).toFixed(1)}" y1="${T}" y2="${Y(0).toFixed(1)}" class="yd-ch"/>` +
      (narrow ? '' : `<text x="${(X(c.sec) + 3).toFixed(1)}" y="${T - 5}" class="sp-ax yd-cht">${i + 1}</text>`) + `<title>${esc(c.t + ' ' + c.title)}</title>`).join('');
    const SM = { filler: 'yd-sf', stumble: 'yd-ss', pause: 'yd-sp' };
    const marks = (d.speech_marks || []).map(m => `<line x1="${X(m.sec).toFixed(1)}" x2="${X(m.sec).toFixed(1)}" y1="${(H - 12).toFixed(1)}" y2="${(H - 4).toFixed(1)}" class="${SM[m.kind] || ''}"><title>${esc(mmss(m.sec) + ' · ' + ({ filler: 'паразит', stumble: 'запинка', pause: 'пауза' + (m.s ? ' ' + m.s + ' с' : '') }[m.kind] || '') + (m.text ? ': ' + m.text : ''))}</title></line>`).join('');
    const hs = d.hotspots || {};
    const hm = [].concat((hs.drops || []).map(h => [h, '▼', 'yd-hd']), (hs.rises || []).map(h => [h, '▲', 'yd-hr'])).map(([h, ch, cl]) =>
      `<text x="${X(h.sec).toFixed(1)}" y="${(Y(h.r) - 7).toFixed(1)}" class="${cl}" text-anchor="middle">${ch}</text>`).join('');
    const cm = d.chapter_marks || [];
    const tip = p => [mmss(p.sec) + ' — смотрят ' + ydPct(p.r) + (p.org != null ? ' (без рекламы ' + ydPct(p.org) + ')' : ''),
      p.st != null || p.sp != null ? `начали тут ${ydPct(p.st)}, бросили ${ydPct(p.sp)}` : '',
      p.rel != null ? `против похожих роликов: ${String(Math.round(p.rel * 100) / 100).replace('.', ',')} (0,5 — середина)` : '',
      p.ch != null && cm[p.ch] ? 'глава: ' + cm[p.ch].title : '', p.ins != null ? 'на экране: ' + (p.ins || 'ведущий') : '', p.ph ? '«…' + p.ph + '…»' : ''].filter(Boolean).join('\n');
    const hits = pts.map(p => `<g class="sp-pt"><rect x="${(X(p.sec) - (W - L - R) / pts.length / 2).toFixed(1)}" y="${T}" width="${((W - L - R) / pts.length).toFixed(1)}" height="${(Y(0) - T).toFixed(1)}" class="yd-hitc"/>` +
      `<circle cx="${X(p.sec).toFixed(1)}" cy="${Y(p.r).toFixed(1)}" r="3.5" class="sp-dot yd-dot"/><title>${esc(tip(p))}</title></g>`).join('');
    return `<svg class="sp-chart yd-chart yd-plus" viewBox="0 0 ${W} ${H}" role="img" aria-label="Кривая удержания по точкам">${grid}${bare}${chs}${xt}<path d="${area}" class="yd-area"/>${orgLine}<path d="${line}" class="sp-line"/>${hm}${marks}${hits}</svg>
      <div class="yd-legend faint"><span><i class="yd-lg-bare"></i>ведущий без вставок дольше 20 с</span><span>▼ резкий уход</span><span>▲ пересматривают</span>${org.length > 1 ? '<span><i class="yd-lg-org"></i>без рекламы</span>' : ''}<span><i class="yd-lg-sf"></i>паразит</span><span><i class="yd-lg-ss"></i>запинка</span><span><i class="yd-lg-sp"></i>пауза</span>${cm.length && !narrow ? '<span>цифры сверху — главы</span>' : ''}</div>
      <div class="faint yd-sub">YouTube отдаёт кривую ровно 100 точками: здесь точка — каждые ${String(d.step_s).replace('.', ',')} с. Наведи на точку — глава, что на экране и что сказано.</div>`;
  }
  function ydComments(c) {   // (11.12, шаг 6) комментарии зрителей YouTube, Facebook и Threads: сколько, тон (Claude Haiku), темы
    if (!c || !c.n) return '';
    const P = { youtube: 'YouTube', facebook: 'Facebook', threads: 'Threads' }, sh = c.share || {};
    const by = Object.entries(c.by_platform || {}).map(([p, n]) => `${P[p] || p} ${n}`).join(' · ');
    const tone = c.toned ? [['pos', 'позитив'], ['neu', 'нейтрально'], ['neg', 'негатив'], ['spam', 'спам']].filter(([k]) => sh[k]).map(([k, t]) => `${t} ${ydPct(sh[k])}`).join(' · ') : 'тон размечается раз в сутки';
    const tops = (c.topics || []).map(t => `<span class="yd-lb">${esc(t.topic)}: <b>${t.n}</b></span>`).join('');
    return `<div class="label yd-gap">Комментарии зрителей</div><div class="faint yd-sub">${c.n} — ${esc(by)}. ${esc(tone)}.</div>${tops ? `<div class="yd-lbs">${tops}</div>` : ''}`;
  }
  function ydReview(e) {   // (11.12, шаг 5) «Где уходили и что было на экране»: кадры горячих мест + что сказал Gemini
    const v = (e.detail || {}).review;
    if (!v || v.status === 'none') return '';
    const head = '<div class="label yd-gap">Где уходили и что было на экране</div>';
    const msg = { nokey: 'Разбор кадров ждёт ключ Gemini: Настройки → Ключи сервисов.', limit: 'Разбор не сделан — лимит денег: ' + (v.error || ''),
      error: 'Разбор не вышел: ' + (v.error || '') + '. Студия попробует ещё раз через несколько часов.', skipped: v.error || 'Разбирать нечего.', running: 'Разбор идёт…' }[v.status];
    if (v.status !== 'ready') return head + `<div class="faint yd-sub">${esc(msg || v.error || '')}</div>`;
    const pp = x => String(x).replace('.', ',');
    const rows = (v.spots || []).map(s => { const [t, cl] = YDH[s.kind] || [s.kind, ''];
      const val = s.value == null ? '' : s.kind === 'drop' ? `−${ydPct(s.value)}` : s.kind === 'rise' ? `+${ydPct(s.value)}` : ydPct(s.value);
      const conf = s.confidence != null ? ` <span class="faint">· уверенность ${pp(Math.round(s.confidence * 100))}%</span>` : '';
      const th = (s.frames || []).map(f => `<figure><img loading="lazy" src="/api/video_review/${encodeURIComponent(e.id)}/frame/${f.t_ms}" alt=""><figcaption>${esc(f.marker)} ${mmss(f.t_ms / 1000)}</figcaption></figure>`).join('');
      return `<div class="yd-hs"><div class="yd-hs-h"><b class="num">${esc(s.from_t || '')}–${esc(s.t || '')}</b><span class="badge ${cl}">${t}</span><span class="num">${val}</span>${s.cause_ru ? `<b>${esc(s.cause_ru)}</b>${conf}` : ''}${s.chapter ? `<span class="faint">${esc(s.chapter)}</span>` : ''}</div>
        ${th ? `<div class="yd-vr-th">${th}</div>` : ''}<div class="yd-hs-b">${s.seen ? `<span>на кадрах: ${esc(s.seen)}</span>` : ''}${s.why ? `<span>${esc(s.why)}</span>` : ''}</div></div>`; }).join('');
    return head + `<div class="yd-hss">${rows}</div><div class="faint yd-sub">Кадры — 3 до и 3 после места, плюс начало вставок рядом. Смотрел ${esc(v.model || 'Gemini')}${v.usd ? ', $' + Number(v.usd).toFixed(4) : ''}. Это догадка по картинке и словам: проверяй глазами.</div>`;
  }
  function ydPlus(d, views) {   // горячие места, сюжеты на кривой, «голые» куски, признаки выпуска
    if (!d || d.error) return d && d.error ? `<div class="note">Удержание подробно не посчиталось: ${esc(d.error)}</div>` : '';
    const few = views != null && views < 300 ? `<div class="faint yd-sub">Зрителей пока мало (${fmtN(views)}): один ушедший человек — заметный скачок кривой, поэтому выводы по сюжетам и местам грубые. Смотри на повторяющееся из выпуска в выпуск.</div>` : '';
    const f = d.features || {}, hs = d.hotspots || {}, pp = v => v == null ? '—' : String(v).replace('.', ',');
    const hook = (d.hook || []).map(h => `${h.t} — <b>${ydPct(h.r)}</b>`).join(' · ');
    const chip = (t, v) => v == null || v === '' ? '' : `<span class="yd-lb">${t}: <b>${v}</b></span>`;
    const feats = [chip('крючок (точки 1–3)', hook), chip('в крючке', (f.hook_kind || []).join(', ')), chip('вступление до 1-го сюжета', f.intro_s != null ? mmss(f.intro_s) : null),
      chip('первая вставка', f.first_insert_s != null ? mmss(f.first_insert_s) : null), chip('вставок в минуту', f.inserts_per_min != null ? pp(f.inserts_per_min) : null),
      chip('средний план', f.avg_shot_s != null ? pp(f.avg_shot_s) + ' с' : null), chip('ведущий во весь кадр', f.host_share != null ? ydPct(f.host_share) : null),
      chip('сюжет, медиана', f.story_med_s != null ? mmss(f.story_med_s) : null), chip('слов в минуту', f.wpm != null ? Math.round(f.wpm) : null),
      chip('против похожих по длине', d.rel_median != null ? pp(Math.round(d.rel_median * 100) / 100) + ' (0,5 — середина)' : null),
      chip('теряем в минуту', d.loss_rel_min != null ? pp(d.loss_rel_min) + '% зрителей' : null)].filter(Boolean).join('');
    const vo = d.voice || {}, dv = d.drops_voice || {};   // (11.12, шаг 10) тембр и подача голоса — кодом по звуку ролика
    const vEnd = x => x == null || Math.abs(x) < 0.3 ? 'ровно' : x < 0 ? `монотоннее на ${pp(Math.abs(x))}` : `живее на ${pp(x)}`;
    const voiceHtml = vo.pitch_hz ? `<div class="label yd-gap">Голос</div><div class="yd-lbs">${[chip('подача', vo.label), chip('живость', pp(vo.pitch_st) + ' полутона'),
      chip('высота', Math.round(vo.pitch_hz) + ' Гц'), chip('громкость', pp(vo.loud_db) + ' дБ'), chip('перепады громкости', pp(vo.loud_range_db) + ' дБ'),
      chip('к концу', vo.end_vs_start_st != null ? vEnd(vo.end_vs_start_st) + (vo.end_vs_start_db != null ? `, ${vo.end_vs_start_db < 0 ? 'тише' : 'громче'} на ${pp(Math.abs(vo.end_vs_start_db))} дБ` : '') : null),
      chip('монотонных минут', vo.mono_min_share != null ? ydPct(vo.mono_min_share) : null),
      chip('в местах резкого ухода', dv.st != null ? pp(dv.st) + ' полутона' : null)].filter(Boolean).join('')}</div>
      <div class="faint yd-sub">Живость — насколько гуляет высота голоса: меньше 1,8 полутона — монотонно, больше 3,2 — живо. Громкость сравнивай между выпусками с той же петличкой. Вклейки не считаются.</div>` : '';
    const hsList = ['drops', 'rises', 'stopped', 'started'].flatMap(k => (hs[k] || []).map(h => h)).sort((a, b) => a.sec - b.sec);
    const hsRows = hsList.map(h => { const [t, cl] = YDH[h.kind] || [h.kind, ''], sp = h.speech || {};
      const said = [sp.fillers ? `паразитов ${sp.fillers}` : '', sp.stumbles ? `запинок ${sp.stumbles}` : '', sp.pause_s ? `пауза ${pp(sp.pause_s)} с` : '',
        h.voice ? `голос ${pp(h.voice.st)} полутона${vo.pitch_st && h.voice.st < vo.pitch_st * 0.7 ? ' (монотоннее обычного)' : ''}` : ''].filter(Boolean).join(', ');
      const val = h.kind === 'drop' ? `−${ydPct(h.value)}` : h.kind === 'rise' ? `+${ydPct(h.value)}` : ydPct(h.value);
      return `<div class="yd-hs"><div class="yd-hs-h"><b class="num">${h.from_t}–${h.t}</b><span class="badge ${cl}">${t}</span><span class="num">${val}</span>${h.chapter ? `<span class="faint">${esc(h.chapter)}</span>` : ''}</div>
        <div class="yd-hs-b">${h.insert != null ? `<span>на экране: ${esc(h.insert || 'ведущий без вставки')}</span>` : ''}${said ? `<span>речь: ${said}</span>` : ''}${h.phrase ? `<span class="faint">«…${esc(h.phrase)}…»</span>` : ''}</div></div>`; }).join('');
    const ch = d.chapters || [], st = d.strongest, wk = d.weakest;
    const chRows = ch.map(c => `<tr class="${st && st.n === c.n ? 'yd-best' : wk && wk.n === c.n ? 'yd-worst' : ''}"><td>${c.n}. ${esc(c.title)}${c.memo ? ` <span class="faint">· ${esc((MEM_CLS[c.memo] || [0, c.memo])[1])}</span>` : ''}</td>
      <td class="r num">${c.t}</td><td class="r num">${mmss(c.len_s)}</td><td class="r num">${ydPct(c.r_start)}</td><td class="r num"><b>${pp(c.loss_rel_min)}%</b></td>
      <td class="r num">${c.accel_t || '—'}</td><td class="r num">${c.wpm != null ? Math.round(c.wpm) : '—'}</td><td class="r num">${(c.speech || {}).fillers || 0}</td><td class="r num">${c.voice ? pp(c.voice.st) : '—'}</td></tr>`).join('');
    const bare = d.bare || [];
    return `${feats ? `<div class="yd-lbs">${feats}</div>` : ''}${few}${voiceHtml}
      ${hsRows ? `<div class="label yd-gap">Горячие места</div><div class="yd-hss">${hsRows}</div>` : ''}
      ${chRows ? `<div class="label yd-gap">Сюжеты на кривой</div><div class="scroll-x"><table class="table yd-chs"><thead><tr><th>Сюжет</th><th class="r">Начало</th><th class="r">Длина</th><th class="r">Смотрят в начале</th><th class="r">Уходят в минуту</th><th class="r">Ускоряется с</th><th class="r">Слов/мин</th><th class="r">Паразитов</th><th class="r" title="Живость голоса: разброс высоты в полутонах">Голос</th></tr></thead><tbody>${chRows}</tbody></table></div>
        <div class="faint yd-sub">«Уходят в минуту» — доля тех, кто смотрел в начале сюжета.${st ? ` Сильнее всего держит «${esc(st.title)}» (${pp(st.loss_rel_min)}% в минуту)${st.next ? `, после него «${esc(st.next.title)}» — ${pp(st.next.loss_rel_min)}%` : ''}.` : ''}${wk ? ` Хуже всего — «${esc(wk.title)}» (${pp(wk.loss_rel_min)}%).` : ''}</div>` : ''}
      ${bare.length ? `<div class="label yd-gap">Ведущий без вставок дольше 20 с</div><div class="yd-lbs">${bare.map(b => `<span class="yd-lb">${b.t}, ${b.len_s} с${b.loss_rel_min != null ? ` — уходят ${pp(b.loss_rel_min)}%/мин` : ''}</span>`).join('')}</div>
        ${d.bare_vs_all != null ? `<div class="faint yd-sub">В таких кусках уходят в ${pp(d.bare_vs_all)} раза ${d.bare_vs_all >= 1 ? 'быстрее' : 'медленнее'}, чем в среднем по выпуску.</div>` : ''}` : ''}`;
  }
  function ydTraffic(t) {   // откуда пришли: доли источников, как в YouTube Studio → «Источники трафика»
    const l = (t && t.list) || [];
    if (!l.length) return '<div class="sp-nochart faint">пока нет данных</div>';
    return `<div class="yd-tr">${l.slice(0, 7).map(s => `<div class="yd-tr-r" title="${esc(s.key)}: ${s.views} просм.${s.minutes != null ? ', ' + Math.round(s.minutes) + ' мин просмотра' : ''}">
        <span class="yd-tr-n">${esc(s.name)}</span><span class="yd-tr-b"><i style="width:${Math.max(2, Math.round(s.share * 100))}%"></i></span><b class="num">${ydPct(s.share)}</b></div>`).join('')}</div>
      <div class="faint yd-sub">${fmtN(t.views)} ${plural(t.views || 0, 'просмотр', 'просмотра', 'просмотров')} по данным YouTube на ${ydDay(t.day)}</div>`;
  }
  function ydSnaps(s) {   // числа на одинаковый возраст выпуска: через сутки, 7 и 30 дней после публикации
    const ages = [['d1', '1 день'], ['d7', '7 дней'], ['d30', '30 дней']];
    const LB = { youtube: 'YouTube', facebook: 'Facebook', threads: 'Threads', instagram: 'Instagram', telegram: 'Telegram' };
    const pls = Object.keys(LB).filter(p => ages.some(([k]) => ((s || {})[k] || {})[p]));
    if (!pls.length) return '<div class="faint yd-sub">первый снимок — через сутки после публикации</div>';
    return `<div class="scroll-x"><table class="table yd-snap"><thead><tr><th>Просмотры через</th>${ages.map(([, t]) => `<th class="r">${t}</th>`).join('')}</tr></thead>
      <tbody>${pls.map(p => `<tr><td>${LB[p]}</td>${ages.map(([k]) => { const v = ((s || {})[k] || {})[p];
        return `<td class="r num">${v ? (v.views == null ? '—' : fmtN(v.views)) + (p === 'youtube' && v.avg_pct != null ? `<small class="faint"> · досмотр ${Math.round(v.avg_pct)}%</small>` : '') : '<span class="faint">—</span>'}</td>`; }).join('')}</tr>`).join('')}</tbody></table></div>`;
  }
  const ydCover = (l, sm) => l && l.cover_template ? `<span class="yd-lb${sm ? ' sm' : ''}"><i class="yd-sw" style="background:${esc(l.cover_hex || 'var(--faint)')}"></i>${sm ? '' : 'обложка: '}${esc(l.cover_name || l.cover_template)}${!sm && l.cover_color_name ? ' · ' + esc(l.cover_color_name) : ''}${!sm && l.cover_by === 'legacy' ? ' (прежняя)' : ''}</span>` : '';
  function ydLabels(l) {   // метки выпуска: по ним месячный разбор ищет, что сработало
    if (!l || !Object.keys(l).length) return '';
    const bits = [ydCover(l)];
    if (l.recorded_hour != null) bits.push(`<span class="yd-lb">записан: ${YD_WD[((l.weekday || 1) - 1) % 7]}, ${l.recorded_hour}:00</span>`);
    if (l.minutes != null) bits.push(`<span class="yd-lb">${String(l.minutes).replace('.', ',')} мин</span>`);
    if (l.stories) bits.push(`<span class="yd-lb">сюжетов: ${l.stories}</span>`);
    if (l.shorts) bits.push(`<span class="yd-lb">шортсов: ${l.shorts}</span>`);
    const mem = Object.entries(l.memory || {});
    if (mem.length) bits.push(`<span class="yd-lb">память: ${mem.map(([k, n]) => `${esc((MEM_CLS[k] || [0, k])[1])} ${n}`).join(' · ')}</span>`);
    const mix = Object.entries(l.sources_mix || {}).slice(0, 3);
    if (mix.length) bits.push(`<span class="yd-lb">откуда сюжеты: ${mix.map(([k, v]) => `${esc(k)} ${Math.round(v * 100)}%`).join(' · ')}</span>`);
    if (l.opening) bits.push(`<span class="yd-lb">начало: «${esc(l.opening)}»</span>`);
    const wd = (l.words || []).map(w => `<span class="yd-lb wd-lb" title="Слова и упаковка: метки считает код, эмоцию — Claude Haiku (или словарь)"><b>${esc(w.place)}:</b> ${(w.bits || []).map(esc).join(' · ')}</span>`).join('');
    return `<div class="yd-lbs">${bits.filter(Boolean).join('')}</div>${wd ? `<div class="yd-lbs wd-lbs">${wd}</div>` : ''}`;
  }
  const ydCtr = e => { const r = (e && e.reach) || {}, w = r.week1 || {};
    return w.ctr != null ? { v: w.ctr, imp: w.impressions, wk: true } : r.ctr != null ? { v: r.ctr, imp: r.impressions } : null; };

  async function pageYtDeep(view, params) {
    view.innerHTML = head('Статистика', 'YouTube подробно: как кликают на обложку, где уходят зрители и откуда приходят — по каждому выпуску. Собирает n8n раз в сутки, считает код, без Claude',
      statModes('yt', params.get('dir'))) + loading();
    let d;
    try { d = await api('/api/ytdeep?direction=' + encodeURIComponent(params.get('dir') || 'news')); }
    catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const dir = d.direction || {}, eps = d.episodes || [], st = d.state || {}, bt = d.by_template || [];
    const dirPick = (d.directions || []).length > 1 ? `<div class="sp-dirs">${d.directions.map(x =>
      `<a class="chip${x.id === dir.id ? ' on' : ''}" href="#/stats?yt=1&dir=${encodeURIComponent(x.id)}">${esc(x.name)}${x.on ? '' : ' · выкл'}</a>`).join('')}</div>` : '';
    const tone = s => ({ ok: 'ok', waiting: 'warn', need_cred: 'err', need_api: 'err', error: 'err' }[s] || '');
    const stLine = (lbl, x) => x ? `<div class="yd-st"><span class="badge ${tone(x.state)}">${esc(lbl)}</span><span>${esc(x.text)}</span></div>` : '';
    const stateCard = `<div class="card yd-state"><div class="card-b">${stLine('CTR обложки', st.ctr)}${stLine('Удержание и трафик', st.deep)}</div></div>`;
    const topSrc = e => { const s = ((e.traffic || {}).list || [])[0]; return s ? `${esc(s.name)} <span class="faint">${ydPct(s.share)}</span>` : '<span class="faint">—</span>'; };
    const cmp = `<div class="card"><div class="card-h"><h2>Сравнение выпусков</h2><span class="faint">нажми строку — подробно ниже</span></div>
      <div class="card-b scroll-x yd-cmpw"><table class="table yd-cmp"><thead><tr><th>Выпуск</th><th>Обложка</th><th class="r">CTR</th><th class="r">Показы</th><th class="r">Через 30 с</th><th class="r">До середины</th><th class="r">Средний досмотр</th><th>Откуда больше всего</th></tr></thead>
      <tbody>${eps.map(e => { const c = ydCtr(e), r = e.retention || {};
        return `<tr class="yd-row" data-ep="${esc(e.id)}"><td class="yd-t"><span class="faint">${ydDay(e.published)}</span><b title="${esc(e.title)}">${esc(e.title)}</b></td><td>${ydCover(e.labels, true) || '<span class="faint">—</span>'}</td>
          <td class="r num">${c ? `<b>${ydPct(c.v)}</b>` : '—'}</td><td class="r num">${c && c.imp != null ? fmtN(c.imp) : '—'}</td>
          <td class="r num">${ydPct(r.at30s)}</td><td class="r num">${ydPct(r.at50)}</td><td class="r num">${ydPct(r.avg)}</td><td>${topSrc(e)}</td></tr>`; }).join('')}</tbody></table>
      <div class="yd-cmp-m">${eps.map(e => { const c = ydCtr(e), r = e.retention || {};   // телефон: те же числа строкой под названием
        const bits = [c ? `CTR <b>${ydPct(c.v)}</b>` : '', r.at30s != null ? `30 с <b>${ydPct(r.at30s)}</b>` : '', r.at50 != null ? `середина <b>${ydPct(r.at50)}</b>` : '',
          r.avg != null ? `досмотр <b>${ydPct(r.avg)}</b>` : ''].filter(Boolean);
        return `<div class="yd-row yd-m" data-ep="${esc(e.id)}"><div><span class="faint">${ydDay(e.published)}</span> ${esc(e.title)}</div>
          <div class="yd-m-n">${ydCover(e.labels, true)}${bits.length ? bits.map(b => `<span class="yd-mb">${b}</span>`).join('') : '<span class="faint">YouTube ещё не отдал цифры</span>'}</div></div>`; }).join('')}</div></div></div>`;
    const tplCard = `<div class="card"><div class="card-h"><h2>CTR по шаблонам обложки</h2><span class="faint">клики ÷ показы за первую неделю выпусков</span></div><div class="card-b">${bt.length
      ? `<div class="scroll-x"><table class="table yd-tpl"><thead><tr><th>Шаблон</th><th class="r">CTR</th><th class="r">Показы</th><th class="r">Выпуски</th></tr></thead><tbody>${bt.map(b =>
          `<tr><td>${esc(b.name)}</td><td class="r num"><b>${ydPct(b.ctr)}</b></td><td class="r num">${fmtN(b.impressions)}</td><td class="r num">${b.episodes}</td></tr>`).join('')}</tbody></table></div>
        <div class="faint yd-sub">Вывод «шаблон работает» — когда у него 3–4 выпуска и больше: один выпуск решает тема, а не обложка.</div>`
      : `<div class="faint">Появится с первыми отчётами CTR: сравним шаблоны (два фото, цитата, крупная цифра…) по доле кликов.</div>`}</div></div>`;
    const help = `<div class="card"><div class="card-h"><h2>Как читать</h2></div><div class="card-b yd-help">
      <p><b>CTR обложки</b> — сколько из увидевших обложку нажали. По справке YouTube, у половины каналов и видео он от 2 до 10%.</p>
      <p><b>Через 30 с</b> — сколько зрителей ещё смотрят на 30-й секунде: здесь уходит больше всего людей.</p>
      <p><b>Средний досмотр</b> — какую часть ролика смотрят в среднем. «Лучше, чем у N% роликов той же длины» — сравнение от самого YouTube, 50% — середина.</p>
      <p><b>Цифры через сутки, 7 и 30 дней</b> — свежий выпуск сравниваем со старым на одинаковом возрасте.</p></div></div>`;
    const epCard = e => {
      const r = e.retention, c = ydCtr(e);
      const k = (lbl, v, sub) => `<div class="yd-k"><span class="faint">${lbl}</span><b class="num">${v}</b>${sub ? `<small class="faint">${sub}</small>` : ''}</div>`;
      const none = !r && !c && !e.traffic;   // свежий выпуск: YouTube ещё ничего не отдал — коротко, без пустых графиков
      return `<div class="card yd-ep" id="yd-${esc(e.id)}"><div class="card-h"><h2>${esc(e.title)}</h2><span class="faint">${e.published ? 'вышел ' + ydDay(e.published) + ' · ' : ''}<a href="${esc(e.url)}" target="_blank" rel="noopener">▶ YouTube</a></span></div>
        <div class="card-b">${e.error ? `<div class="note">Не удалось посчитать: ${esc(e.error)}</div>` : ''}${none ? `<div class="faint yd-none">Удержание и откуда пришли зрители появятся на 2-й день после публикации, CTR обложки — с отчётами YouTube.</div>` : `
          <div class="yd-ks">${k('CTR обложки', c ? ydPct(c.v) : '—', c ? `${fmtN(c.imp)} ${plural(c.imp || 0, 'показ', 'показа', 'показов')}${c.wk ? ' за 1-ю неделю' : ''}` : 'ждём отчёты YouTube')}
            ${k('Через 30 с', r ? ydPct(r.at30s) : '—', 'ещё смотрят')}${k('До середины', r ? ydPct(r.at50) : '—', 'досмотрели до половины')}
            ${k('Средний досмотр', r ? ydPct(r.avg) : '—', r && r.rel_median != null ? `лучше, чем у ${Math.round(r.rel_median * 100)}% роликов той же длины` : '')}</div>
          ${e.detail && e.detail.points ? `<div class="label">Удержание по точкам <span class="faint">· на ${ydDay(e.detail.day || (r || {}).day)}</span></div>${ydCurvePlus(e.detail)}${ydPlus(e.detail, (e.traffic || {}).views)}${ydReview(e)}${ydComments(e.comments)}
            <div class="label yd-gap">Откуда пришли</div>${ydTraffic(e.traffic)}`
          : `<div class="yd-two"><div><div class="label">Удержание${r ? ` <span class="faint">· на ${ydDay(r.day)}</span>` : ''}</div>${ydCurve(r)}${r && r.steepest_min != null ? `<div class="faint yd-sub">Сильнее всего уходят около ${mmss(r.steepest_min * 60)}</div>` : ''}</div>
            <div><div class="label">Откуда пришли</div>${ydTraffic(e.traffic)}</div></div>${e.detail && e.detail.error ? ydPlus(e.detail) : ''}`}`}
          <div class="label yd-gap">Цифры на одинаковый возраст выпуска</div>${ydSnaps(e.snapshots)}
          ${ydLabels(e.labels)}</div></div>`;
    };
    view.lastElementChild.outerHTML = dirPick + (dir.on ? '' : `<div class="note" style="margin-bottom:14px"><b>У направления «${esc(dir.name || '')}» сбор выключен</b> Включается в «Направлениях»: «Статистика YouTube: CTR, удержание, трафик».</div>`) + stateCard +
      (eps.length ? cmp + `<div class="grid two yd-top">${tplCard}${help}</div><div class="sp-group">По выпускам</div>${eps.map(epCard).join('')}`
        : `<div class="card"><div class="empty"><b>Выпусков на YouTube у направления «${esc(dir.name || '')}» пока нет</b>Как опубликуешь — через 2 дня появятся удержание и источники трафика, CTR — с отчётами YouTube</div></div>`);
    const go = id => { const el = view.querySelector('#yd-' + CSS.escape(id)); if (el) { el.scrollIntoView({ behavior: 'smooth', block: 'start' }); el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash'); } };
    view.querySelectorAll('.yd-row').forEach(tr => tr.addEventListener('click', () => go(tr.dataset.ep)));
    if (params.get('ep')) setTimeout(() => go(params.get('ep')), 60);   // пришёл из «Площадок» по строке выпуска
  }
  // ---------- Месяц (10.12, этап 4 плана PDF 8.12 — «CRM»): месячный пакет для разбора и журнал экспериментов ----------
  // Считает код Студии (monthpack.py), без Claude. Раз в месяц Claude берёт тот же пакет через коннектор (month_pack) и пишет
  // отчёт и стратегию (docs/МЕСЯЧНЫЙ_РАЗБОР.md). Здесь: полнота, площадки, лучшие и худшие, журнал экспериментов, речь, производство.
  const MP_PL = { youtube: 'YouTube', facebook: 'Facebook', threads: 'Threads', instagram: 'Instagram', telegram: 'Telegram' };
  const MP_ST = { planned: ['в плане', ''], running: ['идёт', 'warn'], done: ['закончен', 'ok'], dropped: ['отменён', ''] };
  const MP_VD = { worked: 'сработало', failed: 'не сработало', unclear: 'пока непонятно' };
  // (11.12, «Аналитик» шаг 9) «Слова и упаковка»: группы признаков заголовка, обложки и первых ≈54 с; вывод — только по порогу честности
  function mpWordsCard(w, did) {
    if (!w || !w.v) return '';
    const ch = w.channel || {}, c = w.cfg || {};
    const sgn = v => v == null ? '—' : (v > 0 ? '+' : '') + String(Math.round(v * 1000) / 10).replace('.', ',') + '%';
    const VD = { works: ['работает', 'ok'], hurts: ['вредит', 'err'], unclear: ['пока непонятно', ''] };
    const NEG = /^(без |не главная|утверждение|нет негативных)/;   // «обратные» группы — только если у них есть вывод
    const gs = (w.groups || []).filter(g => g.verdict !== 'unclear' || (g.n >= 2 && !NEG.test(g.key)))
      .sort((a, b) => (a.verdict === 'unclear') - (b.verdict === 'unclear') || b.n - a.n);
    const rowG = g => { const [vl, tone] = VD[g.verdict] || VD.unclear, op = g.place === 'o';
      return `<tr><td>${esc(g.key)}</td><td class="r num">${g.n}</td>
        <td class="r num">${op ? (g.hook != null ? ydPct(g.hook) : '—') : (g.ctr_smooth != null ? ydPct(g.ctr_smooth) : '—')}</td>
        <td class="r num">${sgn(op ? g.hook_diff : g.ctr_diff)}</td><td class="r num">${g.resid != null ? '×' + String(g.resid).replace('.', ',') : '—'}</td>
        <td><span class="badge ${tone}" title="${esc(g.why || '')}">${vl}</span>${g.verdict === 'unclear' && g.why ? ` <small class="faint">${esc(g.why)}</small>` : ''}</td></tr>`; };
    const place = (p, name, mlab) => { const xs = gs.filter(g => g.place === p);
      return xs.length ? `<tr class="wd-pl"><th colspan="6">${name}</th></tr><tr class="wd-h"><td class="faint">группа</td><td class="r faint">выпуски</td><td class="r faint">${mlab}</td><td class="r faint">против ${p === 'o' ? 'всех' : 'канала'}</td><td class="r faint">остаток</td><td class="faint">вывод</td></tr>${xs.map(rowG).join('')}` : ''; };
    const tbl = gs.length ? `<div class="scroll-x"><table class="table wd-t"><tbody>${place('t', 'Заголовок', 'CTR сглаж.')}${place('c', 'Обложка', 'CTR сглаж.')}${place('o', 'Начало: первые ≈54 с', 'точки 2–3')}</tbody></table></div>`
      : `<div class="faint">Метки появятся у выпусков после публикации (раз в час), числа — с отчётами CTR YouTube.</div>`;
    const hy = w.hypotheses || {}, hf = (hy.features || []).filter(h => h.hypothesis);
    const hyp = hy.videos ? `<div class="label yd-gap">Гипотезы из чужих выбросов <span class="faint">· ${hy.videos} роликов за ${hy.days} дней, выбросов ${hy.outliers}</span></div>${hf.length
      ? `<ul class="wd-hyp">${hf.map(h => `<li>у выбросов чаще <b>${esc(h.label)}</b>: ${ydPct(h.share_out)} против ${ydPct(h.share_all)} у всех <button class="btn small" data-wflag="${esc(h.flag)}" title="Эксперимент «по меткам», метрика — CTR 1-й недели">В журнал</button></li>`).join('')}</ul>
        <div class="faint yd-sub">Это идеи для опыта, а не доказательство: у чужого канала своя тема и аудитория.</div>`
      : `<div class="faint">${esc(hy.note || 'Перевеса признаков у выбросов пока нет.')}</div>`}` : '';
    const ab = w.ab || {}, ar = ab.results || {};
    const abl = ab.n ? `<div class="label yd-gap">A/B-тесты YouTube за месяц</div><div class="faint yd-sub">${ab.n}: победитель ${ar.winner || 0}, одинаково ${ar.same || 0}, неясно ${ar.unclear || 0}${Object.keys(ab.winners || {}).length ? ' · побеждали: ' + Object.entries(ab.winners).map(([k, n]) => `«${esc(k)}» ${n}`).join(', ') : ''}</div>` : '';
    const er = w.emo_run || {};
    const emo = er.err ? `<div class="note wd-note">Эмоцию пока размечает словарь: Claude Haiku не ответил (${esc(String(er.err).slice(0, 120))}).</div>` : '';
    return `<div class="card wd"><div class="card-h"><h2>Слова и упаковка</h2><span class="faint">CTR канала за ${c.ch_days || 60} дней: <b>${ch.ctr != null ? ydPct(ch.ctr) : '—'}</b> · размечено ${w.labeled || 0} из ${w.of || 0}</span></div><div class="card-b">
      ${emo}${tbl}<div class="faint yd-sub">«Работает / вредит» — только если в группе ≥ ${c.min_n || 5} выпусков, разница ≥ ${Math.round((c.ctr_x || .15) * 100)}% (точки 2–3 — ≥ ${Math.round((c.hook_x || .05) * 100)}%) и в прошлом месяце так же. CTR сглажен к уровню канала: маленькая группа почти не отходит от общего. Остаток — просмотры на 7-й день против ожидаемых по похожим выпускам (сила новостного дня и класс сюжетов): ×1 — как ожидали.</div>
      ${hyp}${abl}</div></div>`;
  }
  const MP_MON = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'];
  const mpShift = (m, k) => { const [y, mo] = m.split('-').map(Number); return new Date(Date.UTC(y, mo - 1 + k, 1)).toISOString().slice(0, 7); };
  const mpName = m => MP_MON[Number(m.slice(5, 7)) - 1] + ' ' + m.slice(0, 4);
  const mpV = (k, v) => v == null ? '—' : /ctr|^ret_/.test(k) ? ydPct(v) : k === 'yt_d7_avg_pct' ? Math.round(v) + '%' : fmtN(Math.round(v));

  // (10.12, «Аналитик» шаг 3) месячный отчёт сам: Opus пишет по готовым числам, код и Sonnet проверяют; советы — «Принять / Отклонить / Изменить»
  const AN_ST = { running: ['собирается', 'warn'], ready: ['готов', 'ok'], sent: ['отправлен в Telegram', 'ok'], error: ['ошибка', 'err'] };
  const AN_CONF = { 'уверенно': 'ok', 'похоже': '', 'пока непонятно': 'warn' };
  const AN_RS = { proposed: ['предложен', ''], accepted: ['принят', 'ok'], rejected: ['отклонён', ''], done: ['сделан', 'ok'], not_done: ['не сделан', 'warn'] };
  let anPoll = null;
  function mpAutoCard(an, did, m) {
    const r = an.report, q = encodeURIComponent, mets = an.metrics || {};
    const fileUrl = (k, inl) => `/api/analyst/file?direction=${q(did)}&month=${q(m)}&kind=${k}${inl ? '&inline=1' : ''}`;
    const [sl, tone] = r ? (AN_ST[r.status] || [r.status, '']) : ['ещё не было', ''];
    const head = `<div class="mp-exp-h"><span class="badge ${tone}">${esc(sl)}</span>${r && r.stage && r.status === 'running' ? `<span class="faint">${esc(r.stage)}…</span>` : ''}
      ${r && r.updated_at ? `<span class="faint">${esc(dt(r.updated_at) || '')}</span>` : ''}${r && r.error ? `<span class="faint">${esc(r.error)}</span>` : ''}</div>`;
    const acts = [r && r.has_html ? `<a class="btn small" href="${fileUrl('html', 1)}" target="_blank" rel="noopener">Открыть отчёт</a>` : '',
      r && r.has_pdf ? `<a class="btn small" href="${fileUrl('pdf')}" download>${I.download}PDF</a>` : '',
      r && ['ready', 'sent'].includes(r.status) ? `<button class="btn small" id="an-send" data-id="${r.id}">Отправить в Telegram</button>` : '',
      an.running || (r && r.status === 'running') ? '' : `<button class="btn small${r ? '' : ' primary'}" id="an-run">${r ? 'Собрать заново' : 'Собрать отчёт сейчас'}</button>`].filter(Boolean).join('');
    const rep = (r && r.report) || {};
    const sum = (rep.summary || []).filter(c => !c.struck);
    const sumHtml = sum.length ? `<ul class="an-sum">${sum.map(c => `<li>${esc(c.text)} <span class="yd-lb sm ${AN_CONF[c.confidence] || ''}">${esc(c.confidence)}</span></li>`).join('')}</ul>` : '';
    const recs = an.recs || [];
    const recRow = x => {
      const [rs, rt] = AN_RS[x.status] || [x.status, ''];
      const btn = x.status === 'proposed' ? `<button class="btn small primary" data-rec="${x.id}" data-ra="accept">Принять</button><button class="btn small" data-rec="${x.id}" data-ra="reject">Отклонить</button><button class="btn small" data-rec="${x.id}" data-ra="edit">Изменить</button>`
        : x.status === 'accepted' ? `<button class="btn small" data-rec="${x.id}" data-ra="edit">Изменить</button><span class="faint">в журнале экспериментов «в плане» — начни его там, когда готов</span>` : '';
      return `<div class="mp-exp" data-recbox="${x.id}"><div class="mp-exp-h"><span class="badge ${rt}">${esc(rs)}</span><span class="yd-lb sm">${x.kind === 'experiment' ? 'эксперимент' : 'правка'} · ${esc(x.area)}</span><b>${esc(x.title)}</b></div>
        <div class="mp-exp-t">${esc(x.text)}</div>${x.change ? `<div class="mp-exp-t faint">Меняем: ${esc(x.change)}</div>` : ''}
        <div class="faint mp-exp-s">Метрика: ${esc(mets[x.metric_key] || x.metric_key)} (${x.expect === 'down' ? 'ждём снижение' : 'ждём рост'}) · порог: ${esc(x.threshold || '—')} · срок ${x.days} дн.${x.rollback ? ' · откат: ' + esc(x.rollback) : ''}</div>
        ${btn ? `<div class="form-row mp-acts">${btn}</div>` : ''}</div>`;
    };
    // (25.12, задача 85) сверху — вывод и один эксперимент, остальные советы и A/B-тесты раскрываются
    const top1 = recs.find(x => x.kind === 'experiment' && x.status !== 'rejected') || recs.find(x => x.status !== 'rejected'), others = recs.filter(x => x !== top1);
    const mainText = rep.main && rep.main.text && !rep.main.struck ? rep.main.text : '';
    const recHtml = top1 ? `<h3>Один эксперимент</h3>${recRow(top1)}` : '';
    const moreHtml = others.length ? `<details class="fold"><summary>Ещё ${others.length === 1 ? 'совет' : 'советы'} <span class="faint">${others.length}</span></summary>${others.map(recRow).join('')}</details>` : '';
    const marks = r ? (r.remarks || []).filter(x => x.problem).length + (r.issues || []).filter(x => !x.hard).length : 0;
    const ab = an.ab || [], abr = an.ab_results || {};
    const abList = ab.length ? `<ul class="mp-top">${ab.map(x => `<li><span class="faint">${ydDay(x.day)}</span> ${esc(x.variants)} → <b>${esc(abr[x.result] || x.result)}</b>${x.winner ? ' «' + esc(x.winner) + '»' : ''}${x.note ? ` <small class="faint">· ${esc(x.note)}</small>` : ''}</li>`).join('')}</ul>` : '<div class="faint">За этот месяц итогов A/B-тестов нет.</div>';
    const abForm = `<details class="mp-new"><summary class="btn small">＋ Итог A/B-теста обложки</summary><div class="mp-form">
      <div class="faint">YouTube не отдаёт итог «Тестирования и сравнения» через API — запиши его здесь, он войдёт в месячный отчёт.</div>
      <div class="form-row"><label class="faint">День выпуска <input class="input" type="date" id="ab-day"></label>
        <input class="input" id="ab-var" placeholder="Варианты: «лицо» против «карта»" style="flex:1;min-width:200px" maxlength="300"></div>
      <div class="form-row"><select class="input" id="ab-res"><option value="winner">Победитель</option><option value="same">Одинаково</option><option value="unclear">Неясно</option></select>
        <input class="input" id="ab-win" placeholder="Какой победил" style="flex:1;min-width:140px" maxlength="120">
        <input class="input" id="ab-note" placeholder="Заметка (необязательно)" style="flex:1;min-width:160px" maxlength="500">
        <button class="btn primary" id="ab-save">Записать</button></div></div></details>`;
    return `<div class="card"><div class="card-h"><h2>Отчёт за месяц</h2><span class="faint">${an.flag_on ? `сам — ${an.cfg.day}-го числа в 0${an.cfg.hour}:00, PDF в Telegram` : 'переключатель «Месячный отчёт сам» в «Направлениях» выключен — собрать можно кнопкой'}</span></div>
      <div class="card-b">${head}${mainText ? `<p class="an-main">${esc(mainText)}</p>` : ''}${sumHtml}${recHtml}${acts ? `<div class="form-row mp-acts an-acts">${acts}</div>` : ''}
      ${marks ? `<div class="faint">Пометок проверки: ${marks} — в конце отчёта.</div>` : ''}${moreHtml}
      <details class="fold"><summary>A/B-тесты обложек <span class="faint">${ab.length || 'нет'}</span></summary>${abList}${abForm}</details></div></div>`;
  }
  function mpAutoBind(view, an, did, m, reload) {
    clearTimeout(anPoll);
    const r = an.report;
    if (an.running || (r && r.status === 'running')) anPoll = setTimeout(() => { if (document.body.contains(view) && location.hash.includes('month')) reload(); }, 10000);
    const run = $('#an-run', view);
    if (run) run.addEventListener('click', async () => {
      if (!confirm('Собрать отчёт за этот месяц сейчас? Claude Opus напишет, Claude Sonnet проверит — около $0,5 с баланса Anthropic API и 3–6 минут.')) return;
      run.disabled = true;
      try { await api('/api/analyst/run', { body: { direction: did, month: m, send: false } }); toast('Собираю отчёт — страница обновится сама'); setTimeout(reload, 1500); }
      catch (e) { toast(e.message, true); run.disabled = false; }
    });
    const snd = $('#an-send', view);
    if (snd) snd.addEventListener('click', async () => {
      snd.disabled = true;
      try { const x = await api('/api/analyst/send', { body: { id: Number(snd.dataset.id) } }); toast(x.via === 'pdf' ? 'PDF отправлен в Telegram' : 'Отправил сообщением (PDF не ушёл)'); reload(); }
      catch (e) { toast(e.message, true); snd.disabled = false; }
    });
    view.querySelectorAll('[data-rec]').forEach(b => b.addEventListener('click', async () => {
      const id = Number(b.dataset.rec), act = b.dataset.ra, x = (an.recs || []).find(y => y.id === id) || {};
      if (act === 'edit') {
        const box = b.closest('.mp-acts');
        box.innerHTML = `<input class="input re-t" value="${esc(x.title || '')}" style="flex:1;min-width:200px"><input class="input re-h" value="${esc(x.threshold || '')}" placeholder="Порог" style="min-width:160px">
          <button class="btn small primary re-ok">Сохранить</button>`;
        box.querySelector('.re-ok').addEventListener('click', async ev => {
          ev.target.disabled = true;
          try { await api('/api/analyst/recs', { body: { id, action: 'edit', title: box.querySelector('.re-t').value, threshold: box.querySelector('.re-h').value } }); toast('Совет изменён'); reload(); }
          catch (e) { toast(e.message, true); ev.target.disabled = false; }
        });
        return;
      }
      if (act === 'accept' && !confirm('Принять совет? Он попадёт в журнал экспериментов «в плане». Начинаешь его сам кнопкой «Начать сегодня»; переключатель, если нужен, — в «Направлениях».')) return;
      b.disabled = true;
      try { await api('/api/analyst/recs', { body: { id, action: act } }); toast(act === 'accept' ? 'Принят — в журнале экспериментов' : 'Отклонён'); reload(); }
      catch (e) { toast(e.message, true); b.disabled = false; }
    }));
    const abs = $('#ab-save', view);
    if (abs) abs.addEventListener('click', async () => {
      const g = id => ($('#' + id, view) || {}).value || '';
      abs.disabled = true;
      try { await api('/api/analyst/ab', { body: { direction_id: did, day: g('ab-day'), variants: g('ab-var'), result: g('ab-res'), winner: g('ab-win'), note: g('ab-note') } }); toast('Итог A/B записан'); reload(); }
      catch (e) { toast(e.message, true); abs.disabled = false; }
    });
  }

  async function pageMonth(view, params) {
    const did = params.get('dir') || 'news', q = encodeURIComponent;
    view.innerHTML = head('Статистика', '', statModes('month', did)) + loading();
    let d, ex, st, an, ms;
    try {
      [d, ex, st, an] = await Promise.all([api(`/api/monthpack?direction=${q(did)}&month=${q(params.get('m') || '')}`), api('/api/experiments?direction=' + q(did)),
        api('/api/stats').catch(() => null), api(`/api/analyst?direction=${q(did)}&month=${q(params.get('m') || '')}`).catch(() => null)]);
    } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    ms = await api(`/api/mainstats?direction=${q(did)}&month=${q(d.month || '')}`).catch(() => null);   // (25.12) восемь чисел месяца; не посчитались — страница как раньше
    const m = d.month || '', cp = d.completeness || {}, cov = cp.coverage || {}, mets = ex.metrics || {};
    const root = location.hash.startsWith('#/month') ? '#/month?' : '#/stats?month=1&';   // отдельный пункт меню или вкладка «Статистики»
    const base = `${root}dir=${q(did)}`;
    const dirs = (st && st.directions) || [];
    const dirPick = dirs.length > 1 ? `<div class="sp-dirs">${dirs.map(x => `<a class="chip${x.id === did ? ' on' : ''}" href="${root}dir=${q(x.id)}&m=${q(m)}">${esc(x.name)}</a>`).join('')}</div>` : '';
    const dl = f => `/api/monthpack?direction=${q(did)}&month=${q(m)}&fmt=${f}`;
    const bar = `<div class="mp-bar"><a class="btn small icon" href="${base}&m=${mpShift(m, -1)}" title="Прошлый месяц" aria-label="Прошлый месяц">‹</a><b class="mp-mon">${esc(mpName(m))}</b>
      <a class="btn small icon" href="${base}&m=${mpShift(m, 1)}" title="Следующий месяц" aria-label="Следующий месяц">›</a></div>`;
    const files = `<div class="actions mp-files"><a class="btn small" href="${dl('json')}" download title="Весь пакет: выпуски, итоги, группы, эксперименты — для Claude или архива">${I.download}Пакет JSON</a>
      <a class="btn small" href="${dl('csv')}" download title="Таблица выпусков для Excel или Google Таблиц">${I.download}Таблица CSV</a></div>`;
    const kv = (lbl, v, sub) => `<div class="card st-kpi"><span class="faint">${lbl}</span><b class="num">${v}</b>${sub ? `<small class="faint">${sub}</small>` : ''}</div>`;
    const part = k => { const c = cov[k] || {}; return c.of ? `${c.have} из ${c.of}` : '—'; };
    const bgd = cp.news_bg_days || {};
    const kpis = `<div class="st-kpis">${kv('Выпусков', cp.episodes ?? 0, `в ${cp.days_with_episode ?? 0} из ${cp.days ?? 0} дней`)}
      ${kv('С 7-м днём', part('yt_d7_views'), 'YouTube, одинаковый возраст')}${kv('С CTR обложки', part('ctr_w1'), 'первая неделя')}
      ${kv('Разбор речи', part('speech_fillers_per_min'))}${kv('Фон дня', (bgd.snapshot || 0) + (bgd.by_items || 0), `дней из ${cp.days ?? 0}`)}</div>`;
    const notes = (cp.notes || []).concat(Object.entries(d.errors || {}).map(([k, v]) => `блок «${k}» не собрался: ${v}`));
    const noteBox = notes.length ? `<div class="note mp-notes">${notes.map(n => `<div>• ${esc(n)}</div>`).join('')}</div>` : '';
    // площадки: подписчики начало → конец, медианы на выпуск (7-й и 1-й день), всплески — отдельно
    const fol = d.followers || {}, pl = d.platforms || {};
    const plats = Object.keys(MP_PL).filter(p => fol[p] || pl[p]);
    const spk = plats.flatMap(p => ((pl[p] || {}).spikes || []).map(x => `<li><span class="faint">${MP_PL[p]}, ${ydDay(x.published)}:</span> <b class="num">${fmtN(x.views_d7)}</b> — в ${String(x.x).replace('.', ',')} раза выше медианы · ${esc(x.title)}</li>`));
    const spikes = spk.length ? `<div class="mp-spikes"><b>Всплески</b> <span class="faint">(в медиану не вмешиваются, разбираем отдельно)</span><ul>${spk.join('')}</ul></div>` : '';
    const platCard = `<div class="card"><div class="card-h"><h2>Площадки</h2><span class="faint">медианы — на выпуск; всплески нормой не считаем</span></div><div class="card-b">${plats.length
      ? `<div class="scroll-x"><table class="table mp-pl"><thead><tr><th>Площадка</th><th class="r">Подписчики</th><th class="r">Медиана, 7-й день</th><th class="r">Медиана, 1-й день</th><th class="r">Сумма, 7-й день</th></tr></thead><tbody>${plats.map(p => {
          const f = fol[p], x = pl[p] || {};
          const fs = f ? `${fmtN(f.start)} → <b>${fmtN(f.end)}</b> <small class="${f.delta > 0 ? 'mp-up' : f.delta < 0 ? 'mp-dn' : 'faint'}">${f.delta > 0 ? '+' : ''}${f.delta}</small>${f.partial ? `<small class="faint"> с ${ydDay(f.start_day)}</small>` : ''}` : '<span class="faint">—</span>';
          return `<tr><td>${MP_PL[p]}</td><td class="r num">${fs}</td><td class="r num">${x.views_d7_median != null ? `<b>${fmtN(x.views_d7_median)}</b> <small class="faint">(${x.episodes_d7})</small>` : '—'}</td>
            <td class="r num">${x.views_d1_median != null ? fmtN(x.views_d1_median) : '—'}</td><td class="r num">${x.views_d7_sum != null ? fmtN(x.views_d7_sum) : '—'}</td></tr>`; }).join('')}</tbody></table></div>${spikes}`
      : '<div class="faint">Пока нет чисел за этот месяц.</div>'}</div></div>`;
    // лучшие и худшие: YouTube на 7-й день; пока 7-го дня нет ни у кого — по первым суткам
    const tp = d.top || {}, useD1 = !(tp.top3 || []).length, tk = useD1 ? 'yt_d1_views' : 'yt_d7_views';
    const tlist = xs => xs.length ? `<ol class="mp-top">${xs.map(x => `<li><span class="faint">${ydDay(x.published)}</span> <b class="num">${fmtN(x[tk])}</b> ${esc(x.title)}${x.ctr_w1 != null ? ` <small class="faint">· CTR ${ydPct(x.ctr_w1)}</small>` : ''}</li>`).join('')}</ol>`
      : '<div class="faint">нужно хотя бы 6 выпусков с числами</div>';
    const topCard = `<div class="card"><div class="card-h"><h2>Лучшие и худшие</h2><span class="faint">YouTube, просмотры ${useD1 ? 'за первые сутки (7-го дня ещё нет)' : 'на 7-й день'}</span></div>
      <div class="card-b mp-two"><div><h3>Топ-3</h3>${tlist(useD1 ? tp.top3_d1 || [] : tp.top3)}</div><div><h3>Анти-топ-3</h3>${tlist((useD1 ? tp.bottom3_d1 : tp.bottom3) || [])}</div></div></div>`;
    // журнал экспериментов: цифры «вариант против базы» — из пакета, записи — из журнала
    const arms = {};
    (d.experiments || []).forEach(x => { arms[x.id] = x.arms || {}; });
    const expRow = x => {
      const [sl, tone] = MP_ST[x.status] || [x.status, ''], a = arms[x.id] || {}, mn = a.main;
      const meta = [x.started ? 'с ' + ydDay(x.started) : '', x.ends ? 'план до ' + ydDay(x.ends) : '', x.stopped ? 'закончен ' + ydDay(x.stopped) : '',
        x.metric || mets[x.metric_key] || '', x.threshold ? 'порог: ' + x.threshold : '', x.flag ? 'переключатель ' + x.flag : '', x.mode === 'marks' ? 'по меткам у выпусков' : ''].filter(Boolean);
      const res = a.test ? `<div class="mp-arms">вариант: <b>${a.test.n}</b> · база: <b>${a.base.n}</b>${mn ? ` · ${esc(mn.label)}: <b>${mpV(mn.metric, mn.test)}</b> против ${mpV(mn.metric, mn.base)} (${mn.change_pct > 0 ? '+' : ''}${String(mn.change_pct).replace('.', ',')}%)` : ''}${a.note ? ` · <span class="faint">${esc(a.note)}</span>` : ''}</div>` : '';
      const acts = x.status === 'planned' ? `<button class="btn small primary" data-x="${x.id}" data-act="start">Начать сегодня</button><button class="btn small" data-x="${x.id}" data-act="drop">Отменить</button>`
        : x.status === 'running' ? `<button class="btn small primary" data-x="${x.id}" data-act="done">Закончить…</button><button class="btn small" data-x="${x.id}" data-act="drop">Отменить</button>` : '';
      return `<div class="mp-exp"><div class="mp-exp-h"><span class="badge ${tone}">${sl}</span><b>${x.code ? esc(x.code) + '. ' : ''}${esc(x.title)}</b>${x.verdict ? `<span class="yd-lb sm">${MP_VD[x.verdict] || esc(x.verdict)}</span>` : ''}</div>
        ${meta.length ? `<div class="faint mp-exp-s">${meta.map(esc).join(' · ')}</div>` : ''}${x.hypothesis ? `<div class="mp-exp-t">${esc(x.hypothesis)}</div>` : ''}${x.change ? `<div class="mp-exp-t faint">Меняем: ${esc(x.change)}</div>` : ''}
        ${res}${x.result ? `<div class="mp-exp-t"><b>Итог:</b> ${esc(x.result)}</div>` : ''}${acts ? `<div class="form-row mp-acts">${acts}</div>` : ''}</div>`;
    };
    const form = `<details class="mp-new"><summary class="btn small">＋ Новый эксперимент</summary><div class="mp-form">
      <input class="input" id="mx-title" placeholder="Что пробуем (например: обложка «лицо» против «цифры»)" maxlength="160">
      <div class="form-row"><input class="input" id="mx-code" placeholder="Буква (A, B…)" maxlength="8" style="width:130px">
        <select class="input" id="mx-key" title="Главная метрика">${Object.entries(mets).map(([k, t]) => `<option value="${esc(k)}">${esc(t)}</option>`).join('')}</select></div>
      <textarea class="input" id="mx-hyp" rows="2" placeholder="Гипотеза: почему должно сработать"></textarea>
      <textarea class="input" id="mx-chg" rows="2" placeholder="Что меняем (и какой переключатель)"></textarea>
      <div class="form-row"><input class="input" id="mx-thr" placeholder="Порог успеха (например: +15% за сутки)" style="flex:1;min-width:180px">
        <select class="input" id="mx-mode"><option value="period">по датам: вариант против дней до старта</option><option value="marks">по меткам у выпусков (чередование)</option></select></div>
      <div class="form-row"><label class="faint">Старт <input class="input" type="date" id="mx-s"></label><label class="faint">План до <input class="input" type="date" id="mx-e"></label>
        <button class="btn primary" id="mx-save">Записать в журнал</button></div>
      <div class="faint">Переключатель эксперимента включается отдельно — в «Направлениях». Правило: одна большая перемена в месяц; вывод — когда в варианте и в базе по 5 выпусков.</div></div></details>`;
    const wdCard = mpWordsCard(d.words, did);
    const xs = ex.experiments || [];
    const expSub = ex.flag_on ? 'что меняли, с какого числа и чем кончилось' : 'у направления выключена «Месячная статистика»: журнал работает, фон дня не снимается';
    const expBody = `${xs.length ? xs.map(expRow).join('') : '<div class="faint mp-empty">Пока пусто. Эксперименты появятся после первого месячного разбора — или запиши свой.</div>'}${form}`;
    const expCard = `<div class="card"><div class="card-h"><h2>Журнал экспериментов</h2><span class="faint">${expSub}</span></div><div class="card-b">${expBody}</div></div>`;
    const sw = d.speech_weeks || [];
    const spCard = sw.length ? `<div class="card"><div class="card-h"><h2>Речь по неделям</h2><span class="faint">медианы; паразиты — цель не больше 3 в минуту</span></div><div class="card-b scroll-x"><table class="table"><thead><tr><th>Неделя</th><th class="r">Записей</th><th class="r">Паразиты в мин</th><th class="r">Темп, слов в мин</th><th class="r">Запинки в мин</th><th class="r">Точность фактов</th><th class="r">Свои слова в мнении</th></tr></thead><tbody>${sw.map(w =>
        `<tr><td>${esc(String(w.week).replace(/^(\d+)-W0?(\d+)$/, '$2-я неделя'))}</td><td class="r num">${w.n}</td><td class="r num">${w.fillers_per_min != null ? String(w.fillers_per_min).replace('.', ',') : '—'}</td><td class="r num">${w.wpm ?? '—'}</td><td class="r num">${w.stumbles_per_min != null ? String(w.stumbles_per_min).replace('.', ',') : '—'}</td>
        <td class="r num">${w.facts_pct != null ? Math.round(w.facts_pct) + '%' : '—'}</td><td class="r num">${w.opinion_own_pct != null ? Math.round(w.opinion_own_pct) + '%' : '—'}</td></tr>`).join('')}</tbody></table></div></div>` : '';
    const pr = d.production || {};
    const prCard = `<div class="card"><div class="card-h"><h2>Производство</h2><span class="faint">медианы на выпуск</span></div><div class="card-b mp-prod">
      <span>от записи до публикации: <b>${pr.rec_to_pub_min_median != null ? pr.rec_to_pub_min_median + ' мин' : '—'}</b></span>
      <span>ИИ за месяц: <b>$${String(pr.cost_usd_month ?? 0).replace('.', ',')}</b></span><span>ИИ на выпуск: <b>${pr.cost_usd_per_episode_median != null ? '$' + String(pr.cost_usd_per_episode_median).replace('.', ',') : '—'}</b></span>
      <span>вставок встало: <b>${pr.inserts_placed_share_median != null ? ydPct(pr.inserts_placed_share_median) : '—'}</b></span></div></div>`;
    const how = `<div class="note">Отчёт за месяц пишется сам (карточка «Отчёт за месяц» вверху), если включён «Месячный отчёт сам». Вручную: новый чат Claude (Opus): «Проведи месячный разбор за ${esc(mpName(mpShift(m, 0)).toLowerCase())}: Без сказок и Автоматизация». Claude возьмёт этот же пакет через коннектор Студии, прочитает прошлый отчёт и журнал, напишет отчёт и стратегию в <code>docs/отчёты/</code> и предложит 1–2 эксперимента. Без твоего «да» эксперименты не начинаются.</div>`;
    const auto = an ? mpAutoCard(an, did, m) : '';
    // (25.12, задача 85) сверху — то, что читают: восемь чисел месяца, выводы, лучшие и слабые, отчёт; остальное — под «Подробно» и «Журнал экспериментов»
    const okMs = ms && ms.episodes, main = okMs ? msGrid(ms.metrics) + ((ms.say || []).length ? `<section class="card ms-say"><div class="card-h"><h2>Что видно</h2></div><div class="card-b"><ul>${ms.say.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div></section>` : '')
      + `<div class="mp-best">${msTop(ms)}</div>` : '';
    const run = xs.filter(x => x.status === 'running').length;
    const fold = (t, sub, inner, open) => `<details class="card fold mp-fold"${open ? ' open' : ''}><summary>${t}${sub ? ` <span class="faint">${sub}</span>` : ''}</summary><div class="mp-in">${inner}</div></details>`;
    view.lastElementChild.outerHTML = okMs ? dirPick + bar + main + auto + fold('Журнал экспериментов', run ? `идёт ${run}` : xs.length ? `записей ${xs.length}` : 'пока пусто', `<div class="mp-exps">${ex.flag_on ? '' : `<p class="faint">${expSub}</p>`}${expBody}</div>`, run > 0)
      + fold('Подробно', 'площадки, слова в заголовках, речь по неделям, производство, полнота данных', kpis + noteBox + platCard + topCard + wdCard + spCard + prCard + files + how)
      : dirPick + bar + auto + kpis + noteBox + platCard + topCard + wdCard + expCard + spCard + prCard + files + how;
    if (an) mpAutoBind(view, an, did, m, () => pageMonth(view, params));
    view.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', async () => {
      const id = Number(b.dataset.x), act = b.dataset.act;
      if (act === 'done') {   // итог — тут же, строкой: сработало / не сработало / пока непонятно + одна фраза
        const box = b.closest('.mp-acts');
        box.innerHTML = `<select class="input mx-vd"><option value="worked">сработало</option><option value="failed">не сработало</option><option value="unclear" selected>пока непонятно</option></select>
          <input class="input mx-rs" placeholder="Итог одной строкой" style="flex:1;min-width:160px"><button class="btn small primary mx-ok">Записать итог</button>`;
        box.querySelector('.mx-ok').addEventListener('click', async ev => {
          ev.target.disabled = true;
          try { await api('/api/experiments', { body: { id, status: 'done', verdict: box.querySelector('.mx-vd').value, result: box.querySelector('.mx-rs').value } }); toast('Итог записан'); pageMonth(view, params); }
          catch (e) { toast(e.message, true); ev.target.disabled = false; }
        });
        return;
      }
      if (!confirm(act === 'start' ? 'Начать эксперимент сегодня? Если для него нужен переключатель — включи его в «Направлениях».' : 'Отменить эксперимент? Запись останется в журнале.')) return;
      b.disabled = true;
      try { await api('/api/experiments', { body: { id, status: act === 'start' ? 'running' : 'dropped' } }); toast('Записал в журнал'); pageMonth(view, params); }
      catch (e) { toast(e.message, true); b.disabled = false; }
    }));
    view.querySelectorAll('[data-wflag]').forEach(b => b.addEventListener('click', async () => {   // (11.12, шаг 9) гипотеза → журнал
      if (!confirm('Записать гипотезу в журнал экспериментов («в плане»)? Начинаешь сам кнопкой «Начать сегодня»; метки «вариант / база» Студия поставит по заголовкам.')) return;
      b.disabled = true;
      try { await api('/api/words/experiment', { body: { direction: did, flag: b.dataset.wflag } }); toast('Гипотеза в журнале'); pageMonth(view, params); }
      catch (e) { toast(e.message, true); b.disabled = false; }
    }));
    const sv = $('#mx-save', view);
    if (sv) sv.addEventListener('click', async () => {
      const g = id => ($('#' + id, view) || {}).value || '';
      if (!g('mx-title').trim()) { toast('Напиши, что пробуем', true); return; }
      sv.disabled = true;
      try {
        await api('/api/experiments', { body: { direction_id: did, title: g('mx-title'), code: g('mx-code'), hypothesis: g('mx-hyp'), change: g('mx-chg'), metric_key: g('mx-key'),
          metric: mets[g('mx-key')] || '', threshold: g('mx-thr'), mode: g('mx-mode'), started: g('mx-s'), ends: g('mx-e'), status: 'planned' } });
        toast('Эксперимент записан'); pageMonth(view, params);
      } catch (e) { toast(e.message, true); sv.disabled = false; }
    });
  }


  // ---------- разбор речи (03.12, план 10г, п. 4): сценарий против записи, считает n8n К9 кодом ----------
  // Три показателя отдельно, без общей оценки: точность фактов, своих слов в мнении, дубли на минуту.
  function speechChart(eps, key, fmt) {
    const pts = eps.slice().reverse().map((e, i) => ({ i, v: e[key], e })).filter(p => p.v != null);
    if (!pts.length) return '<div class="sp-nochart faint">пока нет данных</div>';
    const n = eps.length, W = 320, H = 92, L = 6, R = 6, T = 10, B = 16;
    const vals = pts.map(p => p.v), lo = Math.min(...vals), hi = Math.max(...vals);
    const pad = (hi - lo) * 0.15 || Math.max(1, Math.abs(hi) * 0.1);
    const y0 = Math.max(0, lo - pad), y1 = hi + pad;
    const X = i => n > 1 ? L + i * (W - L - R) / (n - 1) : W / 2, Y = v => T + (1 - (v - y0) / (y1 - y0 || 1)) * (H - T - B);
    const line = pts.map((p, k) => (k ? 'L' : 'M') + X(p.i).toFixed(1) + ' ' + Y(p.v).toFixed(1)).join(' ');
    return `<svg class="sp-chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(key)}">
      <line x1="${L}" x2="${W - R}" y1="${H - B}" y2="${H - B}" class="sp-axis"/>
      <text x="${L}" y="${H - 3}" class="sp-ax">${esc(dt(pts[0].e.at) || '')}</text><text x="${W - R}" y="${H - 3}" class="sp-ax" text-anchor="end">${esc(dt(pts[pts.length - 1].e.at) || '')}</text>
      ${pts.length > 1 ? `<path d="${line}" class="sp-line"/>` : ''}
      ${pts.map(p => `<g class="sp-pt"><circle cx="${X(p.i).toFixed(1)}" cy="${Y(p.v).toFixed(1)}" r="9" class="sp-hit"/><circle cx="${X(p.i).toFixed(1)}" cy="${Y(p.v).toFixed(1)}" r="4" class="sp-dot"/>
        <title>${esc(dt(p.e.at) || '')} · ${esc(p.e.title)}: ${esc(fmt(p.v))}</title></g>`).join('')}
    </svg>`;
  }

  // ---------- (11.12, «Аналитик» шаг 7) Telegram-канал подробно и воронка: ссылки /go/, метки бота, приглашения, заявки ----------
  async function pageTgFunnel(view, params) {
    view.innerHTML = head('Telegram и воронка', 'Канал подробно (рост, откуда пришли, пересылки, реакции) и путь «просмотр → переход → бот → заявка → продажа». Считает код, $0', statModes('tg', params.get('dir'))) + loading();
    let dirs;
    try { dirs = (await api('/api/stats')).directions || []; } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const did = params.get('dir') && dirs.some(g => g.id === params.get('dir')) ? params.get('dir') : (dirs.find(g => g.id === 'avtomatizaciya-i-uroki') || dirs[0] || { id: 'news' }).id;
    let T, F;
    try { [T, F] = await Promise.all([api('/api/tgstats?direction=' + encodeURIComponent(did)), api('/api/funnel?direction=' + encodeURIComponent(did))]); }
    catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    T.dir = did;
    T.here = true;
    const reload = () => route();
    const n = v => v == null ? '—' : fmtN(v);
    const pc = v => v == null ? '—' : String(Math.round(v * 1000) / 10).replace('.', ',') + '%';
    const tabs = `<div class="st-bar"><nav class="seg-tabs">${dirs.map(x => `<a href="#/stats?tg=1&dir=${encodeURIComponent(x.id)}" class="${x.id === did ? 'on' : ''}">${esc(x.name)}</a>`).join('')}</nav></div>`;
    const M = T.month || {};
    const kpi = (lbl, v, sub) => `<div class="card st-kpi"><span class="faint">${lbl}</span><b class="num">${v}</b>${sub ? `<small class="faint">${sub}</small>` : ''}</div>`;
    const srcList = (o) => Object.entries(o || {}).slice(0, 6).map(([k, v]) => `<span class="chip">${esc(k)} · ${pc(v)}</span>`).join(' ') || '<span class="faint">—</span>';
    const days = (T.days || []).slice(-14);
    const chan = `<div class="card"><div class="card-h"><h2><span class="conn-ic telegram">${I.tg}</span>Канал за 30 дней</h2>${badge(T.flag_on ? 'включено' : 'выключено', T.flag_on ? 'ok' : '')}</div><div class="card-b">
      <div id="tgs-box2">${tgStatsHtml(T)}</div>
      ${M.have ? `<div class="st-kpis">${kpi('Подписчики', n(M.followers_end), M.followers_change != null ? (M.followers_change >= 0 ? '+' : '') + M.followers_change + ' за период' : '')}
        ${kpi('Пришли / ушли', (M.joined == null ? '—' : M.joined) + ' / ' + (M.left == null ? '—' : M.left), M.joined == null ? 'Telegram даёт с ~500 подписчиков' : '')}
        ${kpi('Постов', n(M.posts), M.views_per_post != null ? '≈' + n(M.views_per_post) + ' просмотров на пост' : '')}
        ${kpi('Пересылки', n(M.post_shares), 'реакций ' + n(M.post_reactions))}${M.notif_on_pct != null ? kpi('Со звуком', M.notif_on_pct + '%', 'включены уведомления') : ''}</div>
        <div class="section-t">Откуда пришли подписчики</div><div>${srcList(M.sources_new_followers)}</div>
        <div class="section-t">Откуда просмотры</div><div>${srcList(M.view_sources)}</div>
        ${days.length ? `<div class="section-t">По дням</div><div class="scroll-x"><table class="table"><tr><th>День</th><th>Подп.</th><th>Пришли</th><th>Ушли</th><th>Постов</th><th>Просм. постов</th></tr>
          ${days.slice().reverse().map(d => `<tr><td>${esc(d.day.slice(8, 10) + '.' + d.day.slice(5, 7))}</td><td>${n(d.followers)}</td><td>${n(d.joined)}</td><td>${n(d.left_n)}</td><td>${n(d.posts)}</td><td>${n(d.post_views)}</td></tr>`).join('')}</table></div>` : ''}`
        : `<div class="faint" style="margin-top:8px">${esc(M.why || 'данных ещё нет')}</div>`}</div></div>`;
    const R = F.report || {}, Tt = R.total || {}, PL = F.plats || {};
    const row = (nm, x) => `<tr><td>${esc(nm)}</td><td>${n(x.views)}</td><td>${n(x.clicks)}</td><td>${n(x.starts)}</td><td>${n(x.joins)}</td><td><b>${n(x.leads)}</b></td><td>${n(x.sales)}${x.amount ? ' · ' + x.amount + ' €' : ''}</td><td>${x.leads_per_1000_views == null ? '—' : String(x.leads_per_1000_views).replace('.', ',')}</td></tr>`;
    const funnelT = `<div class="scroll-x"><table class="table"><tr><th>Площадка</th><th>Просмотры</th><th>Переходы</th><th>«Старт» в боте</th><th>Вступили</th><th>Заявки</th><th>Продажи</th><th>Заявок на 1000</th></tr>
      ${Object.entries(R.platforms || {}).map(([k, x]) => row(PL[k] || k, x)).join('')}${row('Всего', Tt)}</table></div>`;
    const botNote = F.bot ? `<div class="faint">Ссылка на бота с меткой: <code>https://t.me/${esc(F.bot)}?start=yt_urok14</code> (yt — площадка, дальше — урок или пост). ${esc((F.bot_state || {}).text || 'Студия начнёт читать бота в течение минуты.')}</div>`
      : '<div class="faint">У направления не подключён Telegram-канал с ботом — метки «Старт» и приглашения недоступны (Подключения → Telegram).</div>';
    const links = (F.links || []).map(l => `<li><div class="grow"><div class="title"><code>${esc(l.short)}</code> <button class="btn small" data-copy="${esc(l.short)}">${I.copy}</button></div>
        <div class="meta"><span>${esc(PL[l.platform] || l.platform)}</span><span>→ ${esc(l.url.length > 60 ? l.url.slice(0, 60) + '…' : l.url)}</span>${l.label ? `<span>${esc(l.label)}</span>` : ''}<span>переходов: <b>${l.clicks}</b></span>${l.last_at ? `<span>последний ${when(l.last_at)}</span>` : ''}</div></div>
        <button class="btn small" data-arch="${esc(l.code)}" title="Ссылка продолжит работать">Убрать из списка</button></li>`).join('');
    const inv = (R.invites || []).map(i => `<li><div class="grow"><div class="title"><code>${esc(i.link)}</code> <button class="btn small" data-copy="${esc(i.link)}">${I.copy}</button></div>
        <div class="meta"><span>${esc(PL[i.platform] || i.platform)}</span><span>вступили: <b>${i.usage == null ? (i.joins_bot || 0) : Math.max(i.usage, i.joins_bot || 0)}</b></span></div></div></li>`).join('');
    const leads = (F.recent || []).filter(x => x.kind !== 'start').map(x => `<li><div class="grow"><div class="title">${x.kind === 'sale' ? '💶 Продажа' : '📩 Заявка'} · ${esc(PL[x.platform] || x.platform)}${x.campaign ? ' · ' + esc(x.campaign) : ''}${x.amount ? ' · ' + x.amount + ' €' : ''}</div>
        <div class="meta"><span>${when(x.at)}</span>${x.contact ? `<span>${esc(x.contact)} ${esc(x.name || '')}</span>` : ''}${x.text || x.note ? `<span>«${esc((x.text || x.note).slice(0, 140))}»</span>` : ''}</div></div>
        ${x.by !== 'bot' ? `<button class="btn small" data-unmark="${x.id}">Убрать</button>` : ''}</li>`).join('');
    const opt = Object.entries(PL).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join('');
    const fun = `<div class="card"><div class="card-h"><h2>Воронка за 30 дней</h2>${badge(F.flag_on ? 'считает' : 'выключено', F.flag_on ? 'ok' : '')}</div><div class="card-b">
      ${funnelT}
      <div class="actions" style="margin-top:10px"><button class="btn small primary" data-mark="lead">+ Заявка</button><button class="btn small" data-mark="sale">+ Продажа</button></div>
      <div class="section-t">Заявки и продажи</div>${leads ? `<ul class="rows">${leads}</ul>` : '<div class="faint">Пока нет. Заявка из бота появится сама (и придёт тебе в Telegram), из лички или по телефону — кнопкой «+ Заявка».</div>'}
      <div class="section-t">Короткие ссылки</div>
      <div class="conn-form" style="max-width:720px"><input class="input" id="go-code" maxlength="64" placeholder="код: yt-urok14-opisanie">
        <input class="input" id="go-url" maxlength="1500" placeholder="куда вести: https://…">
        <input class="input" id="go-label" maxlength="200" placeholder="подпись (необязательно)">
        <label class="faint" style="display:flex;gap:8px;align-items:center;flex-direction:row"><input type="checkbox" id="go-utm" style="width:auto">UTM-метки (только для своего сайта)</label>
        <div class="actions"><button class="btn primary" id="go-add">Создать ссылку</button></div>
        <div class="faint">Начало кода — площадка: yt, th, fb, ig, tg, tt, site. Короткий адрес: ${esc(F.base || '')}код. Превью ссылок в соцсетях переходами не считаются, IP не хранится.</div></div>
      ${links ? `<ul class="rows">${links}</ul>` : ''}
      <div class="section-t">Метки бота и приглашения в канал</div>${botNote}
      ${F.bot ? `<div class="conn-page" style="margin-top:6px"><select class="input" id="inv-pl">${opt}</select><button class="btn" id="inv-add">Ссылка-приглашение для площадки</button></div>` : ''}
      ${inv ? `<ul class="rows">${inv}</ul>` : ''}
      ${F.bot ? `<details class="conn-more"><summary>Приветствие бота на «Старт»${F.welcome ? ' · есть' : ' · нет (бот молчит)'}</summary>
        <textarea class="input" id="fw-text" rows="3" maxlength="2000" placeholder="например: Привет! Напиши, что хочешь автоматизировать — отвечу лично.">${esc(F.welcome || '')}</textarea>
        <div class="actions"><button class="btn small" id="fw-save">Сохранить</button></div></details>` : ''}
    </div></div>`;
    view.lastElementChild.outerHTML = tabs + chan + `<div style="height:14px"></div>` + fun;
    bindTgStats(view.querySelector('#tgs-box2'), T, reload);
    view.querySelectorAll('[data-copy]').forEach(b => b.addEventListener('click', () => copyText(b.dataset.copy)));
    const go = async (fn) => { try { await fn(); reload(); } catch (e) { toast(e.message, true); } };
    const q = s => view.querySelector(s);
    if (q('#go-add')) q('#go-add').addEventListener('click', () => go(async () => {
      const r = await api('/api/funnel/link', { body: { direction: did, code: q('#go-code').value, url: q('#go-url').value, label: q('#go-label').value, utm: q('#go-utm').checked } });
      copyText(r.short); toast('Ссылка создана и скопирована');
    }));
    view.querySelectorAll('[data-arch]').forEach(b => b.addEventListener('click', () => go(() => api('/api/funnel/link/' + encodeURIComponent(b.dataset.arch), { method: 'PUT', body: { archived: true } }))));
    if (q('#inv-add')) q('#inv-add').addEventListener('click', () => go(async () => { const r = await api('/api/funnel/invite', { body: { direction: did, platform: q('#inv-pl').value } }); copyText(r.link); toast(r.again ? 'Ссылка уже была — скопирована' : 'Приглашение создано и скопировано'); }));
    if (q('#fw-save')) q('#fw-save').addEventListener('click', () => go(async () => { await api('/api/funnel/welcome', { method: 'PUT', body: { direction: did, text: q('#fw-text').value } }); toast('Сохранено'); }));
    view.querySelectorAll('[data-unmark]').forEach(b => b.addEventListener('click', () => { if (confirm('Убрать эту отметку?')) go(() => api('/api/funnel/mark/' + b.dataset.unmark, { method: 'DELETE' })); }));
    view.querySelectorAll('[data-mark]').forEach(b => b.addEventListener('click', () => {
      const sale = b.dataset.mark === 'sale';
      const dlg = drawer(sale ? 'Продажа' : 'Заявка', 'отметить вручную', `<div class="conn-form">
        <label>Откуда<select class="input" id="mk-pl">${opt}</select></label>
        <label>Метка или ссылка (необязательно)<input class="input" id="mk-c" maxlength="80" placeholder="например yt-urok14"></label>
        <label>Контакт (необязательно)<input class="input" id="mk-ct" maxlength="120" placeholder="@имя или телефон"></label>
        ${sale ? '<label>Сумма, €<input class="input" id="mk-a" inputmode="decimal" maxlength="12"></label>' : ''}
        <label>Заметка<input class="input" id="mk-n" maxlength="500"></label>
        <div class="actions"><button class="btn primary" id="mk-save">Сохранить</button></div></div>`);
      dlg.querySelector('#mk-save').addEventListener('click', () => go(async () => {
        await api('/api/funnel/mark', { body: { direction: did, kind: sale ? 'sale' : 'lead', platform: dlg.querySelector('#mk-pl').value, campaign: dlg.querySelector('#mk-c').value,
          contact: dlg.querySelector('#mk-ct').value, amount: sale ? dlg.querySelector('#mk-a').value : null, note: dlg.querySelector('#mk-n').value } });
        closeDrawer(); toast('Отмечено');
      }));
    }));
  }

  // ---------- (11.12, «Аналитик» шаг 8) чужие каналы: список с кнопкой «Добавить», снимки раз в сутки, выбросы, обложки и разборы ----------
  async function pageComp(view, params) {
    const acts = `<button class="btn" id="cp-collect">${I.refresh}Снять сейчас</button><button class="btn" id="cp-bulk">${I.plus}Добавить списком</button>` +
      `<button class="btn primary" id="cp-add">${I.plus}Добавить канал</button>`;
    view.innerHTML = head('Конкуренты', 'Чужие каналы: раз в сутки — их ролики и просмотры, «выстрелившие» (в 3+ раза выше своих), обложки и приёмы. Только официальный YouTube API', statModes('comp', params.get('dir')) + acts) + loading();
    let dirs;
    try { dirs = (await api('/api/stats')).directions || []; } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const did = params.get('dir') && dirs.some(g => g.id === params.get('dir')) ? params.get('dir') : (dirs.find(g => g.id === 'news') || dirs[0] || { id: 'news' }).id;
    let D;
    try { D = await api('/api/competitors?direction=' + encodeURIComponent(did)); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const n = v => v == null ? '—' : fmtN(v);
    const x = v => v == null ? '—' : '×' + String(Math.round(v * 10) / 10).replace('.', ',');
    const age = h => h == null ? '' : h < 48 ? Math.round(h) + ' ч' : Math.round(h / 24) + ' дн';
    const tabs = `<div class="st-bar"><nav class="seg-tabs">${dirs.map(g => `<a href="#/stats?comp=1&dir=${encodeURIComponent(g.id)}" class="${g.id === did ? 'on' : ''}">${esc(g.name)}</a>`).join('')}</nav></div>`;
    const run = D.run || {}, gw = D.gateway || {}, gm = D.gemini || {};
    const notes = [];
    if (!D.flag_on) notes.push(`<div class="note warnnote">У направления выключен переключатель «Чужие каналы» — список можно вести, но снимков нет. Включить: <a href="#/directions">Направления</a>.</div>`);
    if (gw.ok === false) notes.push(`<div class="note warnnote">YouTube API через n8n К13 не ответил: ${esc(gw.err || '')}. Пока снимаем по RSS — 15 последних роликов, только просмотры.</div>`);
    if (!gm.ready) notes.push(`<div class="note">Обложки и разбор роликов «по смыслу» ${esc(gm.why || '')}. Снимки и выбросы работают без него.</div>`);
    const state = `<div class="card src-sum" style="margin-bottom:12px"><div class="card-b"><div class="sum-row">
        <div class="sum-num"><span class="big-num">${(D.channels || []).filter(c => c.enabled).length}</span><span class="muted"> из ${(D.channels || []).length}</span><div class="muted small">каналов снимаем</div></div>
        <div class="sum-text">Раз в сутки после ${D.cfg.snap_hour}:00 Студия берёт у YouTube ролики каналов за 30 дней с просмотрами, лайками и комментариями (≈ 30–60 единиц квоты из 10 000, $0). «Выстрелил» — набрал в ${String(D.cfg.x).replace('.', ',')}+ раза больше медианы своего канала в том же возрасте и не меньше ${fmtN(D.cfg.min_views)} просмотров.
          <div class="muted small" style="margin-top:6px">последний снимок: ${run.at ? when(run.at) + (run.mode === 'rss' ? ' (по RSS)' : '') + ` · роликов ${run.videos || 0} · новых выбросов ${run.new_outliers || 0}` : 'ещё не было'} · квота сегодня: ${D.quota_today}</div></div>
      </div></div></div>`;
    const chRow = c => `<li data-id="${c.id}" class="comp${c.enabled ? '' : ' off'}">${c.thumb ? `<img src="${esc(c.thumb)}" alt="" width="36" height="36" style="border-radius:50%;flex:none" loading="lazy" referrerpolicy="no-referrer">` : `<span class="conn-ic youtube">${I.yt}</span>`}
      <div class="grow"><div class="title"><a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.title || c.channel_id)}</a> ${'★'.repeat(c.weight || 1)}</div>
        <div class="meta"><span>${c.subs != null ? n(c.subs) + ' подп.' : 'подписчики скрыты'}</span>${c.niche ? `<span>${esc(c.niche)}</span>` : ''}<span>роликов за 30 дн: ${c.videos_30d}</span>
          <span>медиана ролика: ${n(c.median_long)}</span>${c.median_short != null ? `<span>шортса: ${n(c.median_short)}</span>` : ''}<span>выбросов: <b>${c.outliers_30d}</b></span>${c.last_ok ? `<span>снят ${when(c.last_ok)}</span>` : '<span>ещё не снят</span>'}</div>
        ${c.last_error ? `<div class="errtxt" title="${esc(c.last_error)}">${esc(c.last_error)}</div>` : ''}</div>
      <button class="btn small" data-cv="${c.id}">Ролики</button><button class="btn small" data-ce="${c.id}">Изменить</button>
      <label class="switch" title="${c.enabled ? 'Не снимать' : 'Снимать'}"><input type="checkbox" data-ct="${c.id}"${c.enabled ? ' checked' : ''} aria-label="Снимать канал"><i></i></label></li>`;
    const coverTxt = cv => !cv ? '' : [cv.face ? 'лицо' + (cv.face_who ? ` (${cv.face_who})` : '') : 'без лица', cv.emotion, cv.text ? `надпись «${cv.text}»` : 'без надписи', cv.number ? 'цифра' + (cv.number_text ? ' ' + cv.number_text : '') : '', (cv.colors || []).join(', '), cv.hook].filter(Boolean).map(esc).join(' · ');
    const deepTxt = d => !d ? '' : `<details class="conn-more"><summary>Разбор ролика по смыслу</summary><div class="small">
        <p><b>Первые 60 с:</b> ${esc(d.hook_60s || '—')}${d.hook_kind ? ` <span class="faint">(${esc(d.hook_kind)})</span>` : ''}</p>
        ${(d.stories || []).length ? `<p><b>Сюжеты:</b> ${d.stories.map(esc).join(' → ')}</p>` : ''}<p><b>Темп:</b> ${esc(d.pace || '—')}</p>${d.visuals ? `<p><b>На экране:</b> ${esc(d.visuals)}</p>` : ''}
        ${(d.techniques || []).length ? `<p><b>Приёмы:</b> ${d.techniques.map(esc).join('; ')}</p>` : ''}${d.promise_kept ? `<p><b>Обещание заголовка:</b> ${esc(d.promise_kept)}</p>` : ''}
        ${(d.try_here || []).length ? `<p><b>Попробовать у себя:</b> ${d.try_here.map(esc).join('; ')}</p>` : ''}</div></details>`;
    const vRow = (v, withCh) => `<li class="comp-v"><a href="${esc(v.url)}" target="_blank" rel="noopener" style="flex:none"><img src="https://i.ytimg.com/vi/${encodeURIComponent(v.video_id)}/mqdefault.jpg" alt="" width="128" height="72" style="border-radius:6px;object-fit:cover" loading="lazy" referrerpolicy="no-referrer"></a>
      <div class="grow"><div class="title" style="white-space:normal">${v.outlier || (v.ratio_max || 0) >= D.cfg.x ? '🔥 ' : ''}<a href="${esc(v.url)}" target="_blank" rel="noopener">${esc(v.title)}</a></div>
        <div class="meta">${withCh ? `<span>${esc(v.channel)}</span>` : ''}<span>${v.kind === 'short' ? 'шортс' : v.kind === 'live' ? 'эфир' : 'ролик'}</span><span>${age(v.age_h)}</span><span>${n(v.views)} просм.</span>
          <span title="во сколько раз выше медианы своего канала (${v.ratio_mode === 'mature' ? 'среди роликов старше недели' : 'среди ровесников того же возраста'}, ${v.peers_n || 0} шт.)"><b>${x(v.ratio_max || v.ratio)}</b> к своим</span></div>
        ${v.cover ? `<div class="faint small" style="margin-top:3px">Обложка: ${coverTxt(v.cover)}</div>` : v.cover_error ? `<div class="errtxt">${esc(v.cover_error)}</div>` : ''}
        ${deepTxt(v.deep)}${v.deep_error ? `<div class="errtxt">${esc(v.deep_error)}</div>` : ''}</div></li>`;
    const list = (D.channels || []).length ? `<ul class="rows">${D.channels.map(chRow).join('')}</ul>`
      : `<div class="empty"><b>Каналов пока нет</b>Нажми «Добавить канал» и вставь ссылку вида youtube.com/@имя — или «Добавить списком», чтобы вставить несколько сразу.</div>`;
    const outl = (D.outliers || []).length ? `<ul class="rows">${D.outliers.map(v => vRow(v, true)).join('')}</ul>`
      : `<div class="empty">${(D.channels || []).length ? 'Пока ни один ролик не «выстрелил». Выбросы видны, когда у канала наберётся 5+ роликов-ровесников: ролики старше недели — сразу, свежие — через несколько дней снимков.' : 'Появятся после первого снимка.'}</div>`;
    view.lastElementChild.outerHTML = tabs + notes.join('') + `<div id="cp-box"></div>` + state +
      `<div class="card"><div class="card-h"><h2><span class="conn-ic youtube">${I.yt}</span>Каналы</h2>${badge(D.flag_on ? 'снимаем' : 'выключено', D.flag_on ? 'ok' : '')}</div>${list}</div>
       <div style="height:14px"></div><div class="card"><div class="card-h"><h2>🔥 Выстрелили за 30 дней</h2><span class="muted small">по силе выброса</span></div>${outl}</div>`;
    const q = s => view.querySelector(s);
    const box = q('#cp-box');
    const reload = () => pageComp(view, params);
    const niches = (D.niches || []).map(s => `<option>${esc(s)}</option>`).join('');
    const choose = (r, done) => {
      box.querySelector('#cp-res').innerHTML = `<div class="faint small" style="margin:8px 0">Нашлось несколько — выбери свой:</div><ul class="rows">${r.choose.map(c =>
        `<li><div class="grow"><div class="title">${esc(c.title)}</div><div class="meta">${c.handle ? `<span>${esc(c.handle)}</span>` : ''}${c.subs ? `<span>${esc(c.subs)}</span>` : ''}</div></div>
         <button class="btn small primary" data-pick="${esc(c.id)}">Этот</button></li>`).join('')}</ul>`;
      box.querySelectorAll('[data-pick]').forEach(b => b.addEventListener('click', () => done(b.dataset.pick)));
    };
    q('#cp-add').addEventListener('click', () => {
      box.innerHTML = `<div class="card add-src" style="margin-bottom:16px"><div class="card-h"><h2>Добавить канал</h2><button class="close" data-x aria-label="Закрыть">×</button></div>
        <div class="card-b"><div class="conn-form" style="max-width:720px">
          <label>Ссылка на канал<input class="input" id="cp-link" maxlength="300" placeholder="https://www.youtube.com/@имя_канала — или просто название"></label>
          <label>Ниша<select class="input" id="cp-niche"><option value="">—</option>${niches}</select></label>
          <label>Важность<select class="input" id="cp-w"><option value="3">★★★ главный ориентир</option><option value="2" selected>★★ обычный</option><option value="1">★ для фона</option></select></label>
          <div class="actions"><button class="btn primary" id="cp-go">Проверить и добавить</button></div>
          <div class="faint small">Открой канал на YouTube и скопируй адрес из строки браузера (или в приложении: канал → ⋮ → «Поделиться» → «Копировать ссылку»). Добавленный канал снимется сразу, дальше — раз в сутки.</div>
          <div id="cp-res"></div></div></div></div>`;
      box.querySelector('[data-x]').addEventListener('click', () => { box.innerHTML = ''; });
      const link = box.querySelector('#cp-link');
      link.focus();
      const send = async (val) => {
        const b = box.querySelector('#cp-go');
        b.disabled = true;
        try {
          const r = await api('/api/competitors', { body: { link: val, direction: did, niche: box.querySelector('#cp-niche').value, weight: Number(box.querySelector('#cp-w').value) } });
          if (r.choose) { choose(r, id => send(id)); b.disabled = false; return; }
          toast(`Добавлен: ${r.title}. Первый снимок — через минуту`);
          setTimeout(reload, 1500);
        } catch (e) { toast(e.message, true); b.disabled = false; }
      };
      box.querySelector('#cp-go').addEventListener('click', () => send(link.value));
      link.addEventListener('keydown', e => { if (e.key === 'Enter') send(link.value); });
    });
    q('#cp-bulk').addEventListener('click', () => {
      box.innerHTML = `<div class="card add-src" style="margin-bottom:16px"><div class="card-h"><h2>Добавить списком</h2><button class="close" data-x aria-label="Закрыть">×</button></div>
        <div class="card-b"><div class="muted small" style="margin-bottom:8px">По одной ссылке на канал в строке (youtube.com/@имя или /channel/UC…). Ниша и важность — для всех из списка, потом можно поменять у каждого.</div>
          <textarea class="input area" id="cp-text" rows="8" spellcheck="false" placeholder="https://www.youtube.com/@имя1&#10;https://www.youtube.com/@имя2"></textarea>
          <div class="form-row" style="margin-top:10px"><select class="input" id="cp-bn"><option value="">ниша —</option>${niches}</select>
            <select class="input" id="cp-bw"><option value="2">★★ обычный</option><option value="3">★★★ главный ориентир</option><option value="1">★ для фона</option></select>
            <button class="btn primary" id="cp-bgo">Проверить и добавить</button></div><ul class="bulk-list" id="cp-bres"></ul></div></div>`;
      box.querySelector('[data-x]').addEventListener('click', () => { box.innerHTML = ''; });
      box.querySelector('#cp-bgo').addEventListener('click', async ev => {
        const lines = box.querySelector('#cp-text').value.split('\n').map(s => s.trim()).filter(s => s && !s.startsWith('#'));
        if (!lines.length) { toast('Вставь хотя бы одну ссылку', true); return; }
        ev.currentTarget.disabled = true;
        const res = box.querySelector('#cp-bres');
        res.innerHTML = lines.map((l, i) => `<li id="cpb${i}"><span class="bk-st">…</span><span class="bk-name">${esc(l)}</span><span class="bk-msg muted small">ждёт</span></li>`).join('');
        let ok = 0;
        for (let i = 0; i < lines.length; i++) {
          const li = res.querySelector('#cpb' + i);
          try {
            const r = await api('/api/competitors', { body: { link: lines[i], direction: did, niche: box.querySelector('#cp-bn').value, weight: Number(box.querySelector('#cp-bw').value) } });
            if (r.choose) throw new Error('это название, а не ссылка — добавь по одному через «Добавить канал»');
            li.className = 'ok'; li.querySelector('.bk-st').textContent = '✓'; li.querySelector('.bk-msg').textContent = 'добавлен: ' + r.title; ok++;
          } catch (e) {
            const dup = /уже есть/.test(e.message);
            li.className = dup ? 'dup' : 'err'; li.querySelector('.bk-st').textContent = dup ? '=' : '✗'; li.querySelector('.bk-msg').textContent = e.message;
          }
        }
        toast(`Готово: добавлено ${ok} из ${lines.length}`);
        res.insertAdjacentHTML('afterend', `<div class="form-row" style="margin-top:12px"><button class="btn primary" id="cp-bdone">Показать список</button></div>`);
        box.querySelector('#cp-bdone').addEventListener('click', reload);
      });
    });
    q('#cp-collect').addEventListener('click', async ev => {
      const b = ev.currentTarget;
      b.disabled = true;
      toast('Снимаю каналы — это до минуты');
      try { const r = await api('/api/competitors/collect', { body: {} }); toast(r.busy ? 'Снимок уже идёт' : `Готово: роликов ${r.videos || 0}, новых выбросов ${r.new_outliers || 0}${r.mode === 'rss' ? ' (по RSS)' : ''}`); reload(); }
      catch (e) { toast(e.message, true); b.disabled = false; }
    });
    view.querySelectorAll('[data-ct]').forEach(cb => cb.addEventListener('change', async () => {
      try { await api('/api/competitors/' + cb.dataset.ct, { method: 'PATCH', body: { enabled: cb.checked } }); toast(cb.checked ? 'Канал снова снимаем' : 'Канал больше не снимаем'); }
      catch (e) { toast(e.message, true); cb.checked = !cb.checked; }
    }));
    view.querySelectorAll('[data-ce]').forEach(b => b.addEventListener('click', () => {
      const c = D.channels.find(z => String(z.id) === b.dataset.ce);
      const dlg = drawer(esc(c.title), 'канал конкурента', `<div class="conn-form">
        <label>Ниша<select class="input" id="ce-n"><option value="">—</option>${(D.niches || []).map(s => `<option${s === c.niche ? ' selected' : ''}>${esc(s)}</option>`).join('')}</select></label>
        <label>Важность<select class="input" id="ce-w">${[[3, '★★★ главный ориентир'], [2, '★★ обычный'], [1, '★ для фона']].map(([v, t]) => `<option value="${v}"${v === c.weight ? ' selected' : ''}>${t}</option>`).join('')}</select></label>
        <label>Заметка<input class="input" id="ce-note" maxlength="300" value="${esc(c.note || '')}"></label>
        <div class="actions"><button class="btn primary" id="ce-save">Сохранить</button><button class="btn danger" id="ce-del">Убрать из списка</button></div>
        <div class="faint small">«Убрать из списка» удаляет канал и его снимки из Студии. На YouTube ничего не меняется.</div></div>`);
      dlg.querySelector('#ce-save').addEventListener('click', async () => {
        try { await api('/api/competitors/' + c.id, { method: 'PATCH', body: { niche: dlg.querySelector('#ce-n').value, weight: Number(dlg.querySelector('#ce-w').value), note: dlg.querySelector('#ce-note').value } }); closeDrawer(); toast('Сохранено'); reload(); }
        catch (e) { toast(e.message, true); }
      });
      dlg.querySelector('#ce-del').addEventListener('click', async () => {
        if (!confirm(`Убрать «${c.title}» из списка? Его снимки в Студии тоже удалятся.`)) return;
        try { await api('/api/competitors/' + c.id, { method: 'DELETE' }); closeDrawer(); toast('Убран'); reload(); } catch (e) { toast(e.message, true); }
      });
    }));
    view.querySelectorAll('[data-cv]').forEach(b => b.addEventListener('click', async () => {
      const dlg = drawer('Ролики канала', 'последние 60, свежие сверху', loading());
      try {
        const r = await api('/api/competitors/' + b.dataset.cv + '/videos');
        const body = dlg.querySelector('.d-b');
        body.innerHTML = r.videos.length ? `<ul class="rows">${r.videos.map(v => vRow(v, false)).join('')}</ul>` : '<div class="empty">Роликов ещё нет — ждём снимок.</div>';
      } catch (e) { toast(e.message, true); }
    }));
  }

  async function pageSpeech(view, params) {
    view.innerHTML = head('Моя речь', 'Как ты говоришь на записи: паразиты, остановки, запинки и насколько близко к сценарию. Считает код после монтажа — бесплатно, без Claude', statModes('speech', params.get('dir'))) + loading();
    let d;
    try { d = await api('/api/speech' + (params.get('dir') ? '?direction=' + encodeURIComponent(params.get('dir')) : '')); }
    catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const dir = d.direction || {}, eps = (d.episodes || []).filter(e => !e.error), L = d.lists || {};
    const pct = v => v == null ? '—' : String(Math.round(v * 10) / 10).replace('.', ',') + '%';
    const num = v => v == null ? '—' : String(Math.round(v * 100) / 100).replace('.', ',');
    const int = v => v == null ? '—' : String(v);
    const mmss = s => s == null ? '—' : Math.floor(s / 60) + ':' + String(Math.round(s % 60)).padStart(2, '0');
    const last = eps[0] || {}, lastV3 = eps.find(e => e.fillers_n != null) || {};
    const kpi = (title, sub, key, fmt, val, cls = '') => `<div class="card sp-kpi ${cls}"><div class="card-b">
        <div class="label">${title}</div><div class="value num">${val}</div><div class="faint sp-sub">${sub}</div>${speechChart(eps, key, fmt)}</div></div>`;
    const tm = (e, ms) => { const t = mmss((ms || 0) / 1000); return e.youtube_id ? `<a class="sp-tm" href="https://youtu.be/${encodeURIComponent(e.youtube_id)}?t=${Math.max(0, Math.floor((ms || 0) / 1000) - 2)}" target="_blank" rel="noopener" title="Открыть на YouTube на этом месте">▶ ${t}</a>` : `<span class="sp-tm">${t}</span>`; };
    const dirPick = (d.directions || []).length > 1 ? `<div class="sp-dirs">${d.directions.map(x =>
      `<a class="chip${x.id === dir.id ? ' on' : ''}" href="#/stats?speech=1&dir=${encodeURIComponent(x.id)}">${esc(x.name)}${x.on ? '' : ' · выкл'}</a>`).join('')}</div>` : '';
    const chips = (arr, kind) => (arr || []).length ? (arr || []).map(x => `<span class="sp-ph">${esc(x.p)}<small>${x.eps} зап.</small>
        <button class="sp-x" data-hide="${esc(x.p)}" title="Убрать из списка и из промпта сценария" aria-label="Убрать">✕</button></span>`).join('')
      : `<span class="faint">${kind === 'mine' ? 'появится, когда оборот повторится в 2 записях' : 'появится, когда оборот сценария пропущен в 2 записях'}</span>`;
    // самый частый паразит последней записи — крупно, с подсказкой
    const ft = (lastV3.fillers_top || []);
    const parasites = lastV3.fillers_n != null ? `<div class="card sp-par"><div class="card-b">
        <div class="sp-par-h"><div><div class="label">Твои слова-паразиты</div><div class="faint sp-sub">последняя запись · ${esc(dt(lastV3.at) || '')} · только то, чего нет в сценарии</div></div>
          <div class="sp-par-big"><b class="num">${lastV3.fillers_n}</b><span class="faint">за ${mmss((lastV3.minutes || 0) * 60)}</span></div></div>
        <div class="sp-par-list">${ft.length ? ft.map((x, i) => `<span class="sp-pw${i === 0 ? ' top' : ''}" style="--w:${Math.max(.25, x.n / ft[0].n)}"><b>${esc(x.w)}</b><i>×${x.n}</i></span>`).join('') : '<span class="faint">паразитов не нашлось — чисто</span>'}</div>
        ${ft[0] && ft[0].n >= 10 ? `<div class="sp-tip">💡 «${esc(ft[0].w)}» — ${ft[0].n} раз, примерно раз в ${Math.max(1, Math.round((lastV3.minutes || 0) * 60 / ft[0].n))} с. Совет дикторов: вместо паразита — короткая пауза. Монтаж её вырежет, а речь станет плотнее.</div>` : ''}
        ${(d.fillers_all || []).length && eps.filter(e => e.fillers_n != null).length > 1 ? `<div class="faint sp-sub" style="margin-top:8px">За все записи: ${d.fillers_all.slice(0, 6).map(x => `«${esc(x.w)}» ×${x.n}`).join(' · ')}</div>` : ''}
      </div></div>` : '';
    const detail = e => {
      const parts = [];
      if ((e.fillers_at || []).length) parts.push(`<div class="sp-sec"><b>Паразиты · ${e.fillers_n}</b>${e.fillers_at.slice(0, 40).map(x => `<div class="sp-it">${tm(e, x.ms)} <span class="sp-q">«${esc(x.w)}»</span> <span class="faint">…${esc(x.ctx)}…</span></div>`).join('')}${e.fillers_n > 40 ? `<div class="faint">и ещё ${e.fillers_n - 40}</div>` : ''}</div>`);
      if ((e.stops_top || []).length) parts.push(`<div class="sp-sec"><b>Остановки · ${e.stops_n}${e.stops_total_s ? ` · всего ${e.stops_total_s} с` : ''}</b><div class="faint" style="margin-bottom:4px">где монтаж вырезал паузу или перечитанное — самые длинные</div>${e.stops_top.map(x => `<div class="sp-it">${tm(e, x.ms)} <span class="sp-q">${String(x.s).replace('.', ',')} с</span>${x.kind === 'screen' ? ' <span class="faint">(ожидание на экране, ускорено)</span>' : ''} <span class="faint">…${esc(x.before)}</span> <span class="sp-gap">‖</span> <span class="faint">${esc(x.after)}…</span></div>`).join('')}</div>`);
      if ((e.stumbles_at || []).length) parts.push(`<div class="sp-sec"><b>Запинки · ${e.stumbles_n}</b>${e.stumbles_at.slice(0, 20).map(x => `<div class="sp-it">${tm(e, x.ms)} <span class="sp-q">«${esc(x.text)}»</span> <span class="faint">…${esc(x.ctx)}…</span></div>`).join('')}</div>`);
      if ((e.flags || []).length) parts.push(`<div class="sp-sec"><b>Цифры не как в сценарии · ${e.flags.length}</b>${e.flags.map(f => `<div class="sp-it">${tm(e, f.at_ms)} сказал <b>«${esc(f.said)}»</b>, в сценарии <b>«${esc(f.script)}»</b> <span class="faint">…${esc(f.context)}…</span></div>`).join('')}</div>`);
      if ((e.added || []).length) parts.push(`<div class="sp-ln"><span class="faint">добавил сам:</span> ${e.added.map(x => esc(x.p) + ' ×' + x.n).join(' · ')}</div>`);
      if ((e.skipped || []).length) parts.push(`<div class="sp-ln"><span class="faint">пропустил из сценария:</span> ${e.skipped.map(x => esc(x.p)).join(' · ')}</div>`);
      if (e.fillers_n == null) parts.unshift(`<div class="faint">Паразиты, остановки и запинки появятся, когда n8n пересчитает эту запись (каждые 15 минут, по две записи)${e.deleted ? ' — у удалённых выпусков пересчёта не будет' : ''}.</div>`);
      return parts.join('');
    };
    const row = e => `<tr class="sp-row" data-ep="${esc(e.id)}"><td>${esc(dt(e.at) || '')}</td><td class="sp-t">${esc(e.title)}${e.deleted ? ' <span class="faint">· удалён</span>' : ''}</td>
        <td class="r num">${e.fillers_per_min == null ? '—' : num(e.fillers_per_min)}</td>
        <td class="r num">${int(e.stops_n)}</td><td class="r num">${int(e.stumbles_n)}</td>
        <td class="r num">${pct(e.facts_pct)}</td>
        <td class="r num">${e.numbers_flags ? `<span class="sp-warn">⚑ ${e.numbers_flags}</span>` : '✓'}</td>
        <td class="r num">${e.opinion_blocks ? mmss(e.opinion_sec) + ' · ' + pct(e.opinion_own_pct) : '—'}</td>
        <td class="r num">${e.wpm ?? '—'}</td></tr>
      <tr class="sp-more hidden" data-more="${esc(e.id)}"><td colspan="9">${detail(e)}</td></tr>`;
    view.lastElementChild.outerHTML = dirPick + (dir.on ? '' : `<div class="note" style="margin-bottom:14px"><b>У направления «${esc(dir.name)}» разбор речи выключен</b>Включается в Направления → Сценарий → «Разбор речи».</div>`) +
      (eps.length ? `${parasites}
      <div class="sp-group">Как говоришь</div>
      <div class="grid sp-kpis">
        ${kpi('Паразиты в минуту', '«в принципе», «ну», «вот», «как бы»… — меньше лучше', 'fillers_per_min', num, num(lastV3.fillers_per_min))}
        ${kpi('Остановки', 'замолчал или перечитал — монтаж вырезал. За запись', 'stops_n', int, int(lastV3.stops_n))}
        ${kpi('Запинки', '«медуза медуза», оборванное слово. За запись', 'stumbles_n', int, int(lastV3.stumbles_n))}
      </div>
      <div class="sp-group">По сценарию</div>
      <div class="grid sp-kpis">
        ${kpi('Точность фактов', 'сколько слов фактов сказано по тексту; цифры — отдельно в таблице', 'facts_pct', pct, pct(last.facts_pct))}
        ${kpi('Своих слов в мнении', 'доля слов не из тезисов, пока говоришь мнение', 'opinion_own_pct', pct, pct(last.opinion_own_pct))}
        ${kpi('Темп', 'слов в минуту без мнения; дикторы новостей — 120–150', 'wpm', int, int(last.wpm))}
      </div>
      <div class="card" style="margin-top:16px"><div class="card-h"><h2>По записям</h2><span class="faint">нажми строку — все места со временем, ▶ откроет YouTube на этой секунде</span></div>
        <div class="card-b tbl-wrap"><table class="tbl sp-tbl"><thead><tr><th>Дата</th><th>Выпуск</th><th class="r">Паразиты/мин</th><th class="r">Остановки</th><th class="r">Запинки</th><th class="r">Факты</th><th class="r">Цифры</th><th class="r">Мнение · своих</th><th class="r">Темп</th></tr></thead>
        <tbody>${eps.map(row).join('')}</tbody></table></div></div>`
      : `<div class="card"><div class="empty"><b>Разборов пока нет</b>Появятся после монтажа записи по сценарию — n8n разбирает её сам в течение 15 минут</div></div>`) +
      `<div class="grid two" style="margin-top:16px">
        <div class="card"><div class="card-h"><h2>Твои обороты</h2><span class="faint">идут в промпт сценария</span></div><div class="card-b sp-list" data-list="mine">${chips(L.mine, 'mine')}</div></div>
        <div class="card"><div class="card-h"><h2>Не писать</h2><span class="faint">из сценария ты их всегда пропускаешь</span></div><div class="card-b sp-list" data-list="skip">${chips(L.skip, 'skip')}</div></div>
      </div>
      ${(L.hidden || []).length ? `<div class="note" style="margin-top:12px"><b>Убрано из списков</b>${L.hidden.map(p => `<span class="sp-ph off">${esc(p)}<button class="sp-x" data-unhide="${esc(p)}" title="Вернуть">↺</button></span>`).join('')}</div>` : ''}
      <div class="note" style="margin-top:12px">Паразиты — слова и обороты, которых нет в сценарии на этом месте («в принципе», «ну», «вот», «как бы», «в общем», «то есть»…); «э-э» расшифровка не пишет, их не видно. Остановки — где монтаж вырезал паузу дольше 1,5 с или перечитанную фразу. Запинки — слово дважды подряд или оборванное. Время — в готовом видео, как на YouTube. Факты: слова сценария, сказанные по порядку (падежи не в счёт), без блоков мнения. Цифры: флаг, если на месте числа сценария прозвучало другое. Обороты попадают в списки, когда повторились в 2 записях; в промпт — до 10.</div>`;
    view.querySelectorAll('.sp-row').forEach(tr => tr.addEventListener('click', ev => { if (ev.target.closest('a')) return; const m = view.querySelector(`[data-more="${CSS.escape(tr.dataset.ep)}"]`); if (m) m.classList.toggle('hidden'); }));
    const want = params.get('ep');  // пришёл из «Площадок» по строке выпуска — сразу раскрыть его
    if (want) { const m = view.querySelector(`[data-more="${CSS.escape(want)}"]`); if (m) { m.classList.remove('hidden'); m.previousElementSibling.scrollIntoView({ block: 'center' }); } }
    const act = async (phrase, on) => {
      try { await api('/api/speech/hide', { body: { direction: dir.id, phrase, on } }); toast(on ? 'Убрал: больше не пойдёт в промпт' : 'Вернул'); pageSpeech(view, params); }
      catch (e) { toast(e.message, true); }
    };
    view.querySelectorAll('[data-hide]').forEach(b => b.addEventListener('click', () => act(b.dataset.hide, true)));
    view.querySelectorAll('[data-unhide]').forEach(b => b.addEventListener('click', () => act(b.dataset.unhide, false)));
  }


  async function pageConnections(view, params) {
    // (04.12) у каждого направления свои соцсети: вкладка направления → его YouTube, Facebook, Threads, Telegram. Аккаунты не пересекаются
    const did = (params && params.get('dir')) || 'news';
    const DQ = encodeURIComponent(did);
    view.innerHTML = head('Подключения', 'Куда публикует каждое направление: у каждого свои каналы и аккаунты, они не пересекаются') + loading();
    if (params && (params.get('ok') || params.get('err'))) {  // вернулись со входа Meta
      toast(params.get('ok') || params.get('err'), !params.get('ok'));
      history.replaceState(null, '', '#/connections?dir=' + DQ);
    }
    let d;
    try { d = await api('/api/connections?direction=' + DQ); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const DIRS = d.directions || [], CUR = DIRS.find(x => x.id === did) || { id: did, name: did }, MAIN = did === 'news';
    const PIDS = ['youtube', 'facebook', 'threads', 'instagram', 'telegram'];
    const cnt = x => PIDS.filter(k => x[k]).length;
    const dirTabs = DIRS.length > 1 ? `<div class="st-bar"><nav class="seg-tabs">${DIRS.map(x => `<a href="#/connections?dir=${encodeURIComponent(x.id)}" class="${x.id === did ? 'on' : ''}">
        ${esc(x.name)}<small class="faint" style="margin-left:6px">${cnt(x)}/${PIDS.length}${x.enabled ? '' : ' · выкл'}</small></a>`).join('')}</nav></div>` : '';
    const P = d.platforms || {};
    const M = d.meta || {};
    const PRIV = { private: 'ограниченный доступ', unlisted: 'по ссылке', public: 'открытый доступ' };
    const metaState = (pid) => {
      const m = M[pid] || {};
      if (m.connected) return ['подключено', 'ok'];
      if (pid === 'facebook' && (m.pages || []).length) return ['выбери страницу', 'warn'];
      return [m.app && m.app.app_id && m.app.secret ? 'осталось войти' : 'не подключено', ''];
    };
    const metaBlock = (pid) => {
      const m = M[pid] || {};
      const ap = m.app || {};
      const redirect = m.redirect_uri || (location.origin + '/oauth/' + pid + '/callback');
      const privacy = m.privacy_url || (location.origin + '/privacy');
      const urlBox = (t, u) => `<div class="conn-redir"><div class="faint">${t}</div><code>${esc(u)}</code>
          <button class="btn small" data-copy="${esc(u)}">${I.copy}Скопировать</button></div>`;
      const steps = `<ol class="conn-steps">${META_HOWTO[pid].map(x => `<li>${esc(x)}</li>`).join('')}</ol>
        ${urlBox('Адрес возврата (URI перенаправления)', redirect)}
        ${pid === 'facebook' ? urlBox('Политика конфиденциальности', privacy) +
            urlBox('Инструкции по удалению данных («Основное»)', privacy + '#delete') +
            urlBox('Деавторизация URL обратного вызова', m.uninstall_url || location.origin + '/oauth/facebook/uninstall') +
            urlBox('URL запроса на удаление данных', m.delete_url || location.origin + '/oauth/facebook/delete')
          : urlBox(pid === 'instagram' ? 'Deauthorize callback URL' : 'Uninstall Callback URL', m.uninstall_url || location.origin + '/oauth/' + pid + '/uninstall') +
            urlBox(pid === 'instagram' ? 'Data deletion request URL' : 'Delete Callback URL', m.delete_url || location.origin + '/oauth/' + pid + '/delete')}`;
      const appBtn = (t, tone = '') => `<button class="btn ${tone || 'small'}" data-mapp="${pid}">${t}</button>`;
      if (m.connected) {
        const name = pid === 'facebook' ? m.page.name : '@' + m.username;
        const link = pid === 'facebook' ? m.page.link : pid === 'instagram' ? 'https://www.instagram.com/' + encodeURIComponent(m.username) : 'https://www.threads.net/@' + encodeURIComponent(m.username);
        const pages = pid === 'facebook' && m.pages.length > 1 ? `<label class="conn-page">Страница <select class="input" data-mpage>${m.pages.map(x =>
          `<option value="${esc(x.id)}"${x.id === m.page.id ? ' selected' : ''}>${esc(x.name)}${x.can_post ? '' : ' (нет права публиковать)'}</option>`).join('')}</select></label>` : '';
        return `<div class="conn-acc"><div class="conn-acc-t"><span class="dot ok"></span><b>${esc(name)}</b>
            <a href="${esc(link)}" target="_blank" rel="noopener">открыть</a></div>
          ${pid === 'facebook' ? `<div class="faint">вошёл: ${esc(m.user || '—')} · подключено ${when(m.connected_at)}</div>
            <div class="faint">все увидят публикации, когда приложение Meta в режиме «Опубликовано» (Live)</div>`
            : `<div class="faint">подключено ${when(m.connected_at)} · доступ продлевается сам${m.expires_at ? ', сейчас до ' + dt(m.expires_at) : ''}</div>`}
          ${pages}
          <div class="actions"><a class="btn small" href="/oauth/${pid}/start?dir=${DQ}">Переподключить</a>${appBtn('Приложение')}
            <button class="btn small danger" data-mdisc="${pid}">Отключить</button></div></div>`;
      }
      if (pid === 'facebook' && (m.pages || []).length) {
        return `<div class="note"><b>Выбери страницу, куда публиковать</b><div class="conn-pages">${m.pages.map(x =>
          `<button class="btn" data-mpick="${esc(x.id)}">${I.fb}${esc(x.name)}${x.can_post ? '' : ' · нет права публиковать'}</button>`).join('')}</div></div>`;
      }
      if (ap.app_id && ap.secret) {
        return `<div class="faint">Приложение Meta № ${esc(ap.app_id)} · секрет сохранён</div>
          <div class="actions"><a class="btn primary" href="/oauth/${pid}/start?dir=${DQ}">Подключить</a>${appBtn('Изменить приложение')}</div>
          <details class="conn-more"><summary>Шаги и адрес возврата</summary>${steps}</details>`;
      }
      return `<div class="note"><b>Один раз — приложение Meta</b>${steps}</div>
        <div class="actions">${appBtn('Вписать номер и секрет приложения', 'primary')}</div>`;
    };
    const T = d.telegram || {};
    const tgBlock = () => {
      if (!T.connected) return `<div class="note"><b>Как подключить канал</b><ol class="conn-steps">${HOWTO_TG.map(x => `<li>${esc(x)}</li>`).join('')}</ol></div>
        <div class="actions"><button class="btn primary" data-tgset>Подключить</button></div>`;
      const ch = T.chat || {};
      return `<div class="conn-acc"><div class="conn-acc-t"><span class="dot ${T.can_post ? 'ok' : 'err'}"></span><b>${esc(ch.title || '@' + ch.username)}</b>
          ${ch.link ? `<a href="${esc(ch.link)}" target="_blank" rel="noopener">открыть</a>` : ''}</div>
        <div class="${T.can_post ? 'faint' : 'conn-warn'}">${T.can_post ? `бот @${esc((T.bot || {}).username)} — администратор, может публиковать` : esc(T.error || 'бот не может публиковать')}</div>
        <div class="faint">подключено ${when(T.connected_at)}${T.checked_at && T.checked_at !== T.connected_at ? ' · проверено ' + when(T.checked_at) : ''}</div>
        <div class="actions"><button class="btn small" data-tgcheck>Проверить</button><button class="btn small" data-tgset>Изменить</button>
          <button class="btn small danger" data-tgoff>Отключить</button></div></div><div id="tgs-box"></div>`;
    };
    // свой YouTube у направления: выбрать вход из n8n (каждый вход — одному направлению) + как завести новый
    const ytPick = () => {
      const Y = P.youtube || {}, free = (Y.choices || []).filter(c => !c.taken_by);
      const n8nLink = d.n8n_credentials_url ? `<a href="${esc(d.n8n_credentials_url)}" target="_blank" rel="noopener">n8n → Credentials</a>` : 'n8n → Credentials';
      return `<div class="note"><b>Свой YouTube-канал у «${esc(CUR.name)}»</b><ol class="conn-steps">
          <li>Создай канал на YouTube (можно на той же почте: YouTube → «Создать канал»).</li>
          <li>Открой ${n8nLink} → «Add credential» → YouTube OAuth2 API → «Sign in with Google» → выбери новый канал. Назови вход «YouTube — ${esc(CUR.name)}».</li>
          <li>Вернись сюда и выбери его ниже. Потом скажи Claude «подключи YouTube автоматизации» — он сделает отдельный процесс публикации под этот канал.</li></ol>
        ${free.length ? `<div class="conn-page" style="margin-top:8px"><select class="input" id="ytsel">${free.map(c => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')}</select>
          <button class="btn primary" data-ytpick>Это канал «${esc(CUR.name)}»</button></div>` : '<div class="faint">Свободных входов YouTube в n8n пока нет — заведи по шагам выше.</div>'}
        <div class="faint" style="margin-top:6px">Пока своего канала нет, выпуски «${esc(CUR.name)}» на YouTube не уходят — в канал новостей они не попадут.</div></div>`;
    };
    const card = (pid) => {
      const p = P[pid] || { accounts: [], directions: [], publications: [] };
      const isTg = pid === 'telegram';
      const isMeta = pid === 'facebook' || pid === 'threads' || pid === 'instagram';
      const ytOk = p.accounts.some(a => a.check && a.check.state === 'ok');
      const [st, tone] = isTg ? (T.connected ? (T.can_post ? ['подключено', 'ok'] : ['не может публиковать', 'err']) : ['не подключено', ''])
        : isMeta ? metaState(pid) : ytOk ? ['подключено', 'ok'] : p.accounts.length ? ['нужно войти', 'warn'] : ['не подключено', ''];
      const accs = p.accounts.map(a => {
        const ck = a.check || { state: 'unknown', channels: [] };
        const [dot, label] = YT_STATE[ck.state] || YT_STATE.unknown;
        const n8nLink = d.n8n_credentials_url ? ` <a href="${esc(d.n8n_credentials_url)}" target="_blank" rel="noopener">открыть n8n</a>` : '';
        return `<div class="conn-acc"><div class="conn-acc-t"><span class="dot ${dot}"></span><b>${esc(a.title)}</b>
          ${a.url ? `<a href="${esc(a.url)}" target="_blank" rel="noopener">открыть</a>` : ''}</div>
          <div class="${ck.state === 'ok' ? 'faint' : 'conn-warn'}">${esc(label)}${ck.state === 'error' && ck.error ? ': ' + esc(ck.error) : ''}</div>
          ${(ck.channels || []).map(ch => `<div class="faint">канал: <a href="${esc(ch.url)}" target="_blank" rel="noopener">${esc(ch.title)}</a></div>`).join('')}
          <div class="faint">вход в n8n: ${esc(a.credential_name)}</div>
          <div class="faint">${a.used_by.length ? 'пользуется: ' + esc(a.used_by.join(', ')) : 'пока ни один процесс не публикует'}</div>
          ${a.notes ? `<div class="faint">${esc(a.notes)}</div>` : ''}
          ${ck.state !== 'ok' && ck.state !== 'unknown' ? `<div class="note"><b>Как войти</b>${n8nLink}<ol class="conn-steps">${HOWTO_YT_LOGIN.map(x => `<li>${esc(x)}</li>`).join('')}</ol></div>` : ''}
          <div class="actions"><button class="btn small" data-edit="${esc(a.credential_id)}">${I.pencil}Изменить</button>
            <button class="btn small" data-recheck>Проверить вход</button></div></div>`;
      }).join('');
      const dirs = p.directions.length ? p.directions.map(x => badge(x.name + (x.privacy ? ' · ' + (PRIV[x.privacy] || x.privacy) : ''), x.enabled ? 'info' : '')).join(' ')
        : `<span class="muted">${isTg ? 'кнопкой на странице выпуска — любое направление; само после YouTube — пока ни одно (включается в «Направлениях» → Публикация)'
          : 'ни одно направление сюда не публикует' + (isMeta ? ' — включается в «Направлениях» → Публикация' : '')}</span>`;
      const pubs = p.publications.length ? `<ul class="rows">${p.publications.map(x => `<li><div class="grow"><div class="title">${x.url
          ? `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title)}</a>` : esc(x.title)}</div>
          <div class="meta"><span>${when(x.at)}</span>${x.shorts ? `<span>шортсов: ${x.shorts}</span>` : ''}</div></div></li>`).join('')}</ul>`
        : '<div class="muted">Пока ничего не публиковали</div>';
      return `<div class="card conn" id="conn-${pid}"><div class="card-h"><h2><span class="conn-ic ${pid}">${PLAT_ICON[pid]()}</span>${esc(p.title || pid)}</h2>${badge(st, tone)}</div>
        <div class="card-b">
          <div class="faint conn-what">${esc(p.what || '')}</div>
          ${!MAIN && isMeta ? `<div class="faint" style="margin-bottom:8px">${pid === 'threads' ? 'Свой аккаунт Threads у «' + esc(CUR.name) + '». Перед «Подключить» выйди на threads.net из аккаунта новостей и войди в нужный — Meta берёт тот, что открыт в браузере.' : pid === 'instagram' ? 'Свой Instagram у «' + esc(CUR.name) + '» (профессиональный). Вход идёт через Facebook: на шаге выбора отметь именно этот Instagram. Публикуются Reels из шортсов выпуска.' : 'Своя страница Facebook у «' + esc(CUR.name) + '»: после входа выбери именно её. Приложение Meta — общее для всех направлений.'}</div>` : ''}
          ${!MAIN && isTg ? `<div class="faint" style="margin-bottom:8px">Свой канал у «${esc(CUR.name)}». Бот может быть тот же, что у новостей: добавь его администратором в новый канал.</div>` : ''}
          ${isTg ? tgBlock() : isMeta ? metaBlock(pid) : (p.accounts.length ? accs : (MAIN ? '' : ytPick()) || `<div class="note"><b>Как подключить</b><ol class="conn-steps">${HOWTO_YT.map(x => `<li>${esc(x)}</li>`).join('')}</ol></div>`)}
          ${!MAIN && !isTg && !isMeta && p.accounts.length ? `<div class="actions"><button class="btn small danger" data-ytset="">Отвязать канал от «${esc(CUR.name)}»</button></div>` : ''}
          <details class="conn-more2"><summary>Кто сюда публикует и что вышло${p.publications.length ? ` · ${p.publications.length}` : ''}</summary>
            <div class="section-t">Кто сюда публикует</div><div class="conn-dirs">${dirs}</div>
            <div class="section-t">Последние публикации</div>${pubs}</details>
        </div></div>`;
    };
    const sumState = pid => {
      const p = P[pid] || { accounts: [] };
      if (pid === 'telegram') return T.connected ? (T.can_post ? 'ok' : 'err') : '';
      if (pid === 'facebook' || pid === 'threads' || pid === 'instagram') return metaState(pid)[1];
      return p.accounts.some(a => a.check && a.check.state === 'ok') ? 'ok' : p.accounts.length ? 'warn' : '';
    };
    const SUM_T = { ok: 'подключено', warn: 'нужно действие', err: 'не публикует', '': 'не подключено' };
    const summary = `<div class="conn-sum">${PIDS.map(pid => {
      const st = sumState(pid);
      return `<button type="button" class="cs ${st || 'none'}" data-goto="conn-${pid}"><span class="conn-ic ${pid}">${PLAT_ICON[pid]()}</span><span class="grow"><b>${esc((P[pid] || {}).title || pid)}</b>
        <span>${SUM_T[st]}</span></span><span class="dot ${st}"></span></button>`;
    }).join('')}${[['TikTok', 'видео и шортсы']].map(([t, w]) => `<div class="cs none soon" title="Подключу, когда заведёшь аккаунт: скажи Claude">
        <span class="conn-ic">+</span><span class="grow"><b>${t}</b><span>скоро · ${w}</span></span></div>`).join('')}</div>`;
    view.lastElementChild.outerHTML = dirTabs + (d.error ? failBox('Не получилось спросить n8n: ' + d.error) : '') + summary +
      `<div class="grid conns">${PIDS.map(card).join('')}</div>
       <div class="note" style="margin-top:16px">Пароли сюда не вводятся. YouTube входит через n8n — статус здесь проверяется по-настоящему: «подключено» только когда вход в Google выполнен. Facebook и Threads — кнопкой «Подключить»: входишь на сайте Meta, а Студия получает доступ и хранит его зашифрованным, никому не показывая. Telegram — бот-администратор канала: токен бота вписываешь сам, Студия хранит его зашифрованным. Куда публикует каждое направление — в «Направлениях». У каждого направления свои каналы: выпуск уходит только в аккаунты своего направления, чужие не берёт.</div>`;
    view.querySelectorAll('[data-copy]').forEach(b => b.addEventListener('click', () => copyText(b.dataset.copy)));
    const ytSet = async (cid) => {
      try { await api('/api/connections/youtube', { method: 'PUT', body: { direction: did, credential_id: cid } }); toast(cid ? 'Канал привязан к «' + CUR.name + '»' : 'Канал отвязан'); route(); }
      catch (e) { toast(e.message, true); }
    };
    view.querySelectorAll('[data-ytpick]').forEach(b => b.addEventListener('click', () => ytSet(view.querySelector('#ytsel').value)));
    view.querySelectorAll('[data-ytset]').forEach(b => b.addEventListener('click', () => { if (confirm('Отвязать YouTube-канал от направления? Выпуски перестанут туда уходить.')) ytSet(''); }));
    view.querySelectorAll('[data-goto]').forEach(b => b.addEventListener('click', () => {
      const el = document.getElementById(b.dataset.goto);
      if (el) el.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
    }));
    view.querySelectorAll('[data-recheck]').forEach(b => b.addEventListener('click', async () => {
      b.disabled = true;
      try { await api('/api/connections?recheck=1'); toast('Проверил'); route(); } catch (e) { toast(e.message, true); b.disabled = false; }
    }));
    view.querySelectorAll('[data-edit]').forEach(b => b.addEventListener('click', () => {
      const a = Object.values(P).flatMap(p => p.accounts).find(x => x.credential_id === b.dataset.edit);
      if (!a) return;
      const dlg = drawer('Подключение', esc(a.credential_name), `<div class="conn-form">
          <label>Подпись<input class="input" id="ctitle" maxlength="120" value="${esc(a.title)}"></label>
          <label>Ссылка на канал или страницу<input class="input" id="curl" maxlength="300" value="${esc(a.url)}" placeholder="https://www.youtube.com/@…"></label>
          <label>Заметка<input class="input" id="cnotes" maxlength="500" value="${esc(a.notes)}" placeholder="например: на какой почте канал"></label>
          <div class="actions"><button class="btn primary" id="csave">Сохранить</button></div></div>`);
      dlg.querySelector('#csave').addEventListener('click', async () => {
        try {
          await api('/api/connections/' + encodeURIComponent(a.credential_id), { method: 'PUT',
            body: { title: dlg.querySelector('#ctitle').value, url: dlg.querySelector('#curl').value, notes: dlg.querySelector('#cnotes').value } });
          toast('Сохранено'); route();
        } catch (e) { toast(e.message, true); }
      });
    }));
    // приложение Meta: номер не секрет, секрет вписывается только сюда и назад не показывается
    view.querySelectorAll('[data-mapp]').forEach(b => b.addEventListener('click', () => {
      const pid = b.dataset.mapp, fb = pid === 'facebook', NM = { facebook: '', threads: 'Threads', instagram: 'Instagram' }[pid];
      const ap = (M[pid] || {}).app || {};
      const dlg = drawer('Приложение Meta для ' + (fb ? 'Facebook' : NM), '', `<div class="conn-form">
          <label>${fb ? 'Идентификатор приложения (App ID)' : `Идентификатор приложения ${NM} (${NM} app ID)`}
            <input class="input" id="mid" inputmode="numeric" autocomplete="off" maxlength="25" value="${esc(ap.app_id || '')}" placeholder="только цифры"></label>
          <label>${fb ? 'Секрет приложения (App Secret)' : `Секрет приложения ${NM} (${NM} app secret)`}
            <input class="input" id="msec" type="password" autocomplete="new-password" spellcheck="false" maxlength="64"
              placeholder="${ap.secret ? 'сохранён — впиши, только если меняешь' : 'нажми «Показать» в Meta, скопируй и вставь сюда'}"></label>
          ${fb ? `<label>Номер конфигурации («Вход через Facebook для бизнеса» → «Конфигурации»)
            <input class="input" id="mcfg" inputmode="numeric" autocomplete="off" maxlength="25" value="${esc(ap.config_id || '')}" placeholder="только цифры"></label>` : ''}
          ${ap.app_id ? `<div class="faint">Меняешь приложение — впиши новый номер, новый секрет${fb ? ' и номер новой конфигурации' : ''}. Старый вход сбросится, потом нажмёшь «Подключить».</div>` : ''}
          <div class="faint">Секрет сразу шифруется на сервере. Назад его не покажу — ни здесь, ни в чате.</div>
          <div class="actions"><button class="btn primary" id="msave">Сохранить</button></div></div>`);
      dlg.querySelector('#msave').addEventListener('click', async (ev) => {
        ev.target.disabled = true;
        try {
          const cfg = dlg.querySelector('#mcfg');
          await api('/api/meta/' + pid + '/app', { method: 'PUT', body: { app_id: dlg.querySelector('#mid').value, secret: dlg.querySelector('#msec').value,
            config_id: cfg ? cfg.value : '' } });
          dlg.querySelector('#msec').value = '';
          toast('Сохранено — теперь нажми «Подключить»'); closeDrawer(); route();
        } catch (e) { toast(e.message, true); ev.target.disabled = false; }
      });
    }));
    view.querySelectorAll('[data-tgset]').forEach(b => b.addEventListener('click', () => {
      const ch = T.chat || {};
      const dlg = drawer('Telegram-канал', T.connected ? esc(ch.title || '') : 'подключение', `<div class="conn-form">
          ${T.connected ? '' : `<ol class="conn-steps">${HOWTO_TG.slice(0, 2).map(x => `<li>${esc(x)}</li>`).join('')}</ol>`}
          <label>Токен бота
            <input class="input" id="tgtok" type="password" autocomplete="new-password" spellcheck="false" maxlength="80"
              placeholder="${T.connected ? 'сохранён — впиши, только если меняешь бота' : MAIN ? '123456789:AA… — у @BotFather' : 'пусто — тот же бот, что у новостей; или токен другого бота'}"></label>
          <label>Канал<input class="input" id="tgch" autocomplete="off" maxlength="80" value="${esc(ch.username ? '@' + ch.username : '')}"
              placeholder="@имя_канала или ссылка t.me/имя_канала"></label>
          <div class="faint">Студия проверит, что бот — администратор канала и может публиковать. Ничего в канал при этом не отправит.</div>
          <div class="faint">Токен сразу шифруется на сервере. Назад его не покажу — ни здесь, ни в чате.</div>
          <div class="actions"><button class="btn primary" id="tgsave">Проверить и подключить</button></div></div>`);
      dlg.querySelector('#tgsave').addEventListener('click', async (ev) => {
        ev.target.disabled = true;
        try {
          await api('/api/telegram', { method: 'PUT', body: { token: dlg.querySelector('#tgtok').value, channel: dlg.querySelector('#tgch').value, direction: did } });
          dlg.querySelector('#tgtok').value = '';
          toast('Telegram подключён — бот может публиковать в канал'); closeDrawer(); route();
        } catch (e) { toast(e.message, true); ev.target.disabled = false; }
      });
    }));
    const tgsBox = view.querySelector('#tgs-box');
    if (tgsBox) api('/api/tgstats?direction=' + DQ).then(s => { s.dir = did; tgsBox.innerHTML = tgStatsHtml(s); bindTgStats(tgsBox, s, route); }).catch(() => {});
    view.querySelectorAll('[data-tgcheck]').forEach(b => b.addEventListener('click', async () => {
      b.disabled = true;
      try { const r = await api('/api/telegram/check?direction=' + DQ, { body: {} }); toast(r.can_post ? 'Проверил: бот может публиковать' : r.error, !r.can_post); route(); }
      catch (e) { toast(e.message, true); b.disabled = false; }
    }));
    view.querySelectorAll('[data-tgoff]').forEach(b => b.addEventListener('click', async () => {
      if (!confirm('Отключить Telegram-канал? Студия забудет токен бота, публикации в канал остановятся. Сам бот и канал не изменятся.')) return;
      try { await api('/api/telegram?direction=' + DQ, { method: 'DELETE' }); toast('Отключено'); route(); } catch (e) { toast(e.message, true); }
    }));
    const setPage = async (id) => {
      try { await api('/api/meta/facebook/page', { method: 'PUT', body: { page_id: id, direction: did } }); toast('Страница выбрана'); route(); }
      catch (e) { toast(e.message, true); }
    };
    view.querySelectorAll('[data-mpick]').forEach(b => b.addEventListener('click', () => setPage(b.dataset.mpick)));
    view.querySelectorAll('[data-mpage]').forEach(s => s.addEventListener('change', () => setPage(s.value)));
    view.querySelectorAll('[data-mdisc]').forEach(b => b.addEventListener('click', async () => {
      const pid = b.dataset.mdisc;
      if (!confirm(`Отключить ${{ facebook: 'Facebook', threads: 'Threads', instagram: 'Instagram' }[pid] || pid}? Студия забудет доступ, публикации туда остановятся. Подключить снова — одной кнопкой.`)) return;
      try { await api('/api/meta/' + pid + '?direction=' + DQ, { method: 'DELETE' }); toast('Отключено'); route(); } catch (e) { toast(e.message, true); }
    }));
  }

  // ---------- Направления ----------
  // Рубрики и каналы: настройки, по которым конвейер пишет сценарий, собирает вставки, монтирует и публикует.
  // Раньше лежали в Google-таблице; процессы n8n читают их отсюда (studio/app/directions.py).
  const STOCK_T = { pixabay: 'Pixabay — видео и фото', coverr: 'Coverr — видео', wikimedia: 'Wikimedia', openverse: 'Openverse — фото', nasa: 'NASA' };
  // ---------- Направления ----------
  // карточка направления: папка для видео (видит ли её монтаж и сколько видео ждут), что конвейер сделает с записью, куда публикует
  const FOLDER_WHY = {
    no_access: 'Монтаж не видит эту папку.', not_folder: 'По ссылке не папка.', no_folder: 'Папка не задана.',
    no_key: 'На сервере монтажа нет ключа Google.', worker: 'Сервер монтажа не ответил.', old_worker: 'Проверка папки заработает после обновления сервера монтажа (пара минут).',
  };
  function folderHTML(x, f) {
    if (!x.folder_url) return `<div class="fold-st warn"><span class="dot warn"></span><span><b>Папка не задана.</b> Создай папку на Google Диске и вставь ссылку в «Изменить» — туда кидаешь записи.</span></div>`;
    if (!f) return `<div class="fold-st"><span class="dot"></span><span class="faint">${x.enabled ? 'проверяю папку…' : 'направление выключено — папку монтаж не смотрит'}</span></div>`;
    if (f.ok) {
      const sub = f.folders_n ? `<div class="fold-warn">В папке есть подпапки (${f.folders_n}: ${esc((f.folders || []).slice(0, 3).join(', '))}${f.folders_n > 3 ? '…' : ''}) — видео из них монтаж не берёт. Клади записи прямо в эту папку.</div>` : '';
      return `<div class="fold-st ok"><span class="dot ok"></span><span><b>Монтаж видит папку${f.name ? ' «' + esc(f.name) + '»' : ''}.</b>
        ${f.waiting_n ? `Ждут монтажа: ${f.waiting_n} ${plural(f.waiting_n, 'видео', 'видео', 'видео')} — возьмёт по одному, в течение пары минут.` : 'Новых видео нет — кинь запись, монтаж начнётся сам.'}</span></div>${sub}`;
    }
    const acct = f.account ? `<div class="fold-acct"><code>${esc(f.account)}</code><button class="btn small" data-copy="${esc(f.account)}">${I.copy}Скопировать</button></div>` : '';
    return `<div class="fold-st err"><span class="dot err"></span><span><b>${esc(FOLDER_WHY[f.reason] || 'Проверить не удалось.')}</b>
      ${f.reason === 'no_access' ? 'Открой папку → «Поделиться» → добавь адрес ниже с правом «Читатель». Или создай эту папку внутри уже подключённой — доступ перейдёт сам.'
        : f.reason === 'worker' || f.reason === 'old_worker' ? '' : esc(f.error || '')}</span></div>${f.reason === 'no_access' ? acct : ''}`;
  }
  function doesHTML(x, d) {
    const items = [];
    items.push(x.mode === 'free' ? 'кидаешь запись без сценария — вставки подберутся по речи' : x.mode === 'sources' ? 'сценарий из новостей источников → суфлёр → запись' : 'сценарий по теме → суфлёр → запись');
    if (x.cut_pauses || x.cut_retakes) items.push([x.cut_pauses && `вырежет паузы длиннее ${x.pause_cut_ms} мс`, x.cut_retakes && 'уберёт дубли'].filter(Boolean).join(' и '));
    items.push('субтитры, главы и подписи на кадре');
    items.push(`вставки: ${x.inserts.length} ${plural(x.inserts.length, 'вид', 'вида', 'видов')} (${esc(x.inserts.slice(0, 4).map(k => (d.kinds[k] || k).toLowerCase()).join(', '))}${x.inserts.length > 4 ? '…' : ''})`);
    if (x.shorts) items.push(`шортсы: ${x.shorts}`);
    items.push('Claude проверит кадры со вставками и напишет тексты для площадок');
    return `<ul class="dir-does">${items.map(t => `<li>${t}</li>`).join('')}</ul>`;
  }
  function pubIcons(x, d) {
    const PRIV = { private: 'ограниченный', unlisted: 'по ссылке', public: 'открытый' };
    const one = (on, ic, t, sub) => `<span class="dp ${on ? 'on' : ''}" title="${esc(t + (on ? '' : ' — выключено'))}">${ic}<span>${esc(sub || t)}</span></span>`;
    return `<div class="dir-pub">${one(x.publish_youtube, I.yt, 'YouTube', x.publish_youtube ? PRIV[x.youtube_privacy] || x.youtube_privacy : 'YouTube')}
      ${one(x.publish_facebook, I.fb, 'Facebook вместе с YouTube', 'Facebook')}${one(x.publish_threads, I.threads, 'Threads вместе с YouTube', 'Threads')}${one(x.publish_instagram, I.instagram, 'Instagram (Reels) вместе с YouTube', 'Instagram')}
      ${one(x.publish_telegram, I.tg, 'Telegram вместе с YouTube', 'Telegram')}
      ${(x.publish_slots || []).length ? `<span class="dp on" title="Окна публикации по расписанию">${I.cal}<span>${esc(x.publish_slots.join(', '))}</span></span>` : ''}</div>`;
  }
  // ---------- короткие новости (вертикаль 9:16, 18.12, задача 68; docs/КОРОТКИЕ_НОВОСТИ/00_ПЛАН.md) ----------
  // Свой раздел: вертикальные направления (format = vertical), их переключатели КН1–КН4, пресет кадра с версиями
  // и схемами шести шаблонов, шаги плана. Длинные новости здесь не видны и не меняются.
  const SH_FLAGS = [
    ['fx_v_script', 'Сценарий сам (КН1)', 'после сценария длинных Claude пишет сценарий коротких 2:50 из тех же сюжетов → суфлёр и файл в бот'],
    ['fx_v_inserts', 'Вставки 9:16 (КН2)', 'до записи: файлы вставок длинных, карточки 9:16 и карта-локатор сразу 9:16 → в бот, сколько готово и что не встало. Выключено — монтаж делает то же сам (карта — от длинных). Нужен и процесс КН2 в n8n'],
    ['fx_v_montage', 'Монтаж из папки (КН3)', 'кинул запись в папку → расшифровка → дубли → монтажный план → рендер → превью в бот и сюда'],
    ['fx_v_publish', 'Публикация одной кнопкой (КН4)', 'YouTube Shorts, Facebook (загрузка видео страницы), Instagram Reels, Telegram — один файл'],
    ['fx_script_align', 'Дубли по сценарию', 'речь сверяется со сценарием: перечитанное вырезается до последней попытки, то, что повторяется в самом сценарии, остаётся; имена в субтитрах — как в сценарии. Выключено — прежнее правило: любые три слова, повторённые рядом, — дубль'],
    ['fx_ear', 'Слух: склейки и оговорки по звуку', 'до сборки сервер прослушивает каждую склейку и сверяет со сценарием: обрывки вырезает, потерянные слова возвращает'],
    ['fx_v_route', 'Перепутал папку — разберётся сама', 'вертикальная запись до 15 минут идёт в короткие, горизонтальная от 10 минут — в длинные, в какую бы из двух папок ты её ни положил; выключи — решает только папка'],
    ['fx_v_word_hl', 'Субтитры: подсветка слова', 'текущее слово — жёлтым; выключи — субтитры белые без подсветки'],
    ['fx_v_plates', 'Плашка сюжета, счётчик, логотип', 'плашка-заголовок 2–3 с в начале сюжета, «2/5» в углу, «Без сказок» в безопасной зоне'],
    ['fx_v_transitions', 'Мягкие переходы на вставки', 'вставка появляется растворением 0,25 с; выключи — все склейки резкие'],
    ['fx_hop', '«Перелёт» между сюжетами', 'камера летит над планетой к месту следующего сюжета, на ней — номер и заголовок; ты не останавливаешься, ролик не длиннее. Плашка сюжета тогда не повторяется. Не нарисовалось или выключено — плашка, как раньше'],
    ['fx_smart_sound', 'Умный звук', 'под твоими словами звук переходов уходит под голос: тише и без середины, поэтому слова разборчивы; замолчал — звук поднимается. Выключи — ровная громкость, как раньше'],
    ['fx_scenes', 'Сцены по словам', 'карта, цифра и цитата — живой сценой, и всё в ней происходит на твоих словах: сказал «Киев» — камера долетела до Киева, сказал «10 ракет» — они полетели, «сбили» — сбиты, слова цитаты загораются под голос. Фото и видео из источников не трогает. Не нарисовалось или выключено — карточка, как раньше'],
    ['fx_scene_dir', 'Режиссёр сцен', 'сценарий готов — Студия сама читает его и ставит до трёх живых сцен: сильное число, проценты, сравнение. Данные — только из текста, слова не меняются; каждая сцена проверяется до записи. Нужны «Сцены по словам»'],
    ['fx_v_len_check', 'Проверка длины', 'готовый ролик сверяется с длиной ± 5 с; не попал — в превью предупреждение, не публикуется молча'],
    ['fx_v_face', 'Кадр по лицу', 'глаза ведущего на высоте из пресета: сервер находит лицо на записи (YuNet) и ставит кадр; выключи — по центру'],
    ['fx_v_intro', 'Заставка в начале', 'стиль — в пресете (intro.style): cover — обложка 1 с как у длинных (фото сюжета, крючок на красной ленте, «БЕЗ СКАЗОК | дата»; строки пишет КН1); overlay — «плашка дня» поверх крючка; stamp — «штамп дня» 0,8 с'],
    ['fx_v_go', 'Считать переходы в длинный', 'ссылка «Полный выпуск» в подписи Facebook и Telegram идёт через Студию (/go/…) — видно, сколько людей перешло. Зритель увидит адрес Студии вместо youtu.be'],
  ];
  const SH_PROC = ['fx_v_script', 'fx_v_inserts', 'fx_v_montage', 'fx_v_publish'];   // процессы — на виду, вид ролика — под «Как собирать ролик»
  const SH_ST = { done: ['сделано', 'ok'], wait: ['ждёт тебя', 'warn'], todo: ['впереди', ''], work: ['в работе', 'info'] };
  // схема шаблона из пресета: холст 1080×1920 в масштабе, ведущий, вставка, окно, субтитры и опасные зоны площадок
  function shSchema(key, p) {
    const L = (p.layouts || {})[key] || {}, s = p.safe || { top: 288, bottom: 672 }, low = 1920 - (s.bottom || 672);
    const host = '<g opacity=".9"><ellipse cx="540" cy="EY" rx="RX" ry="RY" fill="#C9A68A"/><path d="M BX 1920 C BX BT, CX BT2, 540 BT2 C DX BT2, EX BT, EX 1920 Z" fill="#2E3A4A"/></g>';
    const hostAt = (eye, k) => host.replace('EY', eye).replace('RX', 150 * k).replace('RY', 190 * k)
      .replace(/BX/g, 540 - 330 * k).replace(/EX/g, 540 + 330 * k).replace(/CX/g, 540 - 200 * k).replace(/DX/g, 540 + 200 * k)
      .replace(/BT2/g, eye + 260 * k).replace(/BT/g, eye + 330 * k);
    const ins = (y, h, c) => `<rect x="0" y="${y}" width="1080" height="${h}" fill="${c || '#3B6EA8'}"/><path d="M60 ${y + h - 60} l200 -${Math.min(220, h / 2)} l160 140 l120 -90 l240 ${Math.min(170, h / 2 - 50)}" stroke="#fff" stroke-opacity=".35" stroke-width="18" fill="none"/>`;
    const sub = (y, anchor) => { const h = 150, y0 = anchor === 'bottom' ? y - h : anchor === 'center' ? y - h / 2 : y;
      return `<rect x="110" y="${y0}" width="860" height="${h}" rx="18" fill="#000" fill-opacity=".55"/><rect x="170" y="${y0 + 28}" width="560" height="38" rx="8" fill="#fff"/><rect x="230" y="${y0 + 88}" width="300" height="38" rx="8" fill="#FFC83D"/><rect x="550" y="${y0 + 88}" width="300" height="38" rx="8" fill="#fff"/>`; };
    let body = '';
    if (key === 'host' || key === 'close') body = `<rect width="1080" height="1920" fill="#4A5563"/>${hostAt(L.eye_y || 700, L.zoom || 1)}`;
    else if (key === 'split') { const ii = L.insert || {}, fy = ((L.host || {}).face_y) || [990, 1240], k = (fy[1] - fy[0]) / 380;
      body = `<rect width="1080" height="1920" fill="#4A5563"/>${hostAt(fy[0] + (fy[1] - fy[0]) * .45, k)}${ins(ii.y || 300, ii.h || 608)}<rect x="24" y="${(ii.y || 300) + 18}" width="330" height="46" rx="10" fill="#111" fill-opacity=".8"/>`; }
    else if (key === 'window') { const w = L.window || { x: 40, y: 304, d: 400 }, r = w.d / 2;
      body = `${ins(0, 1920, '#5B7F4A')}<circle cx="${w.x + r}" cy="${w.y + r}" r="${r}" fill="#4A5563" stroke="#E53935" stroke-width="${w.ring || 8}"/><ellipse cx="${w.x + r}" cy="${w.y + r - 10}" rx="${r * .42}" ry="${r * .55}" fill="#C9A68A"/>`; }
    else if (key === 'voice') body = `<rect width="1080" height="1920" fill="#28323E"/>${ins(656, 608, '#8A5A3B')}<rect x="24" y="${656 + 18}" width="330" height="46" rx="10" fill="#111" fill-opacity=".8"/>`;
    else body = `<rect width="1080" height="1920" fill="#141414"/><rect x="80" y="420" width="920" height="760" rx="36" fill="#E53935" fill-opacity=".9"/><rect x="160" y="560" width="620" height="70" rx="12" fill="#fff"/><rect x="160" y="680" width="740" height="140" rx="14" fill="#fff" fill-opacity=".85"/><rect x="160" y="880" width="420" height="50" rx="10" fill="#fff" fill-opacity=".6"/>`;
    const sy = (L.subs || {}).y || 1236;
    return `<svg class="sh-schema" viewBox="0 0 1080 1920" role="img" aria-label="${esc(L.title || key)}">${body}${sub(sy, (L.subs || {}).anchor)}
      <rect x="0" y="0" width="1080" height="${s.top}" fill="#E53935" fill-opacity=".18"/><rect x="0" y="${low}" width="1080" height="${s.bottom}" fill="#E53935" fill-opacity=".18"/>
      ${s.side ? `<rect x="0" y="0" width="${s.side}" height="1920" fill="#E53935" fill-opacity=".14"/><rect x="${1080 - s.side}" y="0" width="${s.side}" height="1920" fill="#E53935" fill-opacity=".14"/>
        <rect x="${1080 - (s.right || 195)}" y="1090" width="${s.right || 195}" height="790" fill="#E53935" fill-opacity=".12"/>`
        : `<rect x="${1080 - (s.right || 150)}" y="${low - 420}" width="${s.right || 150}" height="420" fill="#E53935" fill-opacity=".12"/>`}
      <rect x="${1050 - (s.side ? s.side - 30 : 0) - 270}" y="${s.top + 12}" width="270" height="58" rx="29" fill="#111" fill-opacity=".85"/><circle cx="${1050 - (s.side ? s.side - 30 : 0) - 235}" cy="${s.top + 41}" r="12" fill="#E53935"/></svg>`;
  }
  // вкладки раздела (25.12): «Сегодня» — короткий дня и его кнопки; настройки, шаблоны, пресет и план — в конце, в «Настройках»
  const shTabs = cur => `<nav class="seg-tabs sh-tabs" aria-label="Короткие новости">${[['', 'Сегодня'], ['stats', 'Статистика'], ['desk', 'Монтажный стол'], ['looks', 'Вид'], ['set', 'Настройки']].map(([k, t]) =>
    `<a href="#/shorts${k ? '?tab=' + k : ''}" class="${k === cur ? 'on' : ''}"${k === cur ? ' aria-current="page"' : ''}>${t}</a>`).join('')}</nav>`;
  const SH_EST = { script_ready: 'сценарий готов', inserts_ready: 'сценарий готов', used: 'сценарий записан', recording: 'запись получена, монтирую',
    rendering: 'монтируется', preview_ready: 'превью готово', partial: 'опубликовано частично', v_publish: 'в очереди на публикацию',
    publishing: 'публикуется', published: 'опубликовано', error: 'ошибка', redo: 'пересборка', cancelled: 'отменён' };
  const SH_BUSY = ['recording', 'rendering', 'redo', 'v_publish', 'publishing'];
  // что из коротких сейчас требует действия: готовое превью и ошибка (3 дня) → идущий монтаж → сценарий на сегодня → вышедшее сегодня
  function shNow(eps) {
    const h = e => (Date.now() - new Date(e.created_at)) / 36e5, live = eps.filter(e => !e.rehearsal && e.status !== 'cancelled');
    const rec = live.filter(e => e.mode === 'vrec'), act = rec.filter(e => ['preview_ready', 'partial', 'error', ...SH_BUSY].includes(e.status) && h(e) < 72);
    const scr = live.find(e => e.mode !== 'vrec' && ['script_ready', 'inserts_ready'].includes(e.status) && h(e) < 36);
    const out = [...act.slice(0, 2), ...(scr ? [scr] : [])];
    return out.length ? out : rec.filter(e => e.status === 'published' && h(e) < 20).slice(0, 1);
  }
  // (28.12) куда уходит короткий — словами, и на кнопке, и под ней: «Опубликовать» не говорило, где он выйдет
  const SH_TO = { youtube: 'YouTube Shorts', facebook: 'Facebook Reels', telegram: 'Telegram' };
  const shTo = x => Object.keys(SH_TO).filter(k => !x || x['publish_' + k]).map(k => SH_TO[k]);
  // 28.12 (задача 96): сервер нашёл брак в готовом ролике — перед публикацией об этом спрашиваем, а не только пишем в превью
  const stopAsk = xs => (xs || []).length ? '⛔ Сервер нашёл ошибку в ролике: ' + xs.join('; ') + '.\nПосмотри его, прежде чем публиковать.\n\n' : '';
  const shAsk = to => `Опубликовать короткий везде: ${to}?\n\nПодпись и хэштеги уже готовы — они в «Текстах». В Facebook и Telegram он выйдет сразу, для всех.${/YouTube/.test(to) ? ' На YouTube загрузится закрытым — откроешь сам, как длинный.' : ''}`;
  function shNowCard(e, x) {
    const v = e.v || {}, id = encodeURIComponent(e.id), rec = e.mode === 'vrec', busy = SH_BUSY.includes(e.status);
    const tx = `<button class="btn" data-tx="${esc(e.id)}" aria-expanded="false">Тексты</button>`, more = `<button class="btn" data-open="${esc(e.id)}">Подробнее</button>`;
    const long = v.duration ? mmss(v.duration) : '', warn = v.len_ok === false ? `Ролик ${long} — не попал в нужную длину, посмотри перед публикацией.` : '';
    const [st, tone, text, acts] = !rec
      ? ['Можно записывать', 'warn', `Сними вертикально, около трёх минут. Файл положи в папку — ролик соберётся сам.`,
        `<button class="btn primary" type="button" data-read="s:${esc(e.id)}">${I.prompter}Открыть суфлёр</button>${x.folder_url ? `<a class="btn" href="${esc(x.folder_url)}" target="_blank" rel="noopener">${I.folder}Папка</a>` : ''}${tx}${e.quick ? '<button class="btn" type="button" data-quick="again">Собрать другой</button>' : ''}`]
      : busy ? [SH_EST[e.status], 'info', e.status === 'v_publish' || e.status === 'publishing' ? 'Уходит на площадки, итог придёт в Telegram.' : 'Обычно 6–15 минут. Превью придёт в бот и сюда.', more]
        : e.status === 'error' ? ['Не собрался', 'err', 'Открой — там видно, на чём остановилось.', `<button class="btn primary" data-open="${esc(e.id)}">Что случилось</button>`]
          : e.status === 'published' ? ['Опубликовано', 'ok', e.views ? `Уже ${ruN(e.views)} ${plural(e.views, 'просмотр', 'просмотра', 'просмотров')}.` : 'Числа появятся через час-два.',
            `${e.youtube_id ? `<a class="btn" href="https://youtu.be/${esc(e.youtube_id)}" target="_blank" rel="noopener">${I.yt}YouTube</a>` : ''}<a class="btn" href="#/stats?dir=${encodeURIComponent(e.direction_id)}">Числа</a>${tx}`]
            : [e.status === 'partial' ? 'Вышло не везде' : (e.stop || []).length ? 'Ошибка в ролике' : 'Готов к проверке', (e.stop || []).length ? 'err' : 'warn', (e.stop || []).length ? 'Сервер посмотрел готовый ролик: ' + e.stop.join('; ') + '. Не публикуй, пока не проверишь.' : warn || (e.status === 'partial' ? 'Что-то не опубликовалось — нажми ещё раз, вышедшее второй раз не уйдёт.' : `${long ? 'Длина ' + long + '. ' : ''}Посмотри и опубликуй.`),
              `<button class="btn primary" data-pub="${esc(e.id)}" data-to="${esc(shTo(x).join(', '))}" data-stop="${esc((e.stop || []).join('; '))}">${e.status === 'partial' ? 'Опубликовать остальное' : '🚀 Опубликовать везде'}</button>${e.preview_url ? `<a class="btn" href="${esc(e.preview_url)}" target="_blank" rel="noopener">Смотреть</a>` : ''}
              ${v.plan ? `<a class="btn" href="#/shorts?tab=desk&ep=${id}">Поправить</a>` : ''}${tx}`];
    return `<section class="card sh-now" data-st="${esc(e.status)}"><div class="card-b"><div class="sh-now-h">${badge(st, tone)}<span class="faint">${esc(dt(e.created_at))}</span></div>
      <h2>${esc(e.title || 'Короткий без названия')}</h2><p>${esc(text)}</p>${busy ? `<div data-live-for="${esc(e.id)}"></div>` : ''}
      <div class="actions sh-now-a">${acts}</div>${acts.includes('data-pub=') ? `<div class="faint sh-to">Уйдёт сюда: ${esc(shTo(x).join(' → '))}. Подпись и хэштеги — в «Текстах»</div>` : ''}${!rec ? `<div class="fold-b" data-fold="${esc(x.id)}">${folderHTML(x, null)}</div>` : ''}
      <div class="sh-tx" data-txbox="${esc(e.id)}" hidden></div></div></section>`;
  }
  // (26.12, задача 89) короткий без длинного: кнопка «Собрать короткий» и ход сборки. old — есть вчерашний неснятый сценарий; в выходные карточка — над ним
  const shDayOff = () => [0, 6].includes(new Date().getDay());
  function shQuickCard(q, old) {
    if (q.run && q.short) return `<section class="card sh-now sh-quick" aria-live="polite"><div class="card-b"><div class="sh-now-h">${badge('Готовлю фото и карточки', 'info')}</div><p>Текст готов, записывать уже можно. Фото и карточки встанут сами.</p></div></section>`;
    if (q.run) return `<section class="card sh-now sh-quick" aria-live="polite"><div class="card-b"><div class="sh-now-h">${badge('Собираю короткий', 'info')}<span class="faint">2–4 минуты</span></div>
      <ol class="sh-steps">${(q.steps || []).map(s => `<li data-s="${esc(s.state)}">${esc(s.label)}</li>`).join('')}</ol><p>Страницу можно закрыть: текст придёт и в бот.</p></div></section>`;
    const off = shDayOff();
    return `<section class="card sh-now sh-quick"><div class="card-b"><h2>${off ? 'Короткий на сегодня' : old ? 'Нужен свежий короткий?' : 'Сегодня короткого ещё нет'}</h2>${q.error ? `<p class="sh-q-err">Не собрался: ${esc(q.error)}</p>` : ''}
      <p>${off ? 'Сегодня выходной, длинного нет.' : (old ? 'Сценарий выше — вчерашний.' : 'По будням он приходит сам, через 5–10 минут после длинного.') + ' Длинного сегодня не будет?'} Соберу короткий прямо из новостей за сутки: 2–4 минуты, около 35 центов.</p>
      <div class="actions sh-now-a"><button class="btn primary" type="button" data-quick="">Собрать короткий</button>${old ? '' : '<a class="btn" href="#/prompter">Суфлёр</a>'}</div></div></section>`;
  }
  function shQuickBind(view, q, now) {
    view.querySelectorAll('[data-quick]').forEach(b => b.addEventListener('click', async () => {
      const again = b.dataset.quick === 'again';
      if (again && !confirm('Собрать другой короткий?\n\nВозьму свежие новости, а этот сценарий станет «Заменён новым».')) return;
      b.disabled = true;
      try { const r = await api('/api/shorts/quick', { body: { again } }); if (r.have) toast('Короткий на сегодня уже готов'); }
      catch (e) { toast(e.message, true); b.disabled = false; return; }
      pageShortsToday(view, true);
    }));
    if (!q.run) return;
    clearInterval(state.timer);
    state.timer = setInterval(async () => {   // пока собирается — раз в 4 секунды смотрим шаг; готов текст или всё — перерисовать страницу
      if (document.hidden) return;
      let x; try { x = await api('/api/shorts/quick'); } catch (e) { return; }
      const box = view.querySelector('.sh-quick');
      if (!box) { clearInterval(state.timer); return; }
      if (!x.run || (x.short && !now.some(e => e.id === x.short))) { clearInterval(state.timer); if (!view.querySelector('.sh-tx:not([hidden])')) pageShortsToday(view, true); }
      else if (!x.short) box.outerHTML = shQuickCard(x, false);
    }, 4000);
  }
  async function pageShortsToday(view, quiet) {
    if (!quiet) view.innerHTML = head('Короткие новости', 'Вертикальный выпуск «главное за день», около трёх минут', shTabs('')) + loading();
    let d;
    try { d = await api('/api/shorts'); } catch (e) { if (!quiet) view.lastElementChild.outerHTML = failBox(e.message); return; }
    const eps = (d.episodes || []).filter(e => !e.rehearsal), now = shNow(eps), dirOf = e => (d.directions || []).find(x => x.id === e.direction_id) || (d.directions || [])[0] || {};
    const rest = eps.filter(e => e.mode === 'vrec' && e.status !== 'cancelled' && !now.includes(e)).slice(0, 10);   // только записанные: сценарии, которые так и не сняли, — не выпуски
    const row = e => { const nums = [e.views != null ? `${ruN(e.views)} ${plural(e.views, 'просмотр', 'просмотра', 'просмотров')}` : '', e.pct != null ? `досмотр ${Math.round(e.pct)} %` : ''].filter(Boolean).join(' · ');
      return `<li><button type="button" data-open="${esc(e.id)}"><span class="ms-t">${esc(e.title || e.id)}</span><span class="faint">${esc(dt(e.created_at))} · ${esc(SH_EST[e.status] || e.status)}</span></button>${nums ? `<span class="sh-r-n">${nums}</span>` : ''}</li>`; };
    const did = ((d.directions || [])[0] || {}).id || 'short_day', q = d.quick || {}, isToday = e => new Date(e.created_at).toDateString() === new Date().toDateString();
    const quick = q.run || !eps.some(e => isToday(e) && !['cancelled', 'superseded'].includes(e.status)) ? shQuickCard(q, now.some(e => e.mode !== 'vrec')) : '';
    const up = q.run ? !q.short : shDayOff();
    const html = `<div class="sh-today">${up ? quick : ''}${now.map(e => shNowCard(e, dirOf(e))).join('')}${up ? '' : quick}
      ${rest.length ? `<section class="card"><div class="card-h"><h2>Прошлые</h2></div><div class="card-b"><ul class="ms-list sh-rest">${rest.map(row).join('')}</ul></div></section>` : ''}
      <div class="actions ms-more"><a class="btn" href="#/stats?dir=${encodeURIComponent(did)}">Статистика коротких</a><a class="btn" href="#/stats?cmp=1">Сравнить с длинными</a></div></div>`;
    if (!view.lastElementChild) return;
    view.lastElementChild.outerHTML = html;
    liveMount(view);
    view.querySelectorAll('[data-open]').forEach(b => b.addEventListener('click', () => openEpisode(b.dataset.open)));
    view.querySelectorAll('[data-read]').forEach(b => b.addEventListener('click', () => readNow(b.dataset.read)));
    bindShActs(view);
    shQuickBind(view, q, now);
    const x = now.length && now.some(e => e.mode !== 'vrec') ? dirOf(now.find(e => e.mode !== 'vrec')) : null, box = x && x.folder_url && view.querySelector(`[data-fold="${CSS.escape(x.id)}"]`);
    if (box) api('/api/directions/' + encodeURIComponent(x.id) + '/folder').then(f => { box.innerHTML = folderHTML(x, f); }).catch(() => { box.innerHTML = ''; });
    if (!quiet && !q.run && now.some(e => SH_BUSY.includes(e.status))) {   // идёт монтаж — раз в минуту смотрим, не готово ли; открытые тексты и карточку не трогаем
      state.timer = setInterval(() => { if (!document.hidden && !document.querySelector('.drawer') && !view.querySelector('.sh-tx:not([hidden])')) pageShortsToday(view, true); }, 60000);
    }
  }
  // «Тексты» и «Опубликовать» у короткого
  function bindShActs(view) {
    // (22.12, задача 69) «Тексты»: заголовок, описание, Facebook, Telegram, закреп — посмотреть, поправить, скопировать
    view.querySelectorAll('[data-tx]').forEach(b => b.addEventListener('click', () => {
      const box = view.querySelector(`[data-txbox="${CSS.escape(b.dataset.tx)}"]`), open = box.hidden;
      box.hidden = !open; b.setAttribute('aria-expanded', String(open));
      if (open) shTexts(box, b.dataset.tx);
    }));
    view.querySelectorAll('[data-pub]').forEach(b => b.addEventListener('click', async () => {
      if (!confirm(stopAsk(b.dataset.stop ? [b.dataset.stop] : []) + shAsk(b.dataset.to || shTo().join(', ')))) return;
      b.disabled = true;
      try { await api('/api/shorts/episodes/' + encodeURIComponent(b.dataset.pub) + '/publish', { body: {} }); toast('В очереди на публикацию'); route(); }
      catch (e) { toast(e.message, true); b.disabled = false; }
    }));
  }
  // ---------- «Автоматизация» (02.01.2027, задача 102): темы со сценариями, ролики с телефона, «Хотят такую же», тексты, вставки ----------
  const avI = d => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`, AV_OK = avI('<path d="m5 12.5 4.6 4.6L19.5 7"/>'), AV_NO = avI('<path d="M7 7l10 10M17 7 7 17"/>');
  const AV_TABS = [['', 'Снимать'], ['want', 'Хотят такую же'], ['posts', 'Тексты'], ['base', 'Вставки']];
  const avTabs = (cur, n) => `<nav class="seg-tabs sh-tabs av-tabs" aria-label="Автоматизация">${AV_TABS.map(([k, t]) => `<a href="#/avto${k ? '?tab=' + k : ''}" class="${k === cur ? 'on' : ''}"${k === cur ? ' aria-current="page"' : ''}>${t}${k === 'want' && n ? `<b class="av-n">${n}</b>` : ''}</a>`).join('')}</nav>`;
  const AV_BUSY = ['recording', 'rendering', 'publish_requested', 'publishing', 'redo'];
  const avSec = s => s == null ? '' : s < 90 ? Math.round(s) + '\u00a0с' : mmss(Math.round(s));
  const avGrp = n => `${n}\u00a0${plural(n, 'вставка', 'вставки', 'вставок')}`;
  function avLinks(e) {
    return (e.links || []).length ? `<ul class="av-out">${e.links.map(l => `<li class="${l.ok ? 'ok' : 'err'}">${l.ok ? AV_OK : AV_NO}${l.ok && l.url ? `<a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.t)}</a>` : `<span>${esc(l.t)}</span>`}${l.error ? `<em>${esc(l.error)}</em>` : ''}</li>`).join('')}</ul>` : '';
  }
  // ролик, который сейчас в работе, ждёт проверки или вышел сегодня
  function avCard(e, d) {
    const busy = AV_BUSY.includes(e.status), pub = ['publish_requested', 'publishing'].includes(e.status), left = (e.links || []).some(l => !l.ok);
    const st = e.status === 'error' ? ['Не собрался', 'err'] : pub ? ['Публикуется', 'info'] : busy ? ['Собираю', 'info'] : e.status === 'published' ? [left ? 'Вышло не везде' : 'Опубликовано', left ? 'warn' : 'ok'] : (e.stop || []).length ? ['Проверь ролик', 'err'] : ['Готов — посмотри', 'warn'];
    const facts = [avSec(e.duration), e.phones === 2 ? 'два телефона' : e.phones ? 'один телефон' : '', (e.inserts || []).length ? avGrp(e.inserts.length) : '', e.retakes ? `оговорок вырезано: ${e.retakes}` : ''].filter(Boolean).join(' · ');
    const can = ['preview_ready', 'partial'].includes(e.status) || (e.status === 'published' && left);
    const more = e.status === 'preview_ready' || e.status === 'error' ? `<details class="av-more"><summary>Что-то не так?</summary><div class="actions">
        <button class="btn small" data-avredo="${esc(e.id)}">Собрать заново</button>${e.files > 1 && !e.one ? `<button class="btn small" data-avredo="${esc(e.id)}" data-one="1">С одного телефона</button>` : ''}${e.one ? `<button class="btn small" data-avredo="${esc(e.id)}" data-one="0">С двух телефонов</button>` : ''}
        ${e.topic ? `<button class="btn small" data-avredo="${esc(e.id)}" data-topic="">Это не по сценарию</button>` : ''}<button class="btn small" data-avcancel="${esc(e.id)}">Убрать ролик</button></div>
        ${e.note ? `<p class="faint">Монтаж отметил: ${esc(e.note)}</p>` : ''}</details>` : '';
    const text = e.status === 'error' ? e.fail || 'Причина не записана.' : pub ? 'Уходит на площадки по очереди, итог придёт в бот.' : busy ? 'Обычно 3–8 минут. Страницу можно закрыть — напишу в бот.' : (e.stop || []).length ? 'Сервер посмотрел готовый ролик: ' + e.stop.join('; ') + '.' : facts;
    return `<section class="card sh-now av-ep" data-st="${esc(e.status)}"><div class="card-b${e.preview_url && !busy ? ' av-two' : ''}">
      ${e.preview_url && !busy ? `<div class="av-vid${e.format === 'horizontal' ? ' wide' : ''}"><video src="${esc(e.preview_url)}"${e.cover_url ? ` poster="${esc(e.cover_url)}"` : ''} controls playsinline preload="none"></video></div>` : ''}
      <div class="av-info"><div class="sh-now-h">${badge(st[0], st[1])}<span class="faint">${esc(dt(e.created_at))}</span></div><h2>${esc(e.title)}</h2><p>${esc(text)}</p>${avLinks(e)}</div>
      <div class="av-act">${busy && !pub ? `<div data-live-for="${esc(e.id)}"></div>` : ''}<div class="actions sh-now-a">${can ? `<button class="btn primary" data-avpub="${esc(e.id)}" data-stop="${esc((e.stop || []).join('; '))}">${e.status === 'published' ? 'Опубликовать остальное' : '🚀 Опубликовать везде'}</button>` : ''}${e.status === 'error' ? `<button class="btn primary" data-avredo="${esc(e.id)}">Собрать заново</button>` : ''}
        ${e.preview_url && !pub && e.status !== 'published' ? `<button class="btn" data-avtx="${esc(e.id)}" aria-expanded="false">Тексты</button><a class="btn" href="${esc(e.preview_url)}" target="_blank" rel="noopener">На весь экран</a>` : ''}</div>
      ${can && d ? `<div class="faint sh-to">Уйдёт сюда: ${esc((d.to || []).join(' → ') || 'ни одна площадка не подключена')}${d.yt_private ? '. На YouTube загрузится закрытым — так стоит в «Направлениях»' : ''}</div>` : ''}
      <div class="sh-tx" data-avtxbox="${esc(e.id)}" hidden></div>${more}</div></div></section>`;
  }
  const avHook = t => `<div class="av-hook" aria-hidden="true">${(t.hook || []).map((h, i, a) => `<span${i === a.length - 1 && a.length > 1 ? ' class="hot"' : ''}>${esc(h)}</span>`).join('')}</div>`;
  const avMeta = t => `${t.format === 'horizontal' ? 'горизонтально' : 'вертикально'} · ≈\u00a0${avSec(t.secs)} · ${avGrp(t.inserts)}`;
  function avNext(t) {
    return `<section class="card av-next"><div class="card-b av-two"><div class="av-phone${t.format === 'horizontal' ? ' wide' : ''}">${avHook(t)}</div><div class="av-info">
      <div class="sh-now-h">${badge('Сними следующим', 'warn')}</div><h2>${esc(t.title)}</h2><p>${esc(t.why)}</p><p class="faint av-meta">${esc(avMeta(t))}</p></div><div class="av-act">
      ${t.shoot ? `<p class="av-shoot">${I.phone}<span>${esc(t.shoot)}</span></p>` : ''}
      <div class="actions sh-now-a"><button class="btn primary" type="button" data-read="s:avto:${esc(t.id)}">${I.prompter}Открыть суфлёр</button><button class="btn" type="button" data-avtopic="${esc(t.id)}" data-to="skip">Не хочу эту</button></div></div></div></section>`;
  }
  const avRow = t => `<li><button type="button" data-read="s:avto:${esc(t.id)}"><span class="ms-t">${esc(t.title)}</span><span class="faint">${esc(avMeta(t))}</span></button>${t.status === 'new' ? `<button class="btn small icon av-x" type="button" data-avtopic="${esc(t.id)}" data-to="skip" title="Убрать из списка" aria-label="Убрать из списка: ${esc(t.title)}">${AV_NO}</button>`
    : `<button class="btn small av-x" type="button" data-avtopic="${esc(t.id)}" data-to="new">${t.status === 'shot' ? 'Снять ещё раз' : 'Вернуть'}</button>`}</li>`;
  async function pageAvto(view, params, quiet) {
    const tab = params.get('tab') || '', sub = { '': 'Ролики с телефона. Ты снимаешь — монтаж, тексты и выкладку делает Студия', want: 'Кто просит, спрашивает цену или «как» — под роликами и под ответами в Threads', posts: 'Готовые тексты для Threads: под чужие посты, свои и ответы', base: 'Что Студия умеет показать поверх твоих слов' }[tab] || '';
    if (!quiet) view.innerHTML = head('Автоматизация', sub, avTabs(tab, 0)) + loading();
    let d;
    try { d = await api('/api/avto'); } catch (e) { if (!quiet) view.lastElementChild.outerHTML = failBox(e.message); return; }
    if (!view.lastElementChild) return;
    const tb = view.querySelector('.av-tabs');
    if (tb) tb.outerHTML = avTabs(tab, (d.hot.items || []).length);
    const cur = view.querySelector('.av-tabs .on');
    if (cur && !quiet) cur.parentElement.scrollLeft = cur.offsetLeft - 24;   // на телефоне вкладки листаются — выбранная видна
    view.lastElementChild.outerHTML = ({ want: avWant, posts: avPosts, base: avBase }[tab] || avShoot)(d);
    liveMount(view);
    avBind(view, params, d);
    if (!tab && (d.episodes || []).some(e => AV_BUSY.includes(e.status))) {
      clearInterval(state.timer);
      state.timer = setInterval(() => { if (!document.hidden && !document.querySelector('.drawer') && !view.querySelector('.sh-tx:not([hidden])') && ![...view.querySelectorAll('video')].some(v => !v.paused)) pageAvto(view, params, true); }, 30000);
    }
  }
  function avShoot(d) {
    const h = e => (Date.now() - new Date(e.created_at)) / 36e5, eps = d.episodes || [];
    const now = eps.filter(e => AV_BUSY.includes(e.status) || ['preview_ready', 'partial', 'error'].includes(e.status) || (e.status === 'published' && (h(e) < 20 || ((e.links || []).some(l => !l.ok) && h(e) < 72)))).slice(0, 4);
    const rest = eps.filter(e => !now.includes(e)).slice(0, 20), tps = d.topics || [], fresh = tps.filter(t => t.status === 'new'), next = fresh.find(t => t.format !== 'horizontal') || fresh[0];
    const groups = (d.groups || []).map(g => [g, fresh.filter(t => t.group === g.id && t !== next)]).filter(x => x[1].length), old = tps.filter(t => t.status !== 'new');
    const warn = !d.on ? 'Папку сейчас никто не смотрит: «Ролики с телефона» выключены в «Направления → Автоматизация и уроки».' : !d.ready ? 'Сервер монтажа обновляется — ролики начнёт собирать через пару минут.' : '';
    return `<div class="sh-today av">${warn ? `<div class="note">${esc(warn)}</div>` : ''}${now.map(e => avCard(e, d)).join('')}${next ? avNext(next) : `<section class="card"><div class="empty"><b>Темы кончились</b>Нажми «Придумать ещё» — Claude напишет пять новых сценариев.</div></section>`}
      <section class="card av-how"><div class="card-b"><h2>Как снять</h2><ol><li>Телефон на уровне глаз, свет в лицо, суфлёр рядом с камерой.</li><li>Есть второй телефон — поставь сбоку и чуть ближе, включи запись на обоих. Хлопать не нужно.</li><li>Сбился — повтори фразу с начала и говори дальше.</li><li>Файлы — в папку. Один, два, хоть вечером: второй ракурс можно положить позже.</li></ol>
        <div class="actions"><a class="btn primary" href="${esc(d.folder_url)}" target="_blank" rel="noopener">${I.folder}Открыть папку</a><a class="btn" href="#/remote">${I.phone}Пульт суфлёра</a></div>
        <p class="faint">Можно и без сценария: расскажи своими словами, вставки и тексты подберу по сказанному (2–4 цента).</p></div></section>
      <section class="card"><div class="card-h"><h2>Ещё темы</h2><button class="btn small" type="button" data-avmore>${I.plus}Придумать ещё</button></div><div class="card-b">${groups.map(([g, xs]) => `<h3 class="av-g">${esc(g.t)}</h3><ul class="ms-list sh-rest">${xs.map(avRow).join('')}</ul>`).join('') || '<p class="faint">Здесь появятся новые темы.</p>'}
        ${old.length ? `<details class="fold av-old"><summary>Снятые и убранные <span class="faint">${old.length}</span></summary><ul class="ms-list sh-rest">${old.map(avRow).join('')}</ul></details>` : ''}</div></section>
      ${rest.length ? `<section class="card"><div class="card-h"><h2>Вышедшие ролики</h2><a href="#/stats?dir=avtomatizaciya-i-uroki">Числа</a></div><div class="card-b"><ul class="ms-list">${rest.map(e => `<li><div class="av-old-e"><span class="ms-t">${esc(e.title)}</span><span class="faint">${esc(dt(e.created_at))}${e.duration ? ' · ' + avSec(e.duration) : ''}</span>${avLinks(e)}</div></li>`).join('')}</ul></div></section>` : ''}</div>`;
  }
  function avWant(d) {
    const xs = d.hot.items || [], pl = { threads: 'Threads', facebook: 'Facebook', youtube: 'YouTube' }, er = d.hot.err ? `<p class="note">${esc(d.hot.err)}</p>` : '';
    if (!xs.length) return `<div class="sh-today av">${er}<section class="card"><div class="empty"><b>Пока никто не просит</b>Здесь появятся те, кто под роликами «Автоматизации» и под твоими ответами в Threads пишет «хочу такую же», спрашивает цену или «как ты это сделал». Ответ будет готов.${d.hot.all ? ` Всего комментариев: ${d.hot.all}.` : ''}</div></section></div>`;
    return `<div class="sh-today av">${er}${xs.map(x => `<section class="card av-hot" data-key="${esc(x.key)}"><div class="card-b"><div class="sh-now-h"><b>${esc(x.author || 'Без имени')}</b><span class="faint">${esc(pl[x.platform] || x.platform)}${x.at ? ' · ' + esc(dt(x.at)) : ''}</span></div>
      <blockquote>${esc(x.text)}</blockquote><div class="faint">${x.under ? `Под твоим ответом «${esc(x.under)}»` : `Под роликом «${esc(x.title)}»`}</div><textarea class="input area" rows="4" aria-label="Ответ" placeholder="Ответь своими словами">${esc(x.answer)}</textarea>
      <div class="actions">${x.can ? `<button class="btn primary" data-avreply>Ответить</button>` : ''}<button class="btn" data-avcopy>Скопировать</button>${x.url ? `<a class="btn" href="${esc(x.url)}" target="_blank" rel="noopener">Открыть</a>` : ''}<button class="btn" data-avhide>Убрать</button></div></div></section>`).join('')}</div>`;
  }
  function avPosts(d) {
    const K = [['under', 'Под чужие посты', 'То, что уже сработало: один такой комментарий увидели 9,8 тысячи человек. Ответ в Threads показывают как отдельный пост — даже тем, кто не подписан ни на тебя, ни на автора. Найди свежий популярный пост на эту тему и ответь одним из первых. Без ссылок.'], ['own', 'Свои посты', 'Ставь между роликами. В конце — вопрос: Threads сильнее всего показывает то, на что отвечают.'], ['answer', 'Ответы на комментарии', 'Чтобы не терять тех, кто уже спросил.']];
    return `<div class="sh-today av">${K.map(([k, t, s]) => `<section class="card"><div class="card-h"><h2>${t}</h2></div><div class="card-b"><p class="faint">${s}</p><div class="av-posts">${(d.posts || []).filter(p => p.k === k).map(p => `<article><b>${esc(p.when)}</b><p data-txt>${esc(p.text)}</p><button class="btn small" data-avcp>Скопировать</button></article>`).join('')}</div></div></section>`).join('')}</div>`;
  }
  function avBase(d) {
    return `<div class="sh-today av av-wide"><section class="card"><div class="card-h"><h2>Вставки Студии</h2><span class="faint">${(d.base || []).length}</span></div><div class="card-b"><p class="faint">Говоришь слово — на нём появляется картинка. Если снимал по сценарию, вставки уже расставлены; своими словами — Студия выберет сама.</p>
      <div class="av-base">${(d.base || []).map(b => `<figure><img src="/static/avto/${esc(b.id)}.webp" alt="" loading="lazy"><figcaption>${esc(b.t)}<span class="faint">${b.words.slice(0, 3).map(w => '«' + esc(w) + '…»').join(', ')}</span></figcaption></figure>`).join('')}</div></div></section>
      <section class="card"><div class="card-h"><h2>Мои клипы</h2><span class="faint">${(d.clips || []).length}</span></div><div class="card-b"><p>Положи в ту же папку видео без голоса и назови его словом, на котором его показать: «расходы.mov», «телеграм канал.mov». Студия запомнит клип и будет ставить его сама — вместо своей вставки.</p>
        ${(d.clips || []).length ? `<ul class="ms-list">${d.clips.map(c => `<li><div class="av-old-e"><span class="ms-t">${esc(c.name)}</span><span class="faint">${avSec(c.dur)}</span></div></li>`).join('')}</ul>` : ''}
        <div class="actions"><a class="btn" href="${esc(d.folder_url)}" target="_blank" rel="noopener">${I.folder}Открыть папку</a></div></div></section></div>`;
  }
  async function avTexts(box, id) {
    box.innerHTML = loading();
    let t; try { t = await api('/api/avto/ep/' + encodeURIComponent(id) + '/texts'); } catch (e) { box.innerHTML = failBox(e.message); return; }
    const f = (k, l, rows, lim) => `<label class="sh-tx-f"><span class="sh-tx-h"><b>${l}</b></span>${rows ? `<textarea class="input area" rows="${rows}" data-k="${k}"${lim ? ` maxlength="${lim}"` : ''}>${esc(t[k])}</textarea>` : `<input class="input" data-k="${k}" value="${esc(t[k])}"${lim ? ` maxlength="${lim}"` : ''}>`}</label>`;
    box.innerHTML = f('title', 'Заголовок', 0, 95) + f('youtube', 'YouTube — описание', 5) + f('youtube_tags', 'YouTube — хэштеги, до 3', 0) + f('threads', 'Threads', 5, 500) + f('instagram', 'Instagram', 4) + f('instagram_tags', 'Instagram — хэштеги, до 5', 0)
      + f('facebook', 'Facebook', 4) + f('facebook_tags', 'Facebook — хэштеги', 0) + f('telegram', 'Telegram', 4, 900) + '<div class="actions"><button class="btn primary" data-save>Сохранить тексты</button></div>';
    box.querySelector('[data-save]').addEventListener('click', async ev => {
      const body = {}; box.querySelectorAll('[data-k]').forEach(x => { body[x.dataset.k] = x.value; });
      ev.target.disabled = true;
      try { await api('/api/avto/ep/' + encodeURIComponent(id) + '/texts', { method: 'PUT', body }); toast('Тексты сохранены'); } catch (e) { toast(e.message, true); }
      ev.target.disabled = false;
    });
  }
  function avBind(view, params, d) {
    const again = () => pageAvto(view, params, true);
    const act = (sel, fn) => view.querySelectorAll(sel).forEach(b => b.addEventListener('click', async () => {
      b.disabled = true;
      try { if (await fn(b) !== false) await again(); } catch (e) { toast(e.message, true); }
      if (b.isConnected) b.disabled = false;
    }));
    const ep = (id, a, body = {}) => api('/api/avto/ep/' + encodeURIComponent(id) + '/' + a, { body });
    view.querySelectorAll('[data-read]').forEach(b => b.addEventListener('click', () => readNow(b.dataset.read)));
    view.querySelectorAll('[data-avtx]').forEach(b => b.addEventListener('click', () => { const box = view.querySelector(`[data-avtxbox="${CSS.escape(b.dataset.avtx)}"]`); box.hidden = !box.hidden; b.setAttribute('aria-expanded', String(!box.hidden)); if (!box.hidden) avTexts(box, b.dataset.avtx); }));
    act('[data-avtopic]', async b => { await api('/api/avto/topic', { body: { id: b.dataset.avtopic, status: b.dataset.to } }); });
    act('[data-avmore]', async () => { toast('Пишу пять новых сценариев — около минуты'); const r = await api('/api/avto/more', { body: {} }); toast(`Готово: новых тем ${r.n}`); });
    act('[data-avpub]', async b => {
      if (!confirm(stopAsk(b.dataset.stop ? [b.dataset.stop] : []) + `Опубликовать ролик: ${(d.to || []).join(', ')}?\n\nПодписи и хэштеги готовы — они в «Текстах». ${d.yt_private ? 'На YouTube загрузится закрытым, в остальных местах' : 'Везде'} выйдет сразу, для всех.`)) return false;
      await ep(b.dataset.avpub, 'publish'); toast('Отправил — итог придёт в бот');
    });
    act('[data-avredo]', async b => { const x = {}; if (b.dataset.one != null) x.one = b.dataset.one === '1'; if (b.dataset.topic != null) x.topic = b.dataset.topic; await ep(b.dataset.avredo, 'redo', x); toast('Собираю заново'); });
    act('[data-avcancel]', async b => { if (!confirm('Убрать этот ролик? Запись на Диске останется, тема вернётся в список.')) return false; await ep(b.dataset.avcancel, 'cancel'); toast('Убрал'); });
    const hot = b => b.closest('.av-hot');
    act('[data-avreply]', async b => { const c = hot(b), text = c.querySelector('textarea').value; if (!confirm('Отправить этот ответ?\n\n' + text)) return false; await api('/api/avto/reply', { body: { key: c.dataset.key, text } }); toast('Ответ отправлен'); });
    act('[data-avhide]', async b => { await api('/api/avto/hide', { body: { key: hot(b).dataset.key } }); });
    view.querySelectorAll('[data-avcopy]').forEach(b => b.addEventListener('click', () => copyText(hot(b).querySelector('textarea').value)));
    view.querySelectorAll('[data-avcp]').forEach(b => b.addEventListener('click', () => copyText(b.parentElement.querySelector('[data-txt]').textContent)));
  }

  async function pageShorts(view, params) {
    const tab = params.get('tab') || '';
    if (tab === 'stats') return pageShortsStats(view);
    if (tab === 'desk') return pageShortsDesk(view, params);
    if (tab === 'looks') return pageShortsLooks(view);
    if (tab !== 'set') return pageShortsToday(view);
    view.innerHTML = head('Короткие новости', 'Папка, переключатели и вид кадра. Длинные новости эти настройки не трогают', shTabs('set')) + loading();
    let d, pr;
    try { d = await api('/api/shorts'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const name = ((d.directions || [])[0] || {}).v_preset || 'news916';
    try { pr = await api('/api/shorts/presets/' + encodeURIComponent(name)); } catch (e) { pr = null; }
    const p = (pr && pr.data) || { layouts: {} }, pinfo = (d.presets || []).find(x => x.name === name) || { versions: [] };
    const sw = (k, on) => `<label class="switch"><input type="checkbox" data-k="${k}" ${on ? 'checked' : ''}><i></i></label>`;
    const row = (label, inner, hint) => `<div class="df"><div class="df-l">${label}${hint ? `<div class="faint">${hint}</div>` : ''}</div><div class="df-i">${inner}</div></div>`;
    const mmss = s => Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
    const dirCard = x => `<div class="card sh-dir" data-dir="${esc(x.id)}" style="--dc:${esc(x.accent_color || '#E53935')}">
      <div class="card-h"><h2>${esc(x.name)}</h2>${badge(x.enabled ? 'включено' : 'выключено', x.enabled ? 'ok' : '')}${badge('вертикаль 9:16', 'info')}</div>
      <div class="card-b">
        <div class="dir-fold"><div class="dir-fold-h">${I.folder}<b>Папка для вертикальных записей</b>
          ${x.folder_url ? `<a class="btn small primary" href="${esc(x.folder_url)}" target="_blank" rel="noopener">${I.ext}Открыть папку</a>
          <button class="btn small icon" data-fcheck="${esc(x.id)}" title="Проверить папку" aria-label="Проверить папку">${I.refresh}</button>` : ''}</div>
          <div class="fold-b" data-fold="${esc(x.id)}">${folderHTML(x, null)}</div>
          <div class="faint" style="margin-top:6px">Монтаж длинных эту папку не смотрит.${x.fx_v_montage === true ? '' : ' «Монтаж из папки (КН3)» выключен — записи здесь просто ждут.'}</div></div>
        ${row('Длина ролика', `<input class="input df-num" type="number" data-k="v_seconds" value="${x.v_seconds || 170}" min="15" max="600"> с <span class="faint">(${mmss(x.v_seconds || 170)} ± 5 с)</span>`,
          'один файл на все площадки: YouTube Shorts до 3:00, Reels рекомендуют до 3:00')}
        ${SH_FLAGS.filter(([k]) => SH_PROC.includes(k)).map(([k, t, h]) => row(t, sw(k, x[k] === true), h)).join('')}
        <details class="fold"><summary>Как собирать ролик <span class="faint">дубли, субтитры, плашки, переходы, заставка</span></summary>
          ${SH_FLAGS.filter(([k]) => !SH_PROC.includes(k)).map(([k, t, h]) => row(t, sw(k, x[k] === true), h)).join('')}</details>
        <div class="foot"><button class="btn primary" data-save="${esc(x.id)}">Сохранить</button>
          <span class="faint">Пресет кадра: <b>${esc(x.v_preset || 'news916')}</b> · код ${esc(x.id)}</span></div>
      </div></div>`;
    const layouts = Object.keys(d.layouts || {}).map(k => { const L = (p.layouts || {})[k] || {};
      return `<figure class="sh-lay">${shSchema(k, p)}<figcaption><b>${esc(L.title || d.layouts[k][0])}</b><span class="faint">${esc(L.when || d.layouts[k][1] || '')}</span></figcaption></figure>`; }).join('');
    const vers = (pinfo.versions || []).map(v => `<div class="sh-ver${v.active ? ' on' : ''}"><b>v${v.version}</b>${v.active ? badge('действующая', 'ok') : `<button class="btn small" data-act="${v.version}">Вернуть</button>`}
      <span class="faint">${esc(dt(v.created_at))} · ${esc(v.created_by || '')}${v.note ? ' — ' + esc(v.note) : ''}</span></div>`).join('');
    const steps = (d.steps || []).map(s => `<tr><td>${s.n}</td><td><b>${esc(s.title)}</b><div class="faint">${esc(s.what)}</div></td><td>${badge((SH_ST[s.status] || [s.status])[0], (SH_ST[s.status] || [])[1] || '')}</td></tr>`).join('');
    const fold = (t, sub, inner) => `<details class="card fold"><summary>${t}${sub ? ` <span class="faint">${sub}</span>` : ''}</summary><div class="card-b">${inner}</div></details>`;
    view.lastElementChild.outerHTML = `
      ${(d.directions || []).length ? (d.directions || []).map(dirCard).join('') : '<div class="card"><div class="empty"><b>Вертикальных направлений нет</b>Создай направление и поставь ему формат «вертикаль» — или попроси Claude</div></div>'}
      ${fold('Как идёт день', 'от сценария до публикации', `<ol class="sh-flow">
        <li><b>≈ 14:00</b> сценарий длинных → сразу за ним КН1 пишет сценарий коротких из тех же сюжетов → суфлёр и файл в бот</li>
        <li><b>до записи</b> КН2 готовит вставки 9:16</li>
        <li><b>запись</b> длинные, потом короткие — 3 минуты вертикально, 4K 30 к/с → файл в папку коротких</li>
        <li><b>6–15 мин</b> КН3: расшифровка → дубли → монтажный план → рендер → превью в бот и сюда</li>
        <li><b>проверил</b> → «Опубликовать» → КН4: YouTube Shorts, Facebook, Instagram Reels, Telegram</li></ol>
        <div class="faint">Публикация — только по кнопке «Опубликовать»; на YouTube ролик загружается закрытым — открываешь руками, как длинные.</div>`)}
      ${fold('Шаблоны кадра', `пресет ${esc(name)}, v${esc(pr ? pr.version : '?')}`, `<div class="sh-lays">${layouts}</div>
        <div class="faint" style="margin-top:8px">Красным — зоны, которые закрывает интерфейс площадок (верх 0–288, низ ниже 1248, кнопки справа). Субтитры и вставки туда не заходят — это проверяет Студия при сохранении пресета.</div>`)}
      ${fold('Пресет раскладок', 'версии и правка', `<div class="sh-vers">${vers || '<span class="faint">версий нет</span>'}</div>
        <details class="sh-json"><summary>Изменить пресет (JSON)</summary>
          <textarea class="input area" rows="18" data-json spellcheck="false">${esc(JSON.stringify(p, null, 2))}</textarea>
          <div class="foot"><input class="input" data-note placeholder="что поменял (для журнала версий)" style="flex:1">
            <button class="btn" data-check>Проверить</button><button class="btn primary" data-psave>Сохранить новой версией</button></div>
          <div class="sh-errs" data-errs></div></details>`)}
      ${fold('Шаги плана', '', `<div class="tbl-wrap"><table class="tbl sh-steps"><tbody>${steps}</tbody></table></div>
        <div class="faint" style="margin-top:8px">Писать Claude: «Короткие новости, шаг N» — следующий шаг; «Короткие новости: …» — поправить; «Короткие новости, восстановление» — если что-то сломалось.</div>`)}`;
    const check = async (id, fresh) => {
      const box = view.querySelector(`[data-fold="${CSS.escape(id)}"]`), x = (d.directions || []).find(r => r.id === id);
      if (!box || !x || !x.folder_url) return;
      let f;
      try { f = await api('/api/directions/' + encodeURIComponent(id) + '/folder' + (fresh ? '?fresh=1' : '')); } catch (e) { f = { ok: false, reason: 'error', error: e.message }; }
      box.innerHTML = folderHTML(x, f);
    };
    (d.directions || []).filter(x => x.folder_url).forEach(x => check(x.id, false));
    view.querySelectorAll('[data-fcheck]').forEach(b => b.addEventListener('click', () => check(b.dataset.fcheck, true)));
    view.querySelectorAll('[data-save]').forEach(b => b.addEventListener('click', async () => {
      const card = b.closest('[data-dir]'), body = {};
      card.querySelectorAll('[data-k]').forEach(i => { body[i.dataset.k] = i.type === 'checkbox' ? i.checked : i.value; });
      b.disabled = true;
      try { await api('/api/directions/' + encodeURIComponent(b.dataset.save), { method: 'PUT', body }); toast('Сохранено'); route(); }
      catch (e) { toast(e.message, true); } finally { b.disabled = false; }
    }));
    const ta = view.querySelector('[data-json]'), errs = view.querySelector('[data-errs]');
    const showErrs = r => { errs.innerHTML = r.ok ? '<div class="note okn">Пресет годится: шаблоны, безопасные зоны и правила в порядке.</div>'
      : `<div class="note warnnote"><b>Не годится:</b><ul>${(r.errors || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>`; };
    const cb = view.querySelector('[data-check]');
    if (cb) cb.addEventListener('click', async () => { try { showErrs(await api('/api/shorts/presets/' + encodeURIComponent(name) + '/check', { body: { data: ta.value } })); } catch (e) { toast(e.message, true); } });
    const sb = view.querySelector('[data-psave]');
    if (sb) sb.addEventListener('click', async () => {
      if (!confirm('Сохранить пресет новой версией? Она сразу станет действующей для монтажа коротких. Старая останется — её можно вернуть.')) return;
      try { const r = await api('/api/shorts/presets/' + encodeURIComponent(name), { method: 'PUT', body: { data: ta.value, note: view.querySelector('[data-note]').value } });
        toast(r.same ? 'Без изменений — версия та же' : 'Сохранено: v' + r.version); route(); }
      catch (e) { errs.innerHTML = `<div class="note warnnote">${esc(e.message)}</div>`; }
    });
    view.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', async () => {
      if (!confirm(`Вернуть пресет v${b.dataset.act}? Он станет действующим, текущий останется в списке.`)) return;
      try { await api('/api/shorts/presets/' + encodeURIComponent(name) + '/activate', { body: { version: Number(b.dataset.act) } }); toast('Вернул v' + b.dataset.act); route(); }
      catch (e) { toast(e.message, true); }
    }));
  }

  // ---------- (22.12, задача 69) тексты короткого под площадки: их пишет КН1 вместе со сценарием, публикуется ровно сохранённое ----------
  async function shTexts(box, id) {
    box.innerHTML = '<div class="faint">Загружаю тексты…</div>';
    let t;
    try { t = await api('/api/shorts/episodes/' + encodeURIComponent(id) + '/texts'); } catch (e) { box.innerHTML = `<div class="note warnnote">${esc(e.message)}</div>`; return; }
    const L = t.limits || {}, ro = t.can_edit ? '' : ' readonly';
    const F = [['youtube', 'title', '▶️ YouTube — заголовок', t.youtube.title, L.yt_title, 2], ['youtube', 'description', '▶️ YouTube — описание', t.youtube.description, L.yt_desc, 9],
      ['facebook', 'text', '📘 Facebook', t.facebook.text, L.fb, 7], ['telegram', 'text', '✈️ Telegram', t.telegram.text, L.tg, 5], ['pin', '', '📌 Закреплённый комментарий', t.pin, L.pin, 2]];
    box.innerHTML = F.map(([a, k, label, v, lim, rows]) => `<div class="sh-tx-f"><div class="sh-tx-h"><b>${label}</b><span class="faint" data-n></span>
        <button class="btn small" data-cp>Скопировать</button></div>
        <textarea class="input area" rows="${rows}" maxlength="${lim || 4500}" data-a="${a}" data-f="${k}"${ro}>${esc(v || '')}</textarea></div>`).join('')
      + `<div class="faint">${t.by === 'old' ? 'Сценарий написан до 22.12 — тексты собраны из старого описания. ' : ''}В Shorts ссылки в описании не нажимаются. После публикации: Творческая студия YouTube → «Контент» → этот Shorts → «Видео по теме» → длинный выпуск → «Сохранить».</div>`
      + (t.can_edit ? '<div class="foot"><button class="btn primary" data-sv>Сохранить тексты</button><span class="faint">уйдут при «Опубликовать»</span></div>' : '<div class="faint">Ролик уже ушёл на публикацию — поменять можно на самих площадках.</div>')
      + '<div data-warn></div>';
    box.querySelectorAll('.sh-tx-f').forEach(f => {
      const ta = f.querySelector('textarea'), n = f.querySelector('[data-n]');
      const cnt = () => { n.textContent = ta.value.length + ' / ' + ta.maxLength; ta.style.height = 'auto'; ta.style.height = ta.scrollHeight + 4 + 'px'; };   // поле — по длине текста
      cnt(); ta.addEventListener('input', cnt);
      f.querySelector('[data-cp]').addEventListener('click', () => copyText(ta.value));
    });
    const sv = box.querySelector('[data-sv]');
    if (sv) sv.addEventListener('click', async () => {
      const body = {};
      box.querySelectorAll('textarea[data-a]').forEach(x => { if (x.dataset.f) (body[x.dataset.a] = body[x.dataset.a] || {})[x.dataset.f] = x.value; else body[x.dataset.a] = x.value; });
      sv.disabled = true;
      try {
        const r = await api('/api/shorts/episodes/' + encodeURIComponent(id) + '/texts', { method: 'PUT', body });
        toast('Тексты сохранены');
        box.querySelector('[data-warn]').innerHTML = (r.warn || []).length ? `<div class="note warnnote">${r.warn.map(esc).join('<br>')}</div>` : '';
      } catch (e) { toast(e.message, true); } finally { sv.disabled = false; }
    });
  }

  // ---------- новости: длинный и короткий выпуск рядом (19.12): реакции и комментарии на 1000 просмотров, досмотр — по площадкам ----------
  async function pageStatsCmp(view) {
    view.innerHTML = head('Статистика', 'Новости: длинный выпуск и короткий того же дня — где больше реагируют и пишут', statModes('cmp')) + loading();
    let d;
    try { d = await api('/api/shorts/compare?days=30'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const PLN = { youtube: '▶️ YouTube', facebook: '📘 Facebook', telegram: '✈️ Telegram', instagram: '📸 Instagram' };
    const nf = n => n == null ? '—' : Number(n).toLocaleString('ru-RU');
    const dec = n => n == null ? '—' : String(Math.round(n * 10) / 10).replace('.', ',');
    const pct = n => n == null ? '—' : dec(n) + '%';
    const x = n => n == null ? '' : ` <span class="${n >= 1 ? 'okc' : 'warnc'}">×${dec(n)}</span>`;
    const sum = (d.summary || []).map(r => `<tr><td class="cmp-h"><b>${PLN[r.platform] || r.platform}</b></td>
      <td data-l="Просмотры"><span>${nf(r.long.views)} <span class="faint">/ ${nf(r.short.views)}</span></span></td>
      <td data-l="Реакции на 1000"><span>${dec(r.long.react_1000)} <span class="faint">/</span> ${dec(r.short.react_1000)}${x(r.react_x)}</span></td>
      <td data-l="Комментарии на 1000"><span>${dec(r.long.com_1000)} <span class="faint">/</span> ${dec(r.short.com_1000)}${x(r.com_x)}</span></td>
      <td data-l="% досмотра"><span>${pct(r.long.pct)} <span class="faint">/ ${pct(r.short.pct)}</span></span></td><td class="faint" data-l="Роликов (длинн. / коротк.)"><span>${r.long.n} / ${r.short.n}</span></td></tr>`).join('');
    const cell = (e, kind) => { const L = kind === 'long' ? 'Длинный' : '📱 Короткий'; if (!e) return `<td class="faint" data-l="${L}">—</td>`;
      const pl = Object.entries(e.plats || {}).map(([p, v]) => `<div class="cmp-pl"><span>${(PLN[p] || p).split(' ')[0]}</span> ${nf(v.views)} · ♥💬↻ ${dec(v.react_1000)}/1000${v.com_1000 ? ' · 💬 ' + dec(v.com_1000) : ''}${v.pct != null ? ' · ' + pct(v.pct) : ''}</div>`).join('');
      return `<td data-l="${L}"><a href="#/episodes?id=${encodeURIComponent(e.id)}">${esc(e.title)}</a>${pl || '<div class="faint">ещё нет чисел</div>'}</td>`; };
    const rows = (d.days || []).map(r => `<tr><td class="vd-t">${esc(r.day.split('-').reverse().slice(0, 2).join('.'))}</td>${cell(r.long, 'long')}${cell(r.short, 'short')}</tr>`).join('');
    view.lastElementChild.outerHTML = `
      <div class="card"><div class="card-h"><h2>Длинные / короткие — медианы за ${d.period_days} дней</h2><span class="faint">дней с обоими: ${d.both_days}</span></div><div class="card-b">
        ${sum ? `<div class="tbl-wrap"><table class="tbl cmp-sum"><thead><tr><th>Площадка</th><th>Просмотры</th><th>Реакции на 1000</th><th>Комментарии на 1000</th><th>% досмотра</th><th>Роликов</th></tr></thead><tbody>${sum}</tbody></table></div>`
          : '<div class="empty"><b>Пока нечего сравнивать</b>Сравнение появится, когда выйдут первые короткие — пары «длинный + короткий» по дню публикации.</div>'}
        <div class="faint" style="margin-top:8px">Слева — длинный выпуск, справа — короткий. Реакции — лайки + комментарии + репосты на 1000 просмотров: так ролики с разными просмотрами сравнимы. ×N — во сколько раз у коротких больше (зелёным) или меньше. Threads не считаем — у коротких его нет.</div></div></div>
      <div class="card"><div class="card-h"><h2>Что улучшать</h2></div><div class="card-b"><ul class="cmp-hints">${(d.hints || []).map(h => `<li>${esc(h)}</li>`).join('')}</ul>
        <div class="faint">Менять одну вещь за раз; эксперименты коротких — <a href="#/shorts?tab=stats">Короткие новости → Статистика</a> (мнение с провокацией — KN-PR).</div></div></div>
      <div class="card"><div class="card-h"><h2>По дням</h2></div><div class="card-b">
        ${rows ? `<div class="tbl-wrap"><table class="tbl cmp-days"><thead><tr><th>День</th><th>Длинный выпуск</th><th>📱 Короткий</th></tr></thead><tbody>${rows}</tbody></table></div>` : '<span class="faint">Опубликованных выпусков за 30 дней нет</span>'}</div></div>`;
  }

  // ---------- статистика коротких (шаг 9, 19.12): ролики по площадкам, 7-й день, % досмотра, подписки, переходы в длинный,
  // ранние просмотры против нарезок из длинных, «ссылки из шортсов» у длинных выпусков, заготовки экспериментов ----------
  // ---------- (19.12) вид коротких: плашки и заставка по дням (тест) и превью на фото последнего длинного выпуска ----------
  async function pageShortsLooks(view) {
    view.innerHTML = head('Короткие новости', 'Какие плашки и заставка будут в какой день и как они выглядят на настоящем фото выпуска', shTabs('looks')) + loading();
    let d;
    try { d = await api('/api/shorts/looks'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const wd = ['вс', 'пн', 'вт', 'ср', 'чт', 'пт', 'сб'];
    const rows = (d.days || []).map((x, i) => { const dt_ = new Date(x.day + 'T12:00:00');
      return `<tr class="${i === 0 ? 'lk-today' : ''}"><td class="vd-t">${i === 0 ? '<b>сегодня</b>' : wd[dt_.getDay()]} ${esc(x.day.slice(8, 10) + '.' + x.day.slice(5, 7))}</td>
        <td class="lk-pl"><span class="lk-sw lk-${esc(x.plates)}"></span>${esc(x.plates_label)}</td><td>${d.intro_on ? esc(x.intro_label) : '<span class="faint">выключена</span>'}</td></tr>`; }).join('');
    const last = d.last;
    const prev = last && last.url ? `<img class="lk-sheet" src="${esc(last.url)}" alt="вид коротких">
      <div class="faint" style="margin-top:6px">Фото — из выпуска ${esc(last.episode || '—')}${last.story ? ' («' + esc(last.story) + '»)' : ''}${last.photo ? '' : ' (фото не нашлось — фирменный фон)'} · ${esc(dt(last.at))} · пресет v${esc(last.preset_version)}</div>`
      : '<div class="empty"><b>Превью ещё не делали</b>Кнопка ниже нарисует обе заставки и три плашки на фото последнего длинного выпуска (выпуски не меняются).</div>';
    view.lastElementChild.outerHTML = `
      <div class="card"><div class="card-h"><h2>По дням</h2><span class="faint">пресет ${esc(d.preset.name)} v${esc(d.preset.version)}</span></div><div class="card-b">
        <div class="tbl-wrap"><table class="tbl lk-cal"><thead><tr><th>День</th><th>Плашка сюжета</th><th>Заставка</th></tr></thead><tbody>${rows}</tbody></table></div>
        <div class="faint" style="margin-top:8px">Стиль меняется по дням по кругу — так видно, какой собирает больше досмотра и реакций (эксперименты KN-PL и KN-IN в «Статистике»). Закрепить один стиль — в пресете: <code>plates.style</code> = red, white или dark; <code>intro.variant</code> = photo или brand.</div></div></div>
      <div class="card"><div class="card-h"><h2>Как выглядит на фото выпуска</h2></div><div class="card-b" id="lk-prev">${prev}
        <button class="btn" id="lk-go" style="margin-top:10px">${last && last.url ? 'Нарисовать заново' : 'Показать на фото выпуска'}</button></div></div>`;
    view.querySelector('#lk-go').addEventListener('click', async ev => {
      const b = ev.currentTarget;
      b.disabled = true; b.textContent = 'Рисую… (до минуты)';
      try {
        await api('/api/shorts/looks/preview', { method: 'POST', body: {} });
        return pageShortsLooks(view);
      } catch (e) { toast(e.message, true); b.disabled = false; b.textContent = 'Показать на фото выпуска'; }
    });
  }

  async function pageShortsStats(view) {
    view.innerHTML = head('Короткие новости', 'Сколько набирают короткие и ведут ли они в длинный выпуск', shTabs('stats')) + loading();
    let d;
    try { d = await api('/api/shorts/stats'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const nf = n => n == null ? '—' : Number(n).toLocaleString('ru-RU');
    const pct = n => n == null ? '—' : String(Math.round(n * 10) / 10).replace('.', ',') + '%';
    const S = d.summary || {}, eps = d.episodes || [];
    const PL = { youtube: '▶️', facebook: '📘', instagram: '📸', telegram: '✈️' };
    const tile = (v, t, h) => `<div class="sh-tile"><b>${v}</b><span>${t}</span>${h ? `<i class="faint">${h}</i>` : ''}</div>`;
    const goOn = (d.directions || []).some(x => x.go);
    const tiles = `<div class="sh-tiles">${tile(nf(S.n), 'роликов опубликовано')}${tile(nf(S.views), 'просмотров всего', 'без Threads — у коротких его нет')}
      ${tile(nf(S.views_d7_med), 'медиана на 7-й день', S.d7_n ? `по ${S.d7_n} роликам` : 'нужны ролики старше 7 дней')}
      ${tile(pct(S.yt_pct_med), '% досмотра YouTube', 'медиана; ориентир 60–70%')}${tile(pct(S.fb_pct_med), '% досмотра Facebook', 'средний просмотр / длина')}
      ${tile(nf(S.subs), 'подписок с роликов', 'YouTube')}${tile(goOn ? nf(S.clicks) : '—', 'перешли в длинный', goOn ? (S.clicks_per_1000 != null ? `${String(S.clicks_per_1000).replace('.', ',')} на 1000 просмотров` : '') : 'включи «Считать переходы»')}</div>`;
    const row = e => { const pl = (e.platforms || []).map(p => `<a href="${esc(p.url || '#')}" target="_blank" rel="noopener" title="${esc(p.label)}">${PL[p.platform] || ''} ${nf(p.views)}</a>`).join(' ');
      const d7 = e.views_d7 ? nf(Object.values(e.views_d7).reduce((a, b) => a + b, 0)) : (e.age_h != null && e.age_h < 168 ? `<span class="faint">через ${Math.ceil((168 - e.age_h) / 24)} дн</span>` : '—');
      return `<tr><td><a href="#/episodes?id=${encodeURIComponent(e.id)}">${esc(e.title)}</a><div class="faint">${esc(dt(e.published_at))}${e.duration ? ' · ' + Math.floor(e.duration / 60) + ':' + String(Math.round(e.duration % 60)).padStart(2, '0') : ''}</div></td>
        <td class="sh-pl">${pl || '<span class="faint">ещё нет чисел</span>'}</td><td>${d7}</td><td>${pct(e.yt_pct)}</td><td>${pct(e.fb_pct)}</td><td>${nf(e.subs)}</td>
        <td>${goOn ? nf((e.clicks || {}).people) : '—'}</td></tr>`; };
    const table = eps.length ? `<div class="tbl-wrap"><table class="tbl sh-st"><thead><tr><th>Ролик</th><th>Просмотры по площадкам</th><th>7-й день</th><th>% досм. YT</th><th>% досм. FB</th><th>Подписки</th><th>В длинный</th></tr></thead>
      <tbody>${eps.map(row).join('')}</tbody></table></div>` : `<div class="empty"><b>Опубликованных коротких пока нет</b>Числа появятся сами: YouTube — каждый час (К8), Facebook и Telegram — Студия. Первый ролик — после «включай КН1/КН3/КН4».</div>`;
    const vs = (d.vs_cut || []).map(a => `<tr><td>${esc(a.label)}</td><td>${nf(a.short_med)} <span class="faint">(${a.short_n})</span></td><td>${nf(a.cut_med)} <span class="faint">(${a.cut_n})</span></td>
      <td>${a.ratio == null ? '—' : '×' + String(a.ratio).replace('.', ',')}</td></tr>`).join('');
    const lf = (d.long_from_shorts || []).map(x => `<tr><td>${esc(x.title)}<div class="faint">замер ${esc(x.day)}</div></td><td>${nf(x.views)}</td><td>${nf(x.from_shorts)}</td>
      <td>${x.share == null ? '—' : pct(x.share * 100)}</td></tr>`).join('');
    const EXS = { planned: ['запланирован', ''], running: ['идёт', 'info'], done: ['закончен', 'ok'], dropped: ['отменён', ''] };
    const exps = (d.experiments || []).map(x => `<div class="sh-ver"><b>${esc(x.code || '')}</b> ${esc(x.title)} ${badge((EXS[x.status] || [x.status])[0], (EXS[x.status] || [])[1] || '')}
      <span class="faint">${esc(x.metric || '')}${x.threshold ? ' · порог: ' + esc(x.threshold) : ''}</span></div>`).join('');
    const have = new Set((d.experiments || []).filter(x => ['planned', 'running'].includes(x.status)).map(x => x.title));
    const tpl = (d.templates || []).map(t => `<div class="sh-ver"><b>${esc(t.title)}</b><span class="faint">${esc(t.hypothesis)} · метрика: ${esc(t.metric)}</span>
      ${have.has(t.title) ? badge('в журнале', 'ok') : `<button class="btn small" data-tpl="${esc(t.key)}">Завести</button>`}</div>`).join('');
    view.lastElementChild.outerHTML = `
      <div class="card"><div class="card-h"><h2>Итог</h2></div><div class="card-b">${tiles}</div></div>
      <div class="card"><div class="card-h"><h2>Ролики</h2></div><div class="card-b">${table}
        <div class="faint" style="margin-top:8px">% досмотра YouTube и подписки — из YouTube Analytics (К8, раз в час, отстаёт на 1–2 дня). «В длинный» — люди, которые нажали ссылку «Полный выпуск» в подписи Facebook и Telegram${goOn ? '' : ' (сейчас не считаем: переключатель «Считать переходы в длинный» выключен — в подписи тогда адрес Студии вместо youtu.be)'}.</div></div></div>
      <div class="card"><div class="card-h"><h2>По виду: плашки и заставка</h2><span class="faint">эксперименты KN-PL и KN-IN</span></div><div class="card-b">
        ${(d.by_look || []).length ? `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>Вид</th><th>Роликов</th><th>Просмотры (медиана)</th><th>% досм. YT</th><th>Реакции на 1000</th><th>Комм. на 1000</th></tr></thead><tbody>
          ${d.by_look.map(x => `<tr><td>${esc(x.label)}</td><td>${nf(x.n)}</td><td>${nf(x.views_med)}</td><td>${pct(x.yt_pct_med)}</td><td>${x.react_1000 == null ? '—' : String(x.react_1000).replace('.', ',')}</td><td>${x.com_1000 == null ? '—' : String(x.com_1000).replace('.', ',')}</td></tr>`).join('')}</tbody></table></div>`
          : '<span class="faint">Появится с первыми роликами пресета v3: у каждого записано, какие были плашки и заставка (по дням по кругу — «🎨 Вид»).</span>'}
        <div class="faint" style="margin-top:8px">Вывод — когда у каждого вида 4+ роликов; сравнивать роликов одного возраста (7-й день).</div></div></div>
      <div class="card"><div class="card-h"><h2>Против нарезок из длинных</h2><span class="faint">YouTube, медианы ровесников</span></div><div class="card-b">
        <table class="tbl"><thead><tr><th>Возраст</th><th>Короткие (роликов)</th><th>Нарезки (шортсов)</th><th>Короткие / нарезки</th></tr></thead><tbody>${vs}</tbody></table>
        <div class="faint" style="margin-top:8px">Нарезки — 3 шортса, которые сейчас режутся из длинного выпуска. Когда короткие стабильно обгоняют — их можно выключить (только твоим словом).</div></div></div>
      <div class="card"><div class="card-h"><h2>Длинные выпуски: пришли из шортсов</h2><span class="faint">YouTube, источник «Ссылки из шортсов»</span></div><div class="card-b">
        ${lf ? `<table class="tbl"><thead><tr><th>Выпуск</th><th>Просмотров (Analytics)</th><th>Из шортсов</th><th>Доля</th></tr></thead><tbody>${lf}</tbody></table>` : '<span class="faint">Трафика YouTube по длинным выпускам пока нет (К8-Р собирает раз в сутки)</span>'}
        <div class="faint" style="margin-top:8px">Чтобы шортс вёл на длинный, в YouTube Studio у шортса выбирается «Связанное видео» — через API этого не сделать, только вручную.</div></div></div>
      <div class="card"><div class="card-h"><h2>Эксперименты коротких</h2><a class="btn small" href="#/stats?month=1&dir=short_day">Журнал экспериментов</a></div><div class="card-b">
        ${exps || '<span class="faint">В журнале пока нет экспериментов коротких</span>'}<h3 style="margin:12px 0 6px">Заготовки</h3>${tpl}
        <div class="faint" style="margin-top:8px">Менять одну вещь за раз. «Завести» кладёт эксперимент в журнал как запланированный — ничего в монтаже не меняет.</div></div></div>`;
    view.querySelectorAll('[data-tpl]').forEach(b => b.addEventListener('click', async () => {
      b.disabled = true;
      try { await api('/api/shorts/experiments', { body: { key: b.dataset.tpl, direction: ((d.directions || [])[0] || {}).id || 'short_day' } }); toast('В журнале экспериментов'); route(); }
      catch (e) { toast(e.message, true); b.disabled = false; }
    }));
  }

  // ---------- монтажный стол коротких (19.12): шаблон кадра у любого плана, убрать вставку, плашки сюжетов, слово в субтитрах →
  // «Проверить правила» (без сборки) → «Пересобрать с правками» (сервер монтажа собирает заново, ≈ 2–4 мин) / «Вернуть как было» ----------
  const SH_LC = { host: '#6B7280', close: '#A3A9B3', split: '#3B6EA8', window: '#5B7F4A', voice: '#8A5A3B', card: '#E53935' };
  async function pageShortsDesk(view, params) {
    const eid = params.get('ep') || '';
    view.innerHTML = head('Короткие новости', 'Поправить готовый ролик без пересъёмки: шаблон кадра, вставки, плашки, слово в субтитрах', shTabs('desk')) + loading();
    if (!eid) {
      let d;
      try { d = await api('/api/shorts'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
      const eps = (d.episodes || []).filter(e => e.mode === 'vrec' && e.v && e.v.duration);
      view.lastElementChild.outerHTML = `<div class="card"><div class="card-h"><h2>Какой ролик править</h2></div><div class="card-b">${eps.length ? eps.map(e =>
        `<div class="sh-ep"><div><a href="#/shorts?tab=desk&ep=${encodeURIComponent(e.id)}">${esc(e.title || e.id)}</a><div class="faint">${esc(dt(e.created_at))} · ${esc(e.status)}</div></div>
         <a class="btn small" href="#/shorts?tab=desk&ep=${encodeURIComponent(e.id)}">🎛 Открыть</a></div>`).join('')
        : '<div class="empty"><b>Смонтированных коротких пока нет</b>Стол появится, когда КН3 соберёт первый ролик из записи.</div>'}</div></div>`;
      return;
    }
    let d;
    try { d = await api('/api/shorts/episodes/' + encodeURIComponent(eid) + '/desk'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const segs = d.segments || [], total = d.duration || 1, L = d.layouts || {};
    const ch = { segments: {}, stories: {}, words: [], look: null };
    const fmt = t => Math.floor(t / 60) + ':' + (t % 60).toFixed(1).padStart(4, '0').replace('.', ',');
    const job = d.job || {};
    const jobNote = job.status === 'running' ? `<div class="note">⏳ Пересобираю с правками (${esc(job.changes || 0)}) — с ${esc(dt(job.at))}. Обнови страницу через пару минут.</div>`
      : job.status === 'error' ? `<div class="note warnnote">Прошлая пересборка не вышла: ${esc(job.error || '')}. Прежний ролик на месте.</div>`
      : job.status === 'done' ? `<div class="note okn">Последняя пересборка — ${esc(dt(job.done_at))}${job.revert ? ' (как было)' : `, правок: ${esc(job.changes || 0)}`}.</div>` : '';
    const strip = `<div class="vd-strip">${segs.map(s => `<button data-seek="${s.t0}" title="${esc(fmt(s.t0) + ' · ' + (L[s.layout] || s.layout))}" style="flex:${(s.t1 - s.t0).toFixed(2)};background:${SH_LC[s.layout] || '#555'}"></button>`).join('')}</div>
      <div class="vd-legend">${Object.keys(SH_LC).map(k => `<span><i style="background:${SH_LC[k]}"></i>${esc(L[k] || k)}</span>`).join('')}</div>`;
    const thumb = ins => !ins ? '<span class="faint">—</span>' : `<div class="vd-ins">${ins.asset ? (ins.video ? `<video src="${esc(ins.asset)}" muted preload="metadata"></video>` : `<img src="${esc(ins.asset)}" alt="" loading="lazy">`) : ''}
      <span>${ins.marker ? '[' + esc(ins.marker) + '] ' : ''}${esc({ video: 'видео', image: 'фото', screenshot: 'скрин', card: 'карточка' }[ins.kind] || ins.kind)}${ins.source ? ' · ' + esc(ins.source) : ''}</span></div>`;
    const rows = segs.map(s => `<tr data-i="${s.i}"><td><button class="btn small icon" data-seek="${s.t0}" title="Смотреть с этого места">▶</button></td>
      <td class="vd-t">${fmt(s.t0)}<div class="faint">${(s.t1 - s.t0).toFixed(1).replace('.', ',')} с</div></td>
      <td><select class="input" data-lay="${s.i}" ${d.can_edit ? '' : 'disabled'}>${s.options.map(o => `<option value="${o}" ${o === s.layout ? 'selected' : ''}>${esc(L[o] || o)}</option>`).join('')}</select>
        ${s.insert && d.can_edit ? `<label class="vd-rm"><input type="checkbox" data-rm="${s.i}"> убрать вставку</label>` : ''}</td>
      <td>${thumb(s.insert)}</td><td class="vd-txt">${esc(s.text)}</td></tr>`).join('');
    const stories = (d.stories || []).map(x => `<div class="df"><div class="df-l">${fmt(x.t0)}</div><div class="df-i"><input class="input" data-st="${x.i}" value="${esc(x.title)}" maxlength="80" ${d.can_edit ? '' : 'disabled'}></div></div>`).join('');
    const chk = d.check || {}, cst = chk.stats || {};
    view.lastElementChild.outerHTML = `
      ${d.can_edit ? '' : `<div class="note warnnote">${esc(d.reason)}</div>`}${jobNote}
      <div class="vd-grid">
        <div class="card vd-player"><div class="card-h"><h2>${esc(d.title)}</h2></div><div class="card-b">
          ${d.preview_url ? `<video controls playsinline preload="metadata" src="${esc(d.preview_url)}"></video>` : '<div class="faint">Ролика нет</div>'}
          ${strip}
          <div class="faint">${fmt(total)} · цель ${Math.floor(d.target_s / 60)}:${String(d.target_s % 60).padStart(2, '0')} ± 5 с${d.len_ok === false ? ' · ⚠️ длина мимо' : ''}${cst.host_share != null ? ' · лицо в кадре ' + Math.round(cst.host_share * 100) + '%' : ''}${d.edited ? ' · ' + badge('с правками', 'info') : ''}</div>
          ${(chk.warnings || []).length ? `<details class="vd-warn"><summary>Предупреждения правил кадра (${chk.warnings.length})</summary><ul>${chk.warnings.map(w => `<li>${esc(w)}</li>`).join('')}</ul></details>` : ''}
        </div></div>
        <div class="vd-side">
          <div class="card"><div class="card-h"><h2>Плашки сюжетов</h2></div><div class="card-b">${stories || '<span class="faint">Сюжетов в плане нет</span>'}
            <div class="vd-look"><label>Вид плашек <select class="input" data-look="plates" ${d.can_edit ? '' : 'disabled'}>${['', 'red', 'white', 'dark'].map(v => `<option value="${v}" ${((d.look || {}).plates || '') === v ? 'selected' : ''}>${v ? esc((d.look_labels || {})[v] || v) : 'по дням'}</option>`).join('')}</select></label>
              <label>Заставка <select class="input" data-look="intro" ${d.can_edit ? '' : 'disabled'}>${['', 'photo', 'brand'].map(v => `<option value="${v}" ${((d.look || {}).intro || '') === v ? 'selected' : ''}>${v ? esc((d.look_labels || {})[v] || v) : 'по дням'}</option>`).join('')}</select></label>
              ${(d.look_made || {}).plates ? `<span class="faint">сейчас в ролике: ${esc((d.look_labels || {})[d.look_made.plates] || d.look_made.plates)}, заставка — ${esc((d.look_labels || {})[d.look_made.intro] || d.look_made.intro || '—')}</span>` : ''}</div></div></div>
          <div class="card"><div class="card-h"><h2>Слово в субтитрах</h2></div><div class="card-b">
            <div class="vd-wf"><input class="input" data-wf-from placeholder="было (одно слово)" ${d.can_edit ? '' : 'disabled'}><span>→</span><input class="input" data-wf-to placeholder="стало" ${d.can_edit ? '' : 'disabled'}>
              <button class="btn small" data-wf-add ${d.can_edit ? '' : 'disabled'}>Добавить</button></div><div class="vd-wfl" data-wf-list></div>
            <div class="faint">Меняется во всех местах ролика; субтитры вшиты в видео — правка уйдёт пересборкой.</div></div></div>
          <div class="card vd-act"><div class="card-b"><div class="vd-n" data-n>Правок: 0</div>
            <div class="foot"><button class="btn" data-chk ${d.can_edit ? '' : 'disabled'}>Проверить правила</button>
              <button class="btn primary" data-go ${d.can_edit ? '' : 'disabled'}>Пересобрать с правками</button>
              ${d.edited ? `<button class="btn" data-rev ${d.can_edit ? '' : 'disabled'}>Вернуть как было</button>` : ''}</div>
            <div data-res></div></div></div>
        </div>
      </div>
      <div class="card"><div class="card-h"><h2>Планы ролика</h2><span class="faint">${segs.length} планов · ▶ — смотреть с этого места</span></div><div class="card-b">
        <div class="tbl-wrap"><table class="tbl vd-tbl"><thead><tr><th></th><th>Время</th><th>Шаблон</th><th>Вставка</th><th>Что звучит</th></tr></thead><tbody>${rows}</tbody></table></div></div></div>`;
    const vid = view.querySelector('.vd-player video');
    view.querySelectorAll('[data-seek]').forEach(b => b.addEventListener('click', () => { if (vid) { vid.currentTime = Number(b.dataset.seek) + 0.05; vid.play().catch(() => {}); vid.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); } }));
    const count = () => Object.keys(ch.segments).length + Object.keys(ch.stories).length + ch.words.length + (ch.look ? 1 : 0);
    const showN = () => { view.querySelector('[data-n]').textContent = 'Правок: ' + count(); };
    const body = () => ({ segments: Object.entries(ch.segments).map(([i, x]) => ({ i: Number(i), ...x })),
      stories: Object.entries(ch.stories).map(([i, t]) => ({ i: Number(i), title: t })), words: ch.words, ...(ch.look ? { look: ch.look } : {}) });
    view.querySelectorAll('[data-look]').forEach(sel => sel.addEventListener('change', () => {
      const lk = {}; let diff = false;
      view.querySelectorAll('[data-look]').forEach(x => { lk[x.dataset.look] = x.value; if (x.value !== ((d.look || {})[x.dataset.look] || '')) diff = true; });
      ch.look = diff ? lk : null; showN();
    }));
    view.querySelectorAll('[data-lay]').forEach(sel => sel.addEventListener('change', () => {
      const i = sel.dataset.lay, s = segs[Number(i)];
      if (sel.value === s.layout) { if (ch.segments[i] && !ch.segments[i].remove) delete ch.segments[i]; } else ch.segments[i] = { layout: sel.value };
      sel.closest('tr').classList.toggle('vd-ch', !!ch.segments[i]); showN();
    }));
    view.querySelectorAll('[data-rm]').forEach(cb => cb.addEventListener('change', () => {
      const i = cb.dataset.rm, tr = cb.closest('tr'), sel = tr.querySelector('[data-lay]');
      if (cb.checked) { ch.segments[i] = { remove: true }; sel.disabled = true; } else { delete ch.segments[i]; sel.disabled = false; sel.value = segs[Number(i)].layout; }
      tr.classList.toggle('vd-ch', cb.checked); showN();
    }));
    view.querySelectorAll('[data-st]').forEach(inp => inp.addEventListener('input', () => {
      const i = inp.dataset.st, orig = (d.stories || [])[Number(i)].title;
      if (inp.value.trim() && inp.value.trim() !== orig) ch.stories[i] = inp.value.trim(); else delete ch.stories[i];
      showN();
    }));
    const wfl = view.querySelector('[data-wf-list]');
    const drawW = () => { wfl.innerHTML = ch.words.map((w, k) => `<span class="chip">${esc(w.from)} → ${esc(w.to)} <button data-wf-del="${k}" aria-label="Убрать">×</button></span>`).join('');
      wfl.querySelectorAll('[data-wf-del]').forEach(b => b.addEventListener('click', () => { ch.words.splice(Number(b.dataset.wfDel), 1); drawW(); showN(); })); };
    const wa = view.querySelector('[data-wf-add]');
    if (wa) wa.addEventListener('click', () => { const f = view.querySelector('[data-wf-from]'), t = view.querySelector('[data-wf-to]');
      if (!f.value.trim() || !t.value.trim()) return toast('Нужно «было» и «стало»', true);
      ch.words.push({ from: f.value.trim(), to: t.value.trim() }); f.value = ''; t.value = ''; drawW(); showN(); });
    const res = view.querySelector('[data-res]');
    const showChk = r => { const c = r.check || {};
      res.innerHTML = (c.errors || []).length ? `<div class="note warnnote"><b>Правила не пускают:</b><ul>${c.errors.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>`
        : `<div class="note okn">Правила кадра в порядке${(c.warnings || []).length ? ' · предупреждений ' + c.warnings.length : ''}. Правок: ${r.changes || 0}.</div>`; };
    const post = async b => api('/api/shorts/episodes/' + encodeURIComponent(eid) + '/desk', { body: b });
    const cbtn = view.querySelector('[data-chk]');
    if (cbtn) cbtn.addEventListener('click', async () => { cbtn.disabled = true; try { showChk(await post({ ...body(), check_only: true })); } catch (e) { res.innerHTML = `<div class="note warnnote">${esc(e.message)}</div>`; } finally { cbtn.disabled = false; } });
    const gbtn = view.querySelector('[data-go]');
    if (gbtn) gbtn.addEventListener('click', async () => {
      if (!count()) return toast('Правок нет', true);
      if (!confirm(`Пересобрать ролик с правками (${count()})? Сервер монтажа соберёт его заново за 2–4 минуты, ссылка на превью останется та же.`)) return;
      gbtn.disabled = true;
      try { await post(body()); toast('Пересобираю — пришлю в бот'); route(); } catch (e) { res.innerHTML = `<div class="note warnnote">${esc(e.message)}</div>`; gbtn.disabled = false; }
    });
    const rbtn = view.querySelector('[data-rev]');
    if (rbtn) rbtn.addEventListener('click', async () => {
      if (!confirm('Вернуть ролик к первому варианту монтажа (как собрал КН3)? Правки стола уйдут.')) return;
      try { await post({ revert: true }); toast('Собираю как было'); route(); } catch (e) { toast(e.message, true); }
    });
  }

  async function pageDirections(view) {
    view.innerHTML = head('Направления', 'Рубрики и каналы: у каждого своя папка на Google Диске — кинул запись, дальше конвейер сам',
      `<a class="btn primary" href="#/directions/edit?new=1">${I.plus}Новое направление</a>`) + loading();
    let d;
    try { d = await api('/api/directions'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const list = d.directions || [];
    const cards = list.map(x => `<div class="card dir${x.enabled ? '' : ' off'}" style="--dc:${esc(x.accent_color || '#E53935')}" data-dir="${esc(x.id)}">
      <div class="dir-h"><div class="grow"><h3>${esc(x.name)}</h3>
        <div class="faint">${x.format === 'vertical' ? 'короткие новости, вертикаль 9:16' : esc(d.modes[x.mode] || x.mode)} · код ${esc(x.id)}</div></div>
        ${x.format === 'vertical' ? badge('9:16', 'info') : ''}${badge(x.enabled ? 'включено' : 'выключено', x.enabled ? 'ok' : '')}</div>
      <div class="dir-fold"><div class="dir-fold-h">${I.folder}<b>Папка для видео</b>
          ${x.folder_url ? `<a class="btn small${x.enabled ? ' primary' : ''}" href="${esc(x.folder_url)}" target="_blank" rel="noopener">${I.ext}Открыть папку</a>
            <button class="btn small icon" data-fcheck="${esc(x.id)}" title="Проверить папку ещё раз" aria-label="Проверить папку">${I.refresh}</button>` : ''}</div>
        <div class="fold-b" data-fold="${esc(x.id)}">${folderHTML(x, null)}</div></div>
      <div class="dir-sec"><div class="dir-sec-t">Что конвейер сделает с записью</div>${x.format === 'vertical'
        ? '<ul class="dir-does"><li>свой монтаж 9:16 (процессы КН1–КН4), длина ' + (x.v_seconds || 170) + ' с ± 5</li><li>шесть шаблонов кадра, субтитры не на лице, плашки сюжетов</li><li>монтаж длинных эту папку не смотрит</li></ul>'
        : doesHTML(x, d)}</div>
      <div class="dir-sec"><div class="dir-sec-t">Куда выйдет</div>${pubIcons(x, d)}</div>
      <div class="foot"><a class="btn small" href="${x.format === 'vertical' ? '#/shorts?tab=set' : '#/directions/edit?id=' + encodeURIComponent(x.id)}">${I.pencil}Изменить</a>
        ${x.episodes_30d ? `<a class="faint dir-n" href="#/episodes?dir=${encodeURIComponent(x.id)}">выпусков за 30 дней: ${x.episodes_30d}</a>` : ''}</div></div>`).join('');
    view.lastElementChild.outerHTML = (list.length ? `<div class="grid dirs">${cards}</div>`
      : `<div class="card"><div class="empty"><b>Направлений пока нет</b>Нажми «Новое направление» — выбери шаблон, и останется только название и папка</div></div>`) +
      `<div class="note" style="margin-top:16px">Как это работает: у каждого направления своя папка на Google Диске. Кинул туда видео — через пару минут монтаж его заберёт:
        вырежет паузы, поставит вставки и субтитры, нарежет шортсы, а превью придёт в Студию и в Telegram. Направление определяется папкой — больше ничего выбирать не надо.</div>`;
    const check = async (id, fresh) => {
      const box = view.querySelector(`[data-fold="${CSS.escape(id)}"]`);
      const x = list.find(r => r.id === id);
      if (!box || !x || !x.folder_url) return;
      box.innerHTML = folderHTML(x, null).replace('проверяю папку…', 'проверяю папку…').replace('направление выключено — папку монтаж не смотрит', 'проверяю папку…');
      let f;
      try { f = await api('/api/directions/' + encodeURIComponent(id) + '/folder' + (fresh ? '?fresh=1' : '')); }
      catch (e) { f = { ok: false, reason: 'error', error: e.message }; }
      box.innerHTML = folderHTML(x, f);
      box.querySelectorAll('[data-copy]').forEach(b => b.addEventListener('click', () => copyText(b.dataset.copy)));
    };
    list.filter(x => x.enabled && x.folder_url).forEach(x => check(x.id, false));
    view.querySelectorAll('[data-fcheck]').forEach(b => b.addEventListener('click', () => check(b.dataset.fcheck, true)));
  }

  // шаблоны нового направления (как шаблоны брендов у Opus Clip и проектов у Kitsu): выбрал — осталось название и папка
  const DIR_TPL = {
    explain: { t: 'Познавательное', d: 'История, наука, объяснения. Кидаешь запись — вставки (схемы, карты, архивные фото, сток) подберутся по речи.',
      v: { mode: 'free', inserts: ['diagram', 'map', 'wikimedia', 'stock', 'number', 'quote', 'card'], accent_color: '#4FC3F7', brand_color: '#0B1D3A',
        style_prompt: 'Объясняй сложное просто: аналогии из жизни, схемы, примеры. Опирайся на исследования и называй их. Тон спокойный, дружелюбный, без воды.' } },
    howto: { t: 'Автоматизация и уроки', d: 'Инструменты, нейросети, пошаговые разборы. Вставки — карточки, цифры, схемы, сток.',
      v: { mode: 'free', inserts: ['card', 'number', 'quote', 'diagram', 'stock'], accent_color: '#7CB342', brand_color: '#102015',
        style_prompt: 'Практично и по шагам: что делаем, зачем и что получится. Называй инструменты и цифры. Короткие фразы, без воды.' } },
    news: { t: 'Новости из источников', d: 'Сценарий из включённых источников → суфлёр → запись. Вставки — скриншоты статей, медиа, цитаты, карты.',
      v: { mode: 'sources', sources_on: true, inserts: ['screenshot', 'source_media', 'card', 'quote', 'number', 'map'], accent_color: '#E53935', brand_color: '#111111', delivery: 'opinion',
        style_prompt: 'Новости без сказок. В каждом сюжете: что произошло (только факты из источников, с цифрами) → почему это важно → короткий разбор. Ничего не выдумывать. Тон прямой и спокойный.' } },
    free: { t: 'Своё видео', d: 'Блог, влог, мысли вслух — без сценария. Монтаж вырежет паузы и дубли, поставит вставки и субтитры.',
      v: { mode: 'free', inserts: ['card', 'quote', 'number', 'map', 'stock', 'wikimedia'], accent_color: '#FFB300', brand_color: '#1A1408' } },
    blank: { t: 'С нуля', d: 'Все настройки вручную.', v: {} },
  };
  // код направления из названия: «Познавательное» → poznavatelnoe (латиница, для конвейера)
  const TR = { а: 'a', б: 'b', в: 'v', г: 'g', д: 'd', е: 'e', ё: 'e', ж: 'zh', з: 'z', и: 'i', й: 'y', к: 'k', л: 'l', м: 'm', н: 'n', о: 'o', п: 'p', р: 'r', с: 's',
    т: 't', у: 'u', ф: 'f', х: 'h', ц: 'c', ч: 'ch', ш: 'sh', щ: 'sch', ъ: '', ы: 'y', ь: '', э: 'e', ю: 'yu', я: 'ya', і: 'i', ї: 'yi', є: 'ye', ґ: 'g' };
  function slug(name, taken) {
    let x = String(name || '').toLowerCase().split('').map(c => TR[c] ?? c).join('').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 28);
    if (!/^[a-z]/.test(x)) x = 'd-' + x;
    x = x.replace(/-+$/, '') || 'dir';
    if (x.length < 2) x += '1';
    let out = x, n = 2;
    while ((taken || []).includes(out)) out = x.slice(0, 28) + '-' + n++;
    return out;
  }

  async function pageDirectionEdit(view, params) {
    const isNew = params.get('new') === '1';
    const tplKey = params.get('tpl') || '';
    view.innerHTML = head(isNew ? 'Новое направление' : 'Направление', isNew && !tplKey ? 'С чего начать? Шаблон заполнит настройки — останется название и папка' : '',
      `<a class="btn" href="#/directions">Назад</a>`) + loading();
    let d;
    try { d = await api('/api/directions'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const all = d.directions || [];
    if (isNew && !DIR_TPL[tplKey] && !params.get('copy')) {
      view.lastElementChild.outerHTML = `<div class="grid tpls">${Object.entries(DIR_TPL).map(([k, t]) => `<a class="card tpl${k === 'blank' ? ' quiet' : ''}"
        href="#/directions/edit?new=1&tpl=${k}" style="--dc:${esc(t.v.accent_color || 'var(--line)')}"><b>${esc(t.t)}</b><span>${esc(t.d)}</span></a>`).join('')}
        ${all.map(r => `<a class="card tpl quiet" href="#/directions/edit?new=1&copy=${encodeURIComponent(r.id)}" style="--dc:${esc(r.accent_color || 'var(--line)')}">
          <b>Как «${esc(r.name)}»</b><span>Скопировать все настройки этого направления, кроме папки.</span></a>`).join('')}</div>`;
      return;
    }
    let x = isNew ? null : all.find(r => r.id === params.get('id'));
    if (!isNew && !x) { view.lastElementChild.outerHTML = failBox('Нет такого направления'); return; }
    if (x && x.format === 'vertical') { location.hash = '#/shorts?tab=set'; return; }   // короткие новости настраиваются в своём разделе (18.12)
    const blank = { id: '', name: '', enabled: true, mode: 'free', language: 'ru', minutes: 15, words_per_min: 130, shorts: 3, sources_on: false,
      style_prompt: '', delivery: 'opinion', inserts: ['card', 'quote', 'number', 'map', 'stock', 'wikimedia'], stock_sources: [], cut_pauses: true, pause_cut_ms: 700,
      pause_keep_ms: 150, cut_retakes: true, host_on_camera: true, fx_sfx: true, fx_bleep: true, fx_zoom: true, fx_denoise: true,
      fx_speedup: true, fx_shorts_fit: true, fx_long_inserts: true, fx_cover: true, fx_cover_pick: true, fx_fb_thumb: true, fx_fb_intro: true, fx_smart_anchors: true, fx_clean_shots: false, fx_pip_docs: false, fx_pip_mix: false, fx_hidden_pauses: false, fx_script_align: false, fx_threads_hook: false, fx_audio_master: false, fx_day_thought: false, fx_len_test: false, fx_no_repeat: false, fx_open_event: false, fx_short_main: false, fx_open_fast: false, fx_title_first: false, fx_say_marks: false, fx_open_ab: false, fx_say_round: false, fx_ask: false, fx_first40: false, fx_shorts_out: false, fx_skip_story: false, fx_plan_py: false, fx_ear: false, fx_resume: true, fx_local_asr: false, fx_asr_reuse: true, fx_stinger_quiet: true, fx_review_reel: true, fx_insert_fix: true, fx_live_video: false, fx_media: false, fx_ins_look: false, fx_hop: false, fx_smart_sound: false, fx_scenes: false, fx_scene_dir: false, fx_short_inserts: false, fx_sub_fix: false, fx_factory_py: false, fx_script_py: false, fx_soft_cuts: true, fx_exit: false, fx_locator_map: false, fx_map_route: false, fx_live_media: false, fx_read_time: false, fx_smart_inserts: false, fx_own_opinion: false, fx_speech_report: false, fx_file_check: false, fx_smart_sources: false, fx_yt_captions: false, fx_ai_label: true, fx_anchor_order: true, fx_fast_redo: true, fx_precheck: false, fx_cold_open: false, fx_align: false, fx_max_host: false, fx_keyterms: false, fx_stinger: false, fx_doubts: false, fx_voice_opinion: false, fx_stinger_gap: false, fx_live: true, fx_tidy: true, fx_multicam: false, fx_keyguard: false, fx_memory: false, fx_echelon: false, fx_cover_rotation: false, fx_cover_v2: false, fx_corner: false, fx_yt_deep: false, fx_month_stats: false, fx_alerts: false, fx_pulse: false, fx_early_stats: false, fx_retake_window: true, fx_chunk_by_cuts: true, fx_short_chunks: true, fx_render_par: true, fx_auto_report: false, fx_retention_plus: false, fx_video_review: false, fx_comments: false, fx_tg_stats: false, publish_youtube: false, youtube_privacy: 'private', publish_facebook: false, publish_threads: false, publish_instagram: false, publish_telegram: false,
      brand_color: '#111111', accent_color: '#E53935',
      logo_url: '', drive_folder_id: '', folder_url: '' };
    const sw = (k, on, off) => `<label class="switch${off ? ' off' : ''}"><input type="checkbox" data-k="${k}" ${on ? 'checked' : ''}${off ? ' disabled' : ''}><i></i></label>`;
    const cn = (x && (d.connected_by || {})[x.id]) || (isNew ? {} : d.connected || {});   // подключения — у каждого направления свои (04.12)
    const row = (label, inner, hint) => `<div class="df"><div class="df-l">${label}${hint ? `<div class="faint">${hint}</div>` : ''}</div><div class="df-i">${inner}</div></div>`;
    const sel = (k, opts, v) => `<select class="input" data-k="${k}">${Object.entries(opts).map(([o, t]) => `<option value="${o}"${o === v ? ' selected' : ''}>${esc(t)}</option>`).join('')}</select>`;
    const num = (k, v, min, max, step = 1) => `<input class="input df-num" type="number" data-k="${k}" value="${v}" min="${min}" max="${max}" step="${step}">`;
    const txt = (k, v, ph = '') => `<input class="input" data-k="${k}" value="${esc(v || '')}" placeholder="${esc(ph)}">`;
    const checks = (k, opts, vals) => `<div class="df-checks">${Object.entries(opts).map(([o, t]) =>
      `<label class="chk"><input type="checkbox" data-list="${k}" value="${o}"${vals.includes(o) ? ' checked' : ''}><span>${esc(t)}</span></label>`).join('')}</div>`;
    // папка — главное у направления: кинул туда запись, дальше конвейер сам. У нового направления — сразу под названием
    const folderRow = v => row('Папка на Google Диске', txt('drive_folder_id', v.folder_url || v.drive_folder_id, 'ссылка на папку, куда кидаешь записи') +
      (v.folder_url ? ` <a class="btn small" href="${esc(v.folder_url)}" target="_blank" rel="noopener">${I.ext}Открыть</a>` : ''),
      'монтаж проверяет её каждые 2 минуты. Удобнее всего создать её внутри папки, которую монтаж уже видит, — доступ перейдёт сам');
    const form = (v) => `
      <div class="card"><div class="card-h"><h2>Основное</h2></div><div class="card-b">
        ${row('Название', txt('name', v.name, 'как назвать рубрику или канал'))}
        ${isNew ? folderRow(v) + row('Код', `<input class="input" id="dnid" placeholder="например blog" maxlength="31">`, 'сам получается из названия; латиницей, без пробелов — по нему конвейер узнаёт направление') +
          row('Взять настройки из', `<select class="input" id="dcopy"><option value="">— с нуля —</option>${all.map(r => `<option value="${esc(r.id)}"${r.id === v._copy ? ' selected' : ''}>${esc(r.name)}</option>`).join('')}</select>`) : ''}
        ${row('Включено', sw('enabled', v.enabled), 'выключенное направление конвейер не трогает: папку не смотрит, выпуски не делает')}
        ${row('Режим', sel('mode', d.modes, v.mode), 'новости — из источников; тема — по запросу боту; своё видео — кидаешь запись без сценария, вставки подберутся по речи')}
        ${row('Язык', sel('language', d.langs, v.language))}
      </div></div>
      <div class="card"><div class="card-h"><h2>Сценарий</h2></div><div class="card-b">
        ${row('Длительность, мин', num('minutes', v.minutes, 1, 90))}
        ${row('Темп чтения, слов в минуту', num('words_per_min', v.words_per_min, 60, 250, 5), 'по нему считается длина текста и скорость суфлёра')}
        ${row('Шортсов', num('shorts', v.shorts, 0, 5))}
        ${row('Собирать новости из источников', sw('sources_on', v.sources_on), 'для режима «Новости из источников»')}
        ${row('Умный отбор источников', sw('fx_smart_sources', v.fx_smart_sources === true), 'перед выбором сюжетов одинаковые новости склеиваются в одну строку («пишут ещё 7: …» — сразу видно, что важно), у каждой группы источников гарантированное место в списке, материалов до 1200 вместо 600. Код, без Claude. Выключи — как раньше')}
        ${row('Подача', sel('delivery', d.delivery || { opinion: 'Новости с моим мнением', facts: 'Только новости, без мнения' }, v.delivery || 'opinion'),
          'для новостей. С мнением — после фактов разбор и вывод ведущего, как у Наки. Только новости — факты и почему это важно, без оценок. Действует на новые сценарии')}
        ${row('Мнение голосом', sw('fx_voice_opinion', v.fx_voice_opinion === true), 'прочитал тему — отправь боту голосовое со своим мнением: расшифровка встанет в суфлёр на место мнения этой темы (по порядку тем). Заменить — ответь голосовым на сообщение бота об этой теме. Обнови суфлёр, чтобы увидеть. Нет голосового — тезисы, как раньше')}
        ${row('Мнение своими словами', sw('fx_own_opinion', v.fx_own_opinion === true), 'сценарий без «Мой разбор» и «Почему это важно» вслух, переходы и даты — как в разговоре. Мнение — 3–4 тезиса в конце сюжета: в суфлёре другим цветом, говоришь своими словами; монтаж не считает это ошибкой. Выключи — мнение снова сплошным текстом, как раньше')}
        ${row('Разбор речи', sw('fx_speech_report', v.fx_speech_report === true), 'после монтажа код (без Claude) сравнивает запись со сценарием: точность фактов и цифр, своих слов в мнении, дубли на минуту — Статистика → Разбор речи. Обороты, которые ты сам добавляешь и которые всегда пропускаешь, сами идут в промпт сценария')}
        ${row('Стиль', `<textarea class="input df-area" data-k="style_prompt" rows="5" placeholder="Как писать: тон, структура, чего избегать">${esc(v.style_prompt || '')}</textarea>`, 'это читает сценарист (Claude) перед каждым текстом')}
      </div></div>
      <div class="card"><div class="card-h"><h2>Вставки</h2></div><div class="card-b">
        ${row('Бриф для вставок', `<textarea class="input df-area" data-k="insert_brief" rows="4" placeholder="О чём эти видео и какие вставки нужны. Например: ролики про автоматизацию и рекламу — делай схемы воронок, скриншоты интерфейсов, графики результатов; без мемов и котиков">${esc(v.insert_brief || '')}</textarea>`, 'главная подсказка монтажу для видео без сценария: по ней он выбирает темы и типы вставок. Пусто — берёт только из твоей речи')}
        ${row('Какие можно', checks('inserts', d.kinds, v.inserts), 'скриншоты и медиа из источника бывают только в новостях')}
        ${row('Откуда брать сток', checks('stock_sources', STOCK_T, v.stock_sources), 'ничего не выбрано — Pixabay и Coverr')}
      </div></div>
      <div class="card"><div class="card-h"><h2>Монтаж</h2></div><div class="card-b">
        ${row('Вырезать паузы', sw('cut_pauses', v.cut_pauses))}
        ${row('Паузы длиннее, мс', num('pause_cut_ms', v.pause_cut_ms, 200, 3000, 50), '700 — обычный темп; меньше — динамичнее')}
        ${row('Оставлять от паузы, мс', num('pause_keep_ms', v.pause_keep_ms, 0, 1000, 50), 'чтобы речь не слипалась')}
        ${row('Убирать дубли', sw('cut_retakes', v.cut_retakes), 'если фразу прочитал два раза — останется последняя')}
        ${row('Дубли: перечитка до 5 предложений', sw('fx_retake_window', v.fx_retake_window !== false), 'начал заново не одну фразу, а 2–5 предыдущих (хоть после обрывка или постороннего куска) — всё от первого прочтения до повтора вырезается, остаётся последний дубль. Названия латиницей и кириллицей («Kyiv Independent» и «Киев Индепендент») — одно. Выключи — дубли ищутся по-старому')}
        ${row('Дубли по сценарию', sw('fx_script_align', v.fx_script_align === true), 'вся речь сверяется со сценарием слово в слово: вернулся назад и прочитал заново — это дубль, остаётся последний полный заход. Дополняет прежний поиск (его вырезы остаются), находит пропавшие главы. Неуверенное не режет, а показывает в нарезке. Выключи — как раньше')}
        ${row('Запинки внутри слова (по звуку)', sw('fx_hidden_pauses', v.fx_hidden_pauses === true), 'расшифровка прячет запинку и паузу в одном растянутом слове («пригородной» 4,5 с) — монтаж ищет тишину по самому звуку: паузу внутри слова вырезает; если после неё ты начал фразу заново («Днепр… Днепр»), остаётся второй заход; повторы подряд сравнивает по корням («говорит / говорил ещё в сентябре»)')}
        ${row('Точные слова (GigaAM на сервере)', sw('fx_local_asr', v.fx_local_asr === true), 'второй распознаватель на сервере монтажа, бесплатно, параллельно AssemblyAI: где AssemblyAI растянул слово на 4–5 с («Главное», «пригородной»), монтаж видит, что там на самом деле — второй заход, обрыв, повтор, паузу — и режет по словам, а не угадывает по тишине. Остальные слова — от AssemblyAI. Сбой или дольше 7 минут — как без него. В превью — строка «🎯 Точные слова».')}
        ${row('Расшифровка у прошлого номера', sw('fx_asr_reuse', v.fx_asr_reuse !== false), '«Пересобрать» той же записи не расшифровывает её заново: слова те же — вырезы те же, кроме правки, и монтаж берёт готовые куски (минуты вместо 20–40). Выключено — каждый раз новая расшифровка, как раньше.')}
        ${row('Звук: −14 LUFS без хрипа', sw('fx_audio_master', v.fx_audio_master === true), 'после сборки сервер ещё раз слушает весь ролик (голос, звуки монтажа, «Радар»), выравнивает громкость до −14 LUFS, как у YouTube, и ставит потолок пикам −1 dBTP — без хрипа на громких местах. Видео не пережимается, +1–2 минуты к монтажу. Не вышло — звук как раньше. Выключи — как раньше')}
        ${row('План монтажа в коде', sw('fx_plan_py', v.fx_plan_py === true), 'что вырезать и куда поставить вставки, решает сервер монтажа, а не n8n. Правила те же, один к одному. Выключено — монтаж идёт по плану n8n, а сервер считает рядом и сверяет: 5 записей подряд совпали — Студия включит сама и напишет в Telegram. Включено, а сервер не ответил — план посчитает n8n')}
        ${row('Слух: склейки и оговорки по звуку', sw('fx_ear', v.fx_ear === true), 'до сборки сервер прослушивает каждую склейку дубля и каждую оговорку и сверяет со сценарием. Чистая склейка в нарезку не идёт; оговорка в одно-два слова («должны рас… должна рассмотреть») вырезается, если с вырезом слышен ровно текст сценария; вырезанное по ошибке возвращается. Любое сомнение — не режет, а показывает тебе. +1 минута к монтажу. Не вышло или выключено — как раньше.')}
        ${row('Сбой повторяет один шаг', sw('fx_resume', v.fx_resume !== false), 'монтаж споткнулся (связь, перезапуск сервера, внешний сервис) — продолжается сам с того же места и под тем же номером: запись, звук, расшифровка и собранные куски заново не делаются. До 3 раз; дело в самой записи или повтор не помог — «Ошибка» и сообщение. Выключено — как раньше: одна пересборка под новым номером')}
        ${row('Тишина под «Радаром»', sw('fx_stinger_quiet', v.fx_stinger_quiet !== false), 'под заставкой «Радар» на паузе и под заставкой в начале микрофон молчит — слышно только саму заставку, без шорохов и движений. Речь не трогается. Выключено — как раньше.')}
        ${row('Нарезка мест для проверки', sw('fx_review_reel', v.fx_review_reel !== false), 'к превью — короткий ролик из мест, где монтаж не уверен: стыки вырезанных дублей и запинок, вставки под вопросом, мат. 1–3 минуты вместо всего выпуска. Выключено — без нарезки.')}
        ${row('Ремонт вставок до записи', sw('fx_insert_fix', v.fx_insert_fix !== false), 'вставка не сделалась или проверка до записи её убрала (на фото не тот человек) — Студия сама чинит её до записи: скрин ещё раз, фото Wikimedia — поиск с повторами, вместо «не того» фото — скрин самой статьи. Итог — в Telegram. Выключено — такие места остаются без вставки.')}
        ${row('Ведущий в кадре', sw('host_on_camera', v.host_on_camera !== false), 'ты сам в кадре — тогда во время вставок тебя видно в уголке. Выключи для записи экрана или закадрового голоса: вставки будут на весь экран, без тебя в углу')}
        ${row('Звуки монтажа', sw('fx_sfx', v.fx_sfx !== false), 'тихие «вжух» на вставках, «поп» на надписях, щелчки и колокольчик в плашке подписки')}
        ${row('Запикивать мат', sw('fx_bleep', v.fx_bleep !== false), 'писк вместо слова, в субтитрах — звёздочки')}
        ${row('Наезды', sw('fx_zoom', v.fx_zoom !== false), 'запись экрана — плавно к месту, где печатаешь и кликаешь; камера — смена плана на склейках')}
        ${row('Чистка голоса', sw('fx_denoise', v.fx_denoise !== false), 'мягкий шумодав: меньше гула и ровного фонового шума')}
        ${row('Ускорять ожидание ×3', sw('fx_speedup', v.fx_speedup !== false), 'только запись экрана: где молчишь дольше 2 секунд, кусок не вырезается, а идёт в 3 раза быстрее с пометкой «×3»')}
        ${row('Источники подольше', sw('fx_long_inserts', v.fx_long_inserts !== false), 'фото и скрины из источников держатся 8–9 секунд, цитаты и карты — 9; если фраза о них длиннее — до её конца (до 12–15 с). Выключи — будет как раньше: 5–6 секунд')}
        ${row('Вставки по смыслу речи', sw('fx_smart_anchors', v.fx_smart_anchors !== false), 'числа словами в сценарии и цифрами в записи — одно и то же; если фразу сценария сказал своими словами, надпись (крупное слово, цифра, имя, место) встанет туда, где ты её произносишь. Выключи — вставки ищутся только по фразе сценария')}
        ${row('Чистые скрины', sw('fx_clean_shots', v.fx_clean_shots === true), 'пост Telegram — только сам пост, без пустых полей; статья — кадр вокруг выделенной фразы; без подписи «Скриншот · снято …». Выключи — как раньше: страница целиком')}
        ${row('Ведущий в окошке на документах', sw('fx_pip_docs', v.fx_pip_docs === true), 'скрин, пост и цитата — на весь кадр, ты в углу; кадры с места — без окошка. Выключи — скрин карточкой по центру без тебя')}
        ${row('Ведущий крупно, вставка в углу', sw('fx_corner', v.fx_corner === true), 'как у Наки (18.12): каждое 2-е фото и скрин статьи — маленькой карточкой справа сверху, ты на весь кадр. Видео, карты и графика — как было. Выключи — фото и скрины крупно, как раньше')}
        ${row('Ведущий в окошке 60/40', sw('fx_pip_mix', v.fx_pip_mix === true), 'по порядку в ролике: 3 вставки из 5 — ты в окошке в углу поверх вставки, 2 из 5 — вставка на весь кадр. Выключи — окошко по типу вставки, как раньше')}
        ${row('Мягкие склейки', sw('fx_soft_cuts', v.fx_soft_cuts !== false), 'на каждой склейке звук плавно уходит и возвращается за доли секунды — без щелчка и обрыва')}
        ${row('Уход вставки', sw('fx_exit', v.fx_exit === true), 'карточка уезжает вниз, тихий «вжух», когда после вставки снова ты. Выключи — просто гаснет')}
        ${row('Карта-локатор', sw('fx_locator_map', v.fx_locator_map === true), 'настоящая карта: наезд на место, сверху область, крупно название, снизу страна. Координаты пишет сценарист — внешние сервисы не нужны. Выключи — просто название места')}
        ${row('Карта удара с расстоянием', sw('fx_map_route', v.fx_map_route === true), 'удар или атака: линия от места пуска (если известно; иначе от Киева — для целей вне Украины) до цели и «≈ 990 км от Киева». Выключи — обычная карта с наездом')}
        ${row('Новый вид вставок', sw('fx_ins_look', v.fx_ins_look === true), 'окошко с тобой в углу — лицо крупнее, скруглённые края, плавно въезжает; скрин статьи всегда крупно, чтобы его можно было прочитать; когда речь о человеке — карточка «кто это»: фото, должность, одна строка о нём. Выключи — как раньше')}
        ${row('Вставки в шортсах', sw('fx_short_inserts', v.fx_short_inserts === true), 'в шортсах из длинного выпуска — те же фото, видео, карты, цифры и цитаты, что и в нём: вставка сверху, ты снизу; цитата и цифра — карточкой на весь экран. Лицо по центру, субтитры прежние. Выключи — только ты и субтитры')}
        ${row('Субтитры по сценарию', sw('fx_sub_fix', v.fx_sub_fix === true), 'имена, названия и числа на экране — как в сценарии: «The Insider», а не «Зейнсайд», «37 спасателей», а не «три темспасателей». Меняется только текст, который звучит так же; сказал по-своему — в субтитрах то, что сказано. Выключи — субтитры прямо из расшифровки')}
        ${row('Фабрика вставок в Студии', sw('fx_factory_py', v.fx_factory_py === true), 'файлы вставок делает код Студии, а не процесс n8n: сбой повторяет одну вставку, а не всё сразу. Вид и порядок — те же. Не вышло или выключено — делает n8n, как раньше')}
        ${row('Сценарий пишет Студия', sw('fx_script_py', v.fx_script_py === true), 'отбор новостей, чтение статей и сценарий делает код Студии, а не процесс n8n: те же правила, тот же Claude, тот же результат в боте. Сбой, выпуск по теме или выключено — пишет n8n, как раньше')}
        ${row('Живое видео', sw('fx_live_video', v.fx_live_video === true), '3 видео на выпуск, по 8–15 секунд под твой голос, в углу — источник. После вставок Студия сама ищет видео событий в каналах и в твоей ленте, Claude смотрит кадры и берёт самые сильные из разных сюжетов. Один и тот же ролик второй раз не ставит. Кровь и чужой город — нет. Не нашлось — остаётся фото. Короткий берёт те же видео. ≈ 8 центов на выпуск, итог — в Telegram')}
        ${row('Медиатека: паспорта и люди', sw('fx_media', v.fx_media === true), 'у каждого фото и видео записано, что на нём, кто и откуда — само, подтверждать ничего не надо. Фото уже стояло в прошлом выпуске — вместо него скрин статьи. Долго говоришь один — на экране новые фото той же новости, а не то же самое второй раз. У пропагандиста в подписи — метка')}
        ${row('Больше живых кадров', sw('fx_live_media', v.fx_live_media === true), 'сценарист ставит на каждый сюжет 2+ настоящих фото или видео из источников, видео — в первую очередь; из поста Telegram сначала пробуем скачать видео, не вышло — фото. Выключи — как раньше: фото источника хотя бы раз на сюжет')}
        ${row('Длина по времени чтения', sw('fx_read_time', v.fx_read_time === true), 'скрины, посты и цитаты держатся, пока их можно прочитать (10–16 с), фото — 8–12 с')}
        ${row('Вставки по смыслу', sw('fx_smart_inserts', v.fx_smart_inserts === true), 'сценарист: цитаты по-русски с пометкой «перевод», посты каналов карточкой, у каждой вставки роль, архивное фото человека — только с подписью имени, карта — только где место названо')}
        ${row('Проверка файла', sw('fx_file_check', v.fx_file_check === true), 'после сборки FFmpeg проверяет готовый ролик: есть ли звук и картинка, длина, чёрный и замёрзший кадр, тишина, громкость. Серьёзное — выпуск не уйдёт по расписанию, причина придёт в Telegram; мелочи — «проверь». Около минуты на 30 минут видео')}
        ${row('Заставка «Радар»', sw('fx_stinger', v.fx_stinger === true), 'в начале выпуска — «Радар» с названием выпуска; между темами и после холодного открытия — «Радар», где ты помолчал 2–3 секунды. Паузы нет — перехода нет, речь не режется')}
        ${row('«Радар» без паузы', sw('fx_stinger_gap', v.fx_stinger_gap === true), 'не помолчал перед новой темой — монтаж сам вклеит 1,7 с с «Радаром» на границе темы: речь не режется и не накрывается, ролик чуть длиннее. Выключи — «Радар» только там, где ты сделал паузу')}
        ${row('«Перелёт» вместо «Радара»', sw('fx_hop', v.fx_hop === true), 'тема закрывается в точку на карте, камера летит над планетой к месту следующей темы — на ней номер и заголовок — и кадр открывается из этой точки. Место Студия находит сама в заголовке и тексте; нет места — видна вся планета. Работает там, где стоит «Радар»: два переключателя выше должны быть включены. Не нарисовалось или выключено — «Радар». Монтаж дольше на 2–4 минуты')}
        ${row('Умный звук', sw('fx_smart_sound', v.fx_smart_sound === true), 'монтаж слышит, говоришь ты или молчишь: под словами звук переходов и вставок уходит под голос (тише и без середины, где живут согласные), в паузе между темами поднимается почти до громкости голоса. Уходит заранее, до первого слова. Не посчиталось или выключено — громкость ровная, как раньше')}
        ${row('Сцены по словам', sw('fx_scenes', v.fx_scenes === true), 'карта, цифра, цитата и выноска с числом — живой сценой на весь экран, и всё в ней происходит на твоих словах: сказал «Киев» — камера долетела до Киева, «165 сбиты» — число досчитало. Фото, видео и скрины из источников остаются. Не нарисовалась — на месте прежняя карточка')}
        ${row('Режиссёр сцен', sw('fx_scene_dir', v.fx_scene_dir === true), 'сценарий готов — Студия сама читает его и ставит до шести живых сцен, сначала в первый сюжет: хроника, схема, сравнение, проценты, точки на карте; на «Дальше в выпуске» — картинки будущих тем. Данные — только из текста, слова не меняются; каждая сцена проверяется до записи. Один запрос Claude, около 5 центов. Нужны «Сцены по словам»')}
        ${row('Ноутбук + телефон', sw('fx_multicam', v.fx_multicam === true), 'запись экрана ноутбука и запись экрана телефона — в одном ролике. Кидай обе в одну подпапку выпуска на Диске (папки на «_» не берутся): сервер сам совместит их по звуку (хлопок, голос), телефон покажет как есть — сбоку, а на «смотрим на телефон» — крупно в центре, ноутбук под ним размоется. Одна запись в подпапке — ждёт телефон 30 минут, потом собирает без него. Выключи — подпапки не смотрим, только файлы в самой папке')}
        ${v.id === 'avtomatizaciya-i-uroki' ? row('Ролики с телефона', sw('fx_avto', v.fx_avto === true), 'Студия раз в минуту смотрит папку «Автоматизация — ролики»: положил видео с одного или двух телефонов — через несколько минут готовый ролик на странице «Автоматизация», сообщение — в бот. Публикуешь сам, кнопкой. Выключено — папку никто не смотрит, «Ноутбук + телефон» работает как раньше') : ''}
        ${row('Замазывать ключи', sw('fx_keyguard', v.fx_keyguard === true), 'запись экрана ноутбука: сервер читает текст на кадрах (Tesseract, бесплатно) и замазывает мозаикой то, что похоже на ключи и токены — sk-…, ghp_…, AIza…, токен бота, JWT, «Bearer …», длинные случайные строки. Номера рекламных кабинетов и ссылки не трогает. Запись телефона не трогает. Нашёл — пишет в «Ходе выпуска», проверь превью глазами. Лучше всё равно снимать с демо-аккаунтами')}
        ${row('Уборка после публикации', sw('fx_tidy', v.fx_tidy !== false), 'выпуск опубликован — сервер сам убирает запись (4K, лёгкая копия, звук) и куски пересборки, а заменённые пересборки той же записи — целиком: ~10 ГБ освобождаются сразу, а не через 7 дней. Готовое видео, версия для Facebook и шортсы остаются 7 дней. Google Диск не трогается. Выключи — запись убирается только у опубликованного выпуска, остальное — через 7 дней')}
        ${row('Ход выпуска в Студии', sw('fx_live', v.fx_live !== false), 'сверху Студии и в «Выпусках» видно, что сервер делает с выпуском прямо сейчас: скачивание с Диска и лёгкая копия (проценты, скорость), расшифровка, монтаж по кускам, шортсы, проверка кадров; у сценария — сколько вставок готово и проверено до записи. Сбой — сразу, с подсказкой и «Пересобрать». Только показывает, монтаж не трогает. Выключи — выпуски направления там не показываются')}
        ${row('Экран сомнительных вставок', sw('fx_doubts', v.fx_doubts === true), 'в готовом выпуске сверху — только вставки, которые стоит посмотреть: место под вопросом (фразу сказал не слово в слово) и сомнение проверки кадров. У каждой — причина, «Посмотреть место» (видео с этого места), «Норм» или правка, пересборка одна на все. Выключи — все вставки в монтажном столе, как раньше')}
        ${row('Словарь названий', sw('fx_keyterms', v.fx_keyterms === true), 'имена, города, каналы и издания из сценария уходят в расшифровку — она пишет их правильно (The Moscow Times, а не «Замосковтайм»), и в субтитрах тоже')}
        ${row('Не дольше 30 с в кадре', sw('fx_max_host', v.fx_max_host === true), 'где ты больше 30 секунд без вставок, монтаж ставит на 6 с фото, видео или карту этой же темы, а тебя — в окошко в углу. Нет картинок у темы — остаёшься в кадре')}
        ${row('Сквозное выравнивание', sw('fx_align', v.fx_align === true), 'весь сценарий и вся речь выстраиваются слово в слово по порядку: вставка встаёт по соседним словам, а не по похожей фразе; сказал своими словами — встаёт между прочитанными соседями с пометкой «проверь». Выключи — поиск фраз по одной, как раньше')}
        ${row('Пропустил сюжет — без его вставок', sw('fx_skip_story', v.fx_skip_story === true), 'не прочитал сюжет или его конец — монтаж не ставит его фото и цифры поверх чужих слов, номера сюжетов на заставках идут подряд, а «Память выпусков» не считает его рассказанным. Прочитано всё — монтаж как был. Нужно «Сквозное выравнивание»')}
        ${row('Вставки по месту в тексте', sw('fx_anchor_order', v.fx_anchor_order !== false), 'фразу для вставки монтаж ищет рядом с прошлой вставкой (до ~4 минут речи) и там, где она стоит по тексту сценария. Если расшифровка записала слово иначе, пропадает одна вставка, а не все после неё. Выключил — как раньше')}
        ${row('Память выпусков', sw('fx_memory', v.fx_memory === true), 'новости не повторяются: отбор сравнивает свежее с тремя прошлыми выпусками. Нового нет — повтор, уходит вниз; есть новое — коротко в главу «Коротко о вчерашнем»; тема два выпуска подряд в главных — не открывает выпуск и не идёт на обложку. Материалы — с прошлого выпуска (−2 ч запаса, 12–48 ч). Перед сценарием бот пишет, что и почему ушло в повтор; /держи Саров — тема остаётся главной. Код, без Claude')}
        ${row('Второй эшелон', sw('fx_echelon', v.fx_echelon === true), 'когда свежего мало: «Резонанс Украины» (только с подтверждением), «Обещали — проверили», «Фейк дня», «Цифра дня»; и в конце выпуска 1,5–2 минуты «Что несут Z-каналы» — дословные цитаты из группы «Пропаганда для разбора» → факт → ирония. Отбор — тем же вызовом Haiku')}
        ${row('Подача: мысль дня и заголовок-формула', sw('fx_day_thought', v.fx_day_thought === true), 'одна мысль выпуска — во вступлении и последней фразой итога; в 2–3 главных сюжетах мнение отвечает на вопрос, который поднял сам сюжет; заголовок YouTube — факт с цифрой → что касается зрителя → неожиданное (первая часть — о главном сюжете, как обложка); сюжеты одной темы подряд под рубрикой («Мобилизация и законы», «Удары по России», «Россия изнутри»), мелочь — главой «Коротко». Выключи — как раньше')}
        ${row('Тест длины: ≈ 12 мин через выпуск', sw('fx_len_test', v.fx_len_test === true), 'выпуски по очереди: короткий (готовый ролик около 12 минут: 5–6 главных глав + «Коротко», только свежее за сутки) и обычный; первый — короткий. В «Сценарий готов» строка 🧪 скажет, какой сегодня. Студия сама отмечает выпуски в эксперименте «Длина» и сравнивает просмотры, досмотр и минуты просмотра. Выключи — все выпуски обычные')}
        ${row('Без повторов и воды', sw('fx_no_repeat', v.fx_no_repeat === true), 'одно событие — одна глава, факт звучит один раз, без «почему это важно» в каждом сюжете и пустых связок; итог — 2–3 фразы. Текст короче примерно на пятую часть, ролик — 18–23 минуты. Выключено — как сейчас. Разбор и образец — docs/ПОВТОРЫ_В_СЦЕНАРИИ.md; решение — после Нового года')}
        ${row('Открывать событием', sw('fx_open_event', v.fx_open_event === true), 'первый сюжет, обложка и начало заголовка — событие, после которого что-то меняется (сделка, обмен, новое оружие, удар по мосту); сводка ударов за сутки — второй, целиком. Большая беда, о которой говорят все, остаётся первой. В декабре событие в начале собирало в разы больше просмотров')}
        ${row('Сразу первая новость', sw('fx_open_fast', v.fx_open_fast === true), 'без перечисления тем в начале (29.12): факт — и сразу первый сюжет, остальные темы ведущий называет одной фразой после него. Раньше список тем звучал с 10-й по 40-ю секунду, и за эти полминуты уходили 24 зрителя из 100. Работает поверх «Холодного открытия»; заставки после вступления тоже нет')}
        ${row('Заголовок — из трёх первых новостей', sw('fx_title_first', v.fx_title_first === true), 'в заголовок и на обложку идёт только то, что звучит в трёх первых сюжетах; третий — про самого зрителя (бронь, отсрочки, выплаты, законы), если сегодня есть такая новость. Раньше вторая и третья темы заголовка начинались на шестой минуте, до них доходили 19 зрителей из 100')}
        ${row('Начало по образцу А / Б', sw('fx_open_ab', v.fx_open_ab === true), 'первые 40 секунд — по образцу: А «факт, который не сходится» или Б «вопрос, который задаёт зритель», по пять выпусков, и по кругу. Какой сегодня — написано в «Сценарий готов». Названия первой новости в суфлёре нет: выпуск начинается с первой фразы. Раньше название звучало дважды подряд, и за первые 13 секунд уходили 18 зрителей из 100. Работает поверх «Сразу первая новость»')}
        ${row('Дробные числа — круглыми', sw('fx_say_round', v.fx_say_round === true), 'в суфлёре вместо «127,2 %» — «больше 127 процентов»; точное число остаётся на экране')}
        ${row('Вопрос зрителю', sw('fx_ask', v.fx_ask === true), 'один вопрос из жизни после новости про самого зрителя: он стоит последним тезисом в суфлёре, а когда выпуск откроется, Студия пишет его первым комментарием на YouTube')}
        ${row('Картинка с первой секунды', sw('fx_first40', v.fx_first40 === true), 'первая картинка встаёт сразу, дальше в первые 40 секунд ты один в кадре не дольше 10 секунд. Заставки и трёх секунд тишины в начале нет: голос звучит сразу. «Перелёт» между темами остаётся')}
        ${row('Первый шортс — о главной новости', sw('fx_short_main', v.fx_short_main === true), 'из трёх шортсов, вырезанных из длинного выпуска, первый — всегда факты главной новости; два других Claude выбирает как раньше: самые сильные куски, хотя бы один — твоё мнение. Тест на 20 выпусков с 30.12: «Что заходит» сравнивает его с двумя другими')}
        ${row('Ударения у трудных имён', sw('fx_say_marks', v.fx_say_marks === true), 'в суфлёре у иностранных и редких имён, городов и названий стоит знак ударения. Claude ставит его, пока сценарий ждёт запись, и только там, где два его ответа сошлись; в самом сценарии, субтитрах и вставках знаков нет. Знак неверный — напиши Claude в чате, он поправит, и слово запомнится')}
        ${row('Холодное открытие', sw('fx_cold_open', v.fx_cold_open === true), 'сценарий начинается с 15–30 секунд самого сильного (сразу живой кадр) и обещания «сегодня: …», потом первая тема; темы — по важности, а не по странам')}
        ${row('Проверка вставок до записи', sw('fx_precheck', v.fx_precheck === true), 'сразу после сценария Claude смотрит фото, видео и скрины: брак убирается до записи, бот пишет, что убрал (можно переделать). После сборки ролик сам не пересобирается — сомнительные места показываются в превью')}
        ${row('Пересборка по кускам', sw('fx_fast_redo', v.fx_fast_redo !== false), 'после проверки кадров и правок на монтажном столе заново собираются только изменённые куски по ~4 минуты, остальные и шортсы берутся готовыми. Выключил — пересобирается весь ролик, как раньше')}
        ${row('Куски по склейкам записи', sw('fx_chunk_by_cuts', v.fx_chunk_by_cuts !== false), 'работает вместе с «Пересборкой по кускам»: куски режутся по месту в записи, а не в готовом ролике. Вырезал или поправил что-то в начале — пересобирается один кусок за несколько минут, а не весь ролик. «Пересобрать» берёт готовые куски и шортсы прошлого номера с той же записью. Выключи — куски как раньше')}
        ${row('Куски по 2 минуты', sw('fx_short_chunks', v.fx_short_chunks !== false), 'ролик собирается кусками по 2 минуты записи, а не по 4: правка на монтажном столе пересобирает кусок вдвое короче — пересборка быстрее примерно на минуту; первый монтаж — почти так же по времени. Выключил — куски по 4 минуты, как раньше')}
        ${row('Быстрая сборка', sw('fx_render_par', v.fx_render_par !== false), 'сервер собирает по два куска сразу, звук сводит рядом с картинкой, а готовый файл проверяет, пока режутся шортсы. Ролик получается тот же, только раньше. Не хватило памяти — сам переходит на сборку по одному. Выключи — всё по очереди, как раньше')}
        ${row('Шортсы: экран целиком', sw('fx_shorts_fit', v.fx_shorts_fit !== false), 'только запись экрана: в шортсе экран целиком сверху, субтитры снизу; камера — как раньше')}
      </div></div>
      <div class="card"><div class="card-h"><h2>Публикация</h2></div><div class="card-b">
        ${row('YouTube', sw('publish_youtube', v.publish_youtube), 'выпуск и шортсы')}
        ${row('Обложка выпуска', sw('fx_cover', v.fx_cover !== false), 'после монтажа Студия рисует обложку: фото из источников и две строки крупного текста; на YouTube ставится сама. Выключи — YouTube возьмёт свой кадр')}
        ${row('Обложка в Facebook', sw('fx_fb_thumb', v.fx_fb_thumb !== false), 'Facebook показывает у видео первый кадр (у нас — красная или тёмная заставка). Студия загружает видео сразу с обложкой выпуска. Уже вышедшим видео Facebook обложку через программу не меняет. Выключи — первый кадр')}
        ${row('Facebook: обложка первым кадром', sw('fx_fb_intro', v.fx_fb_intro !== false), 'в Facebook уходит версия ролика, где первая секунда — обложка: превью у Reels Facebook берёт с первого кадра. Ролик не пережимается, +2–4 минуты к загрузке. Выключи — ролик как на YouTube')}
        ${row('Статистика YouTube: CTR, удержание, трафик', sw('fx_yt_deep', v.fx_yt_deep === true), 'раз в сутки n8n «К8-Р» берёт у YouTube показы и CTR обложки по дням, кривую удержания (где уходят зрители) и источники трафика; Студия ещё считает снимки чисел через сутки, 7 и 30 дней после публикации и метки выпуска (шаблон обложки, рубрики, сюжеты). Только сбор — выпуски не меняет. Для CTR нужен отдельный вход YouTube с правом на отчёты')}
        ${row('Месячная статистика: фон дня и эксперименты', sw('fx_month_stats', v.fx_month_stats === true), 'каждый час Студия запоминает новостной фон дня (сколько материалов и сильных новостей собрали источники — материалы хранятся 30 дней), а в «Статистике» → «🗓 Месяц» ведётся журнал экспериментов. Месячный пакет для разбора собирается всегда; выключено — фон дня не снимается. Выпуски не меняет')}
        ${row('Алерты в Telegram', sw('fx_alerts', v.fx_alerts === true), 'только редкое и важное, без ежедневных отчётов: не опубликовалось, сломался сбор статистики, кончается квота YouTube, не встало больше 20 % вставок; выпуск взлетает или проседает, всплеск в Facebook / Threads, шортс выстрелил. Одно и то же — не чаще раза в сутки, ночью (00–07) копится до утра. Выключи — ничего не придёт')}
        ${row('Пульс выпуска', sw('fx_pulse', v.fx_pulse === true), 'в 16:00: сегодня есть сценарий или запись, а превью ещё нет — в Telegram придёт, на каком шаге стоит выпуск (монтаж меньше часа без ошибки — норма, тогда ждёт). В 17:00: превью готово, но не опубликовано — ещё одно. Каждое — раз в день, время можно поменять (скажи Claude). Выключи — молчит')}
        ${row('Просмотры первых суток', sw('fx_early_stats', v.fx_early_stats === true), 'первые 24 часа после публикации Студия и n8n «К8-Б» снимают просмотры каждые 15 минут и сравнивают выпуск с «ровесниками» — прошлыми выпусками того же возраста (1, 3, 6, 24 ч). Строка «Против ровесников» — на странице выпуска. Квота YouTube — около 100 единиц в сутки из 10 000')}
        ${row('Удержание подробно', sw('fx_retention_plus', v.fx_retention_plus === true), 'на «YouTube подробно» — все 100 точек кривой с секундами (у 30-минутного выпуска каждые 18 с), где начинают и бросают смотреть, горячие места с главой, вставкой и фразой, потери по сюжетам, куски без вставок, паразиты и паузы на кривой; признаки выпуска (вступление, первая вставка, вставок в минуту, доля ведущего, «крючок») — в месячный пакет. Только счёт кодом, выпуски не меняет, $0')}
        ${row('Чужие каналы', sw('fx_competitors', v.fx_competitors === true), 'раз в сутки Студия снимает каналы конкурентов из «Статистика» → «🥊 Конкуренты» (там же кнопка «Добавить канал»): их ролики за 30 дней с просмотрами, лайками и комментариями через n8n «К13» (официальный YouTube API, ≈ 30–60 единиц квоты из 10 000, $0). «Выстрелил» — в 3+ раза выше медианы своего канала в том же возрасте. Обложки таких роликов и до 20 роликов в месяц «по смыслу» разбирает Gemini (нужен ключ Gemini, копейки). Всё — в месячный отчёт. Выключено — снимков нет, список каналов остаётся')}
        ${row('Слова и упаковка', sw('fx_words', v.fx_words === true), 'раз в час код размечает заголовок, текст обложки и первые ≈54 с выпуска: имя, цифра, вопрос, «что это значит / почему / что будет», срочность, цитата, длина; эмоцию (грусть, страх, гнев, нейтрально) раз в сутки — Claude Haiku (доли цента в месяц). На «Месяце» — карточка «Слова и упаковка»: сглаженный CTR групп, остаток против ожидаемого, вывод только по порогу честности, гипотезы из чужих выбросов. Выключи — разметки и раздела нет')}
        ${row('Статистика в боте', sw('fx_bot_stats', v.fx_bot_stats === true), 'бот-продюсер отвечает на /вчера, /сегодня, /неделя, /месяц, /сравни 12.12 15.12, /обложки, /опыты, /уходы 10.12, /конкуренты, /здоровье, /расходы, /noda и на вопросы словами («как вчерашний выпуск?»): Claude Haiku только выбирает команду, все числа — из Студии. Список — /стат. Выключено — бот как раньше. Меньше $1 в месяц')}
        ${row('Telegram подробно и воронка', sw('fx_tg_stats', v.fx_tg_stats === true), 'Telegram-канал подробно: просмотры, пересылки и реакции постов выпусков, рост подписчиков, кто пришёл и ушёл, откуда (раз в сутки; нужен вход Telegram для статистики в «Подключениях», без него — просмотры как раньше). Воронка: короткие ссылки Студии /go/ со счётчиком переходов, метки бота «Старт», ссылки-приглашения в канал по площадкам, заявки (из бота — сами, с сообщением тебе) и продажи кнопкой. Всё — на «Статистика» → «📣 Telegram и воронка» и в месячный отчёт. $0. Выключено — ссылки /go/ всё равно ведут, но не считают')}
        ${row('Комментарии, Facebook и Threads подробно', sw('fx_comments', v.fx_comments === true), 'комментарии зрителей YouTube, Facebook и Threads раз в 6 часов; раз в сутки Claude Haiku размечает тон (позитив, нейтрально, негатив, спам) и тему — доли цента; у Facebook — среднее время просмотра, досмотры и удержание, у Threads — репосты, цитаты, пересылки. Всё идёт в месячный пакет и отчёт; в Telegram ничего не шлёт')}
        ${row('Разбор видео по смыслу', sw('fx_video_review', v.fx_video_review === true), 'на 2-й день после публикации (когда YouTube отдал кривую) Студия берёт кадры из готового ролика в горячих местах — 3 до и 3 после — с расшифровкой ±30 с и списком вставок и спрашивает Gemini Flash-Lite, что там случилось: смена темы, длинный монолог, повтор, сбой, скучная вставка. Ответ — на «YouTube подробно» («Где уходили и что было на экране») и в месячный пакет. Раз в месяц — сравнение лучших и худших выпусков целиком (Gemini Flash) в месячном отчёте. Нужен ключ Gemini: Настройки → Ключи сервисов. Меньше цента за выпуск, ≈$1–2 в месяц, лимит — там же')}
        ${row('Месячный отчёт сам', sw('fx_auto_report', v.fx_auto_report === true), '3-го числа в 06:00 Claude Opus пишет отчёт и стратегию за прошлый месяц по готовым числам (цифры подставляет код), код и Claude Sonnet проверяют, PDF приходит в Telegram и лежит в «Месяц · отчёт» с кнопками «Принять / Отклонить» у советов. Около $0,5–1 в месяц на направление (баланс Anthropic API). Выключи — отчёт не пишется, разбор вручную в чате')}
        ${row('Обложка: разные шаблоны', sw('fx_cover_rotation', v.fx_cover_rotation === true), '8 шаблонов: два фото со швом, главное, три сюжета, крупная цифра, цитата, скрин поста, карта, лицо ведущего. Каждый выпуск — не как вчера: шаблон не как у двух прошлых обложек, тема первой строки тоже, цвет не как у прошлой. Claude предлагает 3 варианта, код проверяет (цифра и цитата — только из выпуска) и выбирает. На странице выпуска — «Другой шаблон» и «Варианты для теста». Выключи — прежняя обложка «два фото со швом»')}
        ${row('Обложка v2: фото, лица, крупный текст', sw('fx_cover_v2', v.fx_cover_v2 === true), 'поверх «Разных шаблонов» (18.12): только шаблоны с фото — «два фото» (лицо ньюсмейкера + кадр события), «главное», «цифра» с фото; без «не как вчера»; 2 строки до 20 знаков о двух главных темах выпуска, буквы крупнее, правый нижний угол пустой — там YouTube пишет длительность. Выключи — ротация 08.12')}
        ${row('Обложки по очереди: 6 видов', sw('fx_cover_mix', v.fx_cover_mix === true), 'поверх «Обложки v2» (29.12): два фото со швом, кадр на весь экран, событие и лицо в круге, цветная половина, «главное», цифра с фото — по кругу, не как у двух прошлых выпусков; цвет тоже меняется. Живые фото, две строки и плашка канала остаются. Недели через три видно, какой вид кликают чаще. Выключи — всегда «два фото» с красной лентой')}
        ${row('Фото обложки — из своей новости', sw('fx_cover_story', v.fx_cover_story === true), 'поверх «Обложки v2» (29.12): снимок к каждой строке — только из сюжета, о котором она. Живого снимка в сюжете нет — Студия берёт фото той же новости из ленты за полтора суток или архивное (дрон, самолёт, человек), Claude смотрит на сами снимки и выбирает. Около 3 центов на выпуск. Выключи — фото из всех сюжетов выпуска')}
        ${row('Обложка: лучшие фото', sw('fx_cover_pick', v.fx_cover_pick !== false), 'сервер смотрит на сами снимки: картинки с текстом и флаги меняет на живые фото, одно — с лицом (лицо справа). Выключи — фото, которые выбрал Claude по подписям')}
        ${row('Доступ к видео', sel('youtube_privacy', d.privacy, v.youtube_privacy))}
        ${row('Длинный открывается сам', sw('fx_yt_open_long', v.fx_yt_open_long === true), 'канал «Без сказок», длинный выпуск: загрузка закрытой, обложка, субтитры — и через 2–5 минут после «Опубликовать» выпуск сам становится открытым для всех, в Telegram придёт сообщение. Нарезки остаются с доступом из строки выше: их выбираешь ты. Не открылся — придёт сообщение, как открыть руками')}
        ${row('Отметка «ИИ-контент»', sw('fx_ai_label', v.fx_ai_label !== false), 'если в выпуске стоят картинки ИИ, после загрузки YouTube получает отметку «изменённый или синтетический контент» — так требуют правила YouTube. Без картинок ИИ ничего не делает')}
        ${row('Субтитры на YouTube', sw('fx_yt_captions', v.fx_yt_captions === true), 'после загрузки выпуска на YouTube уходит и дорожка субтитров (кнопка «CC», русский): точные имена и цифры для поиска и автоперевода. Вшитые в видео субтитры остаются. Не получилось — выпуск всё равно выйдет, в итоге будет строка об этом')}
        ${row('Хэштеги канала', txt('hashtags', v.hashtags || '', '#БезСказок #новости'), 'добавляются ко всем публикациям; ещё 2–3 по темам выпуска пишет Claude')}
        ${row('Окна публикации', txt('publish_slots', (v.publish_slots || []).join(', '), 'например 19:00 или 9:30, 19:00'),
          'время по часам Студии; у готового выпуска появится кнопка «В окно: сегодня в 19:00» — дату выбирать не надо. Пусто — публикуешь сразу или ставишь своё время')}
        ${row('Facebook вместе с YouTube', sw('publish_facebook', v.publish_facebook, !cn.facebook && !v.publish_facebook),
          cn.facebook ? 'включено — после YouTube выпуск сам уйдёт и сюда, сразу для всех; выключено — только кнопкой на странице выпуска' : 'сначала подключи страницу в <a href="#/connections">«Подключениях»</a>')}
        ${row('Threads вместе с YouTube', sw('publish_threads', v.publish_threads, !cn.threads && !v.publish_threads),
          cn.threads ? 'включено — после YouTube цепочка выйдет сама, сразу для всех; выключено — только кнопкой на странице выпуска' : 'сначала подключи в <a href="#/connections">«Подключениях»</a>')}
        ${row('Открытый шортс — на Facebook и в Threads', sw('fx_shorts_out', v.fx_shorts_out === true), 'открыл шортс на YouTube — в течение часа он сам выйдет и на Facebook (Reels), и в Threads. Закрытые никуда не идут. Между шортсами — не меньше двух часов, ночью ждём до восьми')}
        ${row('Threads: цепляющая цепочка', sw('fx_threads_hook', v.fx_threads_hook === true),
          'первый пост — обложка выпуска картинкой и крючок до 220 знаков, второй — «главное за день», дальше самые острые сюжеты: факт, позиция ведущего и 1–2 живых вопроса для спора; ссылка на видео — в последнем посте. Только правда из выпуска, без «ШОК» и приманок. Выключи — цепочка как раньше (ссылка в первом посте)')}
        ${row('Instagram вместе с YouTube', sw('publish_instagram', v.publish_instagram, !cn.instagram && !v.publish_instagram),
          cn.instagram ? 'включено — после YouTube шортсы выпуска сами уйдут в Instagram как Reels; выключено — не публикуются' : 'сначала подключи Instagram в <a href="#/connections">«Подключениях»</a>')}
        ${row('Telegram вместе с YouTube', sw('publish_telegram', v.publish_telegram, !cn.telegram && !v.publish_telegram),
          cn.telegram ? 'включено — после YouTube пост с обложкой и ссылкой сам уйдёт в канал; выключено — только кнопкой на странице выпуска' : 'сначала подключи канал в <a href="#/connections">«Подключениях»</a>')}
        <div class="note">На странице выпуска у каждой площадки своя кнопка «Опубликовать»: Facebook, Threads и Telegram выходят сразу, YouTube — с доступом, как выше. Включённые здесь Facebook, Threads и Telegram выйдут ещё и сами, следом за YouTube.</div>
      </div></div>
      <div class="card"><div class="card-h"><h2>Оформление и папка</h2></div><div class="card-b">
        ${row('Цвет фона карточек', `<input class="input df-color" type="color" data-k="brand_color" value="${esc(v.brand_color)}">`)}
        ${row('Акцентный цвет', `<input class="input df-color" type="color" data-k="accent_color" value="${esc(v.accent_color)}">`)}
        ${row('Логотип', txt('logo_url', v.logo_url, 'ссылка на картинку, можно пусто'))}
        ${isNew ? '' : folderRow(v)}
      </div></div>`;
    const draw = (v) => {
      view.lastElementChild.outerHTML = `<div class="dir-form">${form(v)}
        <div class="actions"><button class="btn primary" id="dsave">Сохранить</button><a class="btn" href="#/directions">Отмена</a></div></div>`;
      const copySel = $('#dcopy');
      if (copySel) copySel.addEventListener('change', () => {
        const src = all.find(r => r.id === copySel.value);
        const nid = $('#dnid').value;
        const fold = ($('[data-k="drive_folder_id"]') || {}).value || '';
        draw(Object.assign({}, src || blank, { id: '', drive_folder_id: fold, folder_url: '', name: $('[data-k="name"]').value, _copy: copySel.value }));
        $('#dnid').value = nid;
      });
      $('#dsave').addEventListener('click', save);
      if (isNew) {  // код сам из названия, пока его не правили руками
        const nm = $('[data-k="name"]'), code = $('#dnid');
        const auto = () => { if (!codeTouched && nm.value.trim()) code.value = slug(nm.value, all.map(r => r.id)); };
        code.addEventListener('input', () => { codeTouched = true; });
        nm.addEventListener('input', auto);
        if (!code.value) auto();
      }
    };
    let codeTouched = false;
    const collect = () => {
      const out = {};
      view.querySelectorAll('[data-k]').forEach(el => { out[el.dataset.k] = el.type === 'checkbox' ? el.checked : el.value; });
      ['inserts', 'stock_sources'].forEach(k => { out[k] = [...view.querySelectorAll(`[data-list="${k}"]:checked`)].map(c => c.value); });
      return out;
    };
    async function save() {
      const btn = $('#dsave'); btn.disabled = true;
      try {
        const body = collect();
        if (isNew) {
          body.id = ($('#dnid').value || '').trim().toLowerCase();
          body.copy_from = ($('#dcopy') || {}).value || null;
          await api('/api/directions', { body });
        } else {
          await api('/api/directions/' + encodeURIComponent(x.id), { method: 'PUT', body });
        }
        toast(isNew ? 'Направление добавлено' : 'Сохранено — следующий выпуск пойдёт по новым настройкам');
        location.hash = '#/directions';
      } catch (e) { toast(e.message, true); btn.disabled = false; }
    }
    if (isNew) {  // шаблон или копия: настройки заполнены, название подсказываем
      const src = params.get('copy') ? all.find(r => r.id === params.get('copy')) : null;
      const tp = DIR_TPL[tplKey] || DIR_TPL.blank;
      x = Object.assign({}, blank, src || tp.v, { id: '', drive_folder_id: '', folder_url: '', name: src ? '' : (tplKey === 'blank' ? '' : tp.t), _copy: src ? src.id : '' });
    }
    draw(x || blank);
  }

  // ---------- Суфлёр ----------
  // Сценарии конвейера и свои тексты. Плеер получает текст блоками (см. studio/app/prompter.py):
  // section — раздел, para — абзац; в абзаце строки — слова, объекты — метки (вставка, пауза, шортс).
  // opinion — мнение «своими словами» (03.12): тезисы-подсказки другим цветом; голос в нём не прыгает, таймер после него встаёт.
  const PKEY = 'studio.prompter.v1';
  const P_DEFAULTS = { wpm: 130, size: 46, width: 820, mirror: false, secHold: true, hints: true, opStop3: true, easy: true };
  const OP_SEC = 17;   // тезис мнения ведущий раскрывает своими словами примерно за 15–20 с (так же считают К3 и prompter.py)
  const CLAIM = { confirmed: ['ok', 'подтверждено'], single: ['warn', 'один источник'], unconfirmed: ['err', 'не подтверждено'] };
  const pNorm = w => String(w).toLowerCase().replace(/ё/g, 'е').replace(/[^0-9a-zа-яіїєґ]+/g, '');
  // ---- слежение за голосом: с чем сравнивать распознанные слова ----
  // латиницу — в кириллицу: распознавание пишет «ВК», в тексте «VK»
  const P_LAT = { a: 'а', b: 'б', c: 'к', d: 'д', e: 'е', f: 'ф', g: 'г', h: 'х', i: 'и', j: 'дж', k: 'к', l: 'л', m: 'м', n: 'н', o: 'о', p: 'п', q: 'к', r: 'р', s: 'с', t: 'т', u: 'у', v: 'в', w: 'в', x: 'кс', y: 'й', z: 'з' };
  const pVoiceNorm = w => pNorm(w).replace(/[a-z]/g, c => P_LAT[c]);
  // Поток слов, которые ты произносишь: текст И заголовки разделов (их тоже читают вслух —
  // раньше их не было в потоке, и слова заголовка совпадали с тем же оборотом ниже: суфлёр прыгал на 2–3 предложения).
  // MW — слова, MT — сколько слов текста прочитано после этого слова (у слов заголовка — начало раздела),
  // MS[i] — с какого места потока начинается «читаю слово i» (с заголовка, если раздел начинается здесь).
  // Тезисы мнения в поток не входят (их говорят своими словами), OP — где они стоят: [первое слово, слово после блока).
  function pStream(blocks, opPlain = false) {
    const MW = [], MT = [], MS = [], OP = [];
    let wi = 0;
    for (const b of blocks || []) {
      if (b.type === 'opinion' && opPlain) {   // мнение как обычный текст: голос идёт и по тезисам (с 03.12 17:15, по умолчанию)
        for (const th of b.theses || []) for (const x of String(th).split(/\s+/)) {
          if (!pNorm(x)) continue;
          if (MS[wi] == null) MS[wi] = MW.length;
          const n = pVoiceNorm(x);
          if (n) { MW.push(n); MT.push(wi + 1); }
          wi++;
        }
        continue;
      }
      if (b.type === 'opinion') {
        const a = wi;
        for (const th of b.theses || []) for (const x of String(th).split(/\s+/)) if (pNorm(x)) wi++;
        if (wi > a) OP.push([a, wi]);
        continue;
      }
      if (b.type === 'section') {
        if (MS[wi] == null) MS[wi] = MW.length;
        for (const x of String(b.text || '').split(/\s+/)) { const n = pVoiceNorm(x); if (n) { MW.push(n); MT.push(wi); } }
        continue;
      }
      for (const it of b.items || []) {
        if (typeof it !== 'string') continue;
        if (MS[wi] == null) MS[wi] = MW.length;
        const n = pVoiceNorm(it);
        if (n) { MW.push(n); MT.push(wi + 1); }  // «—» и прочие знаки в потоке не участвуют
        wi++;
      }
    }
    if (MS[wi] == null) MS[wi] = MW.length;
    for (let i = wi; i >= 0; i--) if (MS[i] == null) MS[i] = MS[i + 1];   // слова мнения: ждём продолжения со следующих фактов
    return { MW, MT, MS, OP, N: wi };
  }
  const pClose = (a, b) => a === b || (a.length > 3 && b.length > 3 && a.slice(0, 4) === b.slice(0, 4));
  // Где в потоке последнее услышанное слово. from — место, с которого ждём продолжения.
  // Чем дальше от него (вперёд или назад), тем больше слов должно совпасть подряд, и при равном совпадении выигрывает ближнее место.
  function pMatch(MW, from, heard, ahead = 40, back = 2, strict = false) {
    const L = heard.length;
    let best = -1, score = 0;
    for (let p = Math.max(0, from - back); p < Math.min(MW.length, from + ahead); p++) {
      let s = 0, m = 0, run = 0, top = 0;
      for (let k = 0; k < L; k++) {
        const w = MW[p - (L - 1 - k)];
        if (w && pClose(w, heard[k])) { s += 1 + k * 0.25; m++; run++; if (run > top) top = run; } else run = 0;
      }
      const d = p - from;
      if (d < -2 || d > 20 ? (m < 4 || top < 3) : d > 8 ? (m < 3 || top < 2) : m < 2) continue;  // одно частое слово («что», «это») — не повод прыгать
      if (strict && (m < 3 || top < 2)) continue;
      s -= Math.abs(d) * (d < 0 ? 0.08 : 0.06);
      if (s > score) { score = s; best = p; }
    }
    return best;
  }
  // Услышанные слова → сколько слов прочитано (target). pend — далёкий прыжок, который ждёт подтверждения следующей фразой.
  // В блоке мнения ведущий говорит своими словами: суфлёр стоит и не прыгает (ни вперёд, ни назад). Подхватывает только начало
  // следующих фактов — заголовок или первые слова после блока: 3 совпавших слова (2 подряд), и следующая фраза ложится туда же.
  // capA — номер слова, дальше которого голос не двигает (начало следующего блока мнения): перепрыгнуть мнение голосом нельзя.
  function pFollow(VS, target, heard, pend, capA = null) {
    const from = VS.MS[Math.max(0, Math.min(VS.N, Math.floor(target)))] ?? VS.MW.length;
    const ahead = capA == null ? 40 : Math.max(0, Math.min(40, (VS.MS[capA] ?? VS.MW.length) - from));
    const key = heard.join(' ');
    const confirmed = p => pend && pend.key !== key && p >= pend.p && p - pend.p <= 8;
    if ((VS.OP || []).some(([a, b]) => target >= a && target < b)) {
      const p = pMatch(VS.MW, from, heard, 60, 0);
      if (p < 0) return { target, pend };
      // начало следующих фактов (заголовок и первые фразы, до 20 слов) — сразу; дальше — только если подтвердит следующая фраза
      return p - from <= 20 || confirmed(p) ? { target: Math.max(target, VS.MT[p]), pend: null } : { target, pend: { p, key } };
    }
    let p = pMatch(VS.MW, from, heard, ahead), backward = false;
    if (p < 0) { p = pMatch(VS.MW, from, heard, -2, 60); backward = p >= 0; }  // назад: перечитываешь фразу (дубль) или суфлёр убежал
    if (p < 0) return { target, pend };
    if ((backward || p - from > 12) && !confirmed(p)) return { target, pend: { p, key } };  // далеко: веришь, только если и следующие слова ложатся туда же
    return { target: backward ? VS.MT[p] : Math.max(target, VS.MT[p]), pend: null };
  }
  const mins = (words, wpm) => { const m = words / Math.max(40, wpm); return m < 1 ? '<1 мин' : '~' + Math.round(m) + ' мин'; };
  const clock = sec => { sec = Math.max(0, Math.round(sec)); return Math.floor(sec / 60) + ':' + String(sec % 60).padStart(2, '0'); };
  function pPrefs() {
    const phone = window.matchMedia('(max-width: 820px)').matches;
    const d = Object.assign({}, P_DEFAULTS, phone ? { size: 32 } : {});
    try { return Object.assign(d, JSON.parse(localStorage.getItem(PKEY) || '{}')); } catch (e) { return d; }
  }
  function pSave(p) { try { localStorage.setItem(PKEY, JSON.stringify(p)); } catch (e) { /* хранилище недоступно — настройки живут до закрытия */ } }
  // ---------- «Д» и «К» (22.12, Алекс: «начал читать короткий, думал — длинный, 5 минут проебал»): формат виден у каждого сценария и выпуска ----------
  const isV = x => !!x && x.format === 'vertical';
  const fmtTile = (x, big) => `<span class="fmt ${isV(x) ? 'k' : 'd'}${big ? ' big' : ''}" title="${isV(x) ? 'Короткий — снимай вертикально' : 'Длинный — снимай горизонтально'}" aria-label="${isV(x) ? 'Короткий' : 'Длинный'}">${isV(x) ? 'К' : 'Д'}</span>`;
  const fmtName = x => isV(x) ? 'Короткий' : 'Длинный';
  const fmtHow = x => isV(x) ? 'снимай вертикально' : 'снимай горизонтально';
  // короткий, пока длинный за сегодня не записан, — переспросить; «Отмена» — открыть длинный
  function readDoc(d, opts) {
    const w = isV(d) && d.long_waiting;
    if (w && !confirm(`Это КОРОТКИЙ сценарий: 3 минуты, снимай вертикально.\n\nДлинный на сегодня ещё не записан: «${w.title}».\n\nОК — читать короткий.\nОтмена — открыть длинный.`)) {
      location.hash = '#/prompter/view?s=' + encodeURIComponent(w.id);
      return;
    }
    openPlayer(d, opts || {});
  }
  const textWords = body => String(body || '').replace(/^\s*#.*$/gm, ' ').replace(/\/{2,}/g, ' ').split(/\s+/).filter(w => pNorm(w)).length;

  // (25.12, Алекс) каждый день — два суфлёра: длинный и короткий, оба сразу видны; прошлые дни — под строкой «Прошлые»
  const ymdS = x => { const t = new Date(x); return isNaN(t) ? '' : `${t.getFullYear()}-${pad2(t.getMonth() + 1)}-${pad2(t.getDate())}`; };
  function ppToday(all) {
    const now = ymdS(Date.now()), waits = s => ['script_ready', 'inserts_ready'].includes(s.status), fresh = s => Date.now() - new Date(s.created_at) < 36 * 36e5;
    const live = all.filter(s => !['superseded', 'cancelled'].includes(s.status) && (isV(s) || s.direction === 'news'));
    // сегодняшний; его ещё нет — вчерашний, который так и не сняли; снял — ждём новый
    const pick = v => { const xs = live.filter(s => isV(s) === v); return xs.find(s => ymdS(s.created_at) === now) || xs.find(s => waits(s) && fresh(s)) || null; };
    return { long: pick(false), short: pick(true) };
  }
  function ppCard(s, vert, wpm, long) {
    const kind = vert ? 'короткий' : 'длинный', f = { format: vert ? 'vertical' : 'horizontal' };
    if (!s) {
      return `<section class="card pp-day none ${vert ? 'k' : 'd'}"><div class="card-b"><div class="pp-day-h">${fmtTile(f, true)}<div><b>${vert ? 'Короткий' : 'Длинный'}</b><span>${vert ? 'вертикально, 3 минуты' : 'горизонтально'}</span></div></div>
        <p class="faint">${vert ? (long ? 'Пишется из новостей длинного — появится здесь через 5–10 минут после него.' : 'Появится сам, через 5–10 минут после длинного.') : 'Сценарий на сегодня приходит около 14:00.'}</p></div></section>`;
    }
    const done = !['script_ready', 'inserts_ready'].includes(s.status), old = ymdS(s.created_at) !== ymdS(Date.now());
    return `<section class="card pp-day ${vert ? 'k' : 'd'}${done ? ' done' : ''}"><div class="card-b"><div class="pp-day-h">${fmtTile(s, true)}<div><b>${vert ? 'Короткий' : 'Длинный'}</b><span>${vert ? 'вертикально, 3 минуты' : 'горизонтально'}</span></div>
        ${badge(done ? 'Записан' : old ? 'Не записан, вчерашний' : 'Можно читать', done ? 'ok' : 'warn')}</div>
      <h2>${esc(s.title)}</h2><div class="faint">${esc(when(s.created_at))} · ${s.words.toLocaleString('ru-RU')} ${plural(s.words, 'слово', 'слова', 'слов')}</div>
      <div class="actions"><button class="btn${done ? '' : ' primary'}" type="button" data-read="s:${esc(s.id)}">${I.prompter}Читать ${kind}</button>
        <a class="btn" href="#/prompter/view?s=${encodeURIComponent(s.id)}">Текст и папка</a></div></div></section>`;
  }
  async function pagePrompter(view) {
    const wpm = pPrefs().wpm;
    view.innerHTML = head('Суфлёр', 'Два текста на сегодня: длинный и короткий',
      `<a class="btn" href="#/remote" title="Открой на телефоне — он станет пультом для суфлёра у камеры">${I.phone}Пульт</a><a class="btn" href="#/prompter/edit">${I.plus}Свой текст</a>`) + loading();
    let d;
    try { d = await api('/api/prompter'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const row = (href, title, meta, right, tile = '') => `<li class="click" data-href="${esc(href)}">${tile}<div class="grow"><div class="title">${esc(title)}</div>
      <div class="meta">${meta.map(m => `<span>${esc(m)}</span>`).join('')}</div></div>${right}</li>`;
    const one = s => row('#/prompter/view?s=' + encodeURIComponent(s.id), s.title,
      [when(s.created_at), s.words.toLocaleString('ru-RU') + ' ' + plural(s.words, 'слово', 'слова', 'слов')],
      `<div class="pp-row-act">${badge(s.status_label || s.status, EP_TONE[s.status] || '')}<a class="btn small" data-read="s:${esc(s.id)}">Читать</a>
        ${EP_BUSY.includes(s.status) ? '' : `<button class="btn small icon" data-pdel="s:${esc(s.id)}" title="Удалить" aria-label="Удалить">${I.trash}</button>`}</div>`, fmtTile(s));
    const all = d.scripts || [], td = ppToday(all), other = all.filter(s => s !== td.long && s !== td.short);
    // сценарий другого направления (урок) или второй на сегодня — тоже на виду
    const more = other.filter(s => ['script_ready', 'inserts_ready'].includes(s.status) && Date.now() - new Date(s.created_at) < 36 * 36e5), past = other.filter(s => !more.includes(s));
    const scripts = past.map(one).join('');
    const texts = (d.texts || []).map(t => row('#/prompter/view?t=' + t.id, t.title,
      [when(t.updated_at), t.words.toLocaleString('ru-RU') + ' ' + plural(t.words, 'слово', 'слова', 'слов'), mins(t.words, wpm)],
      `<div class="pp-row-act"><a class="btn small primary" data-read="t:${t.id}">Читать</a>
        <button class="btn small icon" data-pdel="t:${t.id}" title="Удалить" aria-label="Удалить">${I.trash}</button></div>`)).join('');
    view.lastElementChild.outerHTML = `
      <div class="pp-days">${ppCard(td.long, false, wpm)}${ppCard(td.short, true, wpm, td.long)}</div>
      ${more.length ? `<div class="card"><div class="card-h"><h2>Ещё ждут записи</h2></div><div class="card-b flush"><ul class="rows pp-list">${more.map(one).join('')}</ul></div></div>` : ''}
      ${scripts ? `<details class="card fold pp-past"><summary>Прошлые сценарии <span class="faint">${past.length}</span></summary><ul class="rows pp-list">${scripts}</ul></details>` : ''}
      ${texts ? `<div class="card"><div class="card-h"><h2>Свои тексты</h2><a href="#/prompter/edit">Добавить</a></div><div class="card-b flush"><ul class="rows">${texts}</ul></div></div>` : ''}
      <details class="note keys" style="margin-top:16px"><summary>Клавиши, кликер и пульт с телефона</summary>
        <div class="keys-g"><div><kbd>Пробел</kbd> или касание</div><span>пауза и пуск</span><div><kbd>↑</kbd> <kbd>↓</kbd></div><span>скорость</span>
          <div><kbd>←</kbd> <kbd>→</kbd></div><span>предыдущий и следующий раздел</span><div><kbd>1</kbd>–<kbd>9</kbd></div><span>к сюжету</span>
          <div><kbd>PageDown</kbd></div><span>кликер или педаль: пуск и пауза</span><div><kbd>PageUp</kbd></div><span>абзац назад</span></div>
        <p>Пульт: суфлёр открыт у камеры, а на телефоне — Студия → Суфлёр → «Пульт». Скорость и размер шрифта запоминаются на этом устройстве.</p></details>`;
    view.querySelectorAll('[data-href]').forEach(li => li.addEventListener('click', ev => {
      if (ev.target.closest('a,button')) return;
      location.hash = li.dataset.href;
    }));
    view.querySelectorAll('[data-read]').forEach(b => b.addEventListener('click', ev => { ev.preventDefault(); ev.stopPropagation(); readNow(b.dataset.read); }));
    view.querySelectorAll('[data-pdel]').forEach(b => b.addEventListener('click', async ev => {
      ev.preventDefault(); ev.stopPropagation();
      const [k, id] = [b.dataset.pdel.slice(0, 1), b.dataset.pdel.slice(2)];
      if (k === 's') {
        const s = (d.scripts || []).find(x => x.id === id);
        if (s && await deleteEpisode(s.id, s.title, true)) route();
        return;
      }
      const t = (d.texts || []).find(x => String(x.id) === id);
      if (!t || !confirm('Удалить текст «' + t.title + '»?')) return;
      try { await api('/api/prompter/texts/' + t.id, { method: 'DELETE' }); toast('Текст удалён'); route(); }
      catch (e) { toast(e.message, true); }
    }));
  }

  async function loadDoc(key) {
    const [k, id] = String(key).split(/:(.*)/s);
    return api(k === 's' ? '/api/prompter/script/' + encodeURIComponent(id) : '/api/prompter/texts/' + encodeURIComponent(id));
  }
  async function readNow(key) {
    try { readDoc(await loadDoc(key)); } catch (e) { toast(e.message, true); }
  }

  // >>> простой вид: разбор абзаца (30.12, просьба Алекса: «пометки, где вопрос, где не вопрос»). Проверка — studio/tests/prompter_easy_check.js
  const P_ABBR = new Set('г гг ул им тыс млн млрд трлн руб грн долл стр др пр см ст обл р проф ген полк св пос с д кв км мин сек чел т п н э ок напр'.split(' '));
  // после этого слова предложение кончилось? next — следующее слово абзаца
  function pEnds(w, next) {
    const m = /[.!?…]+[»"”)]*$/.exec(w);
    if (!m) return false;
    if (next == null) return true;
    if (/^[«"„“(]*[a-zа-яёіїєґ]/.test(next)) return false;                       // дальше с маленькой буквы — это ещё то же предложение
    const bare = w.slice(0, m.index).replace(/^[«"„“(]+/, '').toLowerCase();
    return !(/^\.(?!\.)/.test(m[0]) && (P_ABBR.has(bare) || /^[a-zа-яёіїєґ]$/.test(bare)));      // «ул. Крещатик», «С. Лавров»
  }
  // items абзаца → предложения [{ items, end }]; у слова-строки рядом пометки: q — вопрос, cit — чужие слова, qs — здесь вопрос начинается
  function pSentences(items) {
    const at = [], W = [];
    (items || []).forEach((x, i) => { if (typeof x === 'string') { at.push(i); W.push(x); } });
    const N = W.length, q = new Array(N).fill(false), qs = new Array(N).fill(false), cit = new Array(N).fill(false), from = new Array(N).fill(0), end = new Array(N).fill(false);
    // цитаты: от « до »; из трёх слов и больше — чужие слова, короче — просто название
    const open = [], pairs = [];
    W.forEach((w, i) => { for (const c of w) { if (c === '«') open.push(i); else if (c === '»' && open.length) pairs.push([open.pop(), i]); } });
    for (const [a, b] of pairs) if (b - a >= 2) for (let i = a; i <= b; i++) cit[i] = true;
    let start = 0;
    for (let i = 0; i < N; i++) {
      from[i] = start;
      if (pEnds(W[i], W[i + 1])) { end[i] = true; start = i + 1; }
    }
    // вопрос: всё предложение до «?»; знак стоит внутри кавычек («Где мы?») — только сама цитата
    for (let i = 0; i < N; i++) {
      if (!/\?[!?…]*[»"”)]*[,.]?(\s*—)?$/.test(W[i])) continue;
      const p = W[i].lastIndexOf('»') > W[i].lastIndexOf('?') || !W[i].includes('»') ? pairs.filter(([a, b]) => a <= i && i <= b).sort((x, y) => y[0] - x[0])[0] : null;
      let a = Math.max(from[i], p ? p[0] : 0);
      for (let k = i - 1; k >= a; k--) if (q[k] || end[k]) { a = k + 1; break; }
      for (let k = a; k <= i; k++) q[k] = true;
      qs[a] = true;
    }
    const out = [];
    let cur = { items: [], end: false };
    const flush = () => { if (cur.items.length) out.push(cur); cur = { items: [], end: false }; };
    let k = 0;
    (items || []).forEach(x => {
      if (typeof x === 'string') {
        if (cur.end) flush();
        cur.items.push({ w: x, q: q[k], qs: qs[k], cit: cit[k] && !q[k], ask: q[k] && end[k] });
        if (end[k]) cur.end = true;
        k++;
      } else if (x.short && cur.end) { flush(); cur.items.push(x); }              // шортс начинается со следующего предложения
      else cur.items.push(x);
    });
    flush();
    return out;
  }
  // короткое служебное слово или число не отрываем от следующего слова: строка не кончается на «в», «на», «223»
  const P_GLUE = new Set('в во на и а но о об у к ко с со по за из от до не ни под над для без при про как что это их его её мы вы он она они ты я'.split(' '));
  const pShort = w => P_GLUE.has(w.toLowerCase().replace(/^[«"„“(]+/, ''));
  // какие слова держать на одной строке: [с какого, по какое] включительно, не длиннее 18 знаков — на телефоне строка около 20
  function pGroups(W) {
    const out = [];
    for (let i = 0; i < W.length; i++) {
      let j = i, len = W[i].length;
      while (j + 1 < W.length && (pShort(W[j]) || (/^[«"„“(]*\d[\d:.,–-]*%?$/.test(W[j]) && !pShort(W[j + 1]))) && len + 1 + W[j + 1].length <= 18) { j++; len += 1 + W[j].length; }
      if (j > i) { out.push([i, j]); i = j; }
    }
    return out;
  }
  // <<< простой вид: разбор абзаца

  // слово в тексте; простой вид — со своими пометками
  const wSpan = (x, wi, cls) => `<span class="w${cls}" data-i="${wi}">${esc(x)} </span>`;
  // абзац простого вида: каждое предложение с новой строки, перед вопросом — знак
  function easyPara(b, st) {
    let html = '<p>';
    for (const s of pSentences(b.items)) {
      const live = s.items.find(x => x.short);
      if (live && st.wi > 0) html += `<span class="pp-live" title="${esc(live.title || '')}">▶ отсюда — шортс: чуть живее</span>`;   // в самом начале шортс всегда — отдельно не пишем
      if (live) st.inShort = live.short;
      html += `<span class="pp-s${st.inShort ? ' sh' : ''}">`;
      const G = pGroups(s.items.filter(x => x.w != null).map(x => x.w)), open = new Set(G.map(g => g[0])), shut = new Set(G.map(g => g[1]));
      let k = 0;
      for (const x of s.items) {
        if (x.w != null) {
          if (x.qs) html += '<span class="pp-qm" aria-hidden="true">?</span>';
          if (open.has(k)) html += '<span class="nb">';
          html += wSpan(x.w, st.wi, (x.q ? ' q' : '') + (x.cit ? ' cit' : ''));
          if (shut.has(k)) html += '</span> ';
          if (st.counter) st.counter.push(x.w);
          if (x.ask && st.qEnd) st.qEnd.push(st.wi);
          st.wi++; k++;
        } else if (x.pause) html += '<span class="pp-pz" title="Пауза">⏸</span> ';
        else if (x.short_end) st.inShort = 0;
      }
      html += '</span>';
    }
    return html + '</p>';
  }
  const insChip = it => `<span class="pp-ins${it.src ? ' src' : ''}" title="${esc(it.detail || 'Здесь на экране появится вставка')}">${esc(it.cue || INS_KIND[it.kind] || 'вставка')}</span> `;

  // текст блоками → HTML (и для просмотра на странице, и для плеера). easy — простой вид, start — «начало» над первой фразой сценария,
  // qEnd — сюда складываем, после какого слова кончается вопрос (плеер там ждёт секунду)
  function blocksHtml(blocks, { counter, hints = true, easy = false, start = false, qEnd = null } = {}) {
    let html = '', wi = 0, inShort = 0;
    const secN = (blocks || []).filter(b => b.type === 'section').length, first = (blocks || [])[0] && blocks[0].type !== 'section' ? 1 : 0;
    let secK = first;
    if (easy && start && first) html += '<div class="pp-topic">Начало · сразу с первой фразы, без приветствия</div>';
    for (const b of blocks || []) {
      if (b.type === 'section') {
        secK++;
        if (easy) html += `<div class="pp-topic">${wi > 0 ? 'помолчи 2 секунды · ' : ''}тема ${secK} из ${secN + first} · прочитай название</div>`;
        else if (wi > 0) html += '<div class="pp-pause">⏸ пауза 2–3 с</div>';   // 05.12: перед новой темой помолчи — туда встанет «Радар»
        html += `<div class="pp-sec" data-sec-at="${wi}">${esc(b.text)}</div>`;
        continue;
      }
      if (b.type === 'opinion') {  // мнение своими словами: тезисы-подсказки, весь блок может быть шортсом
        html += `<div class="pp-op${b.short ? ' sh' : ''}${b.voice ? ' voice' : ''}" data-op-at="${wi}"><div class="pp-op-h">${b.voice ? '🎙 твоё мнение — из голосового' : '💬 своими словами'}${b.short ? ` <span class="pp-shs" title="${esc(b.title || '')}">▶ шортс ${b.short} — весь блок</span>` : ''}</div>`;
        for (const th of b.theses || []) {
          // простой вид: вопрос зрителю — в жёлтой рамке, «Дальше» — отдельной пометкой; слова те же, по ним считается место в тексте
          const kind = !easy || b.voice ? '' : /^спроси(те)? зрителя\s*:/i.test(th) ? 'ask' : /^дальше\s*:/i.test(th) ? 'next' : '';
          let head = kind === 'ask' ? 2 : kind === 'next' ? 1 : 0;
          html += `<div class="pp-op-t${kind ? ' ' + kind : ''}">` + (head ? '<span class="pp-op-l">' : '');
          for (const x of String(th).split(/\s+/)) {
            if (!pNorm(x)) { if (x) html += esc(x) + ' '; continue; }
            html += `<span class="w op${b.short ? ' sh' : ''}" data-i="${wi}">${esc(x)} </span>`;
            if (counter) counter.push(x);
            wi++;
            if (head && !--head) html += '</span>';
          }
          html += '</div>';
        }
        html += (b.short ? `<span class="pp-she" title="Конец шортса">■</span>` : '') + '</div>';
        continue;
      }
      if (easy) {
        const st = { wi, inShort, counter, qEnd };
        html += easyPara(b, st);
        wi = st.wi; inShort = st.inShort;
        continue;
      }
      html += '<p>';
      for (const it of b.items || []) {
        if (typeof it === 'string') {
          html += wSpan(it, wi, inShort ? ' sh' : '');
          if (counter) counter.push(it);
          wi++;
        } else if (it.ins) {
          if (hints) html += insChip(it);
        } else if (it.pause) {
          html += `<span class="pp-pz" title="Пауза">⏸</span> `;
        } else if (it.short) {
          inShort = it.short;
          html += `<span class="pp-shs" title="${esc(it.title || '')}">▶ шортс ${it.short}</span> `;
        } else if (it.short_end) {
          inShort = 0;
          html += `<span class="pp-she" title="Конец шортса">■</span> `;
        }
      }
      html += '</p>';
    }
    return html;
  }

  // сюжеты текста с хронометражем (как сюжеты в выпуске новостей): слова, длительность при твоём темпе, с какой минуты
  function rundown(blocks, wpm, secHold) {
    const out = [];
    let wi = 0, cur = { title: 'Начало', at: 0, words: 0, pause: 0 };
    for (const b of blocks || []) {
      if (b.type === 'section') { out.push(cur); cur = { title: b.text, at: wi, words: 0, pause: secHold && wi > 0 ? 1.5 : 0 }; continue; }
      if (b.type === 'opinion') {  // мнение: тезисы говорятся своими словами — время по числу тезисов, слова в «читать» не входят
        const ow = (b.theses || []).reduce((n, th) => n + String(th).split(/\s+/).filter(x => pNorm(x)).length, 0);
        if (b.voice) cur.pause += ow / (wpm || 130) * 60;   // мнение из голосового: время по словам
        else { cur.theses = (cur.theses || 0) + (b.theses || []).length; cur.pause += (b.theses || []).length * OP_SEC; }
        wi += ow;
        continue;
      }
      for (const it of b.items || []) {
        if (typeof it === 'string') { cur.words++; wi++; } else if (it.pause) cur.pause += it.pause;
      }
    }
    out.push(cur);
    let start = 0;
    return out.filter(x => x.words || x.theses).map(x => { const dur = x.words / Math.max(40, wpm) * 60 + x.pause; const r = Object.assign(x, { start, dur }); start += dur; return r; });
  }

  async function pagePrompterView(view, params) {
    const key = params.get('s') ? 's:' + params.get('s') : params.get('t') ? 't:' + params.get('t') : '';
    view.innerHTML = head('Суфлёр', '') + loading();
    if (!key) { location.hash = '#/prompter'; return; }
    let d;
    try { d = await loadDoc(key); } catch (e) { view.innerHTML = head('Суфлёр', '', `<a class="btn" href="#/prompter">Назад</a>`) + failBox(e.message); return; }
    const wpm = pPrefs().wpm;
    const isScript = d.kind === 'script';
    const meta = [isScript ? 'сценарий' : 'свой текст', when(d.updated_at || d.created_at),
      d.words.toLocaleString('ru-RU') + ' ' + plural(d.words, 'слово', 'слова', 'слов') + (d.theses ? ` + ${d.theses} ${plural(d.theses, 'тезис', 'тезиса', 'тезисов')} мнения` : ''),
      (d.theses ? mins(d.words + d.theses * OP_SEC / 60 * wpm, wpm) : mins(d.words, wpm)) + ' при ' + wpm + ' сл/мин'];
    const actions = `<a class="btn" href="#/prompter">Назад</a>
      ${isScript ? `<button class="btn" id="pcopy">${I.pencil}Копия для правки</button>${EP_BUSY.includes(d.status) ? '' : `<button class="btn" id="psdel">${I.trash}Удалить</button>`}`
        : `<a class="btn" href="#/prompter/edit?t=${d.id}">${I.pencil}Править</a><button class="btn" id="pdel">${I.trash}Удалить</button>`}
      <button class="btn primary" id="pread">${I.play.replace('fill="#fff"', 'fill="currentColor"')}Читать${isScript ? (isV(d) ? ' короткий' : ' длинный') : ''}</button>`;
    // первое, что видно на странице сценария: какой это, как снимать, куда класть
    const shoot = !isScript ? '' : `<div class="fmt-bar ${isV(d) ? 'k' : 'd'}">${fmtTile(d, true)}<div class="grow"><b>${isV(d) ? 'Короткий — снимай вертикально' : 'Длинный — снимай горизонтально'}</b>
        <span>${isV(d) ? '3 минуты' : '≈ ' + mins(d.words + (d.theses || 0) * OP_SEC / 60 * wpm, wpm)} · файл — в ${d.folder ? `<a href="${esc(d.folder)}" target="_blank" rel="noopener">${isV(d) ? 'папку коротких' : 'папку длинных'}</a>` : 'папку направления'} на Google Диске</span></div>
        ${isV(d) && d.long_waiting ? `<a class="btn small" href="#/prompter/view?s=${encodeURIComponent(d.long_waiting.id)}">Открыть длинный</a>` : ''}</div>`;
    const claims = d.claims || [];
    const pS = pPrefs();
    const rd = rundown(d.blocks, wpm, pS.secHold);
    const rdTotal = rd.reduce((a, x) => a + x.dur, 0);
    const rdCard = rd.length > 1 ? `<div class="card"><div class="card-h"><h2>Сюжеты</h2><span class="faint">${clock(rdTotal)} при ${wpm} сл/мин</span></div><div class="card-b flush">
        <ul class="rows pp-rd">${rd.map(x => `<li><span class="pp-rd-at num">${clock(x.start)}</span><div class="grow"><div class="title">${esc(x.title)}</div>
          <div class="meta"><span>${x.words.toLocaleString('ru-RU')} ${plural(x.words, 'слово', 'слова', 'слов')}</span>${x.theses ? `<span class="pp-op-k">💬 ${x.theses} ${plural(x.theses, 'тезис', 'тезиса', 'тезисов')}</span>` : ''}<span>${clock(x.dur)}</span></div></div>
          <button class="btn small" data-from="${x.at}" title="Открыть суфлёр с этого сюжета">▶ Читать отсюда</button></li>`).join('')}</ul></div></div>` : '';
    const side = (rdCard || '') + (isScript ? `
      <div class="card"><div class="card-h"><h2>Шортсы</h2><span class="faint">${(d.shorts || []).length}</span></div><div class="card-b flush">
        ${(d.shorts || []).length ? `<ul class="rows">${d.shorts.map(s => `<li><span class="dot ${s.found === true ? 'ok' : 'warn'}"></span><div class="grow">
          <div class="title">${s.n}. ${esc(s.title)}</div><div class="meta">${s.opinion ? 'мнение целиком — говоришь своими словами, монтаж вырежет весь блок' : s.found === true ? 'отмечен в тексте красным ▶ … ■ — это место читай живее'
            : s.found ? 'начало отмечено ▶, конец примерный — в сценарии он записан неточно' : 'не нашёлся в тексте'}</div></div></li>`).join('')}</ul>`
          : `<div class="empty">Шортсов нет</div>`}</div></div>
      <div class="card"><div class="card-h"><h2>Факты</h2><span class="faint">${claims.length}</span></div><div class="card-b flush">
        ${claims.length ? `<ul class="rows pp-claims">${claims.map(c => { const [tone, label] = CLAIM[c.status] || CLAIM.single; return `<li><div class="grow">
          <div>${badge(label, tone)}</div><div class="pp-claim">${esc(c.text)}</div>
          ${c.sources.length ? `<div class="meta">${c.sources.map(s => `<a href="${esc(s.url)}" target="_blank" rel="noopener" title="${esc(s.title)}">${esc(s.name || 'источник')}</a>`).join('')}</div>` : ''}
          ${c.note ? `<div class="faint" style="font-size:12.5px">${esc(c.note)}</div>` : ''}</div></li>`; }).join('')}</ul>` : `<div class="empty">Фактов нет</div>`}</div></div>`
      : `<div class="card"><div class="card-h"><h2>Как размечать свой текст</h2></div><div class="card-b pp-help">
          <p><code># Заголовок</code> — новый раздел: по разделам можно прыгать стрелками ← →, перед разделом суфлёр делает паузу.</p>
          <p><code>//</code> — пауза в этом месте (<code>///</code> — длинная).</p>
          <p><code>&gt; тезис</code> — мнение своими словами: подсказка другим цветом, суфлёр на ней ждёт.</p>
          <p>Пустая строка — новый абзац.</p></div></div>`);
    view.innerHTML = shoot + head(esc(d.title), meta.map(esc).join(' · '), actions) + `
      <div class="pp-view">
        <div class="card"><div class="card-h"><h2>Текст</h2>${pS.easy ? `<span class="faint pp-leg"><i class="pp-qm">?</i>вопрос · <span class="pp-cit-k">чужие слова</span>${d.theses ? ' · <span class="pp-op-k">💬 своими словами</span>' : ''}</span>`
            : isScript ? `<span class="faint">◆ вставка · <span class="pp-ins src">источник на экране</span> · ⏸ пауза · <span class="pp-shs">▶ шортс</span>${d.theses ? ' · <span class="pp-op-k">💬 своими словами</span>' : ''}</span>` : ''}</div>
          <div class="card-b"><div class="pp-preview${pS.easy ? ' easy' : ''}">${blocksHtml(d.blocks, { easy: !!pS.easy, start: isScript })}</div></div></div>
        <div class="grid">${side}</div>
      </div>`;
    $('#pread').addEventListener('click', () => readDoc(d));
    view.querySelectorAll('[data-from]').forEach(b => b.addEventListener('click', () => readDoc(d, { from: +b.dataset.from })));
    view.querySelectorAll('.pp-preview .pp-sec').forEach(sec => {  // заголовок сюжета в тексте — тоже «читать отсюда»
      sec.classList.add('click');
      sec.title = 'Читать отсюда';
      sec.addEventListener('click', () => readDoc(d, { from: +sec.dataset.secAt }));
    });
    const copy = $('#pcopy');
    if (copy) copy.addEventListener('click', () => {
      try { sessionStorage.setItem('prompter.draft', JSON.stringify({ title: d.title + ' (копия)', body: d.plain || '' })); } catch (e) { /* без черновика откроется пустой редактор */ }
      location.hash = '#/prompter/edit?draft=1';
    });
    const sdel = $('#psdel');
    if (sdel) sdel.addEventListener('click', async () => {
      if (await deleteEpisode(d.id, d.title, true)) location.hash = '#/prompter';
    });
    const del = $('#pdel');
    if (del) del.addEventListener('click', async () => {
      if (!confirm('Удалить текст «' + d.title + '»?')) return;
      try { await api('/api/prompter/texts/' + d.id, { method: 'DELETE' }); toast('Текст удалён'); location.hash = '#/prompter'; }
      catch (e) { toast(e.message, true); }
    });
  }

  async function pagePrompterEdit(view, params) {
    const tid = params.get('t');
    let d = { title: '', body: '' };
    view.innerHTML = head(tid ? 'Правка текста' : 'Свой текст', '') + loading();
    if (tid) {
      try { d = await api('/api/prompter/texts/' + encodeURIComponent(tid)); }
      catch (e) { view.innerHTML = head('Правка текста', '', `<a class="btn" href="#/prompter">Назад</a>`) + failBox(e.message); return; }
    } else if (params.get('draft')) {
      try { d = Object.assign(d, JSON.parse(sessionStorage.getItem('prompter.draft') || '{}')); } catch (e) { /* нет черновика */ }
    }
    const wpm = pPrefs().wpm;
    view.innerHTML = head(tid ? 'Правка текста' : 'Свой текст', 'Вставь или напиши текст — суфлёр прокрутит его в твоём темпе',
      `<a class="btn" href="${tid ? '#/prompter/view?t=' + esc(tid) : '#/prompter'}">Отмена</a><button class="btn" id="psave">Сохранить</button><button class="btn primary" id="pgo">${I.play.replace('fill="#fff"', 'fill="currentColor"')}Сохранить и читать</button>`) + `
      <div class="card"><div class="card-b pp-edit">
        <input class="input" id="ptitle" maxlength="200" placeholder="Название (можно не писать — возьму первую строку)" value="${esc(d.title || '')}">
        <textarea class="input" id="pbody" placeholder="Текст для суфлёра…&#10;&#10;# Заголовок — новый раздел&#10;// — пауза&#10;&gt; тезис — мнение своими словами&#10;пустая строка — новый абзац">${esc(d.body || '')}</textarea>
        <div class="pp-edit-foot"><span id="pcount" class="muted"></span><span class="faint"><code># Заголовок</code> — раздел · <code>//</code> — пауза · <code>&gt; тезис</code> — мнение своими словами · пустая строка — абзац</span></div>
      </div></div>`;
    const body = $('#pbody'), count = $('#pcount');
    const upd = () => { const n = textWords(body.value); count.textContent = `${n.toLocaleString('ru-RU')} ${plural(n, 'слово', 'слова', 'слов')} · ${mins(n, wpm)} при ${wpm} сл/мин`; };
    body.addEventListener('input', upd); upd();
    if (!tid && !d.body) body.focus();
    async function save(andRead) {
      const payload = { title: $('#ptitle').value, body: body.value };
      $('#psave').disabled = $('#pgo').disabled = true;
      try {
        const r = tid ? await api('/api/prompter/texts/' + encodeURIComponent(tid), { method: 'PUT', body: payload })
          : await api('/api/prompter/texts', { body: payload });
        try { sessionStorage.removeItem('prompter.draft'); } catch (e) { /* нечего чистить */ }
        toast('Сохранено');
        location.hash = '#/prompter/view?t=' + r.id;
        if (andRead) openPlayer(r);
      } catch (e) { toast(e.message, true); $('#psave').disabled = $('#pgo').disabled = false; }
    }
    $('#psave').addEventListener('click', () => save(false));
    $('#pgo').addEventListener('click', () => save(true));
  }

  // ---------- плеер суфлёра ----------
  function openPlayer(doc, opts = {}) {
    document.querySelectorAll('.pp').forEach(e => { if (e.prompter) e.prompter.close(); else e.remove(); });
    const S = pPrefs();
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    const el = document.createElement('div');
    el.className = 'pp';
    el.innerHTML = `
      <div class="pp-stage"><div class="pp-track"></div></div>
      <div class="pp-read" aria-hidden="true"><i></i><i></i></div>
      <div class="pp-fade pp-fade-top"></div><div class="pp-fade pp-fade-bot"></div>
      <div class="pp-hud"><div class="pp-prog"><i></i></div><div class="pp-hud-row">${doc.kind === 'script' && doc.format ? `<span class="pp-fmt ${isV(doc) ? 'k' : 'd'}"><b>${isV(doc) ? 'К' : 'Д'}</b>${isV(doc) ? 'короткий · вертикально' : 'длинный · горизонтально'}</span>` : ''}<span class="pp-secname"></span><span class="pp-remote" title="Пульт с телефона на связи">📱 пульт</span><span class="pp-left"></span></div></div>
      <div class="pp-count hidden"></div>
      <div class="pp-done hidden"><b>Конец текста</b><span>Нажми «В начало», чтобы прочитать ещё раз</span></div>
      <div class="pp-ophint hidden"></div>
      <div class="pp-panel hidden"></div>
      <div class="pp-legend"><span><i class="pp-qm">?</i><b class="q">жёлтое</b> — вопрос</span><span><b class="cit">голубое</b> — чужие слова</span><span><b class="op">красное</b> — говоришь сам, суфлёр ждёт</span></div>
      <div class="pp-bar">
        <button data-a="close" title="Закрыть (Esc)">✕</button>
        <button data-a="start" class="pp-opt" title="В начало">⏮</button>
        <button data-a="prev" title="Предыдущий раздел (←)">◀</button>
        <button data-a="play" class="pp-play" title="Пуск / пауза (пробел)">▶</button>
        <button data-a="next" title="Следующий раздел (→)">▶▏</button>
        <span class="pp-speed" title="Слов в минуту"><button data-a="slower" title="Медленнее (↓)">−</button><b><span data-v="wpm"></span><small>сл/мин</small></b><button data-a="faster" title="Быстрее (↑)">+</button></span>
        ${SR ? `<button data-a="voice" class="pp-opt" title="Следить за голосом (проба)">🎙</button>` : ''}
        <button data-a="panel" title="Настройки">⚙</button>
      </div>`;
    document.body.appendChild(el);
    el.classList.toggle('easy', !!S.easy);
    document.body.classList.add('pp-open');
    const stage = $('.pp-stage', el), track = $('.pp-track', el), bar = $('.pp-bar', el), panel = $('.pp-panel', el);
    const hudProg = $('.pp-prog i', el), hudLeft = $('.pp-left', el), hudSec = $('.pp-secname', el), doneBox = $('.pp-done', el), opHint = $('.pp-ophint', el);

    // ---- разметка и измерения ----
    const words = [];
    let VS = { MW: [], MT: [], MS: [0], OP: [] }, vPend = null, N = 0, lines = [], lineOf = [], holds = new Float32Array(1), holdLeft = new Float32Array(1), secs = [], paras = [], opEnd = new Set(), opB = [], opWait = null, vPaused = false;
    function build() {
      words.length = 0;
      const qEnd = [];
      track.classList.toggle('easy', !!S.easy);
      track.innerHTML = blocksHtml(doc.blocks, { counter: words, hints: S.hints, easy: !!S.easy, start: doc.kind === 'script', qEnd });
      N = words.length;
      VS = pStream(doc.blocks, !S.opStop3); vPend = null;
      // паузы: «//» — всегда, перед разделом — если включено
      holds = new Float32Array(N + 1);
      paras = []; opEnd = new Set(); opB = [];
      let wi = 0;
      for (const b of doc.blocks || []) {
        if (b.type === 'section') { if (S.secHold && wi > 0) holds[wi - 1] += 1.5; continue; }
        paras.push(wi);
        if (b.type === 'opinion') {
          // «Стоп на мнении» (по умолчанию, 03.12 вечер, после записи Алекса): и таймер, и голос встают В НАЧАЛЕ блока и ждут.
          // Голос мнение не перепрыгивает никогда (capA в pFollow) — дальше только пробел, педаль, ▶, → или «Дальше» на пульте.
          const a = wi;
          for (const th of b.theses || []) {
            const n = String(th).split(/\s+/).filter(x => pNorm(x)).length;
            wi += n;
          }
          if (S.opStop3 && wi > a) opB.push([a, wi]);   // выключено — мнение читается как обычный текст
          continue;
        }
        for (const it of b.items || []) {
          if (typeof it === 'string') wi++;
          else if (it.pause && wi > 0) holds[wi - 1] += it.pause;
        }
      }
      for (const i of qEnd) holds[i] += 0.8;   // простой вид: задал вопрос — секунда тишины, суфлёр ждёт вместе с тобой
      holdLeft = new Float32Array(N + 1);  // сумма пауз от слова i до конца — для «осталось»
      for (let i = N - 1; i >= 0; i--) holdLeft[i] = holdLeft[i + 1] + holds[i];
      secs = [...track.querySelectorAll('.pp-sec')].map(s => ({ at: +s.dataset.secAt, title: s.textContent, y: null, n: s.textContent.split(/\s+/).filter(x => pNorm(x)).length }));
      if (S.easy) {   // простой вид ждёт, пока читаешь название темы, — это время тоже в «осталось»
        let sum = 0;
        for (const x of [...secs].reverse()) x.rest = (sum += x.n / S.wpm * 60 + 0.4);   // тишина перед темой уже посчитана в holds
      }
      style();
    }
    function style() {
      track.style.fontSize = S.size + 'px';
      track.style.width = `min(${S.width}px, 94vw)`;
      stage.classList.toggle('mirror', !!S.mirror);
      $('[data-v="wpm"]', el).textContent = S.wpm;
      measure();
    }
    let lineH = 60;
    function measure() {
      const spans = track.querySelectorAll('.w');
      lines = []; lineOf = new Int32Array(N);
      let lastTop = -1;
      // высота слова — от верха всей дорожки. offsetTop тут нельзя: у тезисов мнения (.pp-op-t, position: relative) он считается
      // от тезиса, а не от дорожки — строки мнения «уезжали» наверх, и суфлёр прыгал (колесо, ▶, голос) не туда (баг до 03.12 17:00)
      const base = track.getBoundingClientRect().top;
      spans.forEach((s, i) => {
        const top = Math.round(s.getBoundingClientRect().top - base);
        if (Math.abs(top - lastTop) > 2) { lines.push({ top, start: i, n: 0 }); lastTop = top; }
        const L = lines.length - 1; lines[L].n++; lineOf[i] = L;
      });
      lineH = S.size * 1.45;
      track.querySelectorAll('.pp-sec').forEach((e, i) => { if (secs[i]) secs[i].y = e.getBoundingClientRect().top - base; });
      smooth();
      seen = -1;
      paint(true);
    }
    // простой вид: предложения с новой строки, строки разной длины — без сглаживания текст ехал бы рывками.
    // Место на экране — среднее по соседним словам (до трёх в каждую сторону); там, где суфлёр встаёт (мнение, начало, конец), — точное
    let yS = null;
    function smooth() {
      yS = null;
      if (!S.easy || !lines.length) return;
      const y = new Float32Array(N + 1), out = new Float32Array(N + 1), stop = new Uint8Array(N + 1);
      for (let i = 0; i <= N; i++) y[i] = yAt(i);
      stop[0] = stop[N] = 1;
      for (const [a, b] of opB) stop[a] = stop[b] = 1;
      for (let i = 0; i <= N; i++) if (i < N && holds[i] > 0) stop[i + 1] = 1;   // и где ждёт: после вопроса и перед новой темой
      const near = new Uint8Array(N + 1);
      for (let i = 0, d = 9; i <= N; i++) { d = stop[i] ? 0 : d + 1; near[i] = Math.min(3, d); }
      for (let i = N, d = 9; i >= 0; i--) { d = stop[i] ? 0 : d + 1; near[i] = Math.min(near[i], d); }
      for (let i = 0; i <= N; i++) { let sum = 0; for (let j = i - near[i]; j <= i + near[i]; j++) sum += y[j]; out[i] = sum / (2 * near[i] + 1); }
      yS = out;
    }
    const yShow = x => {
      if (!yS) return yAt(x);
      const i = Math.max(0, Math.min(N, Math.floor(x)));
      return i >= N ? yS[N] : yS[i] + (yS[i + 1] - yS[i]) * (x - i);
    };
    // простой вид, новая тема: под стрелками сначала её название — его читаешь вслух; суфлёр ждёт (тишина перед темой и само название), потом едет дальше.
    // Раньше стрелки вставали сразу на первую фразу, а название оставалось выше, в затемнении
    let hd = null, off = 0;
    const headSec = x => (x.at > 0 && S.secHold ? 1.5 : 0) + x.n / S.wpm * 60 + 0.4;
    function arrive(at, glide) {
      const x = S.easy && secs.find(q => q.at === at && q.y != null);
      hd = x || null;
      if (!hd) return;
      hold = headSec(hd);
      if (!glide) off = hd.y - yShow(t);
    }
    // позиция (в пикселях дорожки) для «прочитано t слов»: плавно внутри строки
    function yAt(t) {
      if (!lines.length) return 0;
      const i = Math.max(0, Math.min(N - 1, Math.floor(t)));
      const L = lineOf[i], ln = lines[L];
      const next = L + 1 < lines.length ? lines[L + 1].top : ln.top + lineH;
      const f = Math.max(0, Math.min(1, (t - ln.start) / ln.n));
      return ln.top + f * (next - ln.top);
    }
    function tAtY(y) {
      if (!lines.length) return 0;
      let lo = 0, hi = lines.length - 1;
      while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (lines[mid].top <= y) lo = mid; else hi = mid - 1; }
      const ln = lines[lo], next = lo + 1 < lines.length ? lines[lo + 1].top : ln.top + lineH;
      return Math.max(0, Math.min(N, ln.start + ln.n * Math.max(0, Math.min(1, (y - ln.top) / Math.max(1, next - ln.top)))));
    }

    // ---- состояние ----
    let t = 0, target = 0, playing = false, hold = 0, last = 0, raf = 0, seen = -1, voiceOn = false, rec = null, hideT = 0, lock = null, closed = false, fresh = true;
    const readY = () => stage.clientHeight * 0.36;
    function paint(force) {
      const y = yShow(t) + off;
      track.style.transform = `translate(-50%, ${Math.round((readY() - y - lineH * 0.55) * 10) / 10}px)`;
      const idx = Math.floor(t);
      if (idx !== seen || force) {
        const spans = track.querySelectorAll('.w');
        const from = Math.max(0, Math.min(seen, idx)), to = Math.min(N, Math.max(seen, idx) + 1);
        for (let i = force ? 0 : from; i < (force ? N : to); i++) spans[i] && spans[i].classList.toggle('past', i < idx);
        seen = idx;
        const s = [...secs].reverse().find(x => x.at <= idx);
        hudSec.textContent = s ? s.title : (doc.title || '');
      }
      hudProg.style.width = (N ? (t / N) * 100 : 0) + '%';
      const nx = S.easy && secs.find(x => x.at > t);
      const left = (N - t) / S.wpm * 60 + (holdLeft[Math.min(N, Math.ceil(t))] || 0) + (nx ? nx.rest || 0 : 0);
      hudLeft.textContent = clock(Math.floor(t) < N ? left : 0) + ' осталось';
    }
    function frame(ts) {
      if (closed) return;
      const dt = last ? Math.min(0.1, (ts - last) / 1000) : 0;
      last = ts;
      if (voiceOn) {
        if (Math.abs(target - t) > 0.01) t += (target - t) * Math.min(1, dt * 5);
        hd = (S.easy && secs.find(x => x.y != null && Math.abs(target - x.at) < 0.01)) || null;   // голос дошёл до новой темы — название под стрелками, пока не пошёл текст
        if (!opWait) { const g = opB.find(([a]) => target >= a - 0.01 && target < a + 0.5); if (g) setOpWait(g); }   // дочитал до мнения — стоп
      } else if (playing) {
        if (hold > 0) { hold -= dt; if (hold < 0.4) hd = null; }
        else {
          const prev = Math.floor(t);
          t += dt * S.wpm / 60;
          for (let k = prev; k < Math.floor(t) && k < N; k++) {
            const g = S.opStop3 && opB.find(([a]) => a === k + 1);
            if (g) { t = target = k + 1; setPlay(false); setOpWait(g); break; }   // дошли до мнения — встаём, говори своими словами
            if (S.easy && secs.some(x => x.at === k + 1)) { t = k + 1; arrive(k + 1, true); break; }
            if (holds[k] > 0) { hold = holds[k]; t = k + 1; break; }
          }
          if (t >= N) { t = N; setPlay(false); doneBox.classList.remove('hidden'); }
        }
      }
      if (!voiceOn && !(hold > 0)) hd = null;   // сдвинул текст рукой — название больше не держим
      const want = hd ? hd.y - yShow(t) : 0;
      off = Math.abs(want - off) < 0.5 ? want : off + (want - off) * Math.min(1, dt * 7);
      paint(false);
      raf = requestAnimationFrame(frame);
    }
    function setPlay(on) {
      if (on && voiceOn) voiceStop();
      playing = on;
      if (on) clearOpWait();
      $('.pp-play', el).textContent = on ? '⏸' : '▶';
      el.classList.toggle('playing', on);
      if (on) { el.classList.add('started'); doneBox.classList.add('hidden'); hideSoon(); } else showBar();
    }
    // ---- мнение «своими словами»: одно понятное состояние «ждём тебя» ----
    const OP_TXT = '💬 Мнение своими словами. Сказал — пробел, педаль, → или «Дальше» на пульте';
    function hint(text) { opHint.textContent = text || ''; opHint.classList.toggle('hidden', !text); }
    function setOpWait(ob) {
      opWait = ob; vPend = null;
      track.querySelectorAll('.pp-op.wait').forEach(x => x.classList.remove('wait'));
      const box = track.querySelector(`.pp-op[data-op-at="${ob[0]}"]`); if (box) box.classList.add('wait');
      hint(OP_TXT); showBar();
    }
    function clearOpWait() {
      opWait = null;
      track.querySelectorAll('.pp-op.wait').forEach(x => x.classList.remove('wait'));
      hint(vPaused ? '⏸ Голос на паузе — пробел: слушать дальше' : '');
    }
    const opAt = x => opB.find(([a, b]) => x >= a && x < b) || null;
    // мнение сказано — к следующему сюжету: таймер едет дальше сам (без отсчёта), голос слушает дальше
    function skipOpinion() {
      const x = voiceOn ? target : t;
      const ob = opWait || opAt(x) || (voiceOn ? opB.find(([a]) => a - x >= -0.01 && a - x <= 8) : null);   // голос мог не расслышать последние слова перед мнением
      if (!ob) return false;
      t = target = ob[1]; hold = 0; vPend = null;
      clearOpWait(); arrive(ob[1]);
      if (!voiceOn) { fresh = false; setPlay(true); }
      return true;
    }
    let counting = 0;
    function toggle() {
      if (counting) return;
      if (!playing && skipOpinion()) return;
      if (voiceOn) {   // текст ведёт голос: пробел/педаль — пауза и продолжение слушания, таймер не включается
        vPaused = !vPaused; vPend = null;
        $('.pp-play', el).textContent = vPaused ? '▶' : '⏸';
        hint(vPaused ? '⏸ Голос на паузе — пробел: слушать дальше' : '');
        return;
      }
      if (playing) { setPlay(false); return; }
      if (t >= N) { t = 0; hold = 0; fresh = true; arrive(0); }
      if (fresh) {  // первый пуск (с начала или с выбранного места) — отсчёт, чтобы успеть сесть и посмотреть в камеру
        fresh = false;
        const c = $('.pp-count', el); let n = 3;
        if (doc.kind === 'script' && doc.format) c.dataset.fmt = isV(doc) ? 'КОРОТКИЙ · ВЕРТИКАЛЬНО' : 'ДЛИННЫЙ · ГОРИЗОНТАЛЬНО';
        c.classList.toggle('k', isV(doc));
        c.classList.remove('hidden'); c.textContent = n;
        counting = setInterval(() => {
          n--;
          if (n > 0) { c.textContent = n; return; }
          clearInterval(counting); counting = 0; c.classList.add('hidden');
          if (!closed) setPlay(true);
        }, 800);
        return;
      }
      setPlay(true);
    }
    const jump = dir => {
      if (dir > 0 && skipOpinion()) return;
      const idx = Math.floor(t) + (dir < 0 ? -2 : 0);
      const s = dir > 0 ? secs.find(x => x.at > idx) : [...secs].reverse().find(x => x.at <= idx);
      t = target = s ? s.at : (dir < 0 ? 0 : t); hold = 0; vPend = null;
      doneBox.classList.add('hidden'); clearOpWait(); if (s) arrive(s.at);
    };
    const speed = d => { S.wpm = Math.max(60, Math.min(260, S.wpm + d)); pSave(S); $('[data-v="wpm"]', el).textContent = S.wpm; };
    const restart = () => { t = target = 0; hold = 0; fresh = true; vPend = null; setPlay(false); el.classList.remove('started'); doneBox.classList.add('hidden'); clearOpWait(); arrive(0); };
    // абзац назад: сбился — к началу абзаца (если только начал его — к предыдущему); пуск не прерывается
    const backPara = () => {
      const cur = Math.floor(t);
      const p = [...paras].reverse().find(x => x <= cur - 3);
      t = target = p != null ? p : 0; hold = 0; vPend = null;
      doneBox.classList.add('hidden'); clearOpWait();
    };
    const bump = d => { S.size = Math.max(20, Math.min(110, S.size + d)); pSave(S); style(); };
    function showBar() { el.classList.remove('calm'); clearTimeout(hideT); if (playing) hideSoon(); }
    function hideSoon() { clearTimeout(hideT); hideT = setTimeout(() => { if (playing && panel.classList.contains('hidden')) el.classList.add('calm'); }, 2500); }

    // ---- голос: суфлёр сам двигается за тем, что ты читаешь (Chrome, нужен микрофон) ----
    function follow(text) {
      const heard = String(text).split(/\s+/).map(pVoiceNorm).filter(Boolean).slice(-6);
      if (heard.length < 2 || opWait || vPaused) return;   // ждём мнение или пауза — голос ничего не двигает
      const g = S.opStop3 ? opB.find(([a]) => a >= target - 0.01) : null;
      const r = pFollow(VS, target, heard, vPend, g ? g[0] : null);
      vPend = r.pend; target = r.target;
    }
    function voiceStart() {
      if (!SR) return;
      try {
        rec = new SR();
        rec.lang = 'ru-RU'; rec.continuous = true; rec.interimResults = true;
        rec.onresult = ev => { let s = ''; for (let i = ev.resultIndex; i < ev.results.length; i++) s += ' ' + ev.results[i][0].transcript; follow(s); };
        rec.onerror = ev => { if (['not-allowed', 'service-not-allowed', 'audio-capture'].includes(ev.error)) { voiceStop(); toast('Нет доступа к микрофону — разреши его браузеру', true); } };
        rec.onend = () => { if (voiceOn && !closed) { try { rec.start(); } catch (e) { /* уже слушает */ } } };
        setPlay(false);
        voiceOn = true; vPaused = false; target = t; vPend = null;
        el.classList.add('started');
        $('.pp-play', el).textContent = '⏸';
        rec.start();
        $('[data-a="voice"]', el).classList.add('on');
        toast('Слушаю: читай вслух — текст пойдёт за голосом');
      } catch (e) { voiceOn = false; toast('Голос не включился: ' + e.message, true); }
    }
    function voiceStop() {
      voiceOn = false; vPaused = false;
      if (!opWait) hint('');
      if (rec) { try { rec.onend = null; rec.stop(); } catch (e) { /* уже остановлен */ } rec = null; }
      const b = $('[data-a="voice"]', el); if (b) b.classList.remove('on');
    }

    // ---- настройки ----
    function drawPanel() {
      const on = v => v ? ' on' : '';
      panel.innerHTML = `
        <div class="pp-p-row"><span>Читать с начала</span><button class="pp-btn" data-p="restart">⏮ В начало</button></div>
        <div class="pp-p-row"><span>Простой вид <small class="pp-dim">вопрос жёлтый, чужие слова голубые, каждое предложение с новой строки. Выключено — как было до 30 декабря</small></span><button class="pp-sw${on(S.easy)}" data-p="easy"></button></div>
        ${SR ? `<div class="pp-p-row"><span>Следить за голосом <small class="pp-dim">проба: текст идёт за тем, что ты читаешь вслух</small></span><button class="pp-sw${on(voiceOn)}" data-p="voice"></button></div>` : ''}
        <div class="pp-p-row"><span>Размер текста</span><span class="pp-step"><button data-p="size:-4">A−</button><b>${S.size}</b><button data-p="size:4">A+</button></span></div>
        <div class="pp-p-row"><span>Ширина строки</span><span class="pp-step"><button data-p="width:-80">−</button><b>${S.width}</b><button data-p="width:80">+</button></span></div>
        <div class="pp-p-row"><span>Зеркало (для стекла суфлёра)</span><button class="pp-sw${on(S.mirror)}" data-p="mirror"></button></div>
        <div class="pp-p-row"><span>Пауза перед разделом</span><button class="pp-sw${on(S.secHold)}" data-p="secHold"></button></div>
        ${S.easy ? '' : `<div class="pp-p-row"><span>Показывать вставки</span><button class="pp-sw${on(S.hints)}" data-p="hints"></button></div>`}
        <div class="pp-p-row"><span>Стоп на мнении <small class="pp-dim">суфлёр встаёт в начале «своими словами» (и с голосом тоже), дальше — пробел, педаль, → или пульт. Выключено — тезисы читаются как обычный текст</small></span><button class="pp-sw${on(S.opStop3)}" data-p="opStop3"></button></div>
        ${document.fullscreenEnabled ? `<div class="pp-p-row"><span>Во весь экран</span><button class="pp-sw${on(!!document.fullscreenElement)}" data-p="fs"></button></div>` : ''}
        <div class="pp-p-row pp-p-note"><span>Пульт с телефона: Студия на телефоне → Суфлёр → «Пульт»${remoteOn ? ' — <b>на связи</b>' : ''}.
          Кликер или педаль: PageDown — пуск и пауза, PageUp — абзац назад, цифры — к сюжету.</span></div>
        ${secs.length ? `<div class="pp-p-t">Разделы</div><div class="pp-secs">${secs.map((s, i) => `<button data-sec="${i}">${esc(s.title)}</button>`).join('')}</div>` : ''}`;
    }
    panel.addEventListener('click', ev => {
      ev.stopPropagation();
      const b = ev.target.closest('button'); if (!b) return;
      if (b.dataset.sec != null) { t = target = secs[+b.dataset.sec].at; hold = 0; vPend = null; clearOpWait(); arrive(t); panel.classList.add('hidden'); return; }
      const [k, v] = String(b.dataset.p || '').split(':');
      if (k === 'restart') { restart(); panel.classList.add('hidden'); return; }
      if (k === 'voice') { if (voiceOn) voiceStop(); else voiceStart(); drawPanel(); return; }
      if (k === 'size') S.size = Math.max(20, Math.min(110, S.size + +v));
      else if (k === 'width') S.width = Math.max(400, Math.min(1600, S.width + +v));
      else if (k === 'fs') { if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); else el.requestFullscreen().catch(() => {}); setTimeout(drawPanel, 300); return; }
      else if (k in S) S[k] = !S[k];
      pSave(S);
      if (k === 'hints' || k === 'secHold' || k === 'opStop3' || k === 'easy') { const keep = t; if (hd) hold = 0; hd = null; off = 0; build(); t = target = keep; el.classList.toggle('easy', !!S.easy); } else style();
      drawPanel();
    });

    // ---- управление ----
    // кнопки не забирают фокус: иначе пробел/Enter ещё и «нажимают» последнюю кнопку (+ скорость, ▶▏ следующий раздел…)
    el.querySelectorAll('button').forEach(b => b.setAttribute('tabindex', '-1'));
    el.addEventListener('mousedown', ev => { if (ev.target.closest('button')) ev.preventDefault(); });
    bar.addEventListener('click', ev => {
      ev.stopPropagation();
      const b = ev.target.closest('button'); if (!b) return;
      b.blur();
      const a = b.dataset.a;
      showBar();
      if (a === 'close') close();
      else if (a === 'play') toggle();
      else if (a === 'start') restart();
      else if (a === 'prev') jump(-1);
      else if (a === 'next') jump(1);
      else if (a === 'slower') speed(-10);
      else if (a === 'faster') speed(10);
      else if (a === 'voice') { if (voiceOn) voiceStop(); else voiceStart(); }
      else if (a === 'panel') { drawPanel(); panel.classList.toggle('hidden'); }
    });
    // касание по тексту — пауза/пуск; тянуть пальцем — двигать текст
    let drag = null;
    stage.addEventListener('pointerdown', ev => { if (ev.button !== 0) return; drag = { y: ev.clientY, t0: t, moved: false }; stage.setPointerCapture(ev.pointerId); });
    // нажатие колёсика: пуск/пауза. Без этого Chrome включает «автопрокрутку», и текст улетает в конец
    el.addEventListener('mousedown', ev => { if (ev.button === 1) { ev.preventDefault(); ev.stopPropagation(); } }, true);
    el.addEventListener('auxclick', ev => { if (ev.button === 1) { ev.preventDefault(); ev.stopPropagation(); toggle(); showBar(); } }, true);
    stage.addEventListener('pointermove', ev => {
      if (!drag) return;
      const dy = ev.clientY - drag.y;
      if (Math.abs(dy) > 8) drag.moved = true;
      if (drag.moved) { t = target = tAtY(yAt(drag.t0) - dy); hold = 0; vPend = null; if (opWait) clearOpWait(); showBar(); }
    });
    stage.addEventListener('pointerup', () => {
      const d = drag; drag = null;
      if (!d) return;
      if (!panel.classList.contains('hidden')) { panel.classList.add('hidden'); return; }
      if (!d.moved) toggle();
    });
    stage.addEventListener('wheel', ev => {
      ev.preventDefault();
      const d = ev.deltaY * (ev.deltaMode === 1 ? lineH : ev.deltaMode === 2 ? lineH * 3 : 1);
      const step = Math.max(-lineH, Math.min(lineH, d));   // колесо: не больше строки за щелчок — не улетает в конец
      t = target = tAtY(yAt(t) + step); hold = 0; vPend = null; if (opWait) clearOpWait(); showBar();
    }, { passive: false });
    el.addEventListener('pointermove', () => showBar());
    function onKey(ev) {
      if (ev.target.closest && ev.target.closest('input,textarea')) return;
      const k = ev.key;
      if (k === ' ' || k === 'Enter') { ev.preventDefault(); toggle(); }
      else if (k === 'PageDown' || k === 'F5' || k === 'b' || k === 'B' || k === 'и' || k === 'И' || k === '.' || k === 'ю') { ev.preventDefault(); toggle(); }
      else if (k === 'PageUp') { ev.preventDefault(); backPara(); }
      else if (k === 'Home') { ev.preventDefault(); restart(); }
      else if (/^[1-9]$/.test(k) && secs[+k - 1]) { ev.preventDefault(); t = target = secs[+k - 1].at; hold = 0; vPend = null; clearOpWait(); arrive(t); doneBox.classList.add('hidden'); }
      else if (k === 'Escape' && playing) { ev.preventDefault(); setPlay(false); }
      else if (k === 'ArrowUp') { ev.preventDefault(); speed(10); }
      else if (k === 'ArrowDown') { ev.preventDefault(); speed(-10); }
      else if (k === 'ArrowLeft') { ev.preventDefault(); jump(-1); }
      else if (k === 'ArrowRight') { ev.preventDefault(); jump(1); }
      else if (k === '+' || k === '=') bump(4);
      else if (k === '-' || k === '_') bump(-4);
      else if (k === 'm' || k === 'ь') { S.mirror = !S.mirror; pSave(S); style(); }
      else if (k === 'Escape' && !document.fullscreenElement) close();
      else return;
      showBar();
    }
    document.addEventListener('keydown', onKey, true);
    const onKeyUp = ev => { if (ev.key === ' ' || ev.key === 'Enter') { ev.preventDefault(); ev.stopPropagation(); } };
    document.addEventListener('keyup', onKeyUp, true);
    const onResize = () => measure();
    window.addEventListener('resize', onResize);
    // экран не гаснет, пока открыт суфлёр
    async function wake() { try { if ('wakeLock' in navigator && !document.hidden) lock = await navigator.wakeLock.request('screen'); } catch (e) { lock = null; } }
    const onVis = () => { if (!document.hidden && !closed) wake(); };
    document.addEventListener('visibilitychange', onVis);
    let remoteT = 0, remoteOn = false;
    const doCmd = c => {
      if (c === 'toggle') toggle();
      else if (c === 'faster') speed(10);
      else if (c === 'slower') speed(-10);
      else if (c === 'next') jump(1);
      else if (c === 'prev') jump(-1);
      else if (c === 'back') backPara();
      else if (c === 'start') restart();
      else if (c === 'bigger') bump(4);
      else if (c === 'smaller') bump(-4);
      else if (c === 'mirror') { S.mirror = !S.mirror; pSave(S); style(); }
      showBar();
    };
    const lineNow = () => {
      if (!lines.length || !N) return '';
      const ln = lines[lineOf[Math.max(0, Math.min(N - 1, Math.floor(t)))]];
      return words.slice(ln.start, ln.start + ln.n).join(' ');
    };
    async function remoteSync() {
      if (closed) return;
      try {
        const r = await api('/api/prompter/remote/state', { noAuthRedirect: true, body: { open: true, title: doc.title || '', sec: hudSec.textContent,
          line: lineNow(), left: hudLeft.textContent.replace(' осталось', ''), pct: N ? t / N * 100 : 0, wpm: S.wpm, size: S.size,
          playing, mirror: !!S.mirror, voice: voiceOn, done: N > 0 && t >= N, counting: !!counting } });
        (r.cmds || []).forEach(doCmd);
        if (!!r.remote !== remoteOn) { remoteOn = !!r.remote; el.classList.toggle('remote', remoteOn); }
      } catch (e) { /* сеть моргнула — спросим ещё раз */ }
      if (!closed) remoteT = setTimeout(remoteSync, 400);
    }
    function close() {
      if (closed) return;
      closed = true;
      clearTimeout(remoteT);
      api('/api/prompter/remote/state', { noAuthRedirect: true, body: { open: false } }).catch(() => {});
      cancelAnimationFrame(raf); clearInterval(counting); clearTimeout(hideT);
      voiceStop();
      if (lock) lock.release().catch(() => {});
      document.removeEventListener('keydown', onKey, true);
      document.removeEventListener('keyup', onKeyUp, true);
      document.removeEventListener('visibilitychange', onVis);
      window.removeEventListener('resize', onResize);
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      document.body.classList.remove('pp-open');
      el.remove();
    }
    build();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => { if (!closed) measure(); });   // шрифт догрузился — строки другие
    if (opts.from > 0) { t = target = Math.min(N, opts.from); }  // «Читать отсюда» — с выбранного сюжета
    arrive(t);
    wake();
    if (!N) doneBox.classList.remove('hidden');
    raf = requestAnimationFrame(frame);
    remoteSync();
    // для проверки и будущих кнопок (Студия, расширения): управление суфлёром снаружи
    el.prompter = { toggle, jump, speed, close, back: backPara, cmd: doCmd, state: () => ({ t, N, playing, wpm: S.wpm, voice: voiceOn, target, remote: remoteOn, size: S.size, mirror: !!S.mirror }),
      seek: v => { t = target = Math.max(0, Math.min(N, v)); vPend = null; clearOpWait(); if (hd) { hd = null; hold = 0; off = 0; } },
      hear: text => { if (!voiceOn) { setPlay(false); voiceOn = true; target = t; } follow(text); } };  // то же, что делает микрофон: для проверки без голоса
  }

  // ---------- пульт суфлёра: телефон управляет суфлёром у камеры ----------
  async function pageRemote(view) {
    view.innerHTML = `<div class="rm">
      <div class="rm-top"><div><h1>Пульт</h1><p class="faint">управляет суфлёром, открытым на другом устройстве</p></div><span class="rm-on badge">ищу суфлёр…</span></div>
      <div class="rm-now card"><div class="card-b"><div class="rm-title"></div><div class="rm-sec faint"></div>
        <div class="pp-prog rm-prog"><i></i></div><div class="rm-meta faint"></div><div class="rm-line"></div></div></div>
      <div class="rm-off note hidden"><b>Суфлёр не открыт</b>На устройстве у камеры открой Студию → Суфлёр → текст → «Читать». Пульт подхватит его сам — нужен тот же вход в Студию.</div>
      <div class="rm-pad">
        <button class="rm-b" data-c="prev" aria-label="Предыдущий сюжет">◀<small>сюжет</small></button>
        <button class="rm-b rm-play" data-c="toggle" aria-label="Пуск или пауза">▶</button>
        <button class="rm-b" data-c="next" aria-label="Следующий сюжет">▶<small>сюжет</small></button>
        <button class="rm-b" data-c="back">↺<small>абзац назад</small></button>
        <button class="rm-b" data-c="slower">−<small>медленнее</small></button>
        <button class="rm-b" data-c="faster">+<small>быстрее</small></button>
        <button class="rm-b" data-c="smaller">A−<small>шрифт</small></button>
        <button class="rm-b" data-c="bigger">A+<small>шрифт</small></button>
        <button class="rm-b" data-c="mirror">⇋<small>зеркало</small></button>
        <button class="rm-b rm-wide" data-c="start">⏮<small>в начало</small></button>
      </div></div>`;
    const $$ = q => view.querySelector(q);
    let st = null, busy = false, stop = false;
    const draw = r => {
      st = r.online ? r.state : null;
      const on = $$('.rm-on');
      on.textContent = st ? 'на связи' : 'суфлёр не открыт';
      on.className = 'rm-on badge ' + (st ? 'ok' : '');
      $$('.rm-off').classList.toggle('hidden', !!st);
      $$('.rm-now').classList.toggle('hidden', !st);
      view.querySelectorAll('.rm-b').forEach(b => { b.disabled = !st; });
      if (!st) return;
      $$('.rm-title').textContent = st.title || 'Текст';
      $$('.rm-sec').textContent = st.sec && st.sec !== st.title ? st.sec : '';
      $$('.rm-prog i').style.width = (st.pct || 0) + '%';
      $$('.rm-meta').textContent = [st.counting ? 'отсчёт…' : st.done ? 'конец текста' : st.playing ? 'идёт' : 'пауза', st.left ? 'осталось ' + st.left : '',
        st.wpm + ' сл/мин', st.mirror ? 'зеркало' : ''].filter(Boolean).join(' · ');
      $$('.rm-line').textContent = st.line || '';
      const play = $$('.rm-play');
      play.textContent = st.playing || st.counting ? '⏸' : '▶';
      play.classList.toggle('on', !!(st.playing || st.counting));
    };
    view.querySelectorAll('.rm-b').forEach(b => b.addEventListener('click', async () => {
      if (navigator.vibrate) navigator.vibrate(12);
      busy = true;
      try { draw(await api('/api/prompter/remote/cmd', { body: { cmd: b.dataset.c } })); } catch (e) { toast(e.message, true); }
      busy = false;
    }));
    const here = () => location.hash.split('?')[0] === '#/remote';
    const gen = pageRemote.gen = (pageRemote.gen || 0) + 1;  // ушёл и вернулся — старый опрос сам закончится
    while (!stop && here() && gen === pageRemote.gen) {  // пока открыт пульт — раз в 0,7 с спрашиваем, что в суфлёре
      if (!busy) { try { draw(await api('/api/prompter/remote')); } catch (e) { if (!here()) break; } }
      await new Promise(r => setTimeout(r, 700));
      if (!document.body.contains(view.querySelector('.rm'))) stop = true;
    }
  }

  // ---------- Журнал ----------
  const isErr = r => ['error', 'crashed'].includes(r.status);
  function runRow(r, o = {}) {
    const [tone, label] = RUN_TONE[r.status] || ['', r.status];
    const err = r.error ? `${r.error.node ? r.error.node + ': ' : ''}${r.error.message || ''}` : '';
    const acked = isErr(r) && r.ack;
    return `<li class="click${acked ? ' acked' : ''}" data-run="${esc(r.id)}"><span class="dot ${acked ? '' : tone.split(' ')[0]}" title="${esc(label)}"></span>
      <div class="grow"><div class="title">${esc(r.workflow)}</div><div class="meta"><span>${when(r.started_at)}</span><span>${dur(r.duration_s)}</span><span class="faint">№${esc(r.id)}</span></div>
      ${err ? `<div class="errtxt">${esc(err)}</div>` : ''}</div><div class="side-val">${acked ? badge('разобрано', '') : badge(label, tone)}
      ${o.ack && isErr(r) && !r.ack ? `<button class="btn small" data-ack="${esc(r.id)}" title="Ошибка больше не будет гореть красным в меню">Разобрано</button>` : ''}</div></li>`;
  }
  function bindRuns(root) {
    root.querySelectorAll('[data-run]').forEach(el => el.addEventListener('click', ev => { if (!ev.target.closest('[data-ack]')) openRun(el.dataset.run); }));
    root.querySelectorAll('[data-ack]').forEach(b => b.addEventListener('click', async ev => {
      ev.stopPropagation();
      b.disabled = true;
      try {
        await api('/api/runs/ack', { body: { ids: [b.dataset.ack] } });
        const li = b.closest('li');
        li.classList.add('acked');
        li.querySelector('.dot').className = 'dot';
        b.closest('.side-val').innerHTML = badge('разобрано', '');
        state.errors24 = Math.max(0, state.errors24 - 1); markNav();
      } catch (e) { toast(e.message, true); b.disabled = false; }
    }));
  }

  async function pageLogs(view, params) {
    const mode = ['important', 'all', 'errors'].includes(params.get('view')) ? params.get('view') : 'important';
    const seg = `<div class="seg">${[['important', 'Важные'], ['all', 'Все'], ['errors', 'Ошибки']].map(([k, t]) =>
      `<button data-v="${k}" class="${k === mode ? 'on' : ''}">${t}</button>`).join('')}</div>`;
    view.innerHTML = head('Журнал', 'Каждый запуск конвейера. Нажми на строку — увидишь, где и что сломалось.',
      `${seg}<button class="btn" id="rf">${I.refresh}Обновить</button><button class="btn hidden" id="ackall" title="Все ошибки за неделю — разобраны: красный счётчик в меню погаснет">Всё разобрано</button>${reportBtn}`) +
      `<div class="note" style="margin-bottom:16px">Если что-то пошло не так — нажми «Скачать отчёт JSON» и пришли файл Claude. Ключи и токены в файле скрыты.</div>
       <div class="card"><div class="card-b flush" id="runs">${loading()}</div></div>
       <div class="faint" id="quiet" style="margin-top:10px;font-size:12.5px"></div>
       <div style="text-align:center;margin-top:14px"><button class="btn hidden" id="more">Показать ещё</button></div>`;
    view.querySelectorAll('[data-v]').forEach(b => b.addEventListener('click', () => { location.hash = '#/logs' + (b.dataset.v === 'important' ? '' : '?view=' + b.dataset.v); }));
    $('#rf').addEventListener('click', () => route());
    let cursor = null, hidden = 0;
    const box = $('#runs');
    async function load(append) {
      let d;
      try { d = await api(`/api/runs?limit=40&view=${mode}` + (cursor ? '&cursor=' + encodeURIComponent(cursor) : '')); }
      catch (e) { box.innerHTML = `<div class="empty"><b>Журнал недоступен</b>${esc(e.message)}</div>`; return; }
      cursor = d.next_cursor;
      const html = (d.runs || []).map(r => runRow(r, { ack: true })).join('');
      if ((d.runs || []).some(r => isErr(r) && !r.ack)) $('#ackall').classList.remove('hidden');
      if (append) box.querySelector('ul').insertAdjacentHTML('beforeend', html);
      else box.innerHTML = html ? `<ul class="rows">${html}</ul>` : `<div class="empty"><b>${mode === 'errors' ? 'Ошибок нет' : 'Запусков нет'}</b></div>`;
      hidden += d.hidden_quiet || 0;
      $('#quiet').textContent = mode === 'important' && hidden ? `Скрыто пустых проверок по расписанию: ${hidden} (монтаж смотрит папку каждые 2 минуты). Показать их — вкладка «Все».` : '';
      bindRuns(box);
      $('#more').classList.toggle('hidden', !cursor);
      // (03.12) открыл журнал — ошибки увидел: красная цифра в меню гаснет, как у других разделов. В списке они пока красные — чтобы было видно, какие новые
      const fresh = (d.runs || []).filter(r => isErr(r) && !r.ack).map(r => String(r.id));
      if (fresh.length) {
        api('/api/runs/ack', { body: { ids: fresh } }).then(() => {
          state.errors24 = 0; markNav(true);
        }).catch(() => { /* не вышло — останется кнопка «Всё разобрано» */ });
      }
    }
    $('#more').addEventListener('click', () => load(true));
    $('#ackall').addEventListener('click', async ev => {
      if (!confirm('Отметить все ошибки за неделю как разобранные? Они останутся в журнале, но перестанут гореть красным в меню и на «Обзоре».')) return;
      ev.target.disabled = true;
      try { const r = await api('/api/runs/ack', { body: { all: true } }); toast(r.acked ? `Отмечено: ${r.acked}` : 'Новых ошибок нет'); state.errors24 = 0; markNav(); route(); }
      catch (e) { toast(e.message, true); ev.target.disabled = false; }
    });
    load(false);
    if (params.get('run')) openRun(params.get('run'));   // ссылка из сообщения о сбое (23.12)
  }

  async function openRun(id) {
    const d0 = drawer('Запуск №' + esc(id), '', loading());
    let r;
    try { r = await api('/api/runs/' + encodeURIComponent(id)); } catch (e) { d0.querySelector('.d-b').innerHTML = failBox(e.message); return; }
    const [tone, label] = RUN_TONE[r.status] || ['', r.status];
    d0.querySelector('.d-h h2').textContent = r.workflow || 'Запуск';
    d0.querySelector('.d-h h2').insertAdjacentHTML('afterend', `<div class="muted" style="margin-top:4px">№${esc(r.id)} · ${dt(r.started_at)}</div>`);
    const nodes = r.nodes || [];
    const slow = Math.max(1, ...nodes.map(n => n.ms || 0));
    d0.querySelector('.d-b').innerHTML = `
      <div class="actions" style="margin-bottom:16px">${badge(label, tone)}
        <a class="btn small" href="/api/runs/${encodeURIComponent(r.id)}/download" download>${I.download}Скачать JSON</a>
        ${r.n8n_link ? `<a class="btn small" href="${esc(r.n8n_link)}" target="_blank" rel="noopener">${I.ext}Открыть в n8n</a>` : ''}
        ${r.live ? `<button class="btn small" id="rstop">Остановить</button>` : ''}${r.by === 'studio' ? '<span class="faint">вела Студия</span>' : ''}</div>
      ${r.error ? `<div class="errbox"><b>${esc(r.error.node || 'Ошибка')}</b><div style="margin-top:4px">${esc(r.error.message || '')}</div>
        ${r.error.description ? `<div class="muted" style="margin-top:6px">${esc(r.error.description)}</div>` : ''}</div>` : ''}
      <div class="section-t">Как прошло</div>
      <dl class="kv"><dt>Начало</dt><dd>${dt(r.started_at)}</dd><dt>Длительность</dt><dd>${dur(r.duration_s)}</dd>
        <dt>Шагов выполнено</dt><dd>${r.nodes_total}</dd><dt>Последний шаг</dt><dd>${esc(r.last_node || '—')}</dd></dl>
      <div class="section-t">Шаги по порядку</div>
      <div class="card scroll-x"><table class="table"><tr><th>Шаг</th><th class="r">Время</th><th class="r">Элементов</th></tr>
        ${nodes.map(n => `<tr><td><span class="dot ${n.error ? 'err' : n.status === 'success' ? 'ok' : 'warn'}" style="display:inline-block;margin-right:8px"></span>${esc(n.node)}
          ${n.error ? `<div class="errtxt" style="white-space:normal">${esc(n.error.message || '')}</div>` : ''}
          <div class="bar" style="height:3px;margin-top:6px"><i style="width:${Math.round((n.ms || 0) / slow * 100)}%"></i></div></td>
          <td class="r num">${n.ms != null ? (n.ms >= 1000 ? (n.ms / 1000).toFixed(1) + ' с' : n.ms + ' мс') : '—'}</td><td class="r num">${n.items ?? '—'}</td></tr>`).join('')}
      </table></div>`;
    const st = d0.querySelector('#rstop');
    if (st) st.addEventListener('click', async () => {
      if (!confirm('Остановить этот запуск? Начатое не доделается.')) return;
      st.disabled = true;
      try { await api(`/api/runs/${encodeURIComponent(r.id)}/stop`, { body: {} }); toast('Останавливаю — закончит текущий шаг'); } catch (e) { toast(e.message, true); }
    });
  }

  // ---------- Расходы ----------
  function chart(byDay) {
    const map = Object.fromEntries((byDay || []).map(d => [d.day, d.usd]));
    const days = [];
    for (let i = 29; i >= 0; i--) {
      const d = new Date(Date.now() - i * 86400000);
      const key = fYMD.format(d);
      days.push({ key, label: fDay.format(d), usd: map[key] || 0 });
    }
    const max = Math.max(0.01, ...days.map(d => d.usd));
    return `<div class="chart">${days.map(d => `<div class="col ${d.usd ? '' : 'zero'}" title="${esc(d.label)}: ${money(d.usd)}"><i style="height:${Math.max(1.5, d.usd / max * 100)}%"></i></div>`).join('')}</div>
      <div class="chart-axis"><span>${esc(days[0].label)}</span><span>${esc(days[15].label)}</span><span>сегодня</span></div>`;
  }

  async function pageCosts(view) {
    view.innerHTML = head('Расходы', 'Сколько стоит Claude: по дням, моделям и процессам', `<button class="btn" id="scan">${I.refresh}Пересчитать</button>`) + loading();
    let d;
    try { d = await api('/api/costs?days=30'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const b = d.balance || {};
    view.innerHTML = head('Расходы', 'Сколько стоит Claude: по дням, моделям и процессам', `<button class="btn" id="scan">${I.refresh}Пересчитать</button>`) + `
      <div class="card" style="margin-bottom:16px"><div class="card-h"><h2>Баланс Claude</h2>${b.known ? (b.low ? badge('пора пополнить', 'err') : badge('в порядке', 'ok')) : ''}</div>
        <div class="card-b"><div class="grid two">
          <div>${b.known ? `<div class="big-num num" style="${b.low ? 'color:var(--err)' : ''}">${money(b.estimate)}</div>
            <div class="muted" style="margin-top:6px">оценка: записано ${money(b.baseline_usd)} ${dt(b.baseline_at)}, потрачено с тех пор ${money(b.spent_since)}</div>`
            : `<div class="big-num" style="font-size:24px">Остаток не указан</div><div class="muted" style="margin-top:6px">Впиши, сколько сейчас на счету в Claude Console — дальше Студия будет вычитать расходы сама.</div>`}
            <div class="note" style="margin-top:14px">Студия считает траты конвейера и Mario по данным запусков n8n. Точный остаток — в Claude Console → Billing; после пополнения впиши новую сумму сюда.</div></div>
          <div>
            <div class="form-row"><label for="bal">Сейчас на счету, $</label></div>
            <div class="form-row" style="margin:6px 0 16px"><input class="input num" id="bal" inputmode="decimal" placeholder="например 19.75" style="width:160px"><button class="btn primary" id="balsave">Сохранить</button></div>
            <div class="form-row"><label for="thr">Предупредить в Telegram, когда останется, $</label></div>
            <div class="form-row" style="margin-top:6px"><input class="input num" id="thr" inputmode="decimal" value="${esc(b.threshold ?? 5)}" style="width:100px"><button class="btn" id="thrsave">Сохранить порог</button></div>
          </div></div></div></div>
      <div class="grid kpis">
        <div class="kpi card"><div class="label">Сегодня</div><div class="value num">${money(d.today)}</div></div>
        <div class="kpi card"><div class="label">7 дней</div><div class="value num">${money(d.d7)}</div></div>
        <div class="kpi card"><div class="label">30 дней</div><div class="value num">${money(d.d30)}</div></div>
        <div class="kpi card"><div class="label">Всего учтено</div><div class="value num">${money(d.total)}</div><div class="sub">${d.runs} ${plural(d.runs, 'запуск', 'запуска', 'запусков')}</div></div>
      </div>
      <div class="card" style="margin-bottom:16px"><div class="card-h"><h2>По дням, 30 дней</h2></div><div class="card-b">${chart(d.by_day)}</div></div>
      <div class="grid two">
        <div class="card"><div class="card-h"><h2>По процессам</h2></div><div class="card-b flush scroll-x">${d.by_workflow.length ? `<table class="table"><tr><th>Процесс</th><th class="r">Запусков</th><th class="r">$</th></tr>
          ${d.by_workflow.map(w => `<tr><td>${esc(w.workflow)}</td><td class="r num">${w.runs}</td><td class="r num">${money(w.usd)}</td></tr>`).join('')}</table>` : '<div class="empty">Пока нет данных</div>'}</div></div>
        <div class="card"><div class="card-h"><h2>По моделям</h2></div><div class="card-b flush scroll-x">${d.by_model.length ? `<table class="table"><tr><th>Модель</th><th class="r">Вход / выход</th><th class="r">$</th></tr>
          ${d.by_model.map(m => `<tr><td class="mono">${esc(m.model)}</td><td class="r num">${Number(m.input_tokens || 0).toLocaleString('ru-RU')} / ${Number(m.output_tokens || 0).toLocaleString('ru-RU')}</td><td class="r num">${money(m.usd)}</td></tr>`).join('')}</table>` : '<div class="empty">Пока нет данных</div>'}</div></div>
      </div>`;
    $('#balsave').addEventListener('click', async () => {
      try { await api('/api/balance', { body: { amount: $('#bal').value } }); toast('Остаток сохранён'); route(); } catch (e) { toast(e.message, true); }
    });
    $('#thrsave').addEventListener('click', async () => {
      try { await api('/api/balance/threshold', { body: { value: $('#thr').value } }); toast('Порог сохранён'); route(); } catch (e) { toast(e.message, true); }
    });
    $('#scan').addEventListener('click', async ev => {
      ev.target.disabled = true;
      try { const r = await api('/api/costs/scan', { method: 'POST' }); toast('Готово: новых запусков ' + r.scanned); route(); } catch (e) { toast(e.message, true); ev.target.disabled = false; }
    });
  }

  // ---------- Источники ----------
  const SRC_IC = { rss: I.globe, telegram: I.tg, youtube: I.yt };
  const SRC_TONE = { ok: 'ok', err: 'err', warn: 'warn', off: '', new: 'info' };
  const WEIGHTS = [[1, 'обычный'], [2, 'важный'], [3, 'главный']];
  let SRC_FILTER = 'all';  // какие источники показывать: все, только включённые, только выключенные
  let SRC_DIR = null;      // открытое направление («папка»), например «Новости»
  let SRC_GROUP = 'all';   // открытая вкладка группы
  const DIR_LABEL = { news: 'Новости' };
  const dirLabel = x => DIR_LABEL[x] || x;

  function hostOf(s) {
    if (s.type === 'telegram') return '@' + s.url;
    if (s.type === 'youtube' && !s.site_url) return 'youtube.com';
    try { return new URL(s.site_url || s.url).host.replace(/^www\./, ''); } catch (e) { return s.url; }
  }
  // группы для выпадающего списка; «none» — без группы
  const roleOptions = (roles, cur) => roles.map(r => `<option value="${esc(r.key)}"${r.key === cur ? ' selected' : ''}>${esc(r.label)}</option>`).join('') +
    `<option value="none"${!cur || cur === 'none' ? ' selected' : ''}>Без группы</option>`;
  const roleLabel = (roles, key) => key === 'auto' ? 'группу определит Студия' : (!key || key === 'none') ? 'без группы' : ((roles.find(r => r.key === key) || {}).label || key);
  function roleFromHeader(text, roles) {
    const t = text.toLowerCase();
    if (/без групп/.test(t)) return 'none';
    const hit = roles.find(r => t.includes(r.label.toLowerCase()) || t.includes(r.key));
    if (hit) return hit.key;
    const map = [['первоисточ', 'official'], ['официал', 'official'], ['украин', 'ua_media'], ['фронт', 'front'], ['росси', 'ru_inside'],
      ['мир', 'world'], ['сша', 'world'], ['мнени', 'opinion'], ['резонанс', 'resonance'], ['z-канал', 'propaganda'], ['военкор', 'propaganda'], ['разбор', 'opinion'], ['сигнал', 'signal'], ['пропаганд', 'signal']];
    const m = map.find(([k]) => t.includes(k));
    return m ? m[1] : 'auto';
  }
  function parseBulk(text, roles, defRole) {
    const out = [];
    let role = defRole || 'auto';
    for (const raw of String(text || '').split(/\r?\n/)) {
      const line = raw.trim();
      if (!line) continue;
      if (line.startsWith('#')) { role = roleFromHeader(line.slice(1), roles); continue; }
      const parts = line.split('|').map(x => x.trim());
      let link = parts[0], name = parts[1] || '';
      if (!/[./@]/.test(link) && parts[1] && /[./@]/.test(parts[1])) { link = parts[1]; name = parts[0]; }
      out.push({ link, name, role });
    }
    return out;
  }

  function srcRow(s, dirs, roles) {
    const st = s.enabled && (s.state === 'ok' || s.state === 'warn')
      ? `<span>${s.d1} за сутки · ${s.d7} за неделю${s.last_item_at ? ' · последний ' + when(s.last_item_at) : ''}</span>` : '';
    // рейтинг (03.12): сколько материалов источника за 30 дней попало в сценарии
    const used = s.enabled && s.d30 ? `<span title="материалов источника за 30 дней, на которые ссылались сценарии">в сценариях: ${s.used30 || 0} из ${s.d30}${s.scripts30 ? ` (${s.scripts30} выпуск.)` : ''}</span>` : '';
    const sel = `<select class="inline-sel" data-move="${s.id}" aria-label="Группа источника «${esc(s.name)}»" title="Перенести в другую группу">${roleOptions(roles, s.role || 'none')}</select>`;
    const tip = !s.role && s.role_guess
      ? `<div class="guess"><span>Подходит группа <b>«${esc(s.role_guess_label)}»</b>${s.role_guess_why ? ' — ' + esc(s.role_guess_why) : ''}</span>
          <button class="btn small" data-accept="${esc(s.role_guess)}">Перенести</button></div>` : '';
    return `<li data-id="${s.id}" class="src${s.enabled ? '' : ' off'}">
      <div class="src-ic ${esc(s.type)}">${SRC_IC[s.type] || I.rss}</div>
      <div class="grow">
        <div class="title">${esc(s.name)}</div>
        <div class="meta"><a href="${esc(s.site_url || s.url)}" target="_blank" rel="noopener">${esc(hostOf(s))}</a><span>${esc(s.type_label)}</span>
          <span>${esc(s.weight_label)}</span>${dirs.length > 1 ? `<span>${esc(s.direction_id)}</span>` : ''}<span class="grp">группа: ${sel}</span></div>
        <div class="meta"><span class="st ${SRC_TONE[s.state] || ''}">${esc(s.state_text)}</span>${st}${used}</div>
        <div class="meta"><span>Берём: ${esc(s.takes || '—')}</span>${s.total ? `<a href="#/sources?src=${s.id}">материалы (${s.total}) →</a>` : ''}</div>
        ${tip}
      </div>
      <div class="src-act">
        <label class="switch" title="${s.enabled ? 'Выключить' : 'Включить'}"><input type="checkbox" data-toggle="${s.id}" aria-label="Включён"${s.enabled ? ' checked' : ''}><i></i></label>
        <button class="btn small icon" data-act="edit" title="Изменить" aria-label="Изменить">${I.pencil}</button>
        <button class="btn small icon" data-act="del" title="Удалить" aria-label="Удалить">${I.trash}</button>
      </div></li>`;
  }
  function srcEditForm(s, dirs, roles) {
    return `<div class="src-ic ${esc(s.type)}">${SRC_IC[s.type] || I.rss}</div>
      <div class="grow src-form">
        <input class="input" data-f="name" value="${esc(s.name)}" maxlength="120" placeholder="Название">
        <select class="input" data-f="role" aria-label="Группа">${roleOptions(roles, s.role || 'none')}</select>
        <select class="input" data-f="weight">${WEIGHTS.map(([v, t]) => `<option value="${v}"${v === s.weight ? ' selected' : ''}>Важность: ${t}</option>`).join('')}</select>
        ${dirs.length > 1 ? `<select class="input" data-f="direction_id">${dirs.map(x => `<option${x === s.direction_id ? ' selected' : ''}>${esc(x)}</option>`).join('')}</select>` : ''}
      </div>
      <div class="src-act"><button class="btn small primary" data-act="save">Сохранить</button><button class="btn small" data-act="cancel">Отмена</button></div>`;
  }
  function itemBadge(it) {
    if (it.content_kind === 'transcript') return badge('расшифровка', 'ok');
    if (it.content_kind === 'article' || it.content_kind === 'post') return badge('полный текст', 'ok');
    if (it.content_kind === 'description') return badge('только описание', 'warn');
    if (it.content_error) return badge('текст не достали', 'warn');
    return badge('текст скоро', 'plain');
  }
  const itemRow = it => `<li class="click${it.in_script === false ? ' off' : ''}" data-item="${it.id}"><div class="grow"><div class="title">${esc(it.title || it.url)}</div>
    <div class="meta"><span>${esc(it.source_name || '—')}</span><span>${when(it.published_at || it.collected_at)}</span>${itemBadge(it)}${it.source_role === 'signal' ? badge('только сигнал', 'warn') : it.source_role === 'propaganda' ? badge('пропаганда: только рубрика Z', 'warn') : it.source_role === 'resonance' ? badge('соцсети: только сигнал', 'warn') : ''}${it.in_script === false ? badge('источник выключен — не в сценарии', 'plain') : ''}${it.used_in ? badge('в выпуске', 'ok') : ''}</div></div></li>`;

  function ytLink(url, sec) {
    const m = String(url || '').match(/[?&]v=([A-Za-z0-9_-]{11})/);
    return m ? `https://www.youtube.com/watch?v=${m[1]}&t=${sec}s` : null;
  }
  async function openItem(id) {
    const d = drawer('Материал', '', loading());
    let it;
    try { it = await api('/api/items/' + id); } catch (e) { d.querySelector('.d-b').innerHTML = failBox(e.message); return; }
    d.querySelector('.d-h h2').textContent = it.title || 'Материал';
    d.querySelector('.d-h h2').insertAdjacentHTML('afterend', `<div class="muted" style="margin-top:4px">${esc(it.src_name || it.source_name || '')} · ${dt(it.published_at || it.collected_at)}</div>`);
    const isImg = it.media_url && /\.(jpe?g|png|webp|gif)(\?|$)/i.test(it.media_url);
    let text = '';
    if (it.content) {
      text = it.content.split(/\n+/).filter(Boolean).map(line => {
        let h = esc(line);
        if (it.content_kind === 'transcript') {
          h = h.replace(/^\[(?:(\d+):)?(\d\d):(\d\d)\]/, (m0, hh, mm, ss) => {
            const link = ytLink(it.url, Number(hh || 0) * 3600 + Number(mm) * 60 + Number(ss));
            return link ? `<a class="ts" href="${link}" target="_blank" rel="noopener">${hh ? hh + ':' : ''}${mm}:${ss}</a>` : m0;
          });
        }
        return `<p>${h}</p>`;
      }).join('');
    }
    const why = it.content_error ? `Не получилось достать текст: ${esc(it.content_error)}.` : 'Текст ещё не достали — он появится после следующего сбора.';
    d.querySelector('.d-b').innerHTML = `
      <div class="actions" style="margin-bottom:14px"><a class="btn small" href="${esc(it.url)}" target="_blank" rel="noopener">${I.ext}Открыть оригинал</a>
        ${it.media_url && !isImg ? `<a class="btn small" href="${esc(it.media_url)}" target="_blank" rel="noopener">${I.ext}Фото или видео</a>` : ''}
        ${it.used_in ? badge('использован в выпуске', 'ok') : ''}</div>
      ${isImg ? `<img class="item-media" src="${esc(it.media_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ''}
      ${it.content_kind === 'description' ? `<div class="note warnnote" style="margin-bottom:12px">Это только описание видео. ${esc(it.content_error ? 'Расшифровку взять не получилось: ' + it.content_error + '.' : 'Расшифровку попробуем взять при следующем сборе.')}</div>` : ''}
      <div class="section-t">${esc(it.content_label || 'Текст')}${it.content_chars ? ` · ${Number(it.content_chars).toLocaleString('ru-RU')} знаков` : ''}</div>
      ${text ? `<div class="item-text">${text}</div>` : `<p class="muted">${why}</p>${it.summary ? `<div class="item-text"><p>${esc(it.summary)}</p></div>` : ''}`}`;
  }

  const hashParams = () => new URLSearchParams(location.hash.split('?')[1] || '');
  function refreshSources(view, delays = [6000, 20000]) {
    delays.forEach(ms => setTimeout(() => {
      if (location.hash.split('?')[0] === '#/sources' && !document.querySelector('.add-src, li.src.editing, .drawer')) pageSources(view, hashParams());
    }, ms));
  }

  function applySrcFilter(root) {
    const rows = root.querySelectorAll('li.src');
    rows.forEach(li => {
      const off = li.classList.contains('off');
      li.classList.toggle('hidden', SRC_FILTER === 'on' ? off : SRC_FILTER === 'off' ? !off : false);
    });
    let shown = 0;
    root.querySelectorAll('.src-group').forEach(g => {
      const n = g.querySelectorAll('li.src:not(.hidden)').length;
      const mine = SRC_GROUP === 'all' || g.dataset.role === SRC_GROUP;
      if (mine) shown += n;
      g.classList.toggle('hidden', !n || !mine);
    });
    root.querySelectorAll('[data-filter]').forEach(b => { const on = b.dataset.filter === SRC_FILTER; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });
    root.querySelectorAll('[data-gtab]').forEach(b => { const on = b.dataset.gtab === SRC_GROUP; b.classList.toggle('on', on); b.setAttribute('aria-selected', String(on)); });
    const note = root.querySelector('#filtnote');
    if (note) note.textContent = rows.length && !shown ? (SRC_FILTER === 'off' ? 'выключенных здесь нет' : SRC_FILTER === 'on' ? 'включённых здесь нет' : '') : '';
  }

  async function pageSources(view, params) {
    const srcId = params && params.get ? params.get('src') : null;
    const actions = `<button class="btn" id="collect">${I.refresh}Собрать сейчас</button><button class="btn" id="bulksrc">${I.plus}Добавить списком</button>` +
      `<button class="btn primary" id="addsrc">${I.plus}Добавить источник</button>`;
    const title = 'Источники', sub = 'Сайты, Telegram- и YouTube-каналы, из которых конвейер берёт новости';
    if (!view.querySelector('.src-page')) view.innerHTML = head(title, sub, actions) + loading();
    let d;
    try { d = await api('/api/sources' + (srcId ? '?src=' + encodeURIComponent(srcId) : '')); } catch (e) { view.innerHTML = head(title, sub) + failBox(e.message); return; }
    const all = d.sources || [], dirs = d.directions || ['news'], col = d.collector || {}, roles = d.roles || [];
    if (!SRC_DIR || !dirs.includes(SRC_DIR)) SRC_DIR = dirs.includes('news') ? 'news' : dirs[0];
    // направление — «папка»: свои источники и свои выпуски (сейчас одно — «Новости»)
    const list = all.filter(s => s.direction_id === SRC_DIR), items = (d.items || []).filter(it => !it.direction_id || it.direction_id === SRC_DIR);
    const on = list.filter(s => s.enabled).length;
    const one = srcId ? list.find(s => String(s.id) === String(srcId)) : null;
    const yt = col.youtube_transcripts || {}, ap = col.apify || {};
    const ytNote = !list.some(s => s.type === 'youtube' && s.enabled) ? ''
      : yt.status === 'ok' ? `<div class="note" style="margin-bottom:16px">Расшифровки YouTube работают: у новых видео будет текст того, что в них говорят.</div>`
      : yt.status !== 'blocked' ? ''
      : !ap.connected ? `<div class="note warnnote" style="margin-bottom:16px">YouTube не отдаёт расшифровки нашему серверу, поэтому из видео пока берутся только название и описание.
          Подключи Apify — и у видео будет полный текст: <a href="#/settings">Настройки → Ключи сервисов</a>.</div>`
      : ap.budget_hit ? `<div class="note warnnote" style="margin-bottom:16px">Расшифровки через Apify на паузе: в этом месяце потрачено $${Number(ap.used_usd || 0).toFixed(2)} — это твой лимит. Поднять его можно в <a href="#/settings">Настройках</a>.</div>`
      : ap.last_status === 'error' ? `<div class="note warnnote" style="margin-bottom:16px">Apify не сработал: ${esc(ap.last_error || 'ошибка')}. Проверь ключ в <a href="#/settings">Настройках</a>.</div>`
      : `<div class="note" style="margin-bottom:16px">Расшифровки YouTube идут через Apify: сегодня ${ap.today_got || 0} ${plural(ap.today_got || 0, 'видео', 'видео', 'видео')} из ${ap.per_day} в сутки, шортсы не берём.${ap.used_usd != null ? ` В этом месяце на Apify потрачено $${Number(ap.used_usd).toFixed(2)} из $${Number(ap.monthly_limit_usd).toFixed(2)}.` : ''}</div>`;
    // группы: в порядке ролей, потом «без группы»; внутри — сначала включённые
    const groups = roles.map(r => ({ ...r, list: list.filter(s => s.role === r.key) }));
    const loose = list.filter(s => !s.role || !roles.some(r => r.key === s.role));
    const known = loose.filter(s => s.role_guess).length;
    if (loose.length) groups.push({ key: 'none', label: 'Без группы', list: loose, known,
      hint: known ? `Студия узнаёт ${known} из ${loose.length}: нажми «Разложить по группам» или выбери группу в строке источника`
        : 'выбери группу в строке источника — так сценарист точнее понимает, чему верить' });
    const groupCard = g => {
      const n = g.list.length, gon = g.list.filter(s => s.enabled).length;
      const sorted = [...g.list].sort((a, b) => (b.enabled - a.enabled) || a.name.localeCompare(b.name, 'ru'));
      return `<div class="card src-group${['signal', 'propaganda', 'resonance'].includes(g.key) ? ' sig' : ''}${g.key === 'none' ? ' loose' : ''}" data-role="${esc(g.key)}">
        <div class="card-h"><div class="grow"><h2>${esc(g.label)} <span class="muted cnt">· включено ${gon} из ${n}</span></h2><div class="muted small">${esc(g.hint)}</div></div>
          ${g.key === 'none' && g.known ? `<button class="btn small primary" data-autogroup>Разложить по группам</button>` : ''}
          <label class="switch" title="${gon ? 'Выключить всю группу' : 'Включить всю группу'}"><input type="checkbox" data-group="${esc(g.key)}" aria-label="Вся группа «${esc(g.label)}»"${gon === n ? ' checked' : ''}${gon && gon < n ? ' data-mixed="1"' : ''}><i></i></label></div>
        <ul class="rows src-list">${sorted.map(s => srcRow(s, dirs, roles)).join('')}</ul></div>`;
    };
    const summary = `<div class="card src-sum" style="margin-bottom:12px"><div class="card-b">
        <div class="sum-row">
          <div class="sum-num"><span class="big-num">${on}</span><span class="muted"> из ${list.length}</span><div class="muted small">источников читает конвейер</div></div>
          <div class="sum-text">Включённые Студия собирает каждые 30 минут, и сценарий пишется только по ним. Выключенные не собираются и в сценарий не попадают. Сбор бесплатный.
            <div class="muted small" style="margin-top:6px">${col.running ? badge('идёт сбор', 'warn live') : `последний сбор: ${col.last_run_at ? when(col.last_run_at) : 'ещё не было'}`}</div></div>
          <div class="actions sum-act">${list.length ? `<button class="btn small" data-all="on">Включить все</button><button class="btn small" data-all="off">Выключить все</button>` : ''}</div>
        </div></div></div>`;
    const shownGroups = groups.filter(g => g.list.length);
    if (SRC_GROUP !== 'all' && !shownGroups.some(g => g.key === SRC_GROUP)) SRC_GROUP = 'all';
    const dirTabs = `<div class="dir-tabs" role="tablist" aria-label="Направления">${dirs.map(x => {
      const n = all.filter(s => s.direction_id === x).length;
      return `<button role="tab" class="dir-tab${x === SRC_DIR ? ' on' : ''}" data-dir="${esc(x)}" aria-selected="${x === SRC_DIR}">${I.rss}<span>${esc(dirLabel(x))}</span><span class="num">${n}</span></button>`;
    }).join('')}</div>`;
    const tools = list.length ? `<div class="src-tabs" role="tablist" aria-label="Группы источников">
        <button role="tab" data-gtab="all">Все группы <span class="num">${on}/${list.length}</span></button>${shownGroups.map(g =>
          `<button role="tab" data-gtab="${esc(g.key)}"${['signal', 'propaganda', 'resonance'].includes(g.key) ? ' class="sig"' : ''}>${esc(g.label)} <span class="num">${g.list.filter(s => s.enabled).length}/${g.list.length}</span></button>`).join('')}
      </div>
      <div class="src-tools"><span class="muted small">Показать:</span><div class="seg" role="group" aria-label="Какие источники показать">${
      [['all', 'Все'], ['on', 'Включённые'], ['off', 'Выключенные']]
        .map(([k, t]) => `<button data-filter="${k}">${t}</button>`).join('')}</div><span class="muted small" id="filtnote"></span>
        <span class="muted small src-tip">Цифры — включено / всего. Включённые конвейер читает, выключенные нет.</span></div>` : '';

    view.innerHTML = head(title, sub, actions) + `<div class="src-page">
      ${dirTabs}<div id="addbox"></div>${ytNote}${summary}${tools}
      ${list.length ? `<div class="src-groups">${shownGroups.map(groupCard).join('')}</div>`
        : `<div class="card" style="margin-bottom:16px"><div class="empty"><b>Источников пока нет</b>Нажми «Добавить списком» → «Вставить стартовый набор»: это проверенные источники, уже разложенные по группам. Или добавь по одной ссылке.</div></div>`}
      <div class="card" id="items" style="margin-top:16px"><div class="card-h"><h2>${one ? 'Материалы: ' + esc(one.name) : 'Последние материалы'}</h2>
          <span class="muted small">${one ? '<a href="#/sources">показать все →</a>' : 'нажми на материал, чтобы увидеть, что внутри'}</span></div>
        ${items.length ? `<ul class="rows item-list">${items.map(itemRow).join('')}</ul>` : '<div class="empty">Пока пусто — материалы появятся после первого сбора.</div>'}
      </div></div>`;
    view.querySelectorAll('input[data-mixed]').forEach(cb => { cb.indeterminate = true; });
    applySrcFilter(view);

    $('#collect').addEventListener('click', async ev => {
      const b = ev.currentTarget;
      b.disabled = true;
      try {
        const r = await api('/api/sources/collect', { body: {} });
        toast(r.started ? 'Сбор запущен — обновлю страницу через несколько секунд' : 'Сбор уже идёт');
        refreshSources(view);
      } catch (e) { toast(e.message, true); }
      setTimeout(() => { b.disabled = false; }, 4000);
    });
    $('#addsrc').addEventListener('click', () => openAddSource(view, dirs, roles));
    $('#bulksrc').addEventListener('click', () => openBulk(view, roles, !list.length));
    const itemsEl = $('.item-list', view);
    if (itemsEl) itemsEl.addEventListener('click', ev => { const li = ev.target.closest('li[data-item]'); if (li) openItem(li.dataset.item); });
    if (one) $('#items').scrollIntoView({ block: 'start' });

    const page = $('.src-page', view);
    const moveTo = async (id, role, el) => {
      if (el) el.disabled = true;
      try {
        await api('/api/sources/' + id, { method: 'PATCH', body: { role } });
        toast(role === 'none' ? 'Источник теперь без группы' : `Перенесён в группу «${roleLabel(roles, role)}»`);
        pageSources(view, hashParams());
      } catch (e) { toast(e.message, true); if (el) el.disabled = false; }
    };
    page.addEventListener('click', async ev => {
      const f = ev.target.closest('button[data-filter]');
      if (f) { SRC_FILTER = f.dataset.filter; applySrcFilter(view); return; }
      const gt = ev.target.closest('button[data-gtab]');
      if (gt) { SRC_GROUP = gt.dataset.gtab; applySrcFilter(view); return; }
      const dt = ev.target.closest('button[data-dir]');
      if (dt) { if (dt.dataset.dir !== SRC_DIR) { SRC_DIR = dt.dataset.dir; SRC_GROUP = 'all'; pageSources(view, hashParams()); } return; }
      const ag = ev.target.closest('button[data-autogroup]');
      if (ag) {
        ag.disabled = true;
        try {
          const r = await api('/api/sources/autogroup', { body: {} });
          toast(`Разложено по группам: ${r.moved.length}` + (r.left.length ? `. Без группы осталось ${r.left.length} — для них выбери группу сам` : ''));
          pageSources(view, hashParams());
        } catch (e) { toast(e.message, true); ag.disabled = false; }
        return;
      }
      const acc = ev.target.closest('button[data-accept]');
      if (acc) { const li = acc.closest('li[data-id]'); if (li) moveTo(Number(li.dataset.id), acc.dataset.accept, acc); return; }
      const all = ev.target.closest('button[data-all]');
      if (all) {
        const enable = all.dataset.all === 'on';
        if (!enable && !confirm('Выключить все источники? Конвейер перестанет собирать новости, пока не включишь хотя бы один.')) return;
        all.disabled = true;
        try { const r = await api('/api/sources/enable', { body: { enabled: enable, role: 'all' } }); toast(enable ? `Включено: ${r.changed}` : `Выключено: ${r.changed}`); pageSources(view, hashParams()); if (enable) refreshSources(view); }
        catch (e) { toast(e.message, true); all.disabled = false; }
        return;
      }
      const btn = ev.target.closest('button[data-act]');
      if (!btn) return;
      const li = btn.closest('li[data-id]');
      if (!li) return;
      const id = Number(li.dataset.id), s = list.find(x => x.id === id);
      const act = btn.dataset.act;
      if (act === 'edit') {
        li.classList.add('editing');
        li.innerHTML = srcEditForm(s, dirs, roles);
        $('[data-f=name]', li).focus();
      } else if (act === 'cancel') {
        li.outerHTML = srcRow(s, dirs, roles);
      } else if (act === 'save') {
        const body = { name: $('[data-f=name]', li).value, weight: Number($('[data-f=weight]', li).value), role: $('[data-f=role]', li).value };
        const dsel = $('[data-f=direction_id]', li);
        if (dsel) body.direction_id = dsel.value;
        btn.disabled = true;
        try { await api('/api/sources/' + id, { method: 'PATCH', body }); toast('Сохранено'); pageSources(view, hashParams()); }
        catch (e) { toast(e.message, true); btn.disabled = false; }
      } else if (act === 'del') {
        if (!confirm(`Удалить источник «${s.name}»?\nУже собранные материалы останутся, но в сценарий больше не попадут.`)) return;
        btn.disabled = true;
        try { await api('/api/sources/' + id, { method: 'DELETE' }); toast('Источник удалён'); pageSources(view, hashParams()); }
        catch (e) { toast(e.message, true); btn.disabled = false; }
      }
    });
    page.addEventListener('change', async ev => {
      const cb = ev.target;
      if (cb.dataset.move) {
        moveTo(Number(cb.dataset.move), cb.value, cb);
      } else if (cb.dataset.toggle) {
        cb.disabled = true;
        try {
          await api('/api/sources/' + cb.dataset.toggle, { method: 'PATCH', body: { enabled: cb.checked } });
          toast(cb.checked ? 'Включён — собираю свежее' : 'Выключен: не собирается и в сценарий не попадает');
          pageSources(view, hashParams());
          if (cb.checked) refreshSources(view);
        } catch (e) { cb.checked = !cb.checked; cb.disabled = false; toast(e.message, true); }
      } else if (cb.dataset.group) {
        const enable = cb.dataset.mixed ? true : cb.checked;
        cb.disabled = true;
        try {
          const r = await api('/api/sources/enable', { body: { enabled: enable, role: cb.dataset.group } });
          toast(enable ? `Группа включена (${r.changed})` : `Группа выключена (${r.changed})`);
          pageSources(view, hashParams());
          if (enable) refreshSources(view);
        } catch (e) { cb.checked = !cb.checked; cb.disabled = false; toast(e.message, true); }
      }
    });
  }

  function openBulk(view, roles, fillStarter) {
    const box = $('#addbox');
    box.innerHTML = `<div class="card add-src" style="margin-bottom:16px">
      <div class="card-h"><h2>Добавить списком</h2><button class="close" data-x aria-label="Закрыть">×</button></div>
      <div class="card-b">
        <div class="muted small" style="margin-bottom:8px">По одной ссылке в строке, можно с названием: <span class="mono">ссылка | название</span>.
          Строка <span class="mono"># Фронт</span> задаёт группу для ссылок под ней. Студия проверит каждую ссылку и добавит те, что работают.</div>
        <textarea class="input area" id="bulktext" rows="12" spellcheck="false" placeholder="# Фронт&#10;https://t.me/DeepStateUA | DeepState&#10;https://militarnyi.com/uk/"></textarea>
        <div class="muted small" id="starterinfo" style="margin-top:6px"></div>
        <div class="form-row" style="margin-top:10px">
          <select class="input" id="bulkrole" aria-label="Группа для строк без заголовка">
            <option value="auto" selected>Без заголовка — группу определит Студия</option>
            ${roles.map(r => `<option value="${esc(r.key)}">Без заголовка — ${esc(r.label)}</option>`).join('')}
            <option value="none">Без заголовка — без группы</option></select>
          <button class="btn" id="bulkstarter">Вставить стартовый набор</button>
          <button class="btn primary" id="bulkgo">Проверить и добавить</button>
        </div>
        <div id="bulkres"></div>
      </div></div>`;
    const ta = $('#bulktext');
    ta.focus();
    $('[data-x]', box).addEventListener('click', () => { box.innerHTML = ''; });
    let starter = null;
    const insertStarter = async () => {
      const b = $('#bulkstarter');
      b.disabled = true;
      try {
        starter = starter || await api('/api/sources/starter');
        ta.value = starter.text;
        const c = starter.check || {};
        let t = `Стартовый набор: ${starter.count} источников в ${starter.groups} группах.`;
        if (c.running) t += ' Сервер как раз проверяет их — это пара минут.';
        else if (c.checked_at && c.fresh) t += ` Сервер проверил их ${when(c.checked_at)}: открываются ${c.ok} из ${c.total}.` +
          (c.failed && c.failed.length ? ` Сейчас не открываются: ${c.failed.map(f => f.name).join(', ')}.` : '');
        $('#starterinfo').textContent = t;
      } catch (e) { toast(e.message, true); }
      b.disabled = false;
    };
    if (fillStarter) insertStarter();
    $('#bulkstarter').addEventListener('click', insertStarter);
    $('#bulkgo').addEventListener('click', async ev => {
      const go = ev.currentTarget;
      const todo = parseBulk(ta.value, roles, $('#bulkrole').value);
      if (!todo.length) { toast('Вставь хотя бы одну ссылку', true); return; }
      go.disabled = true; $('#bulkstarter').disabled = true; ta.readOnly = true;
      const res = $('#bulkres');
      res.innerHTML = `<div class="bulk-sum muted small" id="bulksum"></div><ul class="bulk-list">${todo.map((t, i) => `<li id="bk${i}"><span class="bk-st">…</span>
        <span class="bk-name">${esc(t.name || t.link)}</span><span class="faint small bk-grp">${esc(roleLabel(roles, t.role))}</span><span class="bk-msg muted small">ждёт проверки</span></li>`).join('')}</ul>`;
      const tally = { ok: 0, dup: 0, err: 0 };
      const sum = () => { $('#bulksum').textContent = `Добавлено: ${tally.ok} · уже были: ${tally.dup} · не получилось: ${tally.err} · осталось: ${todo.length - tally.ok - tally.dup - tally.err}`; };
      sum();
      let next = 0;
      const worker = async () => {
        while (next < todo.length) {
          const i = next++, t = todo[i], li = $('#bk' + i);
          li.querySelector('.bk-msg').textContent = 'проверяю…';
          try {
            const s = await api('/api/sources', { body: { link: t.link, name: t.name || undefined, role: t.role || 'auto' } });
            li.className = 'ok'; li.querySelector('.bk-st').textContent = '✓';
            li.querySelector('.bk-grp').textContent = s.role_label || 'без группы';
            li.querySelector('.bk-msg').textContent = `добавлен: ${s.type_label}`;
            tally.ok++;
          } catch (e) {
            const dup = /уже есть/.test(e.message);
            li.className = dup ? 'dup' : 'err'; li.querySelector('.bk-st').textContent = dup ? '=' : '✗';
            li.querySelector('.bk-msg').textContent = e.message;
            dup ? tally.dup++ : tally.err++;
          }
          sum();
        }
      };
      await Promise.all([worker(), worker(), worker()]);
      go.disabled = false; $('#bulkstarter').disabled = false; ta.readOnly = false;
      toast(`Готово: добавлено ${tally.ok}, уже были ${tally.dup}, не получилось ${tally.err}`, tally.err > 0 && !tally.ok);
      res.insertAdjacentHTML('beforeend', `<div class="form-row" style="margin-top:12px"><button class="btn primary" id="bulkdone">Показать список источников</button></div>`);
      $('#bulkdone').addEventListener('click', () => { box.innerHTML = ''; pageSources(view, hashParams()); refreshSources(view); });
    });
  }

  function openAddSource(view, dirs, roles) {
    const box = $('#addbox');
    box.innerHTML = `<div class="card add-src" style="margin-bottom:16px">
      <div class="card-h"><h2>Новый источник</h2><button class="close" data-x aria-label="Закрыть">×</button></div>
      <div class="card-b">
        <form class="form-row" id="chkform"><input class="input" id="srclink" style="flex:1;min-width:220px" autocomplete="off" inputmode="url"
          placeholder="Ссылка на сайт, t.me/канал или youtube.com/@канал"><button class="btn primary" type="submit">Проверить</button></form>
        <div class="muted small" style="margin-top:8px">Например: <span class="mono">meduza.io</span> · <span class="mono">t.me/durov</span> · <span class="mono">youtube.com/@varlamov</span>.
          Студия сама найдёт ленту и покажет, что в ней последнее. X (Twitter) пока не подключаем — он платный.</div>
        <div id="chkres"></div>
      </div></div>`;
    $('#srclink').focus();
    $('[data-x]', box).addEventListener('click', () => { box.innerHTML = ''; });
    $('#chkform').addEventListener('submit', async ev => {
      ev.preventDefault();
      const link = $('#srclink').value.trim();
      if (!link) return;
      const res = $('#chkres'), sb = ev.target.querySelector('button');
      sb.disabled = true;
      res.innerHTML = '<div class="muted" style="margin-top:14px">Проверяю ссылку… (до 20 секунд)</div>';
      let r;
      try { r = await api('/api/sources/check', { body: { link } }); }
      catch (e) { res.innerHTML = `<div class="errbox" style="margin-top:14px"><b>Не получилось.</b> ${esc(e.message)}</div>`; sb.disabled = false; return; }
      sb.disabled = false;
      res.innerHTML = `<div class="chk">
        <div class="chk-h"><div class="src-ic ${esc(r.type)}">${SRC_IC[r.type] || I.rss}</div>
          <div class="grow"><b>${esc(r.feed_title || r.name)}</b><div class="muted small">${esc(r.type_label)} · ${r.count} ${plural(r.count, 'материал', 'материала', 'материалов')} в ленте${r.newest_at ? ' · последний ' + when(r.newest_at) : ''}</div></div>
          ${badge('лента найдена', 'ok')}</div>
        <div class="muted small" style="margin-top:10px">Что будем брать: <b>${esc(r.takes || '—')}</b></div>
        <div class="muted small" style="margin-top:4px">${r.role_guess ? `Группа: <b>«${esc(r.role_guess_label)}»</b> — ${esc(r.role_guess_why || '')}. Можно поменять ниже.`
          : 'Студия не знает этот источник: выбери ему группу ниже — так сценарист поймёт, чему верить.'}</div>
        ${r.warning ? `<div class="note warnnote">${esc(r.warning)}</div>` : ''}
        ${r.items.length ? `<ul class="chk-items">${r.items.map(i => `<li><a href="${esc(i.url)}" target="_blank" rel="noopener">${esc(i.title)}</a><span class="faint">${i.published_at ? when(i.published_at) : ''}</span></li>`).join('')}</ul>` : ''}
        <div class="form-row" style="margin-top:14px">
          <input class="input" id="nname" value="${esc(r.name)}" maxlength="120" style="flex:1;min-width:200px" placeholder="Название" aria-label="Название">
          <select class="input" id="nrole" aria-label="Группа">${roleOptions(roles, r.role_guess || 'none')}</select>
          <select class="input" id="nweight" aria-label="Важность">${WEIGHTS.map(([v, t]) => `<option value="${v}">Важность: ${t}</option>`).join('')}</select>
          ${dirs.length > 1 ? `<select class="input" id="ndir" aria-label="Направление">${dirs.map(x => `<option>${esc(x)}</option>`).join('')}</select>` : ''}
          <button class="btn primary" id="nsave">Сохранить и включить</button>
        </div></div>`;
      $('#nsave').addEventListener('click', async ev2 => {
        const b = ev2.currentTarget;
        b.disabled = true;
        const body = { link, name: $('#nname').value, weight: Number($('#nweight').value), role: $('#nrole').value || 'none' };
        if ($('#ndir')) body.direction_id = $('#ndir').value;
        try {
          const s = await api('/api/sources', { body });
          toast('Добавлен «' + s.name + '» — собираю первые материалы');
          box.innerHTML = '';
          pageSources(view, hashParams());
          refreshSources(view);
        } catch (e) { toast(e.message, true); b.disabled = false; }
      });
    });
  }

  // ---------- Настройки ----------
  // ---------- Версии конвейера (03.12): снимок направлений, источников, процессов n8n и кода; статистика выпусков по версиям ----------
  const V_KIND = { first: 'первая', manual: 'вручную', auto: 'сама', backup: 'перед возвратом' };
  const V_TYPES = { telegram: 'Telegram', rss: 'сайты', youtube: 'YouTube' };
  function verStats(st) {
    if (!st || !st.episodes) return '<div class="faint">выпусков с этой версией ещё нет</div>';
    const pct = v => v == null ? null : String(Math.round(v * 10) / 10).replace('.', ',') + '%';
    const parts = [`${st.episodes} ${plural(st.episodes, 'выпуск', 'выпуска', 'выпусков')}`, `опубликовано ${st.published}`];
    if (st.yt_views_avg != null) parts.push(`YouTube в среднем <b>${fmtN(Math.round(st.yt_views_avg))}</b> просм.`);
    if (st.yt_avg_pct != null) parts.push(`досмотр <b>${pct(st.yt_avg_pct)}</b>`);
    if (st.yt_ctr != null) parts.push(`CTR <b>${pct(st.yt_ctr)}</b>`);
    if (st.facts_pct != null) parts.push(`точность фактов ${pct(st.facts_pct)}`);
    if (st.retakes_per_min != null) parts.push(`дубли ${String(st.retakes_per_min).replace('.', ',')}/мин`);
    if (st.cost_avg != null) parts.push(`≈ $${st.cost_avg.toFixed(2)} за выпуск`);
    return `<div class="ver-stats">${parts.join(' · ')}</div>`;
  }
  function verCard(v) {
    const sm = v.summary || {}, ch = sm.changes || [];
    const types = Object.entries(sm.by_type || {}).map(([k, n]) => `${V_TYPES[k] || k} ${n}`).join(' · ');
    const flags = ((sm.directions || []).find(d => d.id === 'news') || {}).flags_on || [];
    const restoredAt = (v.events || []).filter(e => e.kind === 'restore').map(e => dt(e.at));
    return `<div class="card ver${v.active ? ' on' : ''}" data-vid="${v.id}">
      <div class="ver-h"><h3>${esc(v.name)}</h3>${v.active ? '<span class="badge ok">действует</span>' : ''}<span class="badge plain">${esc(V_KIND[v.kind] || v.kind)}</span>
        <span class="faint ver-at">${dt(v.created_at)}${v.created_by && v.created_by !== 'studio' ? ' · ' + esc(v.created_by) : ''}</span></div>
      ${v.note ? `<div class="ver-note">${esc(v.note)}</div>` : ''}
      <div class="ver-sum">${sm.sources_on != null ? `<b>${sm.sources_on}</b> ${plural(sm.sources_on, 'источник', 'источника', 'источников')}${types ? ` (${esc(types)})` : ''}` : ''}
        ${sm.code && sm.code.commit ? ` · код <code>${esc(sm.code.commit)}</code>` : ''}${sm.n8n ? ` · процессов n8n ${sm.n8n.count}` : ' · процессы n8n не сохранены'}</div>
      ${flags.length ? `<details class="ver-more"><summary>Новости: включено ${flags.length}</summary><div class="faint">${esc(flags.join(', '))}</div></details>` : ''}
      ${ch.length && sm.base ? `<details class="ver-more"${ch.length <= 3 ? ' open' : ''}><summary>Отличия от ${esc(sm.base)}: ${ch.length}</summary><ul>${ch.map(x => `<li>${esc(x)}</li>`).join('')}</ul></details>` : ''}
      ${restoredAt.length ? `<div class="faint">возвращали: ${esc(restoredAt.join(', '))}</div>` : ''}
      ${verStats(v.stats)}
      <div class="ver-act"><button class="btn small" data-vdiff="${v.id}">Что изменилось с тех пор</button>
        ${v.active ? '' : `<button class="btn small" data-vback="${v.id}" data-vname="${esc(v.name)}">Вернуть настройки ${esc(v.name)}</button>`}</div>
      <div class="ver-diff hidden"></div></div>`;
  }
  // ---------- Процессы (23.12, задача 80): кто ведёт работу — n8n или сама Студия ----------
  const FLOW_ST = { success: ['ok', 'прошёл'], error: ['err', 'ошибка'], crashed: ['err', 'оборвался'], canceled: ['', 'остановлен'], running: ['warn', 'идёт'] };
  const FLOW_HELD = ['publish', 'montage', 'bot'];   // пока идёт выпуск, эти части не переводим
  function flowRow(f, busy) {
    const held = busy && FLOW_HELD.includes(f.part);
    const why = held ? 'Идёт выпуск — переведу, когда закончится' : (!f.studio && f.stop.length ? 'Пока нельзя: ' + f.stop.join('; ') : '');
    const l = f.last_run, [tone, label] = l ? (FLOW_ST[l.status] || ['', l.status]) : [];
    return `<li class="flow"><span class="dot ${f.studio ? 'ok' : ''}"></span>
      <div class="grow"><div class="title">${esc(f.title)}</div>
        <div class="meta"><span>${esc(f.what)}</span>${f.when ? `<span class="faint">${esc(f.when)}</span>` : ''}</div>
        ${f.with.length ? `<div class="flow-sub">вместе с ним: ${esc(f.with.join(', '))}</div>` : ''}
        ${l && f.studio ? `<div class="flow-sub">последний запуск: <a href="#/logs?run=${esc(l.id)}">${esc(label)}, ${when(l.at)}</a></div>${l.error ? `<div class="errtxt" title="${esc(l.error)}">${esc(String(l.error).slice(0, 200))}</div>` : ''}`
          : (f.studio && f.last_tick ? `<div class="flow-sub">проверял ${when(f.last_tick)} — делать было нечего</div>` : '')}
        ${f.note && !f.studio ? `<div class="flow-sub">${esc(f.note)}</div>` : ''}</div>
      <div class="side-val">${badge(f.studio ? 'ведёт Студия' : 'ведёт n8n', f.studio ? 'ok' : '')}
        <button class="btn small" data-flow="${esc(f.id)}" data-to="${f.studio ? '' : '1'}" ${why ? `disabled title="${esc(why)}"` : ''}>${f.studio ? 'Вернуть в n8n' : 'Перевести на Студию'}</button></div></li>`;
  }

  async function pageFlows(view) {
    view.innerHTML = head('Процессы', 'Кто ведёт работу: n8n или сама Студия. Переводи по одному — вернуть обратно можно в любой момент.',
      `<button class="btn" id="rf">${I.refresh}Обновить</button>`) + loading();
    let d;
    try { d = await api('/api/flows'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const lg = d.logins || {}, rows = lg.logins || [], have = rows.filter(x => x.have).length, rep = lg.report || {};
    const bad = rows.filter(x => ['expired', 'error'].includes(x.state));
    const logins = `<div class="card" style="margin-bottom:16px"><div class="card-h"><h2>Входы сервисов</h2>${badge(bad.length ? 'войти заново: ' + bad.length : `${have} из ${rows.length}`, bad.length ? 'err' : have === rows.length ? 'ok' : 'warn')}</div>
      <div class="card-b"><div class="muted">Claude, YouTube, боты Telegram, расшифровка и сток. Раньше эти входы лежали только в n8n. Кнопка просит сервер перенести их в Студию — до 2 минут, вводить ничего не надо. В n8n они остаются как были.</div>
        <div class="actions" style="margin:12px 0">${lg.wanted ? `<span class="muted">Переношу… обычно до 2 минут</span>` : `<button class="btn ${lg.missing ? 'primary' : ''}" id="lwant">${lg.missing ? 'Перенести входы из n8n' : 'Перенести заново'}</button>`}
          ${rep.at ? `<span class="faint">${rep.error ? 'не вышло: ' + esc(rep.error) : `перенесено ${when(rep.at)}${(rep.missing || []).length ? ', не нашлись: ' + esc(rep.missing.join(', ')) : ''}`}</span>` : ''}</div>
        <details ${bad.length ? 'open' : ''}><summary class="faint">Список входов</summary><ul class="rows">${rows.map(x => `<li class="flow"><span class="dot ${!x.have ? '' : ['expired', 'error'].includes(x.state) ? 'err' : 'ok'}"></span>
          <div class="grow"><div class="title">${esc(x.name)}</div><div class="meta"><span>${esc(x.kind)}</span><span class="faint">${esc(x.flows.length)} ${x.flows.length === 1 ? 'процесс' : x.flows.length < 5 ? 'процесса' : 'процессов'}</span></div>
            ${x.error ? `<div class="errtxt">${esc(x.error)}</div>` : ''}</div>
          <div class="side-val">${badge(!x.have ? 'в n8n' : x.state === 'ok' ? 'работает' : ['expired', 'error'].includes(x.state) ? 'войти заново' : 'перенесён', !x.have ? '' : ['expired', 'error'].includes(x.state) ? 'err' : 'ok')}
            ${x.have ? `<button class="btn small" data-login="${esc(x.id)}">Проверить</button>` : ''}</div></li>`).join('')}</ul></details></div></div>`;
    const top = `<div class="card" style="margin-bottom:16px"><div class="card-b"><div class="big-num" style="font-size:26px">Студия ведёт ${d.on} из ${d.total}</div>
      <div class="bar" style="height:6px;margin:10px 0"><i style="width:${Math.round(d.on / Math.max(1, d.total) * 100)}%"></i></div>
      <div class="muted">${d.on === d.total ? 'Все процессы студии ведёт Студия. В n8n они выключены и лежат про запас: вернуть можно любой или всё сразу.' : 'Каждый процесс ведёт кто-то один. Перевод: n8n выключает его у себя, Студия включает у себя; не вышло — сама вернёт как было.'}</div>
      ${d.on ? `<div class="actions" style="margin-top:12px"><button class="btn small" id="fback">Вернуть всё в n8n</button></div>` : ''}
      ${d.busy ? `<div class="note" style="margin-top:12px">Сейчас идёт выпуск ${esc(d.busy)}: бота, публикацию и монтаж переведу после него, остальное можно.</div>` : ''}
      ${d.node ? '' : '<div class="note" style="margin-top:12px">На сервере ещё нет Node — появится с обновлением Студии.</div>'}</div></div>`;
    view.lastElementChild.outerHTML = `<div>${top}${logins}${(d.parts || []).map(p => {
      const fs = d.flows.filter(f => f.part === p.id);
      const held = d.busy && FLOW_HELD.includes(p.id), can = held ? [] : fs.filter(f => !f.studio && !f.stop.length);
      return `<div class="card" style="margin-bottom:16px"><div class="card-h"><h2>${esc(p.name)}</h2><span class="flow-h">${can.length > 1 ? `<button class="btn small" data-part="${esc(p.id)}">Перевести все</button>` : ''}<span class="faint">${fs.filter(f => f.studio).length} из ${fs.length}</span></span></div><div class="card-b flush"><ul class="rows">${fs.map(f => flowRow(f, d.busy)).join('')}</ul></div></div>`;
    }).join('')}</div>`;
    view.querySelector('#rf').addEventListener('click', () => route());
    const w = view.querySelector('#lwant');
    if (w) w.addEventListener('click', async () => {
      w.disabled = true;
      try { await api('/api/flows/logins', { body: { do: 'want' } }); toast('Попросил сервер перенести входы — до 2 минут'); route(); } catch (e) { toast(e.message, true); w.disabled = false; }
    });
    view.querySelectorAll('[data-login]').forEach(b => b.addEventListener('click', async () => {
      b.disabled = true;
      try { const r = await api('/api/flows/logins', { body: { do: 'check', id: b.dataset.login } }); toast(r.ok ? 'Вход работает' : 'Не работает: ' + r.error, !r.ok); route(); } catch (e) { toast(e.message, true); b.disabled = false; }
    }));
    view.querySelectorAll('[data-flow]').forEach(b => b.addEventListener('click', async () => {
      const f = d.flows.find(x => x.id === b.dataset.flow), to = !!b.dataset.to;
      if (!confirm(to ? `Перевести «${f.title}» на Студию?\n\nВ n8n процесс выключится, дальше его ведёт Студия. Если что-то не так — «Вернуть в n8n» одной кнопкой.`
        : `Вернуть «${f.title}» в n8n?\n\nСтудия перестанет его вести, в n8n он включится — как было раньше.${f.ahead ? ' Там прежняя версия, без последних правок.' : ''}`)) return;
      b.disabled = true; b.textContent = 'Секунду…';
      try { await api('/api/flows/switch', { body: { id: f.id, studio: to } }); toast(to ? `«${f.title}» ведёт Студия` : `«${f.title}» снова ведёт n8n`); } catch (e) { toast(e.message, true); }
      route();
    }));
    const many = async (btn, ids, to, ask) => {
      if (!confirm(ask)) return;
      btn.disabled = true; btn.textContent = 'Секунду…';
      try {
        const r = await api('/api/flows/switch', { body: { ids, studio: to } });
        toast(r.bad.length ? `Готово: ${r.done.length}. Не вышло: ${r.bad.map(x => `«${x.title}» — ${x.why}`).join('; ')}` : `${to ? 'Ведёт Студия' : 'Снова ведёт n8n'}: ${r.done.length}`, !!r.bad.length);
      } catch (e) { toast(e.message, true); }
      route();
    };
    view.querySelectorAll('[data-part]').forEach(b => b.addEventListener('click', () => {
      const p = d.parts.find(x => x.id === b.dataset.part), fs = d.flows.filter(f => f.part === p.id && !f.studio && !f.stop.length);
      many(b, fs.map(f => f.id), true, `Перевести на Студию всю часть «${p.name}»?\n\n${fs.map(f => '• ' + f.title).join('\n')}\n\nВернуть можно по одному или всё сразу.`);
    }));
    const back = view.querySelector('#fback');
    if (back) back.addEventListener('click', () => {
      const fs = d.flows.filter(f => f.studio);
      many(back, fs.map(f => f.id), false, `Вернуть в n8n всё, что ведёт Студия (${fs.length})?\n\nСтанет как было до перевода.${fs.some(f => f.ahead) ? ' В n8n прежние версии, без последних правок.' : ''}`);
    });
    if (lg.wanted) setTimeout(() => { if (location.hash.startsWith('#/flows')) route(); }, 10000);
  }

  async function pageVersions(view) {
    view.innerHTML = head('Версии', 'Снимок настроек, источников и процессов. Выпуск считается по версии, которая действовала, когда он записан',
      `<button class="btn primary" id="vnew">${I.plus || '+'}Зафиксировать версию</button>`) + loading();
    let d;
    try { d = await api('/api/versions'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const vs = d.versions || [];
    const drift = (d.drift || []).length ? `<div class="card ver-drift"><div class="card-b"><b>После ${esc(d.active || 'последней версии')} изменилось</b>
        <ul>${d.drift.map(x => `<li>${esc(x)}</li>`).join('')}</ul>
        <div class="faint">Станет новой версией само — через ${d.settle_min} минут после последнего изменения. Или зафиксируй сейчас и подпиши, что меняли.</div></div></div>` : '';
    const before = d.before && d.before.episodes ? `<div class="card ver"><div class="ver-h"><h3>До версий</h3></div>${verStats(d.before)}</div>` : '';
    view.lastElementChild.outerHTML = drift + (vs.length ? `<div class="ver-list">${vs.map(verCard).join('')}${before}</div>`
      : `<div class="card"><div class="empty"><b>Версий пока нет</b>Первая (v1) появится сама через пару минут после запуска Студии — или зафиксируй сейчас</div></div>`) +
      `<div class="note" style="margin-top:14px">«Вернуть настройки» меняет направления и источники как в той версии: лишние источники выключаются (не удаляются), удалённые — добавляются обратно; перед этим текущее состояние само сохраняется версией. Процессы n8n и код кнопка не трогает — их возвращает Claude по просьбе: «верни процессы и код к v1».</div>`;
    view.querySelector('#vnew').addEventListener('click', () => {
      const dlg = drawer('Зафиксировать версию', 'Снимок того, что есть сейчас', `<div class="conn-form">
          <label>Что меняем и зачем<input class="input" id="vnote" maxlength="300" placeholder="например: +50 источников, проверяем охват"></label>
          <div class="faint">Сохранится: направления со всеми переключателями, источники, процессы n8n конвейера и версия кода. Выпуски после этого считаются по новой версии.</div>
          <div class="actions"><button class="btn primary" id="vsave">Зафиксировать</button></div></div>`);
      dlg.querySelector('#vsave').addEventListener('click', async ev => {
        ev.target.disabled = true;
        try { const r = await api('/api/versions', { body: { note: dlg.querySelector('#vnote').value } }); closeDrawer(); toast('Сохранено: ' + r.name); route(); }
        catch (e) { toast(e.message, true); ev.target.disabled = false; }
      });
    });
    view.querySelectorAll('[data-vdiff]').forEach(b => b.addEventListener('click', async () => {
      const box = b.closest('.ver').querySelector('.ver-diff');
      if (!box.classList.contains('hidden')) { box.classList.add('hidden'); return; }
      b.disabled = true;
      try {
        const x = await api('/api/versions/' + b.dataset.vdiff);
        box.innerHTML = x.same_as_now ? '<div class="faint">Сейчас всё как в этой версии.</div>'
          : `<div class="faint">С тех пор:</div><ul>${(x.since_then || []).map(t => `<li>${esc(t)}</li>`).join('')}</ul>`;
        box.classList.remove('hidden');
      } catch (e) { toast(e.message, true); }
      b.disabled = false;
    }));
    view.querySelectorAll('[data-vback]').forEach(b => b.addEventListener('click', async () => {
      const name = b.dataset.vname;
      if (!confirm(`Вернуть настройки ${name}?\n\nНаправления и источники станут как в ${name}: лишние источники выключатся (не удалятся), удалённые вернутся. Текущее состояние сначала сохранится версией. Процессы n8n и код не меняются.`)) return;
      b.disabled = true;
      try {
        const r = await api(`/api/versions/${b.dataset.vback}/restore`, { body: {} });
        const s = r.sources || {};
        toast(r.nothing ? `Уже как в ${r.name}` : `Вернул ${r.name}: направлений ${r.directions}, источников выключено ${s.disabled || 0}, включено ${s.enabled || 0}, возвращено ${s.restored || 0}` +
          ((r.not_restored || []).length ? '. Не вернул кнопкой: ' + r.not_restored.join('; ') : ''));
        route();
      } catch (e) { toast(e.message, true); b.disabled = false; }
    }));
  }

  async function pageSettings(view) {
    view.innerHTML = head('Настройки', 'Доступы, версия и безопасность') + loading();
    let d;
    try { d = await api('/api/settings'); } catch (e) { view.lastElementChild.outerHTML = failBox(e.message); return; }
    const v = d.version || {};
    view.innerHTML = head('Настройки', 'Доступы, версия и безопасность') + `
      <div class="grid two">
        <div class="grid">
          <div class="card look-card"><div class="card-h"><h2>Оформление</h2></div><div class="card-b">
            <p style="margin-top:0">Тема (Студия, День, Котики), обои с котами или своё фото, кот в меню.</p>
            <button class="btn primary" data-look-s>${I.palette}Настроить</button></div></div>
          <div class="card" id="tg-quiet"></div>
          <div class="card"><div class="card-h"><h2>Доступ Claude (MCP)</h2>${d.mcp_enabled ? badge('включён', 'ok') : badge('выключен', 'warn')}</div><div class="card-b">
            <p style="margin-top:0">Через этот вход Claude сам смотрит журнал, ошибки, выпуски и расходы. Секреты в ответах скрыты, каждое действие пишется в журнал действий.</p>
            <ol class="steps"><li>Адрес с токеном показал установщик на сервере. Показать ещё раз (в окне сервера): <span class="mono">cd /opt/n8n &amp;&amp; docker compose exec -T studio python -m app.cli mcp-url</span></li>
              <li>В Claude: Плагины → Добавить → Добавить пользовательский коннектор. Название — «Студия», URL — этот адрес, аутентификация — «Без входа».</li>
              <li>Токен никому не пересылай и в чат не вставляй.</li></ol></div></div>
          <div class="card" id="svc-apify"></div>
          <div class="card" id="svc-gemini"></div>
          <div class="card" id="svc-claude"></div>
          <div class="card" id="copies-key"></div>
          <div class="card" id="copies-b2"></div>
          <div class="card"><div class="card-h"><h2>Сменить пароль</h2></div><div class="card-b">
            <div class="form-row" style="margin-bottom:8px"><input class="input" type="password" id="pw0" placeholder="Текущий пароль" autocomplete="current-password" style="flex:1"></div>
            <div class="form-row"><input class="input" type="password" id="pw1" placeholder="Новый, от 10 символов" autocomplete="new-password" style="flex:1"><button class="btn primary" id="pwsave">Сменить</button></div>
          </div></div>
        </div>
        <div class="grid">
          <div class="card"><div class="card-h"><h2>Версия</h2></div><div class="card-b"><dl class="kv">
            <dt>Код</dt><dd class="mono">${esc(v.commit || 'dev')}</dd><dt>Обновлено</dt><dd>${esc(v.at || '—')}</dd>
            <dt>Ключ n8n API</dt><dd>${d.n8n_key ? badge('есть', 'ok') : badge('нет — журнал недоступен', 'err')}</dd></dl>
            <p class="muted" style="margin-bottom:0">Студия обновляется сама: сервер раз в 2 минуты смотрит GitHub и берёт только подписанный код.</p>
            <div class="actions" style="margin-top:12px">${d.links.n8n ? `<a class="btn small" href="${esc(d.links.n8n)}" target="_blank" rel="noopener">${I.ext}n8n</a>` : ''}
              ${d.links.settings_sheet ? `<a class="btn small" href="${esc(d.links.settings_sheet)}" target="_blank" rel="noopener">${I.ext}Таблица настроек</a>` : ''}</div></div></div>
          <div class="card" id="release"></div>
          <div class="card"><div class="card-h"><h2>Пользователи</h2></div><div class="card-b flush"><ul class="rows">${(d.users || []).map(u => `<li><div class="grow"><div class="title">${esc(u.name || u.login)}</div>
            <div class="meta"><span>${esc(u.login)}</span><span>${esc(u.role)}</span><span>вход ${when(u.last_login)}</span></div></div></li>`).join('')}</ul></div></div>
          <div class="card"><div class="card-h"><h2>Последние действия</h2></div><div class="card-b flush"><ul class="rows">${(d.audit || []).map(a => `<li><div class="grow"><div class="title">${esc(a.action)}</div>
            <div class="meta"><span>${esc(a.actor || '—')}</span><span>${when(a.at)}</span></div></div></li>`).join('') || '<li class="muted">пусто</li>'}</ul></div></div>
        </div>
      </div>`;
    drawApify($('#svc-apify'), (d.services || {}).apify || {}, d.role === 'owner');
    drawGemini($('#svc-gemini'), (d.services || {}).gemini || {}, d.role === 'owner');
    drawClaude($('#svc-claude'), (d.services || {}).anthropic || {}, d.role === 'owner');
    drawCopies($('#copies-key'), d.role === 'owner');
    drawRelease($('#release'), d.role === 'owner');
    drawOutbox($('#tg-quiet'), d.role === 'owner');
    view.querySelector('[data-look-s]').addEventListener('click', openLook);
    $('#pwsave').addEventListener('click', async () => {
      try { await api('/api/password', { body: { current: $('#pw0').value, new: $('#pw1').value } }); toast('Пароль изменён'); $('#pw0').value = $('#pw1').value = ''; }
      catch (e) { toast(e.message, true); }
    });
  }

  // (26.12, задача 90) в Telegram — только то, где нужен Алекс; остальное видно здесь
  async function drawOutbox(box, owner) {
    if (!box) return;
    let d;
    try { d = await api('/api/outbox'); } catch (e) { box.remove(); return; }
    const w = d.week || {}, items = d.items || [];
    box.innerHTML = `<div class="card-h"><h2>Сообщения в Telegram</h2>${d.all ? badge('всё подряд', 'warn') : badge('только важное', 'ok')}</div><div class="card-b">
      <p style="margin-top:0">В бот приходит то, где нужен ты: сценарий, превью, публикация, сбой монтажа, заявка, вход, который скоро кончится. Остальное лежит здесь.</p>
      ${owner ? `<label class="look-row"><span class="switch"><input type="checkbox" data-tg-all${d.all ? ' checked' : ''}><i></i></span><span>Присылать всё подряд</span></label>` : ''}
      ${items.length ? `<details class="tg-q"><summary>Что не пришло <span class="faint">за неделю ${Number(w.quiet || 0)}</span></summary><ul class="tg-list">${items.map(x => `<li><div class="faint">${when(x.at)}${x.what ? ' · ' + esc(x.what) : ''}</div><div>${esc(x.text)}</div></li>`).join('')}</ul></details>` : '<p class="faint" style="margin-bottom:0">Пока пусто.</p>'}</div>`;
    const t = box.querySelector('[data-tg-all]');
    if (t) t.addEventListener('change', async () => {
      try { await api('/api/outbox', { body: { all: t.checked } }); toast(t.checked ? 'В бот снова приходит всё' : 'В бот — только важное'); drawOutbox(box, owner); }
      catch (e) { t.checked = !t.checked; toast(e.message, true); }
    });
  }

  // Ключ копий (18.12, Главный план 4.2): пароль Алекса шифрует закрытую часть ключа; сервер копирует секреты открытой частью.
  // Пароль не хранится нигде: ни в Студии, ни в журнале. Потеряешь пароль — копии секретов не открыть.
  async function drawCopies(box, owner) {
    if (!box) return;
    let c;
    try { c = await api('/api/copies'); } catch (e) { box.innerHTML = `<div class="card-h"><h2>🔐 Ключ копий</h2></div><div class="card-b">${esc(e.message)}</div>`; return; }
    const k = c.key || {}, L = c.last || {}, run = c.host_run || {};
    drawB2($('#copies-b2'), c.third_place || {}, owner);
    const kb = n => n == null ? '—' : n >= 1048576 ? (n / 1048576).toFixed(1).replace('.', ',') + ' МБ' : Math.max(1, Math.round(n / 1024)) + ' КБ';
    const row = (t, x, extra) => x ? `<dt>${t}</dt><dd>${dt(x.at)} · ${kb(x.bytes)}${extra}${x.sent_at ? ' · ушла в Telegram' : ' · <span class="muted">ещё не в Telegram</span>'}</dd>` : `<dt>${t}</dt><dd class="muted">ещё не было</dd>`;
    box.innerHTML = `<div class="card-h"><h2>🔐 Ключ копий</h2>${k.set ? badge('создан', 'ok') : badge('не создан', 'warn')}</div><div class="card-b">
      <p style="margin-top:0">Каждую ночь сервер копирует то, чего нет в копии базы: входы n8n, подключения Студии (Facebook, Threads, Instagram, Telegram-канал, Apify), ключи шифрования и настройки сервера.
        Копию он шифрует ключом копий, а открыть её можно только твоим паролем. Пароль нигде не хранится — ни на сервере, ни у Claude.</p>
      <dl class="kv">${row('Процессы n8n', L.workflows, L.workflows && L.workflows.workflows != null ? ` · ${L.workflows.workflows} шт.` : '')}
        ${k.set ? row('Секреты', L.secrets, L.secrets && L.secrets.files != null ? ` · входов n8n ${L.secrets.credentials ?? '—'}, ключей Студии ${L.secrets.studio_keys ?? '—'}, файлов ${L.secrets.files}` : '') : ''}
        ${run.started_at ? `<dt>Последний запуск</dt><dd>${when(run.started_at)}${(run.errors || []).filter(e => !/ключ копий не создан/.test(e)).length ? ` · <span class="errtxt">${esc(run.errors.filter(e => !/ключ копий не создан/.test(e)).join('; '))}</span>` : ''}</dd>` : ''}
        ${k.set ? `<dt>Ключ</dt><dd>создан ${dt(k.created_at)} · …${esc(k.recipient_tail || '')}${k.sent_at ? ' · файл ключа в Telegram' : ' · файл ключа придёт в Telegram в течение часа'}</dd>` : ''}</dl>
      ${!owner ? '<p class="muted" style="margin-bottom:0">Ключ создаёт только владелец кабинета.</p>' : k.set ? `
        <form class="form-row" id="cpcheck" autocomplete="off" style="margin-top:12px"><input class="input" type="password" id="cppw" placeholder="Пароль ключа копий" autocomplete="off" style="flex:1;min-width:200px">
          <button class="btn small" type="submit">Проверить пароль и копию</button></form>
        <div class="actions" style="margin-top:10px"><button class="btn small" id="cpnow" ${c.asked ? 'disabled' : ''}>${c.asked ? 'Копия делается…' : 'Сделать копию сейчас'}</button>
          <a class="btn small" href="/api/copies/key-file">${I.ext}Скачать файл ключа</a></div>` : `
        <ol class="steps"><li>Придумай пароль от 12 знаков — например, 3–4 слова через пробел.</li>
          <li>Запиши его в менеджер паролей и на бумагу. Потеряешь — копии секретов не открыть, восстановить пароль нельзя.</li>
          <li>Введи два раза и нажми «Создать ключ». Файл ключа придёт в Telegram — закрепи это сообщение.</li></ol>
        <form id="cpform" autocomplete="off"><div class="form-row" style="margin-bottom:8px"><input class="input" type="password" id="cp1" placeholder="Пароль копий, от 12 знаков" autocomplete="new-password" style="flex:1"></div>
          <div class="form-row"><input class="input" type="password" id="cp2" placeholder="Ещё раз" autocomplete="new-password" style="flex:1"><button class="btn primary" type="submit">Создать ключ</button></div></form>`}</div>`;
    const form = $('#cpform', box);
    if (form) form.addEventListener('submit', async ev => {
      ev.preventDefault();
      const btn = form.querySelector('button'), p1 = $('#cp1', box), p2 = $('#cp2', box);
      if (p1.value !== p2.value) { toast('Пароли не совпадают', true); return; }
      btn.disabled = true; btn.textContent = 'Создаю…';
      try { await api('/api/copies/key', { body: { password: p1.value, password2: p2.value } }); p1.value = p2.value = ''; toast('Ключ копий создан. Первая копия секретов — через пару минут'); drawCopies(box, owner); }
      catch (e) { toast(e.message, true); btn.disabled = false; btn.textContent = 'Создать ключ'; }
    });
    const now = $('#cpnow', box);
    if (now) now.addEventListener('click', async () => {
      now.disabled = true;
      try { await api('/api/copies/now', { body: {} }); toast('Сервер сделает копию за пару минут (во время монтажа — сразу после него)'); drawCopies(box, owner); }
      catch (e) { toast(e.message, true); now.disabled = false; }
    });
    const chk = $('#cpcheck', box);
    if (chk) chk.addEventListener('submit', async ev => {
      ev.preventDefault();
      const btn = chk.querySelector('button'), inp = $('#cppw', box);
      btn.disabled = true;
      try {
        const r = await api('/api/copies/check', { body: { password: inp.value } });
        inp.value = '';
        const cp = r.copy;
        toast(!cp ? 'Пароль подходит. Копии секретов ещё не было — проверь через несколько минут' : cp.ok ? `Пароль подходит, копия открывается: файлов ${cp.files}, входов n8n ${cp.credentials ?? '—'}, ключей Студии ${cp.studio_keys ?? '—'}` : 'Пароль подходит, но копия не открылась: ' + cp.error, cp && !cp.ok);
      } catch (e) { toast(e.message, true); }
      btn.disabled = false;
    });
  }

  // Копия, которую нельзя удалить (25.12, задача 84): Backblaze B2 с замком Object Lock. Ключ вводит Алекс; Студия проверяет замок делом.
  function drawB2(box, b, owner) {
    if (!box) return;
    const last = b.last || {}, okd = b.last_ok, mb = n => (n / 1048576).toFixed(1).replace('.', ',') + ' МБ';
    const state = !b.set ? badge('не подключена', 'warn') : last.at && !last.ok ? badge('не вышло', 'err') : okd ? badge('под замком', 'ok') : badge('первая копия идёт', 'info');
    box.innerHTML = `<div class="card-h"><h2>🧊 Копия, которую нельзя удалить</h2>${state}</div><div class="card-b">
      <p style="margin-top:0">Telegram и Google Диск можно стереть: доступ к ним лежит на этом же сервере. В Backblaze B2 каждый файл ложится под замок на ${b.lock_days || 30} дней:
        до срока его не удалит никто — ни взломщик, ни мы сами. В нашем объёме бесплатно.</p>
      ${b.set ? `<dl class="kv"><dt>Корзина</dt><dd class="mono">${esc(b.bucket || '—')} · ключ …${esc(b.last4 || '')}</dd>
        ${okd ? `<dt>Последняя копия</dt><dd>${dt(okd.at)} · файлов ${okd.files} · ${mb(okd.bytes)}<br><span class="muted">замок до ${dt(okd.locked_until)}</span></dd>` : ''}
        ${last.at && !last.ok ? `<dt>Не вышло</dt><dd><span class="errtxt">${esc((last.errors || []).join('; ') || '?')}</span><br><span class="muted">${when(last.at)}, повторю через час</span></dd>` : ''}
        ${b.proof ? `<dt>Проверка замка</dt><dd>${b.proof.ok ? '✅ ' : '❌ '}${esc(b.proof.text)} · ${when(b.proof.at)}</dd>` : ''}</dl>
        ${owner ? '<div class="actions" style="margin-top:10px"><button class="btn small" id="b2off">Отключить ключ</button></div>' : ''}` : !owner ? '<p class="muted" style="margin-bottom:0">Подключает только владелец кабинета.</p>' : `
      <ol class="steps"><li><a href="https://www.backblaze.com/b2/sign-up.html" target="_blank" rel="noopener">Зарегистрируйся в Backblaze</a>: почта и пароль, карта не нужна. Регион — EU Central. Пароль запиши в менеджер паролей.</li>
        <li>Buckets → Create a Bucket: любое имя, Private, <b>Object Lock — Enable</b>.</li>
        <li>Application Keys → Add a New Application Key: любое имя, в «Allow access to Bucket(s)» — эта корзина, «Type of Access» — Read and Write → Create New Key.</li>
        <li>Скопируй сюда keyID и applicationKey. Второй показывают один раз. В чат их не присылай.</li></ol>
      <form id="b2form" autocomplete="off"><div class="form-row" style="margin-bottom:8px"><input class="input" id="b2id" placeholder="keyID" autocomplete="off" style="flex:1"></div>
        <div class="form-row"><input class="input" type="password" id="b2key" placeholder="applicationKey" autocomplete="off" style="flex:1"><button class="btn primary" type="submit">Подключить и проверить</button></div></form>`}</div>`;
    const form = $('#b2form', box), off = $('#b2off', box);
    if (form) form.addEventListener('submit', async ev => {
      ev.preventDefault();
      const btn = form.querySelector('button'), i = $('#b2id', box), k = $('#b2key', box);
      btn.disabled = true; btn.textContent = 'Проверяю замок…';
      try { const r = await api('/api/copies/b2', { body: { key_id: i.value, app_key: k.value } }); i.value = k.value = ''; toast('Подключено, замок держит. Первая копия — в течение 5 минут'); drawB2(box, r, owner); }
      catch (e) { toast(e.message, true); btn.disabled = false; btn.textContent = 'Подключить и проверить'; }
    });
    if (off) off.addEventListener('click', async () => {
      if (!confirm('Отключить ключ B2?\n\nНовые копии туда перестанут ложиться. Старые останутся: они под замком.')) return;
      try { drawB2(box, await api('/api/copies/b2', { body: { remove: true } }), owner); } catch (e) { toast(e.message, true); }
    });
  }

  // Подпись выкладки (25.12, задача 84): сервер берёт с GitHub только подписанный код; отсюда же — вернуть прошлый.
  async function drawRelease(box, owner, ready) {
    if (!box) return;
    let r = ready;
    if (!r) { try { r = await api('/api/release'); } catch (e) { box.innerHTML = `<div class="card-h"><h2>🚀 Выкладка</h2></div><div class="card-b">${esc(e.message)}</div>`; return; } }
    const h = r.host || {}, p = r.permit, a = r.asked, g = r.repo, prev = (r.history || []).find(x => p && x.sha !== p.sha);
    const first = !p && !a;      // подпись ещё ни разу не ставили: сервер пока берёт всё, что в main (deploy/update.sh)
    const state = a ? badge('ждём тесты', 'info') : first ? badge('не включена', 'warn') : r.waiting ? badge('ждёт подписи', 'warn') : badge('всё подписано', 'ok');
    box.innerHTML = `<div class="card-h"><h2>🚀 Выкладка</h2>${state}</div><div class="card-b">
      <p style="margin-top:0">${first ? 'Сейчас сервер ставит всё, что лежит на GitHub. Включи подпись — будет ставить только код, который подписала Студия, и только после зелёных тестов. Чужой, вошедший в GitHub, подписать не сможет.'
    : 'Сервер берёт с GitHub только подписанный код. Подпись Студия ставит, когда тесты зелёные. Чужой, вошедший в GitHub, подписать не сможет.'}</p>
      <dl class="kv">${p ? `<dt>Подписан</dt><dd><span class="mono">${esc(p.sha.slice(0, 7))}</span> ${esc(p.subject || '')}<br><span class="muted">${when(p.at)} · ${p.mode === 'rollback' ? 'откат' : 'тесты: ' + esc(p.ci || '—')}</span></dd>` : '<dt>Подпись</dt><dd class="muted">ещё не было</dd>'}
        ${a ? `<dt>На очереди</dt><dd>${a.sha ? `<span class="mono">${esc(a.sha.slice(0, 7))}</span> ${esc(a.subject || '')}` : 'новый код'}<br><span class="muted">${esc(a.ci || '')}</span></dd>`
    : r.waiting ? `<dt>Без подписи</dt><dd><span class="mono">${esc((h.main || '').slice(0, 7))}</span> ${esc(h.subject || '')}<br><span class="muted">${esc(h.author || '')} · ${when(h.committed_at)}</span></dd>` : ''}
        ${g ? `<dt>Код на GitHub</dt><dd>${g.open === false ? 'закрыт: видишь только ты' : g.open ? '<span class="errtxt">открыт: может прочитать любой</span>' : 'не узнал'}</dd><dt>Ключ сервера</dt><dd>${g.key_ok ? 'GitHub его принял' : 'ещё не добавлен в GitHub'}</dd>` : ''}</dl>
      ${g && owner && !g.key_ok && g.key ? `<details class="fold" style="margin-top:12px"><summary>Как закрыть код</summary><ol class="steps">
          <li>Скопируй ключ сервера: <button class="btn small" type="button" data-relkey>Скопировать ключ</button><br>Это открытая половина: по ней можно только читать код, и только с нашего сервера.</li>
          <li>На компьютере открой github.com, войди и открой репозиторий <b>bez-skazok-studio</b> → <b>Settings</b> → слева <b>Deploy keys</b> → <b>Add deploy key</b>. В Title напиши «сервер», в Key вставь ключ. Галочку <b>Allow write access</b> не ставь. Нажми <b>Add key</b>.</li>
          <li>Подожди до пяти минут: бот напишет «GitHub принял ключ сервера». Закрывать раньше нельзя — сервер останется без обновлений.</li>
          <li>Там же слева <b>General</b>, в самом низу — <b>Change visibility</b> → <b>Change to private</b> и подтверди.</li></ol></details>` : g && g.key_ok && g.open ? '<p class="note" style="margin-top:12px">Ключ работает, код можно закрывать. GitHub → репозиторий bez-skazok-studio → Settings → General, в самом низу Change visibility → Change to private.</p>' : ''}
      ${owner ? `<div class="actions" style="margin-top:12px">${first ? '<button class="btn small primary" data-rel="sign">Включить подпись</button>' : r.waiting && !a ? '<button class="btn small primary" data-rel="sign">Подписать и выложить</button>' : ''}${a ? '<button class="btn small" data-rel="cancel">Не выкладывать</button>' : ''}
        ${prev ? '<button class="btn small" data-rel="rollback">Вернуть прошлый код</button>' : ''}</div>` : ''}</div>`;
    const rk = box.querySelector('[data-relkey]');
    if (rk) rk.addEventListener('click', () => copyText(g.key));
    box.querySelectorAll('[data-rel]').forEach(b => b.addEventListener('click', async () => {
      const act = b.dataset.rel;
      if (act === 'rollback' && !confirm(`Вернуть прошлый код?\n\n${prev.sha.slice(0, 7)} «${prev.subject || ''}»\n\nСтудия и монтаж перейдут на него за 2–5 минут. База, выпуски и процессы n8n не меняются.`)) return;
      if (act === 'sign' && first && !confirm('Включить подпись?\n\nСервер будет ставить только подписанный код. Выложит Claude новое — здесь появится кнопка «Подписать и выложить», или он подпишет сам.')) return;
      if (act === 'sign' && !first && !confirm(`Выложить на сервер?\n\n${(h.main || '').slice(0, 7)} «${h.subject || ''}»\n\nНажимай, только если это выкладывал Claude.`)) return;
      b.disabled = true;
      try { const x = await api('/api/release/' + act, { body: { sha: act === 'rollback' ? prev.sha : act === 'sign' ? h.main : '' } }); toast((x.result || {}).text || 'Готово'); drawRelease(box, owner, x); }
      catch (e) { toast(e.message, true); b.disabled = false; }
    }));
  }

  // Apify — посредник для расшифровок YouTube. Ключ вводит сам человек; Студия показывает только последние 4 знака.
  function drawApify(box, a, owner, acct) {
    const st = a.state || {};
    const usd = v => v == null ? '—' : '$' + Number(v).toFixed(2);
    const used = acct ? acct.used_usd : st.used_usd;
    box.innerHTML = `<div class="card-h"><h2>Ключи сервисов: Apify</h2>${a.set ? badge('подключён', 'ok') : badge('не подключён', 'warn')}</div><div class="card-b">
      <p style="margin-top:0">Apify достаёт расшифровки YouTube-видео: наш сервер YouTube не пускает. Это примерно $5 за 1000 видео.
        Бесплатно Apify даёт $5 в месяц, Студия берёт до ${st.per_day ?? 20} видео в сутки, без шортсов.</p>
      ${a.set ? `<dl class="kv">
          <dt>Ключ</dt><dd class="mono">…${esc(a.last4 || '')}</dd>
          ${acct ? `<dt>Аккаунт</dt><dd>${esc(acct.username || '—')}${acct.plan ? ' · тариф ' + esc(acct.plan) : ''}</dd>` : ''}
          <dt>Потрачено в этом месяце</dt><dd>${usd(used)}${acct && acct.max_usd != null ? ` <span class="muted">(лимит аккаунта Apify ${usd(acct.max_usd)})</span>` : ''}</dd>
          <dt>Сегодня</dt><dd>${st.today_got || 0} ${plural(st.today_got || 0, 'расшифровка', 'расшифровки', 'расшифровок')}${st.last_run_at ? ` · последний запуск ${when(st.last_run_at)}` : ' · ещё не запускался'}</dd>
          ${st.last_error ? `<dt>Ошибка</dt><dd class="errtxt">${esc(st.last_error)}</dd>` : ''}</dl>
        <div class="form-row" style="margin-top:12px"><label for="aplim">Тратить не больше, $ в месяц</label>
          <input class="input" id="aplim" type="number" min="0" max="500" step="0.5" value="${esc(st.monthly_limit_usd ?? 4)}" style="width:90px"${owner ? '' : ' disabled'}>
          <label for="apday">видео в сутки</label><input class="input" id="apday" type="number" min="0" max="300" step="1" value="${esc(st.per_day ?? 20)}" style="width:80px"${owner ? '' : ' disabled'}>
          ${owner ? '<button class="btn small" id="apsave">Сохранить</button>' : ''}</div>
        <div class="actions" style="margin-top:12px"><button class="btn small" id="apcheck">Проверить</button>${owner ? '<button class="btn small" id="apoff">Отключить</button>' : ''}</div>`
      : owner ? `<ol class="steps">
          <li>Зарегистрируйся на <a href="https://apify.com" target="_blank" rel="noopener">apify.com</a> — это бесплатно.</li>
          <li>В Apify: Settings → API &amp; Integrations → скопируй Personal API token.</li>
          <li>Вставь его сюда и нажми «Подключить». Ключ хранится на нашем сервере в зашифрованном виде. Никому его не пересылай и в чат не вставляй.</li></ol>
        <form class="form-row" id="apform" autocomplete="off"><input class="input" type="password" id="aptoken" placeholder="Ключ Apify (apify_api_…)" autocomplete="off" spellcheck="false" style="flex:1;min-width:220px">
          <button class="btn primary" type="submit">Подключить</button></form>`
      : '<p class="muted" style="margin-bottom:0">Подключить ключ может только владелец кабинета.</p>'}</div>`;
    const form = $('#apform', box);
    if (form) form.addEventListener('submit', async ev => {
      ev.preventDefault();
      const inp = $('#aptoken', box), btn = form.querySelector('button');
      const token = inp.value.trim();
      if (!token) { toast('Вставь ключ', true); return; }
      btn.disabled = true; btn.textContent = 'Проверяю…';
      try {
        const r = await api('/api/services/apify', { body: { token } });
        inp.value = '';
        toast('Apify подключён' + (r.account && r.account.username ? ': ' + r.account.username : '') + '. Расшифровки начнутся при ближайшем сборе');
        drawApify(box, r, owner, r.account);
      } catch (e) { toast(e.message, true); btn.disabled = false; btn.textContent = 'Подключить'; }
    });
    const chk = $('#apcheck', box);
    if (chk) chk.addEventListener('click', async () => {
      chk.disabled = true;
      try { const r = await api('/api/services/apify/check', { body: {} }); drawApify(box, r, owner, r.account); toast('Ключ работает'); }
      catch (e) { toast(e.message, true); chk.disabled = false; }
    });
    const save = $('#apsave', box);
    if (save) save.addEventListener('click', async () => {
      save.disabled = true;
      try {
        const r = await api('/api/services/apify/settings', { method: 'PATCH', body: { monthly_limit_usd: Number($('#aplim', box).value), per_day: Number($('#apday', box).value) } });
        drawApify(box, r, owner, acct); toast('Сохранено');
      } catch (e) { toast(e.message, true); save.disabled = false; }
    });
    const off = $('#apoff', box);
    if (off) off.addEventListener('click', async () => {
      if (!confirm('Отключить Apify? Расшифровки YouTube перестанут приходить. Ключ удалится с нашего сервера.')) return;
      off.disabled = true;
      try { const r = await api('/api/services/apify', { method: 'DELETE' }); drawApify(box, r, owner); toast('Apify отключён'); }
      catch (e) { toast(e.message, true); off.disabled = false; }
    });
  }

  // Gemini — разбор видео по смыслу (11.12, «Аналитик» шаг 5): кадры в горячих местах + раз в месяц сравнение лучших и худших выпусков.
  function drawGemini(box, g, owner) {
    if (!box) return;
    const st = g.state || {}, usd = v => v == null ? '—' : '$' + Number(v).toFixed(2);
    box.innerHTML = `<div class="card-h"><h2>Ключи сервисов: Gemini</h2>${g.set ? badge('подключён', 'ok') : badge('не подключён', 'warn')}</div><div class="card-b">
      <p style="margin-top:0">Gemini смотрит кадры в местах, где зрители уходят, и говорит, что там было: смена темы, длинный монолог, повтор, сбой, скучная вставка.
        Раз в месяц сравнивает лучшие и худшие выпуски для месячного отчёта. Меньше цента за выпуск, около $1–2 в месяц. Включается у направления переключателем «Разбор видео по смыслу».</p>
      ${g.set ? `<dl class="kv">
          <dt>Ключ</dt><dd class="mono">…${esc(g.last4 || '')}</dd>
          <dt>Модели</dt><dd>${esc(st.model || '—')} · раз в месяц ${esc(st.deep_model || '—')}</dd>
          <dt>Потрачено в этом месяце</dt><dd>${usd(st.spent_month)} <span class="muted">из ${usd(st.max_usd_month)}</span></dd>
          <dt>Разобрано выпусков</dt><dd>${st.ready || 0}${st.last_at ? ' · последний ' + when(st.last_at) : ''}</dd>
          ${st.last_error ? `<dt>Последняя ошибка</dt><dd class="errtxt">${esc(st.last_error)}</dd>` : ''}</dl>
        <div class="form-row" style="margin-top:12px"><label for="gmlim">Тратить не больше, $ в месяц</label>
          <input class="input" id="gmlim" type="number" min="0" max="50" step="0.5" value="${esc(st.max_usd_month ?? 3)}" style="width:90px"${owner ? '' : ' disabled'}>
          ${owner ? '<button class="btn small" id="gmsave">Сохранить</button><button class="btn small" id="gmoff">Отключить</button>' : ''}</div>`
      : owner ? `<ol class="steps">
          <li>Открой <a href="https://aistudio.google.com/apikey" target="_blank" rel="noopener">aistudio.google.com/apikey</a> и войди аккаунтом Google.</li>
          <li>Нажми «Create API key» и выбери проект. Лучше проект с подключённой оплатой (Billing): на бесплатном уровне Google может учиться на присланных кадрах.</li>
          <li>Скопируй ключ (начинается с AIza…), вставь сюда и нажми «Подключить». Студия сначала проверит его у Google, хранит зашифрованным. Никому не пересылай и в чат не вставляй.</li></ol>
        <form class="form-row" id="gmform" autocomplete="off"><input class="input" type="password" id="gmtoken" placeholder="Ключ Gemini (AIza…)" autocomplete="off" spellcheck="false" style="flex:1;min-width:220px">
          <button class="btn primary" type="submit">Подключить</button></form>`
      : '<p class="muted" style="margin-bottom:0">Подключить ключ может только владелец кабинета.</p>'}</div>`;
    const form = $('#gmform', box);
    if (form) form.addEventListener('submit', async ev => {
      ev.preventDefault();
      const inp = $('#gmtoken', box), btn = form.querySelector('button'), token = inp.value.trim();
      if (!token) { toast('Вставь ключ', true); return; }
      btn.disabled = true; btn.textContent = 'Проверяю…';
      try {
        const r = await api('/api/services/gemini', { body: { token } });
        inp.value = '';
        const ch = r.check || {};
        toast('Gemini подключён' + (ch.has_model === false ? ' — но модели ' + ((r.state || {}).model || '') + ' в списке нет, напиши Claude' : ''));
        drawGemini(box, r, owner);
      } catch (e) { toast(e.message, true); btn.disabled = false; btn.textContent = 'Подключить'; }
    });
    const save = $('#gmsave', box);
    if (save) save.addEventListener('click', async () => {
      save.disabled = true;
      try { const r = await api('/api/services/gemini/settings', { method: 'PATCH', body: { max_usd_month: Number($('#gmlim', box).value) } }); drawGemini(box, r, owner); toast('Сохранено'); }
      catch (e) { toast(e.message, true); save.disabled = false; }
    });
    const off = $('#gmoff', box);
    if (off) off.addEventListener('click', async () => {
      if (!confirm('Отключить Gemini? Разбор видео перестанет делаться. Ключ удалится с нашего сервера.')) return;
      off.disabled = true;
      try { const r = await api('/api/services/gemini', { method: 'DELETE' }); drawGemini(box, r, owner); toast('Gemini отключён'); }
      catch (e) { toast(e.message, true); off.disabled = false; }
    });
  }

  // Claude (23.12, задача 79) — чтобы Студия звала Claude сама, без n8n. Ключа нет — всё идёт через n8n, как раньше.
  function drawClaude(box, g, owner) {
    if (!box) return;
    box.innerHTML = `<div class="card-h"><h2>Ключи сервисов: Claude</h2>${g.set ? badge('Студия зовёт сама', 'ok') : badge('через n8n', 'ok')}</div><div class="card-b">
      <p style="margin-top:0">Сейчас ключ Claude лежит в n8n, и Студия просит Claude через него. Вставишь ключ сюда — живое видео, карточки «кто это» и сценарий пойдут напрямую, n8n для них не нужен.
        Делать это не обязательно: и так всё работает. Расход виден там же — «Расходы».</p>
      ${g.set ? `<dl class="kv"><dt>Ключ</dt><dd class="mono">…${esc(g.last4 || '')}</dd></dl>${owner ? '<div class="form-row" style="margin-top:12px"><button class="btn small" id="cloff">Отключить</button></div>' : ''}`
      : owner ? `<ol class="steps">
          <li>Открой <a href="https://platform.claude.com/settings/keys" target="_blank" rel="noopener">platform.claude.com → API keys</a> — тот же аккаунт, где баланс для n8n.</li>
          <li>Нажми «Create Key», назови «Студия», скопируй ключ (начинается с sk-ant-) и вставь сюда. Студия проверит его и хранит зашифрованным. Никому не пересылай и в чат не вставляй.</li></ol>
        <form class="form-row" id="clform" autocomplete="off"><input class="input" type="password" id="cltoken" placeholder="Ключ Claude (sk-ant-…)" autocomplete="off" spellcheck="false" style="flex:1;min-width:220px">
          <button class="btn primary" type="submit">Подключить</button></form>`
      : '<p class="muted" style="margin-bottom:0">Подключить ключ может только владелец кабинета.</p>'}</div>`;
    const form = $('#clform', box);
    if (form) form.addEventListener('submit', async ev => {
      ev.preventDefault();
      const inp = $('#cltoken', box), btn = form.querySelector('button'), token = inp.value.trim();
      if (!token) { toast('Вставь ключ', true); return; }
      btn.disabled = true; btn.textContent = 'Проверяю…';
      try { const r = await api('/api/services/anthropic', { body: { token } }); inp.value = ''; toast('Claude подключён: Студия зовёт его сама'); drawClaude(box, r, owner); }
      catch (e) { toast(e.message, true); btn.disabled = false; btn.textContent = 'Подключить'; }
    });
    const off = $('#cloff', box);
    if (off) off.addEventListener('click', async () => {
      if (!confirm('Отключить ключ Claude в Студии? Запросы снова пойдут через n8n. Ключ удалится с нашего сервера.')) return;
      off.disabled = true;
      try { const r = await api('/api/services/anthropic', { method: 'DELETE' }); drawClaude(box, r, owner); toast('Отключено: снова через n8n'); }
      catch (e) { toast(e.message, true); off.disabled = false; }
    });
  }

  // ---------- чистый экран (03.12, просьба Алекса): только фото, часы и «Скачать отчёт JSON»; раздел выезжает, когда нажал его в меню ----------
  // Переключатель — в «Оформлении» (на этом устройстве). Выключен — Студия открывается сразу «Обзором», как раньше.
  const DESK = 'studio.desk';
  const deskOn = () => { try { return localStorage.getItem(DESK) !== '0'; } catch (e) { return true; } };
  function pageHome(view) {
    view.innerHTML = `<div class="desk"><div class="desk-act">${reportBtn}</div></div>`;
  }


  // ---------- живой экран (03.12, «удиви меня»): кот гуляет по чистому экрану, гоняется за лазерной точкой; фото плывёт за мышкой ----------
  // Только на чистом экране и только на компьютере. Переключатели — в «Оформлении» (на этом устройстве). «Меньше движения» в системе — выключено.
  // Кот не мешает работе: ловит нажатия только он сам; открыл раздел — убегает обратно в меню.
  const ROAM_KEY = 'studio.roam', LIVE_KEY = 'studio.livephoto', ROAM_ALL = 'studio.roam.all';
  const optOn = k => { try { return localStorage.getItem(k) !== '0'; } catch (e) { return true; } };
  const calmMotion = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
  function applyLive() {
    document.documentElement.classList.toggle('live-photo', optOn(LIVE_KEY) && !calmMotion());
  }
  const CAT_SIDE = '<svg viewBox="0 0 150 100" class="p-side pose"><ellipse cx="76" cy="96.5" rx="46" ry="3.6" fill="#000" opacity=".16"/>'
    + '<path class="tl" d="M34 58C18 56 10 44 14 28" fill="none" stroke="#ea7f22" stroke-width="9" stroke-linecap="round"/>'
    + '<g class="lg a"><rect x="40" y="60" width="10" height="34" rx="5" fill="#de7522"/></g>'
    + '<g class="lg b"><rect x="96" y="60" width="10" height="34" rx="5" fill="#de7522"/></g>'
    + '<g class="bd"><path d="M30 64c0-15 14-26 40-26h24c14 0 24 9 24 22 0 11-9 18-22 18H46c-10 0-16-6-16-14z" fill="#ff9a3d"/>'
    + '<path d="M60 40c3 5 3 11 1 16M74 38c3 5 3 12 1 17M88 39c3 5 3 11 1 15" stroke="#ea7f22" stroke-width="3.2" stroke-linecap="round" fill="none"/>'
    + '<ellipse cx="76" cy="74" rx="24" ry="5" fill="#fff4e8"/></g>'
    + '<g class="lg b"><rect x="48" y="62" width="12" height="33" rx="6" fill="#ff9a3d"/><ellipse cx="54" cy="94" rx="8" ry="4" fill="#fff4e8"/></g>'
    + '<g class="lg a"><rect x="102" y="62" width="12" height="33" rx="6" fill="#ff9a3d"/><ellipse cx="109" cy="94" rx="8" ry="4" fill="#fff4e8"/></g>'
    + '<g class="hd"><path d="M110 30c-1-9 1-17 4-22 5 3 9 7 11 12zM126 22c2-6 6-11 11-14 3 6 4 14 2 21z" fill="#ff9a3d"/>'
    + '<path d="M113 26c0-5 1-10 2-13 3 2 5 5 6 8zM129 21c1-4 4-8 7-10 2 4 2 9 1 13z" fill="#ffb3c1"/>'
    + '<ellipse cx="126" cy="40" rx="20" ry="17" fill="#ff9a3d"/><path d="M122 25v6M116 27l2 5" stroke="#ea7f22" stroke-width="2.6" stroke-linecap="round"/>'
    + '<ellipse cx="137" cy="46" rx="9" ry="7" fill="#fff4e8"/><g class="ey"><ellipse cx="131" cy="36" rx="4" ry="5" fill="#2b2018"/><circle cx="132.4" cy="34.2" r="1.5" fill="#fff"/></g>'
    + '<path d="M142 41.5h5l-2.5 3z" fill="#ff7d95"/><path d="M144.5 44.5c-.6 2.6-3 3.4-5 2" fill="none" stroke="#2b2018" stroke-width="1.4" stroke-linecap="round"/>'
    + '<path d="M138 46l14-2M138 48.5l13 3" stroke="#2b2018" stroke-width="1" opacity=".5" stroke-linecap="round"/>'
    + '<ellipse cx="128" cy="47" rx="3.6" ry="2.2" fill="#ff8fa6" opacity=".55"/></g></svg>';
  const roam = (() => {
    const W = 120, H = 84;
    let el, dot, say, raf = 0, running = false, leaving = false, last = 0;
    let x = 0, y = 0, face = 1, act = '', until = 0, tx = 0, ty = 0, zoom = 0, mode = 'walk';
    let mx = -1, my = -1, mAt = -1e9, sayT = 0;  // mAt — когда последний раз двигалась мышь (лазер горит 2,5 с)
    let plan = [], perched = false, onDesk = true, pawAt = 0;  // (07.12) шалости на разделах: план «добежать → сделать», сидит ли на карточке/часах
    const rnd = (a, b) => a + Math.random() * (b - a);
    const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
    function bounds() {
      const sd = document.querySelector('.side'), r = sd ? sd.getBoundingClientRect() : null;
      const dt_ = document.querySelector('.dtop'), top = dt_ && dt_.offsetParent ? dt_.getBoundingClientRect().bottom + 6 : 70;
      return { l: (r && r.width ? r.right : 0) + 10, r: innerWidth - W - 14, t: onDesk ? 150 : top, b: innerHeight - H - 12 };
    }
    function nest() {  // где кот живёт в меню — туда он прыгает и оттуда выпрыгивает
      const m = document.querySelector('.mascot');
      const r = m && m.offsetParent ? m.getBoundingClientRect() : null;
      return r && r.width ? { x: r.left + r.width / 2 - W / 2, y: r.bottom - H } : { x: -W - 20, y: innerHeight - H - 12 };
    }
    function build() {
      if (el) return;
      el = document.createElement('div');
      el.id = 'roam';
      el.innerHTML = `<div class="rc">${CAT_SIDE}${CAT.sit.replace('<svg ', '<svg class="p-sit pose" ').replace('<g class="eyes">', '<g class="look"><g class="eyes">').replace('</g> <path d="M55.5', '</g></g> <path d="M55.5')}${CAT.sleep.replace('<svg ', '<svg class="p-sleep pose" ')}</div>
        <div class="zz" aria-hidden="true"><i>z</i><i>z</i><i>Z</i></div><div class="roam-say" role="status"></div>`;
      say = el.querySelector('.roam-say');
      dot = document.createElement('div');
      dot.id = 'laser';
      document.body.append(el, dot);
      el.querySelectorAll('.pose').forEach(p => p.addEventListener('click', poke));
      addEventListener('mousemove', onMove, { passive: true });
      addEventListener('resize', () => { if (running) { const b = bounds(); x = clamp(x, b.l, b.r); y = clamp(y, b.t, b.b); } });
      document.addEventListener('visibilitychange', () => { if (!document.hidden && running && !raf) { last = performance.now(); raf = requestAnimationFrame(tick); } });
    }
    function setAct(a, ms, pose) { act = a; until = performance.now() + ms; el.dataset.act = a; el.dataset.pose = pose; }
    function goTo(nx, ny, m) { const b = bounds(); tx = clamp(nx, b.l, b.r); ty = clamp(ny, b.t, b.b); mode = m; act = m; el.dataset.act = m; el.dataset.pose = 'side'; }
    function think() {  // чем заняться дальше: гулять, сидеть, носиться («зумиз»), спать (ночью — чаще)
      perched = false; plan = [];
      if (!onDesk && Math.random() < .5 && prank()) return;  // (07.12) на разделах — шалит
      const b = bounds(), hr = new Date().getHours(), night = hr >= 23 || hr < 7, r = Math.random();
      if (r < (night ? .3 : .1)) return setAct('sleep', rnd(15000, 30000), 'sleep');
      if (r < (night ? .36 : .2)) { zoom = 3; return goTo(x < (b.l + b.r) / 2 ? b.r : b.l, rnd(b.b - 140, b.b), 'run'); }
      if (r < .5) return setAct('sit', rnd(2500, 6000), 'sit');
      goTo(rnd(b.l, b.r), rnd(Math.max(b.t + 60, b.b - innerHeight * .32), b.b), 'walk');
    }
    // ---- шалости (07.12, «пусть творит дичь — для видео это круто»): сидит у часов и бьёт лапой, ходит по краю карточек
    // (оставляет следы), спит на карточке, роняет значки, гоняется за хвостом. Только картинка: ничего не нажимает и не меняет.
    const PRANK_SAY = { clock: ['Мяу! Время — моё', 'Тик-так… лапой!', 'Эти цифры подозрительно бегают'], knock: ['Ой.', 'Само упало', 'Мур. Так лучше'],
      prowl: ['Я просто проверяю край', 'Хожу по выпускам'], nap: ['Тут тепло…', 'Посплю на конвейере'], spin: ['Где мой хвост?!', 'Мр-р-р!'] };
    function chatter(kind) {
      if (Math.random() > .55) return;
      const L = PRANK_SAY[kind] || [];
      say.textContent = L[Math.floor(Math.random() * L.length)] || '';
      say.classList.add('on'); clearTimeout(sayT); sayT = setTimeout(() => say.classList.remove('on'), 2600);
    }
    function perchTo(nx, ny, m) {  // туда, где обычно нельзя: на край карточки, к часам — только в пределах экрана
      tx = clamp(nx, 4, innerWidth - W - 4); ty = clamp(ny, 2, innerHeight - H - 4); mode = m; act = m; el.dataset.act = m; el.dataset.pose = 'side';
    }
    const seen = r => r && r.width > 0 && r.top > 70 && r.top < innerHeight - 150 && r.left > 0 && r.right < innerWidth;
    function prank() {
      const opts = [];
      const clk = document.querySelector('#sclock');
      const cr = clk && clk.offsetParent ? clk.getBoundingClientRect() : null;
      if (cr && cr.width && cr.left > W + 40) opts.push('clock');
      const side = document.querySelector('.side'), sr = side ? side.getBoundingClientRect().right : 0;
      const cards = [...document.querySelectorAll('#view .card')].map(c => c.getBoundingClientRect())
        .filter(r => seen(r) && r.width > 280 && r.left > sr + 4 && r.top > H + 20);
      if (cards.length) opts.push('prowl', 'prowl', 'nap');
      const smalls = [...document.querySelectorAll('#view .badge, #view .p-cnt, #view .count:not(.hidden), #view .p-tok, #view .p-dl')]
        .filter(e => { const r = e.getBoundingClientRect(); return seen(r) && r.left > sr + W + 10 && r.right < innerWidth - 20; });
      if (smalls.length) opts.push('knock');
      opts.push('spin');
      const k = opts[Math.floor(Math.random() * opts.length)];
      if (k === 'clock') {  // к часам: садится слева и бьёт лапой — цифры дрожат
        perchTo(cr.left - W + 16, cr.top + cr.height - H + 18, 'run'); perched = true;
        plan.push(() => { setAct('swat', 2200, 'sit'); clk.classList.add('cat-swat'); chatter('clock'); setTimeout(() => clk.classList.remove('cat-swat'), 2300); });
        return true;
      }
      if (k === 'prowl' || k === 'nap') {  // по верхнему краю карточки: запрыгнул, прошёлся (следы лап), сел или уснул
        const r = cards[Math.floor(Math.random() * cards.length)], y0 = r.top - H + 6;
        if (k === 'nap') {
          perchTo(r.left + 20 + Math.random() * Math.max(10, r.width - W - 40), y0 + 14, 'run'); perched = true;
          plan.push(() => { setAct('sleep', 9000 + Math.random() * 9000, 'sleep'); chatter('nap'); });
          return true;
        }
        const ltr = Math.random() < .5, xa = ltr ? r.left + 8 : r.right - W - 8, xb = ltr ? r.right - W - 8 : r.left + 8;
        perchTo(xa, y0, 'run'); perched = true;
        plan.push(() => { perchTo(xb, y0, 'prowl'); chatter('prowl'); });
        plan.push(() => setAct('sit', 1600 + Math.random() * 2200, 'sit'));
        return true;
      }
      if (k === 'knock') {  // подходит к значку и сбивает лапой — значок падает и возвращается
        const e = smalls[Math.floor(Math.random() * smalls.length)], r = e.getBoundingClientRect();
        perchTo(r.left - W + 22, r.bottom - H + 4, 'run'); perched = true;
        plan.push(() => { setAct('swat', 900, 'sit'); setTimeout(() => { e.classList.add('cat-knock'); chatter('knock'); setTimeout(() => e.classList.remove('cat-knock'), 1700); }, 260); });
        return true;
      }
      setAct('spin', 1700, 'sit'); chatter('spin');  // гоняется за хвостом
      return true;
    }
    function paw() {  // след лапы на краю карточки — тает за 3 с
      const p = document.createElement('i');
      p.className = 'paw';
      p.style.left = (x + W / 2 + (face > 0 ? -8 : 8)) + 'px'; p.style.top = (y + H - 9) + 'px'; p.style.setProperty('--r', (face > 0 ? 90 : -90) + 'deg');
      document.body.append(p);
      setTimeout(() => p.remove(), 3200);
    }
    function step(dt, spd) {
      const dx = tx - x, dy = ty - y, d = Math.hypot(dx, dy);
      if (Math.abs(dx) > 3) face = dx > 0 ? 1 : -1;
      if (d <= spd * dt) { x = tx; y = ty; return true; }
      x += dx / d * spd * dt; y += dy / d * spd * dt;
      return false;
    }
    function onMove(e) {
      if (!running || leaving) return;
      const over = e.target && e.target.closest && e.target.closest('a, button, input, label, .side, .dtop, .drawer, #roam');
      if (over) { mAt = -1e9; return; }
      mx = e.clientX; my = e.clientY; mAt = performance.now();
    }
    function poke(e) {  // нажал на кота: подпрыгнет, скажет, что в конвейере, и сердечки
      e.stopPropagation();
      setAct('hop', 480, act === 'sleep' ? 'sit' : (el.dataset.pose || 'sit'));
      say.textContent = catLine();
      say.classList.add('on');
      clearTimeout(sayT); sayT = setTimeout(() => say.classList.remove('on'), 3800);
      for (let i = 0; i < 4; i++) {
        const h = document.createElement('i');
        h.className = 'heart'; h.textContent = '♥';
        h.style.left = rnd(30, 90) + 'px'; h.style.animationDelay = (i * 0.09) + 's';
        el.append(h);
        setTimeout(() => h.remove(), 1400);
      }
    }
    function render() {
      el.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0)`;
      el.style.setProperty('--face', face);
      if (el.dataset.pose === 'sit') {  // сидит — следит глазами за точкой
        const lk = el.querySelector('.look');
        if (lk) {
          const cx = x + W / 2, cy = y + H / 2, on = performance.now() - mAt < 2500;
          lk.style.transform = on ? `translate(${clamp((mx - cx) / 120, -1, 1) * 3.2}px, ${clamp((my - cy) / 120, -1, 1) * 2.6}px)` : '';
        }
      }
    }
    function tick(now) {
      raf = 0;
      if (!running) return;
      if (!document.querySelector('.app')) { stop(); return; }
      if (document.hidden) return;
      const dt = Math.min(.05, (now - last) / 1000); last = now;
      const laser = !leaving && now - mAt < 2500 && (onDesk || document.documentElement.hasAttribute('data-demo'));
      dot.classList.toggle('on', laser);
      if (laser) dot.style.transform = `translate3d(${mx}px, ${my}px, 0)`;
      if (leaving) {
        const n = nest(); tx = n.x; ty = n.y;
        el.dataset.act = 'run'; el.dataset.pose = 'side';
        if (step(dt, 520)) { finish(); return; }
      } else if (act === 'hop' || act === 'pounce' || act === 'wake' || act === 'swat' || act === 'spin') {
        if (now > until) { if (act === 'pounce') setAct('look', 1300, 'sit'); else if (laser) act = ''; else if (plan.length) plan.shift()(); else think(); }
      } else if (laser) {
        if (act === 'sleep') setAct('wake', 650, 'sit');  // проснулся от лазера
        else if (act !== 'look' || now > until) {
          tx = mx - (mx > x + W / 2 ? W * .95 : W * .05); ty = my - H * .5;
          const b = bounds(); tx = clamp(tx, b.l, b.r); ty = clamp(ty, b.t, b.b);
          const far = Math.hypot(tx - x, ty - y);
          el.dataset.act = 'run'; el.dataset.pose = 'side'; act = 'chase';
          if (step(dt, far > 260 ? 420 : 300)) {
            if (Math.hypot(mx - (x + (face > 0 ? W * .95 : W * .05)), my - (y + H * .5)) < 40) setAct('pounce', 520, 'side');
            else setAct('look', 900, 'sit');
          }
        }
      } else if (act === 'chase' || act === 'look') {
        if (act === 'chase' || now > until) setAct('sit', rnd(1500, 3000), 'sit');
      } else if (act === 'walk' || act === 'run' || act === 'enter' || act === 'prowl') {
        if (act === 'prowl' && now - pawAt > 420) { pawAt = now; paw(); }
        if (step(dt, act === 'walk' ? 70 : act === 'prowl' ? 62 : act === 'enter' ? 380 : 330)) {
          if (plan.length) plan.shift()();
          else if (zoom > 0) { zoom--; const b = bounds(); goTo(x < (b.l + b.r) / 2 ? b.r : b.l, rnd(b.b - 140, b.b), 'run'); }
          else if (act === 'enter') setAct('sit', 1800, 'sit');
          else think();
        }
      } else if (now > until) { if (plan.length) plan.shift()(); else think(); }
      render();
      raf = requestAnimationFrame(tick);
    }
    function start() {
      build();
      const spot = document.querySelector('.mascot-spot');
      if (spot) spot.classList.add('away');
      const n = nest(), b = bounds();
      x = n.x; y = n.y; face = 1; zoom = 0; leaving = false; running = true;
      el.classList.add('on');
      goTo(rnd(b.l + 40, b.l + Math.min(420, (b.r - b.l) * .5)), rnd(b.b - 120, b.b), 'run');
      act = 'enter'; el.dataset.act = 'run';
      render();
      last = performance.now();
      if (!raf) raf = requestAnimationFrame(tick);
    }
    function finish() {
      running = false; leaving = false;
      if (el) el.classList.remove('on');
      if (dot) dot.classList.remove('on');
      const spot = document.querySelector('.mascot-spot');
      if (spot) spot.classList.remove('away');
    }
    function stop() { if (raf) cancelAnimationFrame(raf); raf = 0; finish(); }
    function sync(desk, path) {
      if (path == null) path = (location.hash.replace(/^#/, '') || '/').split('?')[0];
      const here = desk || (optOn(ROAM_ALL) && !/^\/(prompter|remote)/.test(path));  // (07.12) по всем разделам, кроме суфлёра
      const was = onDesk; onDesk = !!desk;  // сначала запоминаем, где кот теперь, потом он решает, что делать
      if (running && was !== onDesk) { plan = []; perched = false; if (!leaving) think(); }
      const want = here && optOn(ROAM_KEY) && !calmMotion() && innerWidth > 820 && !!document.querySelector('.side');
      if (want && (!running || leaving)) { if (running && leaving) { leaving = false; think(); } else start(); }
      else if (!want && running && !leaving) {
        if (!here && optOn(ROAM_KEY) && !calmMotion()) { leaving = true; mAt = -1e9; say && say.classList.remove('on'); }  // открыл раздел — кот убегает в меню
        else stop();
      }
    }
    addEventListener('scroll', () => { if (running && perched && !leaving) { perched = false; plan = []; think(); } }, { passive: true });  // листаешь — кот спрыгивает
    let rsT = 0;  // окно стало шире или уже (телефон ↔ компьютер) — кот появляется или прячется сам
    addEventListener('resize', () => { clearTimeout(rsT); rsT = setTimeout(() => { if (document.querySelector('.app')) sync(document.documentElement.classList.contains('is-desk')); }, 250); });
    return { sync, stop };
  })();
  // фото плывёт за мышкой (только на чистом экране) — переменные --px/--py, не чаще кадра
  let pxRaf = 0;
  addEventListener('mousemove', e => {
    if (pxRaf || !document.documentElement.classList.contains('is-desk')) return;
    pxRaf = requestAnimationFrame(() => {
      pxRaf = 0;
      const r = document.documentElement.style;
      r.setProperty('--px', ((e.clientX / innerWidth) * 2 - 1).toFixed(3));
      r.setProperty('--py', ((e.clientY / innerHeight) * 2 - 1).toFixed(3));
    });
  }, { passive: true });

  // ---------- маршруты ----------
  // ---------- «Пульт» (07.12, вместо «Обзора»): что требует меня, где каждый выпуск, как идут дела ----------
  // Только показывает: данные те же, что у меню, «Хода выпуска», «Статистики» и «Сервера и ошибок» (под капотом ничего не менялось).
  Object.assign(I, {
    mic: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7"/></svg>',
    alert: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M10.3 4.2 2.6 17.6A2 2 0 0 0 4.3 20.6h15.4a2 2 0 0 0 1.7-3L13.7 4.2a2 2 0 0 0-3.4 0z"/><path d="M12 9.5v4M12 17h.01"/></svg>',
    send: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 3 10.5 13.5M21 3l-6.5 18-4-7.5L3 9.5 21 3z"/></svg>',
    check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m8 12.3 2.7 2.7L16 9.7"/></svg>',
    cut: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 8.5h17v11a1.5 1.5 0 0 1-1.5 1.5H5a1.5 1.5 0 0 1-1.5-1.5z"/><path d="m3.5 8.5 1.6-4.4 15.4 4.4M8.6 5.1 9.9 8.5M14.5 6.8l.6 1.7"/></svg>',
  });
  const QUOTES = [['Краткость — сестра таланта', 'А. П. Чехов'], ['Чтение — вот лучшее учение', 'А. С. Пушкин'], ['Зри в корень!', 'Козьма Прутков'],
    ['Тише едешь — дальше будешь', 'пословица'], ['Глаза боятся, а руки делают', 'пословица'], ['Никто не обнимет необъятного', 'Козьма Прутков'],
    ['Дело мастера боится', 'пословица']];
  const PULT_DIR = 'studio.pult.dir';
  const PIPE = [['script', 'Ждёт записи', 'mic'], ['montage', 'Монтаж', 'cut'], ['review', 'Проверка', 'eye'], ['publish', 'Публикация', 'send'], ['aired', 'В эфире', 'stats']];
  const ST_OF = { script_ready: 'script', inserts_ready: 'script', recording: 'montage', rendering: 'montage', redo: 'montage',
    preview_ready: 'review', partial: 'review', publish_requested: 'publish', publishing: 'publish', published: 'aired' };
  const hm = iso => { const d = new Date(iso); return isNaN(d) ? '' : pad2(d.getHours()) + ':' + pad2(d.getMinutes()); };
  const nf = n => n == null ? '—' : Number(n).toLocaleString('ru-RU');
  // спарклайн: линия + мягкая заливка (цвет — currentColor); bars — столбиками
  function sparkSVG(vals, bars) {
    const v = (vals || []).map(Number).filter(x => !isNaN(x));
    if (v.length < 2) return '<svg class="p-spark" viewBox="0 0 200 32" preserveAspectRatio="none"></svg>';
    const W = 200, H = 32, mn = Math.min(...v), mx = Math.max(...v), k = (H - 7) / ((mx - mn) || 1);
    if (bars) {
      const w = W / v.length;
      return `<svg class="p-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${v.map((x, i) => {
        const h = Math.max(2, (x - Math.min(0, mn)) / ((mx - Math.min(0, mn)) || 1) * (H - 3));
        return `<rect x="${(i * w + w * .18).toFixed(1)}" y="${(H - h).toFixed(1)}" width="${(w * .64).toFixed(1)}" height="${h.toFixed(1)}" rx="1.5" fill="currentColor" opacity="${i === v.length - 1 ? 1 : .45}"/>`; }).join('')}</svg>`;
    }
    const pts = v.map((x, i) => [i * W / (v.length - 1), H - 3 - (x - mn) * k]);
    const line = pts.map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' ');
    return `<svg class="p-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><path d="${line} L${W} ${H} L0 ${H} Z" fill="currentColor" opacity=".16"/>`
      + `<path d="${line}" fill="none" stroke="currentColor" stroke-width="1.8" vector-effect="non-scaling-stroke" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
  }
  function pultPipe(P) {
    const { nv, eps, dir } = P;
    const live = ((state.live || {}).items || []).filter(x => !dir || x.dir === dir);
    const run = live.find(x => x.state === 'run' && x.kind !== 'script');
    const counts = {};
    PIPE.forEach(([k]) => { counts[k] = dir ? 0 : (nv[k] || 0); });
    if (dir) eps.forEach(e => { const k = ST_OF[e.status]; if (k) counts[k]++; });
    const toks = k => eps.filter(e => ST_OF[e.status] === k && k !== 'aired').slice(0, 1);
    const act = run ? 'montage' : '';
    const sts = PIPE.map(([k, t, ic], i) => {
      const n = counts[k], on = n > 0, isAct = k === act;
      const pct = isAct && run.pct != null ? Math.max(0, Math.min(100, run.pct)) : null;
      const ring = pct != null ? `<svg class="p-ring" viewBox="0 0 84 84"><circle cx="42" cy="42" r="39" fill="none" stroke="currentColor" stroke-opacity=".18" stroke-width="3"/>`
        + `<circle cx="42" cy="42" r="39" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-dasharray="${(pct / 100 * 245).toFixed(1)} 245"/></svg>` : '';
      const tk = toks(k).map(e => `<button type="button" class="p-tok" data-ep="${esc(e.id)}" title="${esc(e.title)}" style="--dc:${esc(e.direction_color || 'var(--faint)')}"><i></i>${esc(e.title.length > 22 ? e.title.slice(0, 21) + '…' : e.title)}</button>`).join('');
      const val = isAct && pct != null ? Math.round(pct) + ' %' : k === 'aired' ? (n ? n + ' за неделю' : '—') : n ? String(n) : '—';
      return `<div class="p-st${on ? ' on' : ''}${isAct ? ' act' : ''}" style="--i:${i}"><div class="p-toks">${tk}</div><div class="p-c">${ring}${I[ic] || I.stats}</div>
        <div class="p-l">${t}</div><div class="p-v">${esc(val)}</div></div>`;
    }).join('');
    let now;
    if (run) now = `<button type="button" class="p-now" data-ep="${esc(run.id)}">${I.cut}<span class="p-nt">${esc(run.head || 'Монтаж')} <span>· «${esc(run.title)}»</span></span>
      <span class="p-nr">${run.pct != null ? Math.round(run.pct) + ' %' : ''}${run.eta ? ' · ещё ≈ ' + Math.max(1, Math.round(run.eta / 60)) + ' мин' : ''}</span>
      <span class="p-bar"><i style="width:${Math.max(2, Math.min(100, run.pct || 0))}%"></i></span></button>`;
    else {
      const ready = live.find(x => x.kind === 'script' && x.state === 'ready' && !isV(x)) || live.find(x => x.kind === 'script' && x.state === 'ready');
      const bad = live.find(x => x.state === 'err');
      now = bad ? `<button type="button" class="p-now bad" data-ep="${esc(bad.id)}">${I.alert}<span class="p-nt">Сбой: ${esc(bad.head || '')} <span>· «${esc(bad.title)}»</span></span><span class="p-nr">открыть</span></button>`
        : ready ? `<a class="p-now" href="#/prompter/view?s=${encodeURIComponent(ready.id)}">${fmtTile(ready)}<span class="p-nt">Можно записывать ${isV(ready) ? 'короткий, вертикально' : 'длинный, горизонтально'} <span>· «${esc(ready.title)}»</span></span><span class="p-nr">в суфлёр →</span></a>`
        : `<div class="p-now calm">${I.check}<span class="p-nt">Сервер монтажа свободен <span>· всё, что пришло, уже обработано</span></span></div>`;
    }
    const feed = eps.slice().sort((a, b) => Date.parse(b.updated_at || 0) - Date.parse(a.updated_at || 0)).slice(0, 3)
      .map(e => `<button type="button" class="p-ev" data-ep="${esc(e.id)}"><time>${hm(e.updated_at)}</time><i style="--dc:${esc(e.direction_color || 'var(--faint)')}"></i><b>${esc(e.status_label || e.status)}</b><span>${esc(e.title)}</span></button>`).join('');
    return `<div class="p-track"><i class="p-flow"></i></div><div class="p-sts">${sts}</div>${now}<div class="p-feed">${feed}</div>`;
  }
  function pultLive() {
    const box = document.querySelector('[data-pult-pipe]');
    if (box && state.pult && document.body.contains(box)) box.innerHTML = pultPipe(state.pult);
  }
  async function pagePult(view) {
    let dir = '';
    try { dir = localStorage.getItem(PULT_DIR) || ''; } catch (e) { /* без памяти — все направления */ }
    const q = QUOTES[Math.floor(Date.now() / 864e5) % QUOTES.length];
    const day = new Date().toLocaleDateString('ru-RU', { weekday: 'long', day: 'numeric', month: 'long' });
    const sub = `${esc(day[0].toUpperCase() + day.slice(1))} · <q>${esc(q[0])}</q> <span class="faint">— ${esc(q[1])}</span>`;
    if (!view.querySelector('.pult')) view.innerHTML = head('Пульт', sub, '<span data-pult-dirs></span>') + '<div class="pult">' + loading() + '</div>';
    let nv, ov, st;
    try { [nv, ov, st] = await Promise.all([api('/api/nav'), api('/api/overview').catch(() => null), api('/api/stats').catch(() => null)]); }
    catch (e) { const b = view.querySelector('.pult'); if (b) b.innerHTML = failBox(e.message); return; }
    state.counts = nv; state.navEps = nv.episodes || [];
    if (ov) state.errors24 = (ov.errors_24h || []).filter(x => !x.ack).length;
    markNav();
    const gdirs = (st && st.directions) || [];
    if (dir && !gdirs.some(g => g.id === dir)) dir = '';
    const per = {};
    (await Promise.all(gdirs.map(g => api('/api/stats/' + encodeURIComponent(g.id)).catch(() => null)))).forEach((x, i) => { if (x) per[gdirs[i].id] = x; });
    const eps = (nv.episodes || []).filter(e => !dir || e.direction === dir);
    const dname = id => { const g = gdirs.find(x => x.id === id); return g ? g.name : ''; };
    state.pult = { nv, eps, dir };
    // направления — переключатель в шапке
    const dsel = view.querySelector('[data-pult-dirs]');
    if (dsel) {
      dsel.outerHTML = `<div class="seg p-dirs" data-pult-dirs>${[['', 'Все', '']].concat(gdirs.map(g => [g.id, g.name.replace(/ — .*$/, ''), g.color]))
        .map(([k, t, c]) => `<button type="button" data-pdir="${esc(k)}" class="${k === dir ? 'on' : ''}">${c ? `<i class="p-dd" style="--dc:${esc(c)}"></i>` : ''}${esc(t)}</button>`).join('')}</div>`;
      view.querySelectorAll('[data-pdir]').forEach(b => b.addEventListener('click', () => {
        try { localStorage.setItem(PULT_DIR, b.dataset.pdir); } catch (e) { /* не запомним */ }
        view.querySelectorAll('[data-pdir]').forEach(x => x.classList.toggle('on', x === b));
        pagePult(view);
      }));
    } else view.querySelectorAll('[data-pdir]').forEach(x => x.classList.toggle('on', x.dataset.pdir === dir));
    // 1. требует внимания
    const att = [];
    const live = ((state.live || {}).items || []).filter(x => !dir || x.dir === dir);
    live.filter(x => x.state === 'err').forEach(x => att.push({ tone: 'err', ic: I.alert, t: `Сбой: «${x.title}»`, s: x.head || '', b: 'Открыть', ep: x.id, dc: x.color }));
    eps.filter(e => REVIEW_ST.includes(e.status)).forEach(e => att.push({ tone: 'warn', ic: I.eye, t: `«${e.title}» готов — посмотри и реши`,
      s: (e.direction_name || dname(e.direction)) + ' · смонтирован ' + when(e.updated_at), b: 'Посмотреть', ep: e.id, dc: e.direction_color }));
    eps.filter(e => SCRIPT_ST.includes(e.status)).sort((a, b) => isV(a) - isV(b)).forEach(e => att.push({ tone: 'run', ic: fmtTile(e), t: `${fmtName(e)} сценарий «${e.title}» ждёт записи`,
      s: fmtHow(e) + ' · ' + (e.direction_name || dname(e.direction)) + (e.inserts_total ? ' · вставки ' + (e.inserts_ok || 0) + ' из ' + e.inserts_total : ''), b: 'В суфлёр',
      go: '#/prompter/view?s=' + encodeURIComponent(e.id), dc: e.direction_color }));
    if (!dir && ov) {
      const errs = (ov.errors_24h || []).filter(x => !x.ack);
      if (errs.length) att.push({ tone: 'err', ic: I.log, t: `В журнале ${errs.length} ${plural(errs.length, 'ошибка', 'ошибки', 'ошибок')} за сутки`,
        s: (errs[0].workflow || '') + ((errs[0].error || {}).node ? ' · ' + errs[0].error.node : ''), b: 'Разобрать', go: '#/logs' });
      const b = ov.balance || {};
      if (b.known && b.low) att.push({ tone: 'warn', ic: I.coin, t: 'Баланс Claude на исходе', s: 'осталось ≈ ' + money(b.estimate), b: 'Расходы', go: '#/costs' });
      const sv = ov.server || {};
      if (sv.n8n === false || sv.worker === false) att.push({ tone: 'err', ic: I.plug, t: sv.n8n === false ? 'n8n не отвечает' : 'Сервер монтажа не отвечает',
        s: 'конвейер может стоять — подробно в «Сервер и ошибки»', b: 'Подробно', go: '#/overview' });
    }
    const attHTML = att.slice(0, 5).map((a, i) => `<div class="p-it ${a.tone}"><span class="p-mk">${a.ic}</span><div class="p-tx"><b>${esc(a.t)}</b>
        <span>${a.dc ? `<i class="p-dd" style="--dc:${esc(a.dc)}"></i>` : ''}${esc(a.s)}</span></div>
        ${a.ep ? `<button type="button" class="btn small${i ? '' : ' primary'}" data-ep="${esc(a.ep)}">${esc(a.b)}</button>` : `<a class="btn small${i ? '' : ' primary'}" href="${a.go}">${esc(a.b)}</a>`}</div>`).join('')
      || `<div class="p-calm">${I.check}<div><b>Всё идёт само</b><span>Проверять нечего, сценариев на запись нет, ошибок нет</span></div></div>`;
    const sv = (ov && ov.server) || {};
    const okLine = ov ? `<div class="p-foot">${I.check}<span>${sv.n8n !== false && sv.worker !== false ? 'n8n и сервер монтажа работают' : 'Есть сбой сервера'} · обновлено в ${hm(new Date().toISOString())}</span>
      <a href="#/overview">Сервер и ошибки →</a></div>` : '';
    // 3. следующая публикация
    const up = (nv.upcoming || []).filter(u => !dir || u.direction_id === dir)[0];
    const lastPub = eps.filter(e => e.status === 'published').sort((a, b) => Date.parse(b.updated_at || 0) - Date.parse(a.updated_at || 0))[0];
    const plats = ['yt', 'fb', 'threads', 'tg'].map(k => `<span class="p-pl">${I[k]}</span>`).join('');
    const nextHTML = up ? `<div class="p-cd" data-countdown="${esc(up.at)}">--:--:--</div><div class="p-cdl"><span>часов</span><span>минут</span><span>секунд</span></div>
        <div class="p-np"><i class="p-dd" style="--dc:${esc((gdirs.find(g => g.id === up.direction_id) || {}).color || 'var(--faint)')}"></i><b>${esc(up.at_text || dt(up.at))}</b> · ${esc(dname(up.direction_id))}</div>
        <div class="p-npt">«${esc(up.title)}»</div><div class="p-nf">${plats}<button type="button" class="btn small" data-ep="${esc(up.id)}">${I.clock}Открыть выпуск</button></div>`
      : `<div class="p-cd idle">--:--:--</div><div class="p-np">По расписанию пока ничего не стоит</div>
        <div class="p-npt">${lastPub ? `Последний вышел ${when(lastPub.updated_at)}: «${esc(lastPub.title)}»` : 'Опубликованных выпусков ещё нет'}</div>
        <div class="p-nf">${plats}<a class="btn small" href="#/episodes">${I.film}Выпуски</a></div>`;
    // 4. цифры: всего по выпускам + подписчики по дням + расходы
    const G = gdirs.filter(g => !dir || g.id === dir);
    const sum = k => G.reduce((a, g) => a + (g[k] || 0), 0);
    const foll = {}, fdays = {};
    G.forEach(g => {
      const f = (per[g.id] || {}).followers || {};
      (f.platforms || []).forEach(p => { const o = foll[p.platform] = foll[p.platform] || { n: 0, d1: 0, has: false }; if (p.n != null) { o.n += p.n; o.has = true; } o.d1 += p.d1 || 0; });
      (f.days || []).forEach(d => { fdays[d.day] = (fdays[d.day] || 0) + Object.values(d.v || {}).reduce((a, x) => a + ((x && x.n) || 0), 0); });
    });
    const fTotal = Object.values(foll).reduce((a, o) => a + (o.has ? o.n : 0), 0), fD1 = Object.values(foll).reduce((a, o) => a + o.d1, 0);
    const fSeries = Object.keys(fdays).sort().slice(-14).map(k => fdays[k]);
    const LB = { youtube: 'YouTube', facebook: 'Facebook', threads: 'Threads', instagram: 'Instagram', telegram: 'Telegram' };
    const PI = { youtube: 'yt', facebook: 'fb', threads: 'threads', instagram: 'instagram', telegram: 'tg' };
    const epViews = [], byPlat = {}, epNums = {};
    G.forEach(g => ((per[g.id] || {}).episodes || []).forEach(e => {
      let s = 0; epNums[e.id] = e.platforms || [];
      (e.platforms || []).forEach(p => { if (typeof p.views === 'number') { if (p.platform !== 'threads') s += p.views; byPlat[p.platform] = (byPlat[p.platform] || 0) + p.views; } });
      epViews.push([Date.parse(e.rec || e.at || 0), s]);
    }));
    epViews.sort((a, b) => a[0] - b[0]);
    const c = (ov && ov.costs) || {}, bal = (ov && ov.balance) || {};
    const kpi = (lb, v, dl, subTxt, sp, ext = '') => `<div class="p-k"><div class="p-kl">${lb}</div><div class="p-kv"><b>${v}</b>${ext}${dl ? `<span class="p-dl${String(dl).startsWith('−') ? ' neg' : ''}">${dl}</span>` : ''}</div>
      <div class="p-ks">${subTxt}</div>${sp}</div>`;
    const fPl = Object.entries(foll).filter(([, o]) => o.has).map(([p, o]) => `${LB[p] || p} ${nf(o.n)}`).join(' · ');
    const thV = sum('views_threads');   // (14.12) Threads отдельно — через палку
    const kpis = kpi('Просмотры', nf(sum('views') - thV), '', `${thV ? 'все площадки, кроме Threads' : 'всего'} · ${sum('episodes_n')} ${plural(sum('episodes_n'), 'выпуск', 'выпуска', 'выпусков')}`, sparkSVG(epViews.slice(-12).map(x => x[1]), true),
        thV ? `<span class="p-split"><i class="v-bar">|</i>Threads ${nf(thV)}</span>` : '')
      + kpi(dir === 'avtomatizaciya-i-uroki' ? 'Новые подписчики' : 'Подписчики', nf(fTotal), fD1 ? (fD1 > 0 ? '+' : '−') + Math.abs(fD1) + ' за сутки' : '', fPl || 'появятся после первого сбора', sparkSVG(fSeries))
      + kpi('Лайки', nf(sum('likes')), '', `комментариев ${nf(sum('comments'))} · репостов ${nf(sum('shares'))}`, '')
      + kpi('Расходы Claude', money(c.today), '', `за 7 дней ${money(c.d7)}${bal.known ? ' · баланс ≈ ' + money(bal.estimate) : ''}`, '');
    const pmax = Math.max(1, ...Object.values(byPlat));
    const platHTML = Object.entries(byPlat).sort((a, b) => b[1] - a[1]).slice(0, 5).map(([p, v]) => `<div class="p-pb">${I[PI[p]] || ''}<span>${LB[p] || p}</span><b>${nf(v)}</b>
      <i class="p-pt"><i style="width:${Math.max(2, v / pmax * 100).toFixed(1)}%"></i></i></div>`).join('');
    // 5. последние выпуски
    const recent = eps.filter(e => e.kind !== 'script').slice(0, 4).map(e => {
      const nums = (epNums[e.id] || []).filter(p => typeof p.views === 'number').slice(0, 3)
        .map(p => `<span>${I[PI[p.platform]] || ''}${fmtN(p.views)}</span>`).join('');
      const d = new Date(e.created_at);
      return `<button type="button" class="p-ep" data-ep="${esc(e.id)}" style="--dc:${esc(e.direction_color || 'var(--faint)')}"><span class="p-th"><b>${esc((e.direction_name || '').replace(/ — .*$/, ''))}</b>
        <span>${isNaN(d) ? '' : d.getDate() + '.' + pad2(d.getMonth() + 1)}</span></span><span class="p-et"><b>${esc(e.title)}</b><span>${esc(e.status_label || '')} · ${when(e.updated_at)}</span>
        <span class="p-en">${nums}</span></span></button>`;
    }).join('') || '<div class="faint">Выпусков пока нет</div>';
    const box = view.querySelector('.pult');
    if (!box) return;
    box.innerHTML = `
      <section class="card p-card p-att"><div class="p-h"><h2>Требует внимания</h2>${att.length ? `<span class="p-cnt">${Math.min(att.length, 5)}</span>` : ''}<span class="p-hr">остальное идёт само</span></div>
        <div class="p-list">${attHTML}</div>${okLine}</section>
      <section class="card p-card p-pipe"><div class="p-h"><h2>Конвейер</h2><span class="p-hr">${gdirs.map(g => `<span><i class="p-dd" style="--dc:${esc(g.color)}"></i>${esc(g.name.replace(/ — .*$/, ''))}</span>`).join('')}</span></div>
        <div data-pult-pipe>${pultPipe(state.pult)}</div></section>
      <section class="card p-card p-next"><div class="p-h"><h2>Следующая публикация</h2></div>${nextHTML}</section>
      <section class="card p-card p-nums"><div class="p-h"><h2>Цифры</h2><span class="p-hr">${dir ? esc(dname(dir)) : 'все направления'} · <a href="#/stats${dir ? '?dir=' + encodeURIComponent(dir) : ''}">Статистика →</a></span></div>
        <div class="p-kpis">${kpis}</div>${platHTML ? `<div class="p-plats">${platHTML}</div>` : ''}</section>
      <section class="card p-card p-recent"><div class="p-h"><h2>Последние выпуски</h2><span class="p-hr"><a href="#/episodes">Длинные новости →</a></span></div>
        <div class="p-eps">${recent}</div></section>`;
    if (!box.dataset.bound) {
      box.dataset.bound = '1';
      box.addEventListener('click', ev => { const b = ev.target.closest('[data-ep]'); if (b) { ev.preventDefault(); openEpisode(b.dataset.ep); } });
    }
    tick();
  }

  // ---------- режим показа (07.12): почты и суммы заменяются маской — для демонстрации экрана. Ctrl+Shift+D или кнопка в меню ----------
  const DEMO = 'studio.demo';
  const demoOn = () => { try { return localStorage.getItem(DEMO) === '1'; } catch (e) { return false; } };
  let demoObs = null;
  const maskText = t => t.replace(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, m => m[0] + '•••@•••').replace(/\$\s?\d[\d\s.,]*\d|\$\d/g, '$•••');
  function maskNode(n) {
    if (!n) return;
    if (n.nodeType === 3) { const v = maskText(n.nodeValue); if (v !== n.nodeValue) n.nodeValue = v; return; }
    if (n.nodeType !== 1 || /^(SCRIPT|STYLE|TEXTAREA|INPUT)$/.test(n.nodeName)) return;
    const w = document.createTreeWalker(n, NodeFilter.SHOW_TEXT);
    for (let t = w.nextNode(); t; t = w.nextNode()) { const v = maskText(t.nodeValue); if (v !== t.nodeValue) t.nodeValue = v; }
  }
  function applyDemo() {
    const on = demoOn();
    document.documentElement.toggleAttribute('data-demo', on);
    document.querySelectorAll('[data-demo-btn]').forEach(b => b.classList.toggle('on', on));
    if (on && !demoObs) {
      demoObs = new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(maskNode)));
      demoObs.observe(document.body, { childList: true, subtree: true });
      maskNode(document.body);
    } else if (!on && demoObs) { demoObs.disconnect(); demoObs = null; }
  }
  function toggleDemo() {
    try { localStorage.setItem(DEMO, demoOn() ? '0' : '1'); } catch (e) { /* не запомним */ }
    applyDemo();
    if (!demoOn()) route();  // выключил — перерисовать раздел с настоящими цифрами
    toast(demoOn() ? 'Режим показа: почты и суммы скрыты. Выключить — Ctrl+Shift+D' : 'Режим показа выключен');
  }
  document.addEventListener('keydown', e => { if (e.ctrlKey && e.shiftKey && e.code === 'KeyD') { e.preventDefault(); toggleDemo(); } });

  const PAGES = { '/month': (view, params) => pageMonth(view, params), '/home': pageHome, '/': pagePult, '/overview': pageOverview, '/episodes': pageEpisodes, '/prompter': pagePrompter, '/prompter/view': pagePrompterView, '/prompter/edit': pagePrompterEdit, '/remote': pageRemote, '/logs': pageLogs, '/costs': pageCosts, '/sources': pageSources, '/directions': pageDirections, '/shorts': pageShorts, '/avto': pageAvto, '/directions/edit': pageDirectionEdit, '/connections': pageConnections, '/stats': pageStats, '/flows': pageFlows, '/versions': pageVersions, '/settings': pageSettings };

  function route() {
    if (!state.user || freshen(true)) return;
    closeDrawer();
    clearInterval(state.timer);
    const [path, qs] = (location.hash.replace(/^#/, '') || '/').split('?');
    const page = PAGES[path] || pagePult;
    markNav();
    // новый контейнер на каждый переход: страница, которая ещё грузится, допишет в старый, а не поверх новой
    const old = $('#view');
    const view = old.cloneNode(false);
    old.replaceWith(view);
    window.scrollTo(0, 0);
    const app = document.querySelector('.app');
    const wasDesk = app && app.classList.contains('on-desk');
    if (app) app.classList.toggle('on-desk', page === pageHome);
    document.documentElement.classList.toggle('is-desk', page === pageHome);
    roam.sync(page === pageHome, path);
    // раздел выезжает (с чистого экрана — заметно, между разделами — легко); суфлёр — без анимации, у него свой полный экран
    if (page !== pageHome && !path.startsWith('/prompter') && !path.startsWith('/remote')) view.classList.add(wasDesk ? 'slide-in' : 'fade-in');
    view.addEventListener('animationend', () => view.classList.remove('slide-in', 'fade-in'), { once: true });
    page(view, new URLSearchParams(qs || ''));
    showTab();
    if (page === pageOverview || page === pagePult) {
      state.timer = setInterval(() => { if (!document.hidden && !document.querySelector('.drawer')) page(view); }, 60000);
    }
  }

  async function boot() {
    try {
      const me = await api('/api/me', { noAuthRedirect: true });
      state.user = me.user;
      state.version = me.version;
    } catch (e) { showLogin(); return; }
    shell();
    if (deskOn() && !location.hash.replace(/^#\/?/, '')) history.replaceState(null, '', '#/home');  // открыл Студию — чистый экран
    applyLive();
    route();
    liveLoop();   // «Ход выпуска»: полоса сверху и табло с процентами
    loadLook();
  }

  window.addEventListener('hashchange', route);
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
  boot();
})();

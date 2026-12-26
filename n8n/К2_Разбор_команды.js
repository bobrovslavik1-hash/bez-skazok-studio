// Пульт: разбор команды из бота-продюсера
const upd = $('Бот-продюсер').first().json;
const OWNER = '6293812767';
const dirs = $input.all().map(i => i.json).filter(r => r && r.id);
const on = (v) => String(v).toUpperCase() === 'TRUE';
const enabled = dirs.filter(d => on(d.enabled));
let chatId = '', text = '', cb = null, cbId = null;
if (upd.callback_query) { chatId = String(upd.callback_query.message.chat.id); cb = String(upd.callback_query.data || ''); cbId = upd.callback_query.id; }
else if (upd.message) { chatId = String(upd.message.chat.id); text = String(upd.message.text || '').trim(); }
if (chatId !== OWNER) return [{ json: { action: 'ignore' } }];
// 05.12: голосовое — мнение к теме сценария (переключатель «Мнение голосом», fx_voice_opinion): расшифровка Whisper → суфлёр.
// Ответ голосовым на сообщение бота о теме — заменить мнение этой темы.
const vo = upd.message && (upd.message.voice || upd.message.audio);
if (vo && vo.file_id) return [{ json: { action: 'voice', file_id: vo.file_id, msg_id: upd.message.message_id, reply_to: upd.message.reply_to_message ? upd.message.reply_to_message.message_id : null, chat_id: chatId, secs: vo.duration || 0 } }];
if (cb) {
  const [act, ep] = cb.split(':');
  const map = { pub: 'publish', redo: 'rerender', del: 'cancel' };
  return [{ json: { action: map[act] || 'help', episode_id: ep || '', chat_id: chatId, callback_id: cbId } }];
}
const t = text.replace(/^\//, '').trim();
const low = t.toLowerCase();
const dirTag = (t.match(/@([a-z0-9_-]+)/i) || [])[1];
const pickDir = (mode) => (dirTag && dirs.find(d => String(d.id).toLowerCase() === dirTag.toLowerCase())) || enabled.find(d => d.mode === mode) || enabled[0] || null;
const tNoTag = t.replace(/@[a-z0-9_-]+/ig, ' ').replace(/\s+/g, ' ').trim();
const minutesM = tNoTag.match(/(\d{1,3})\s*(?:мин\S*|min\S*)?\s*$/i);
const minutesOf = (d) => Math.min(90, Math.max(3, minutesM ? Number(minutesM[1]) : Number(d && d.minutes) || 15));
const strip = (s) => s.replace(/@[a-z0-9_-]+/ig, ' ').replace(/\s+/g, ' ').trim().replace(/(\d{1,3})\s*(?:мин\S*|min\S*)?\s*$/i, '').replace(/^\S+\s*/, '').trim();
const help = 'Команды:\n• /news 30 — выпуск из собранных источников на 30 минут\n• /news 3 — короткий на 3 минуты прямо из новостей, без длинного (для выходных)\n• /topic Что такое тревожность 15 — сценарий по теме\n• /status — что сейчас в работе\n• /dirs — список направлений\n• /держи Саров — тема остаётся главной 3 дня, даже если память считает её повтором (/держи Саров 7 — на 7 дней; /держи — список)\n• /отпусти Саров — снова как обычно (/отпусти все)\n• /проба — отбор сюжетов и лог памяти, без сценария и записи (1–2 мин)\nНаправление можно указать так: /news 20 @science\nБез сценария: просто кинь запись в папку направления на Google Диске.\n🎙 Голосовое — твоё мнение к теме сценария новостей (по порядку тем); ответь голосовым на сообщение бота о теме — заменю.\n📊 /стат — статистика: /вчера, /сегодня, /неделя, /месяц, /сравни 12.12 15.12, /обложки, /опыты, /уходы 10.12, /конкуренты, /здоровье, /расходы, /noda; можно словами: «как вчерашний выпуск?»';
// 08.12 «Память выпусков»: /держи Саров [дней] — тема не считается повтором и может открывать выпуск; /держи — список; /отпусти Саров | все
if (/^(держи|hold|отпусти|release)(?=\s|$)/i.test(low)) {
  const d = pickDir('sources');
  if (!d) return [{ json: { action: 'reply', chat_id: chatId, text: 'Нет направления с новостями из источников.' } }];
  const esc = (x) => String(x || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  let holds = d.memory_holds;
  if (typeof holds === 'string') { try { holds = JSON.parse(holds); } catch (e) { holds = []; } }
  holds = Array.isArray(holds) ? holds : [];
  const till = (u) => { const x = new Date(u); return isNaN(x) ? '' : x.toLocaleDateString('ru-RU', { timeZone: 'Europe/Sofia', day: '2-digit', month: '2-digit' }); };
  const rest = tNoTag.replace(/^\S+\s*/, '').trim();
  const dm = rest.match(/\s(\d{1,2})\s*(?:дн\S*|д\.?|day\S*)?\s*$/i);
  const words = (dm ? rest.slice(0, dm.index) : rest).replace(/[«»"]/g, '').trim().slice(0, 80);
  const listOf = (hs) => hs.length ? hs.map(h => '• ' + esc(h.words) + ' — до ' + till(h.until)).join('\n') : 'пока ничего';
  if (/^(держи|hold)/i.test(low)) {
    if (words.length < 3) return [{ json: { action: 'reply', chat_id: chatId, text: '📌 Держу темы:\n' + listOf(holds) + '\n\nДобавить: /держи Саров (на 3 дня) или /держи Саров 7. Отпустить: /отпусти Саров' } }];
    const days = dm ? Math.min(14, Math.max(1, Number(dm[1]))) : 3;
    return [{ json: { action: 'hold', op: 'add', direction_id: d.id, words, days, chat_id: chatId, text: '📌 Держу тему «' + esc(words) + '» ' + days + ' дн.: в отборе она не считается повтором и может открывать выпуск. Отпустить: /отпусти ' + esc(words) } }];
  }
  if (!words) return [{ json: { action: 'reply', chat_id: chatId, text: 'Какую тему отпустить? Например: /отпусти Саров или /отпусти все\nСейчас держу:\n' + listOf(holds) } }];
  const all = /^(все|всё|all)$/i.test(words), lw = words.toLowerCase();
  const hit = holds.filter(h => all || String(h.words).toLowerCase().includes(lw) || lw.includes(String(h.words).toLowerCase()));
  if (!hit.length) return [{ json: { action: 'reply', chat_id: chatId, text: 'Такую тему не держу. Сейчас держу:\n' + listOf(holds) } }];
  return [{ json: { action: 'hold', op: 'del', direction_id: d.id, words, days: 1, chat_id: chatId, text: '🔓 Отпустил: ' + hit.map(h => '«' + esc(h.words) + '»').join(', ') + '. Дальше память решает сама.' } }];
}
// 08.12: /проба — отбор сюжетов и лог «Памяти выпусков» без сценария: Opus не зовём, выпуск не сохраняем (К3: Старт.dry_run)
if (/^(проба|probe)(?=\s|$)/i.test(low)) { const d = pickDir('sources'); if (!d) return [{ json: { action: 'reply', chat_id: chatId, text: 'Нет направления с новостями из источников.' } }]; return [{ json: { action: 'script', mode: 'sources', direction_id: d.id, minutes: minutesOf(d), topic: '', chat_id: chatId, dry_run: true } }]; }
// 26.12 (задача 89): «news 3» и «короткий» — короткий выпуск без длинного (выходные): его собирает Студия (/internal/bot, quickshort.py).
// От 1 до 5 минут — короткий; больше — длинный выпуск, как раньше. Раньше «news 3» заказывал длинному сценарию 3 минуты.
if (/^(короткий|короткие|short)(?=[\s!.]|$)/i.test(low) || /^(news|выпуск|новости)\s*[1-5](\s*(мин|min)\S*)?$/i.test(tNoTag)) return [{ json: { action: 'stats', chat_id: chatId, text: t, help } }];
if (/^(news|выпуск|новости)(?=\s|$)/i.test(low)) { const d = pickDir('sources'); if (!d) return [{ json: { action: 'reply', chat_id: chatId, text: 'Нет включённых направлений. Включи в таблице «🎬 Конвейер — настройки».' } }]; return [{ json: { action: 'script', mode: 'sources', direction_id: d.id, minutes: minutesOf(d), topic: '', chat_id: chatId } }]; }
if (/^(topic|тема)(?=\s|$)/i.test(low)) { const d = pickDir('topic'); const topic = strip(t); if (!topic) return [{ json: { action: 'reply', chat_id: chatId, text: 'Напиши тему: /topic Что такое тревожность 15' } }]; if (!d) return [{ json: { action: 'reply', chat_id: chatId, text: 'Нет включённых направлений.' } }]; return [{ json: { action: 'script', mode: 'topic', direction_id: d.id, minutes: minutesOf(d), topic, chat_id: chatId } }]; }
if (/^(status|статус)(?=\s|$)/i.test(low)) return [{ json: { action: 'status', chat_id: chatId } }];
if (/^(dirs|направления)(?=\s|$)/i.test(low)) return [{ json: { action: 'reply', chat_id: chatId, text: 'Направления:\n' + dirs.map(d => (on(d.enabled) ? '🟢 ' : '⚪️ ') + d.id + ' — ' + d.name + ' (режим ' + d.mode + ', источники ' + (on(d.sources_on) ? 'вкл' : 'выкл') + ')').join('\n') } }];
// 11.12 «Аналитик» шаг 10: статистика в боте — /вчера, /сравни 12.12 15.12 … и свободный текст → Студия (/internal/bot).
// Студия сама смотрит переключатель «Статистика в боте»: выключено или не про статистику — вернёт help как раньше; Студия молчит — тоже help.
if (/^(вчера|yesterday|сегодня|today|неделя|week|месяц|month|сравни|compare|обложки|covers|опыты|эксперименты|experiments|уходы|drops|конкуренты|competitors|здоровье|health|расходы|costs|noda|нода|стат|stats|статистика)(?=[\s@]|$)/i.test(low)
    || (text && !text.startsWith('/'))) return [{ json: { action: 'stats', chat_id: chatId, text, help } }];
return [{ json: { action: 'reply', chat_id: chatId, text: help } }];

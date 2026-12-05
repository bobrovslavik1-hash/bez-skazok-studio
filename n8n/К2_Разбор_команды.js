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
const help = 'Команды:\n• /news 30 — выпуск из собранных источников на 30 минут\n• /topic Что такое тревожность 15 — сценарий по теме\n• /status — что сейчас в работе\n• /dirs — список направлений\nНаправление можно указать так: /news 20 @science\nБез сценария: просто кинь запись в папку направления на Google Диске.\n🎙 Голосовое — твоё мнение к теме сценария новостей (по порядку тем); ответь голосовым на сообщение бота о теме — заменю.';
if (/^(news|выпуск|новости)(?=\s|$)/i.test(low)) { const d = pickDir('sources'); if (!d) return [{ json: { action: 'reply', chat_id: chatId, text: 'Нет включённых направлений. Включи в таблице «🎬 Конвейер — настройки».' } }]; return [{ json: { action: 'script', mode: 'sources', direction_id: d.id, minutes: minutesOf(d), topic: '', chat_id: chatId } }]; }
if (/^(topic|тема)(?=\s|$)/i.test(low)) { const d = pickDir('topic'); const topic = strip(t); if (!topic) return [{ json: { action: 'reply', chat_id: chatId, text: 'Напиши тему: /topic Что такое тревожность 15' } }]; if (!d) return [{ json: { action: 'reply', chat_id: chatId, text: 'Нет включённых направлений.' } }]; return [{ json: { action: 'script', mode: 'topic', direction_id: d.id, minutes: minutesOf(d), topic, chat_id: chatId } }]; }
if (/^(status|статус)(?=\s|$)/i.test(low)) return [{ json: { action: 'status', chat_id: chatId } }];
if (/^(dirs|направления)(?=\s|$)/i.test(low)) return [{ json: { action: 'reply', chat_id: chatId, text: 'Направления:\n' + dirs.map(d => (on(d.enabled) ? '🟢 ' : '⚪️ ') + d.id + ' — ' + d.name + ' (режим ' + d.mode + ', источники ' + (on(d.sources_on) ? 'вкл' : 'выкл') + ')').join('\n') } }];
return [{ json: { action: 'reply', chat_id: chatId, text: help } }];

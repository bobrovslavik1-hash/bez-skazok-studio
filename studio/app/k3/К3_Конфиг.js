// Настройки направления + номер выпуска
const req = $('Старт').first().json;
const on = v => String(v).toUpperCase() === 'TRUE';
const dirs = $input.all().map(i => i.json).filter(r => r && r.id);
const d = dirs.find(x => String(x.id) === String(req.direction_id));
if (!d) throw new Error('Направление не найдено в таблице настроек: ' + req.direction_id);
const st = new Date().toLocaleString('sv-SE', { timeZone: 'Europe/Sofia' }).replace(/\D/g, '');
const minutes0 = Math.min(90, Math.max(3, Number(req.minutes) || Number(d.minutes) || 15));
// 18.12 «Тест длины» (fx_len_test, задача 66, решение Алекса): выпуски по очереди — короткий (готовый ролик ≈ 12 мин) и обычный (≈ 22–25).
// «Направления» отдаёт len_next: 30.12 (задача 101) — по дню недели: с 4 января понедельник и среда короткие, остальные обычные (18.12 было через выпуск).
// Короткий — заказ 15 мин (18.12 вечер, Алекс: «короткий — на минут 12»): заказ 30 → ролик 17:41–24:08 (11–18.12), 18.12 — 24:08
// ≈ 133 слова в минуту текста + мнение ≈ 25 с на сюжет; 15 мин → ≈ 1270 слов текста + 6 мнений ≈ 12 мин. Выключено — как раньше
const LEN = on(d.fx_len_test) && (req.mode || d.mode || 'topic') === 'sources' ? (String(d.len_next || '') === 'long' ? 'long' : 'short') : '';
const SHORT_MIN = 15;
const minutes = LEN === 'short' ? Math.min(minutes0, SHORT_MIN) : minutes0;
const wpm = Number(d.words_per_min) || 130;
const kinds = String(d.inserts || 'card,quote,number').split(',').map(s => s.trim()).filter(Boolean).filter(k => k !== 'ai_image' || on(d.ai_images));
if (!kinds.includes('card')) kinds.push('card');
return [{ json: {
  episode_id: d.id + '-' + st.slice(0, 8) + '-' + st.slice(8, 12) + '-' + Math.random().toString(36).slice(2, 5),
  direction_id: String(d.id), direction_name: d.name || d.id, mode: req.mode || d.mode || 'topic', topic: req.topic || '',
  minutes, words: minutes * wpm, kinds, style: d.style_prompt || '', shorts: Number(d.shorts) || 3, language: d.language || 'ru',
  chat_id: String(req.chat_id || '6293812767'), sources_on: on(d.sources_on), stories: Math.max(3, Math.round(minutes / 2.5)),
  delivery: String(d.delivery || 'opinion') === 'facts' ? 'facts' : 'opinion',  // подача: «с моим мнением» или «только новости» (Студия → Направления)
  ...(LEN ? { len_variant: LEN } : {})   // тест длины: 'short' / 'long'; выключен — поля нет
} }];


// Ответ Haiku → список статей, которые надо прочитать целиком
// 08.12 «Память выпусков» (fx_memory): у каждого сюжета — класс по строкам, из которых его собрал Haiku (пометки «Промпт отбора»):
//   НОВОЕ / РАЗВИТИЕ+ — полноценный сюжет; РАЗВИТИЕ — коротко, в главу «Коротко о вчерашнем»; ПОВТОР — вниз, обычно выпадает;
//   «устала» (2 выпуска подряд в главных) — не первым. Свежие — вперёд, повторы — в конец; Haiku выбирал с запасом (+3).
// 08.12 «Второй эшелон» (fx_echelon): свежих сильных меньше ~70% сюжетов — свободные места занимают рубрики по очереди:
//   «Резонанс Украины» (только с подтверждением), «Обещали — проверили», «Фейк дня», «Что несут в Z-каналах» (самый последний
//   вариант — Алекс 08.12; только цитата, которую код нашёл в посте дословно), «Цифра дня».
const resp = $input.first().json || {};
const c = $('Конфиг').first().json;
// у моделей 5.x первым идёт блок размышлений (thinking), поэтому берём именно текстовый блок
const txt = ((resp.content || []).find(b => b && b.type === 'text') || {}).text || '';
let stories = [], obj = {};
const m = txt.match(/\{[\s\S]*\}/);
try { obj = JSON.parse(m ? m[0] : txt) || {}; stories = obj.stories || []; } catch (e) {
  // ответ оборвался на середине (stop_reason = max_tokens) — берём сюжеты, которые успели записаться целиком
  obj = {};
  const re = /\{\s*"title"\s*:\s*"((?:[^"\\]|\\.)*)"\s*,\s*"why"\s*:\s*"((?:[^"\\]|\\.)*)"\s*,\s*"ids"\s*:\s*\[([\d\s,]*)\]\s*\}/g;
  let x;
  while ((x = re.exec(txt))) stories.push({ title: JSON.parse('"' + x[1] + '"'), why: JSON.parse('"' + x[2] + '"'), ids: x[3].split(',').map(s => Number(s.trim())).filter(Boolean) });
  if (!stories.length) throw new Error('Haiku не вернул список сюжетов (' + (resp.stop_reason || 'нет ответа') + '): ' + txt.slice(0, 200));
}
let PO = {}; try { PO = $('Промпт отбора').first().json || {}; } catch (e) { PO = {}; }
const MEMO = PO.memo || {}, MEM = !!(PO.memory && PO.memory.on), ECH = PO.echelon || null;
const NS = Number(c.stories) || stories.length;
const byId = {}; for (const r of $('Материалы за сутки').all().map(i => i.json)) byId[String(r.id)] = r;
// «Пропаганда для разбора» — никогда не сюжет: если Haiku всё же поставил такой материал в stories — убираем его
stories = stories.map(s => Object.assign({}, s, { ids: (s.ids || []).filter(id => !byId[String(id)] || byId[String(id)].source_role !== 'propaganda') })).filter(s => (s.ids || []).length);
const plan = { mem: MEM, ech: !!ECH, fresh: 0, dev: 0, rep_dropped: 0, threshold: Math.round(NS * 0.7), rubrics: [] };
const RANKC = { hold: 0, new: 0, devp: 1, dev: 2, rep: 3 };
if (!MEM) stories = stories.slice(0, NS);
else {
  // класс сюжета: по строкам, из которых его собрал Haiku. Есть совпавшая с прошлым — тема прошлая; две и больше несовпавших строк — +1 к новому
  // (одна несовпавшая — чаще та же новость на другом языке, которую память не узнала: проба 08.12, «Герань-5»)
  stories = stories.map(s => {
    const ids = (s.ids || []).map(String), ms = ids.map(id => MEMO[id]).filter(Boolean);
    let cls = 'new', mm = null;
    if (ms.some(x => x.cls === 'hold')) { cls = 'hold'; mm = ms.find(x => x.cls === 'hold'); }
    else if (ms.length) {
      mm = ms.slice().sort((a, b) => RANKC[a.cls] - RANKC[b.cls] || b.d - a.d)[0];
      const d = Math.min(5, mm.d + (ids.length - ms.length >= 2 ? 1 : 0));
      cls = (mm.cls === 'devp' || mm.strong || d >= 3) ? 'devp' : d >= 2 ? 'dev' : 'rep';
    }
    const fat = cls !== 'hold' && ms.some(x => x.fat) && !ms.some(x => x.strong);
    return Object.assign({}, s, { _cls: cls, _m: mm, _fat: fat });
  });
  // «Резонанс Украины» без подтверждения не берём совсем (ТЦК и мобилизация — любимая тема российских ИПСО)
  if (ECH) {
    const bad = new Set((ECH.resonance || []).filter(x => !x.ok).map(x => x.id));
    stories = stories.filter(s => !(s.ids || []).length || !(s.ids || []).map(String).every(id => bad.has(id)));
  }
  const fresh = stories.filter(s => ['new', 'hold', 'devp'].includes(s._cls)), dev = stories.filter(s => s._cls === 'dev').slice(0, 3);
  const rep = stories.filter(s => s._cls === 'rep');
  const devSlots = Math.ceil(dev.length * 0.4);
  let order = fresh.slice(0, Math.max(1, NS - devSlots)).concat(dev);
  // повторы: обычно выпадают; если свежего совсем мало — не больше двух, в самом конце (в первые 5 не попадают)
  if (order.length < 5) order = order.concat(rep.slice(0, 2));
  plan.rep_dropped = rep.length - order.filter(s => s._cls === 'rep').length;
  plan.dropped = rep.filter(s => !order.includes(s)).concat(fresh.slice(Math.max(1, NS - devSlots)), stories.filter(s => s._cls === 'dev').slice(3))
    .map(s => ({ t: String(s.title || '').slice(0, 90), cls: s._cls, past: s._m && s._m.past ? s._m.past : null })).slice(0, 12);
  // начало выпуска: свежий сюжет, не «уставшая» тема и не развитие
  const iOpen = order.findIndex(s => !s._fat && s._cls !== 'dev' && s._cls !== 'rep');
  if (iOpen > 0) order.unshift(order.splice(iOpen, 1)[0]);
  stories = order;
  plan.fresh = stories.filter(s => ['new', 'hold', 'devp'].includes(s._cls)).length;
  plan.dev = stories.filter(s => s._cls === 'dev').length;
}
// склейки одинаковых новостей из «Промпта отбора» (переключатель «Умный отбор источников»): к выбранным Haiku номерам
// добавляем тексты других редакций из той же склейки — Haiku видел одну строку на всю склейку
const CL = PO.clusters || {};
const MEMO_TXT = (s) => {
  if (!s._cls || s._cls === 'new') return '';
  const mm = s._m || {}, was = mm.past ? 'было ' + mm.past.date + ' «' + mm.past.title + '»' : '';
  const told = (mm.told || []).length ? '; уже рассказали: ' + mm.told.join('; ') : '';
  const nw = [].concat((mm.nn || []).slice(0, 3), (mm.nm || []).slice(0, 3));
  const fat = s._fat ? ' НЕ ПЕРВЫМ и не в холодное открытие: тема уже 2 выпуска подряд была главной.' : '';
  if (s._cls === 'hold') return 'ДЕРЖИМ ТЕМУ (просьба ведущего): полноценный сюжет' + (was ? ', ' + was + told + ' — не повторяй уже сказанное как новость' : '') + '.';
  if (s._cls === 'dev') return 'РАЗВИТИЕ (' + was + told + ') → в главу «Коротко о вчерашнем», 30–60 секунд: одной фразой напомни, дальше только новое' + (nw.length ? ' (новое: ' + nw.join(', ') + ')' : '') + '.' + fat;
  // 10.12 (Алекс: «Таганрог мы уже рассказывали»): большое развитие — не дольше 90 секунд и без пересказа фона из «уже рассказали»
  if (s._cls === 'devp') return 'РАЗВИТИЕ+ (' + was + told + '): сюжет до 90 секунд (≈200 слов): начни с новости дня, прошлое — одной фразой без подробностей; всё из «уже рассказали» (кто, где, откуда взялось, цифры, цитаты) не пересказывай — ни как новость, ни как фон или предысторию.' + fat;
  return 'ПОВТОР (' + was + told + '): нового почти нет — максимум 2–3 фразы ближе к концу.' + fat;
};
const out = [];
const push = (story, s, rows, extra) => {
  const seenSrc = new Set(); const pick = [];
  for (const r of rows) if (!seenSrc.has(r.source_name)) { seenSrc.add(r.source_name); pick.push(r); }
  for (const r of rows) if (!pick.includes(r)) pick.push(r);
  pick.slice(0, 3).forEach((r, k) => {
    out.push({ json: Object.assign({ story, story_title: s.title || '', why: s.why || '', sid: (typeof story === 'number' ? 'S' + story : story) + '-' + (k + 1), url: r.url, source_name: r.source_name, source_type: r.source_type, title: r.title, summary: r.summary, media_url: r.media_url || '', published_at: r.published_at, content: r.content || '', content_kind: r.content_kind || '', source_role: r.source_role || '',
      cls: s._cls || '', memo: MEMO_TXT(s), fat: !!s._fat, past: s._m && s._m.past ? s._m.past : null, delta: s._m ? s._m.d : null }, extra ? extra(r, k) : {}) });
  });
};
const rowsOf = (ids0) => {
  ids0 = (ids0 || []).map(String);
  const more = [].concat(...ids0.map(id => CL[id] || []));
  return (more.length ? [...new Set(ids0.concat(more))] : ids0).map(id => byId[id]).filter(Boolean);
};
stories.forEach((s, si) => push(si + 1, s, rowsOf(s.ids)));   // сначала разные редакции (для независимой проверки), потом остальные
if (!out.length) throw new Error('Не удалось выбрать сюжеты: в ответе нет известных номеров материалов');

// ================= второй эшелон =================
if (ECH) {
  const norm = t => String(t || '').replace(/\s+/g, ' ').replace(/[«»“”„"]/g, '"').replace(/[—–]/g, '-').replace(/ё/g, 'е').trim();
  // рубрика Z: только цитаты, которые код нашёл в тексте поста дословно; на пост — факт из надёжной склейки
  const zc = {}; (ECH.z || []).forEach(z => { zc[z.id] = z; });
  const zs = (Array.isArray(obj.z) ? obj.z : []).map(z => ({ id: String(z && z.id || ''), quote: String(z && z.quote || '').trim() }))
    .filter(z => zc[z.id] && byId[z.id] && z.quote.split(/\s+/).length >= 4 && norm(byId[z.id].content || byId[z.id].summary || byId[z.id].title).toLowerCase().includes(norm(z.quote).toLowerCase()))
    .slice(0, 3);
  // свободные места (свежих сильных меньше порога) — рубрики по очереди
  let free = MEM ? Math.max(0, NS - plan.fresh - Math.ceil(plan.dev * 0.4)) : 0;
  const take = (cost) => { if (free <= 0) return false; free -= cost; return true; };
  if (MEM && plan.fresh < plan.threshold) {
    const res = (ECH.resonance || []).find(x => x.ok && String(x.id) === String(obj.resonance || ''));
    if (res && byId[res.id] && take(1)) {
      const already = out.find(o => o.json.story !== undefined && rowsOf([res.id]).some(r => r.url === o.json.url));
      if (already) out.filter(o => o.json.story === already.json.story).forEach(o => { o.json.rubric = 'resonance'; });
      else push('R1', { title: 'Резонанс Украины', why: 'подтвердили: ' + (res.conf || []).join(', '), _cls: 'new' }, rowsOf([res.id]), () => ({ rubric: 'resonance' }));
      plan.rubrics.push('resonance');
    }
    const pr = obj.promise && typeof obj.promise === 'object' ? obj.promise : null;
    const pc = pr && (ECH.promises || []).find(p => p.p === String(pr.p || ''));
    if (pc && take(0.5)) {
      const ids = [...new Set((Array.isArray(pr.ids) ? pr.ids.map(String) : []).concat(pc.ids))].filter(id => byId[id]);
      if (ids.length) { push('P1', { title: 'Обещали — проверили', why: 'обещали ' + pc.date + ': «' + pc.text + '»' }, rowsOf(ids), () => ({ rubric: 'promise', promise: pc.text, promise_date: pc.date })); plan.rubrics.push('promise'); }
    }
    const fk = obj.fake && typeof obj.fake === 'object' ? obj.fake : null;
    const BAD = ['signal', 'propaganda', 'resonance', 'opinion'];
    if (fk && byId[String(fk.id)] && ['signal', 'propaganda'].includes(byId[String(fk.id)].source_role)) {
      const ref = (Array.isArray(fk.refute) ? fk.refute.map(String) : []).filter(id => byId[id] && !BAD.includes(byId[id].source_role));
      if (ref.length && take(0.5)) {
        push('F1', { title: 'Фейк дня', why: 'что утверждают — и что на самом деле' }, [byId[String(fk.id)]].concat(ref.slice(0, 2).map(id => byId[id])), (r, k) => ({ rubric: 'fake', fake_role: k === 0 ? 'claim' : 'refute' }));
        plan.rubrics.push('fake');
      }
    }
    // «Что несут в Z-каналах» — самый последний вариант: только когда место ещё осталось после остальных рубрик
    if (zs.length && take(1)) {
      let zk = 0;
      zs.forEach(z => {
        zk++;
        const post = byId[z.id], cand = zc[z.id];
        push('Z' + zk, { title: 'Что сегодня несут в Z-каналах', why: '' }, [post], () => ({ rubric: 'z', quote: z.quote, views: Number(post.views) || 0, views_ratio: cand.ratio || 0, post_text: String(post.content || post.summary || '').slice(0, 2500) }));
        if (cand.fact && byId[cand.fact]) push('Z' + zk + 'f', { title: 'Факт к цитате ' + zk, why: '' }, [byId[cand.fact]], () => ({ rubric: 'z_fact', fact_for: 'Z' + zk }));
      });
      plan.rubrics.push('z');
    }
    if (take(0.2)) plan.rubrics.push('number');
  }
}
out.forEach(o => { o.json.plan = plan; });
return out;

// 18.12 (Алекс): 18.12 отбор вернул 1 сюжет из 15 заказанных — выпуск на 13 мин, и никто не заметил.
// Считаем сюжеты в ответе; если меньше 5 и это первая попытка — «Мало сюжетов?» отправит на повтор с напоминанием.
// Запасной ход: RETRY_ON = false — всё идёт как раньше (ответ сразу в «Статьи для чтения»).
const RETRY_ON = true;
const resp = $input.first().json || {};
let n = -1;
try {
  const t = (resp.content || []).filter(b => b && b.type === 'text').map(b => b.text).join('');
  const m = t.match(/\{[\s\S]*\}/);
  n = ((JSON.parse(m ? m[0] : t) || {}).stories || []).length;
} catch (e) { n = -1; }
let want = 5;
try { want = Math.min(5, Number($('Конфиг').first().json.stories) || 5); } catch (e) {}
return [{ json: Object.assign({}, resp, { _sel_n: n, _sel_try: $runIndex, _sel_want: want, _few: RETRY_ON && n >= 0 && n < want && $runIndex === 0 }) }];

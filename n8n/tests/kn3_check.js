// Короткие новости, шаг 7 (19.12, задача 68): процесс КН3 «Монтаж коротких новостей» — копия n8n/КН3_Монтаж.json.
// Проверяем граф и код узлов на подставных данных:
//  граф: берёт только вертикальные направления с «Монтаж из папки (КН3)», ждёт свободный сервер, по одной записи, циклы ожидания
//    с выходом по ошибке и по времени, обработчик ошибок — тот же, что у К5 (помечает выпуск «Ошибка», временный сбой — пересборка),
//    расшифровка AssemblyAI удаляется после монтажа, сообщения — через очередь Студии (studio_outbox), публикации нет;
//  код: видео из папок (не видео и мелочь — мимо), одна новая запись, номер выпуска, задание для /vertical/auto (слова в мс,
//    сценарий, вставки длинных, пресет, переключатели), текст превью (длина, вырезано, не вставшие вставки, предупреждения).
const fs = require('fs');
const path = require('path');
let fail = 0;
const ok = (cond, msg, extra) => { if (!cond) { fail++; console.log('❌ ' + msg + (extra !== undefined ? '  ' + JSON.stringify(extra).slice(0, 300) : '')); } else console.log('✅ ' + msg); };
const WF = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'КН3_Монтаж.json'), 'utf8'));
const N = Object.fromEntries(WF.nodes.map(n => [n.name, n]));
const next = (a, out = 0) => ((WF.connections[a] || {}).main || [])[out] || [];
const to = (a, out = 0) => next(a, out).map(x => x.node);

// ---------- граф ----------
const q = N['Короткие: направления'].parameters.query;
ok(/format = 'vertical'/.test(q) && /fx_v_montage = 'TRUE'/.test(q) && /enabled = 'TRUE'/.test(q), 'только вертикальные, включённые, с «Монтаж из папки (КН3)»');
ok(/studio_layout_presets/.test(q) && /p\.active/.test(q), 'действующая версия пресета кадра — из базы');
ok(to('Каждые 2 минуты')[0] === 'Монтаж занят?' && to('Монтаж занят?')[0] === 'Сервер свободен?' && to('Сервер свободен?')[0] === 'Короткие: направления',
  'сначала — свободен ли сервер (как К5: одна запись за раз на сервере)');
for (const [w, st, ok_, bad, err] of [['Ждём: загрузка', 'Статус: загрузка', 'Готово: загрузка?', 'Сбой: загрузка?', 'Ошибка: загрузка'],
  ['Ждём расшифровку', 'AssemblyAI: статус', 'Расшифровано?', 'Сбой расшифровки?', 'Ошибка: расшифровка'],
  ['Ждём: монтаж', 'Статус: монтаж (задача)', 'Готово: монтаж?', 'Сбой: монтаж?', 'Ошибка: монтаж']]) {
  ok(to(w)[0] === st && to(st)[0] === ok_ && to(ok_, 1)[0] === bad && to(bad, 0)[0] === err && to(bad, 1)[0] === w
    && N[err].type === 'n8n-nodes-base.stopAndError' && /\$runIndex/.test(JSON.stringify(N[bad].parameters)), 'цикл «' + w + '»: готово → дальше, сбой или долго → ошибка, иначе ждём');
}
ok(WF.settings.errorWorkflow === 'P4dpsHFBCEFezCXj', 'обработчик ошибок — как у К5 (выпуск «Ошибка», временный сбой — пересборка)');
ok(N['AssemblyAI: удалить расшифровку'].parameters.method === 'DELETE' && N['AssemblyAI: удалить расшифровку'].onError === 'continueRegularOutput',
  'расшифровка удаляется у AssemblyAI после монтажа (не мешает, если не вышло)');
ok(!WF.nodes.some(n => /telegram|youtube|facebook/i.test(n.type)) && /studio_outbox/.test(N['Сохранить превью'].parameters.query),
  'никакой публикации; сообщения — через очередь Студии');
ok(/'vrec'/.test(N['Статус: запись получена'].parameters.query) && /'recording'/.test(N['Статус: запись получена'].parameters.query),
  'выпуск-монтаж: mode vrec (статистика длинных его не считает), статус recording (К5 ждёт, пока сервер занят)');
ok(N['Монтаж коротких'].parameters.url === 'http://worker:8080/vertical/auto' && N['Скачать на сервер'].parameters.url === 'http://worker:8080/vertical/fetch',
  'сервер монтажа: /vertical/fetch → /vertical/auto');
ok(WF.nodes.filter(n => n.type === 'n8n-nodes-base.httpRequest' && /worker:8080/.test(n.parameters.url || '')).every(n => n.credentials.httpHeaderAuth.id === 'iIalyrDIP0hwQiM2'),
  'все вызовы сервера монтажа — с ключом конвейера');

// ---------- код ----------
const run = (name, $input, $) => new Function('$input', '$', N[name].parameters.jsCode)($input, $);
const items = a => ({ all: () => a.map(j => ({ json: j })), first: () => ({ json: a[0] }), last: () => ({ json: a[a.length - 1] }),
  itemMatching: i => ({ json: a[i] }) });
const dirs = [{ id: 'short_day', folder_id: 'F', fx_v_word_hl: 'TRUE', fx_v_plates: 'TRUE', fx_v_transitions: 'FALSE', fx_v_len_check: 'TRUE', fx_v_face: 'TRUE', fx_v_intro: 'TRUE',
  cut_pauses: 'TRUE', cut_retakes: 'TRUE', pause_cut_ms: 600, pause_keep_ms: 120, preset: JSON.stringify({ name: 'news916', rules: { target_s: 170 } }) }];
const files = { files: [{ id: 'v2', name: 'b.MOV', mimeType: 'video/quicktime', size: 5e8, createdTime: '2026-12-19T15:02:00Z' },
  { id: 'v1', name: 'a.MOV', mimeType: 'video/quicktime', size: 4e8, createdTime: '2026-12-19T15:00:00Z' },
  { id: 'p', name: 'x.jpg', mimeType: 'image/jpeg', size: 4e6 }, { id: 's', name: 'tiny.mp4', mimeType: 'video/mp4', size: 1e5 }] };
const V = run('Видео в папках', items([files]), n => ({ 'Короткие: направления': items(dirs) })[n]).map(i => i.json);
ok(V.length === 2 && V[0].file_id === 'v1' && V[0].direction_id === 'short_day', 'видео из папки: только видео больше 1 МБ, старые сначала', V);
const R = run('Новая запись', items([{ drive_file_id: 'v1' }]), n => ({ 'Видео в папках': items(V) })[n]);
ok(R.length === 1 && R[0].json.file_id === 'v2', 'одна новая запись: v1 уже видели — берём v2');
const E = run('Эпизод', items([{ id: 'short-20261219-1400-abc', script: '{}' }]), n => ({ 'Новая запись': items([R[0].json]) })[n])[0].json;
ok(/^short_day-\d{8}-\d{4}-v[a-z0-9]{3}$/.test(E.episode_id) && E.script_id === 'short-20261219-1400-abc' && E.has_script, 'номер выпуска-монтажа и ссылка на сценарий', E);
const E0 = run('Эпизод', items([{}]), n => ({ 'Новая запись': items([R[0].json]) })[n])[0].json;
ok(!E0.has_script && E0.script_id === '', 'нет сценария — монтаж без него (has_script = false)');
const script = { segments: [{ heading: 'Крючок', text: 'Главное' }], v: { from: 'news-20261219-1300-x' } };
const aai = { status: 'completed', words: [{ text: 'Главное', start: 400, end: 800, confidence: 0.9 }, { text: 'за', start: 820, end: 900 }] };
const J = run('Задание монтажа', items([{}]), n => ({ 'Эпизод': items([E]), 'Короткие: направления': items(dirs), 'Сценарий коротких': items([{ id: E.script_id, script: JSON.stringify(script) }]),
  'AssemblyAI: статус': items([{ status: 'processing' }, aai]), 'Вставки длинных': items([{ marker: '1', kind: 'source_media', path: '/data/media/x/1.mp4', status: 'ok' }, {}]) })[n])[0].json;
const B = J.body;
ok(B.episode_id === E.episode_id && B.words.length === 2 && B.words[0].start === 400 && B.words[0].text === 'Главное' && B.words[0].confidence === undefined,
  'задание: слова AssemblyAI в мс (последний ответ), без лишнего');
ok(B.script.v.from === 'news-20261219-1300-x' && B.long_inserts.length === 1 && B.preset.name === 'news916', 'задание: сценарий, вставки длинных (пустые — мимо), пресет из базы');
ok(B.flags.fx_v_word_hl === true && B.flags.fx_v_transitions === false && B.direction.pause_cut_ms === 600, 'задание: переключатели и паузы направления');
ok(B.flags.fx_v_intro === true && /d\.fx_v_intro/.test(N['Короткие: направления'].parameters.query), 'задание: заставка (fx_v_intro) доходит до монтажа (19.12)');
const res = { status: 'done', result: { duration: 168.4, len_ok: false, cut_s: 41.2, retakes: 3, segments: 52, soft_cuts: 9, inserts_used: ['1', '3', '5'],
  insert_fails: [{ marker: '27', why: 'видео не скачалось' }], aligned: 0.97, seconds: 312, final_url: 'https://media/x/final.mp4',
  check: { warnings: ['длина 168.4 с — норма 170 ± 5 с'], stats: { host_share: 0.71 } } } };
const P = run('Превью', items([{}]), n => ({ 'Эпизод': items([E]), 'Статус: монтаж (задача)': items([{ status: 'running' }, res]) })[n])[0].json;
ok(/2:48/.test(P.text) && /вырезано 0:41/.test(P.text) && /дублей 3/.test(P.text) && /71%/.test(P.text), 'превью: длина, вырезано, дубли, лицо в кадре', P.text);
ok(/\[27\] видео не скачалось/.test(P.text) && /👀 длина 168.4/.test(P.text) && /^⚠️ Длина мимо/.test(P.text), 'превью: не вставшие вставки, предупреждения, длина мимо — первой строкой');
ok(P.url === 'https://media/x/final.mp4' && P.meta.v_result.retakes === 3 && P.meta.final_url === P.url, 'в базу: ссылка и итог монтажа');
const res2 = JSON.parse(JSON.stringify(res));
res2.result.look = { plates: 'red', cards: 'mix', intro: 'brand' };
res2.result.intro = { style: 'cover', variant: 'brand', seconds: 1.0, png: '/x.png' };
const P2 = run('Превью', items([{}]), n => ({ 'Эпизод': items([E]), 'Статус: монтаж (задача)': items([res2]) })[n])[0].json;
ok(/🎨 Плашки: красные · заставка: фирменная/.test(P2.text) && P2.meta.v_result.look.plates === 'red' && P2.meta.v_result.intro.variant === 'brand' && !P2.meta.v_result.intro.png,
  'превью: вид ролика (плашки, заставка) — в сообщении и в итоге для статистики (19.12)');
ok(!/🎨/.test(P.text) && P.meta.v_result.look === null, 'старый сервер монтажа без look — как было');
// 22.12 (задача 72): сбой коротких разбирает обработчик по номеру запуска; обрыв связи — повтор узла, а не «Ошибка»
ok(/'kn3_exec', \$6::text/.test(N['Статус: запись получена'].parameters.query) && /\$execution\.id/.test(N['Статус: запись получена'].parameters.options.queryReplacement),
  'номер запуска КН3 — в выпуске (его ищет k_montage_failed)');
ok(['Уже видели?', 'Отметить файл', 'Сценарий коротких', 'Статус: запись получена', 'Вставки длинных', 'Статус: монтаж', 'Сохранить превью', 'Скачать на сервер', 'Монтаж коротких']
  .every(n => N[n].retryOnFail && N[n].maxTries >= 3), 'обрыв связи — узел повторяется, как у К5');
ok(/meta->>'rehearsal'/.test(N['Сценарий коротких'].parameters.query) && /position\(id in \$2::text\)/.test(N['Сценарий коротких'].parameters.query) && /json\.name/.test(N['Сценарий коротких'].parameters.options.queryReplacement),
  'сценарий репетиции достаётся только её файлу');
// 22.12 (задача 72, Л1): дубли по сценарию и «слух» у коротких
ok(/coalesce\(to_jsonb\(d\)->>'fx_script_align', 'TRUE'\) AS fx_script_align/.test(q) && /coalesce\(to_jsonb\(d\)->>'fx_ear', 'FALSE'\) AS fx_ear/.test(q),
  'переключатели «Дубли по сценарию» и «Слух» читаются (нет столбца — как по умолчанию)');
{
  const d2 = [Object.assign({}, dirs[0], { fx_script_align: 'TRUE', fx_ear: 'FALSE' })];
  const j2 = run('Задание монтажа', items([{}]), n => ({ 'Эпизод': items([E]), 'Короткие: направления': items(d2), 'Сценарий коротких': items([{ id: E.script_id, script }]),
    'AssemblyAI: статус': items([aai]), 'Вставки длинных': items([]) })[n])[0].json;
  ok(j2.body.direction.fx_script_align === 'TRUE' && j2.body.direction.fx_ear === 'FALSE' && j2.body.direction.pause_cut_ms === 600, 'переключатели дошли до сервера монтажа', j2.body.direction);
  const base = { duration: 170, cut_s: 20, retakes: 1, segments: 40, seconds: 150, inserts_used: ['1'], insert_fails: [], check: { warnings: [], stats: { host_share: .7 } }, final_url: 'u' };
  const msg = r => run('Превью', items([{}]), n => ({ 'Эпизод': items([E]), 'Статус: монтаж (задача)': items([{ result: r }]) })[n])[0].json;
  const a = msg(base), b = msg(Object.assign({}, base, { cuts_by: 'script', cuts_note: '', ear: { joints: 6, clean: 5, cut: 1, restored: 0 } })),
    c = msg(Object.assign({}, base, { cuts_by: 'words', cuts_note: 'запись мало похожа на сценарий (15 %)', ear: { off: 'timeout' } }));
  ok(!/👂|✂️/.test(a.text) && a.meta.v_result.cuts_by === null, 'старый сервер монтажа — строк про слух и дубли нет');
  ok(b.text.includes('👂 Склейки на слух: чистых 5 из 6, вырезал оговорок: 1\n') && b.meta.v_result.cuts_by === 'script', 'слух сработал — строка «👂»', b.text);
  ok(c.text.includes('✂️ Дубли искал по-старому: запись мало похожа на сценарий (15 %)') && !c.text.includes('👂'), 'запасной ход — сказано почему', c.text);
}
console.log(fail ? `ИТОГ: ошибок: ${fail}` : 'ИТОГ: всё хорошо');
process.exit(fail ? 1 : 0);

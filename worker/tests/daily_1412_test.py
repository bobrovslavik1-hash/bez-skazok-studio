"""Задача 47 (14.12): ежедневный выпуск без поломок — проверки сервера монтажа без сети и без n8n.

1. Шаблоны постов Telegram: у скрина (TG_POST) — группы канал/номер, у «видео из поста» — своё имя (TG_POST_URL). Раньше второе
   определение затирало первое, /screenshot падал на group(1), и вместо поста шла страница t.me целиком (пост мелко посередине).
2. /screenshot для t.me: чистый скрин не вышел дважды → карточка поста с текстом из материалов (post_text), страница целиком не нужна.
3. Тишина под «Радаром»: заставка на оставленной паузе и в начале глушат микрофон, но не задевают ни одного слова; вклейки не трогаем.
4. Расшифровка у прошлого номера: сохранили у номера A → номер B с той же записью (жёсткая ссылка) берёт её; другая запись — нет.
5. Wikimedia: «поиск занят» → повтор → фото и подпись (сеть подменена).
6. Нарезка для проверки: места рядом склеиваются в одно, ролик из 3 мест ~6,5 с каждое, 720p, со звуком.
7. Проверка файла: тишина энд-карты в конце не «проверь», такая же тишина в середине — «проверь».
Запуск: python3 worker/tests/daily_1412_test.py (нужен ffmpeg)."""
import asyncio
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
import app  # noqa: E402

ok = True


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
    ok = ok and bool(cond)


# 1. шаблоны
m = app.TG_POST.match('https://t.me/unian/209731')
check('TG_POST: канал и номер поста', m and m.group(1) == 'unian' and m.group(2) == '209731')
check('TG_POST: t.me/s/… и хвост ?single', app.TG_POST.match('https://t.me/s/hromadske_ua/92526?single').group(1) == 'hromadske_ua')
check('TG_POST_URL — отдельный шаблон (видео из поста)', app.TG_POST_URL is not app.TG_POST and app.TG_POST_URL.match('https://t.me/unian/209731'))

# 2. /screenshot для t.me: чистый скрин падает → карточка с текстом из материалов
calls = {'shot': 0, 'card': None}


async def fake_shot(ch, mid, hl, out):
    calls['shot'] += 1
    raise RuntimeError('таймаут (подмена)')


async def fake_card(ch, mid, hl, out, text='', owner=''):
    calls['card'] = (ch, mid, text, owner)
    open(out, 'wb').write(b'png')
    return bool(text)


class Req:
    def __init__(self, body):
        self.body = body

    async def json(self):
        return self.body


app.shot_tg_post, app.tg_post_card = fake_shot, fake_card
app.safe_url = lambda u: str(u)   # без сети: адрес не проверяем по DNS
res = asyncio.run(app.screenshot(Req({'episode_id': 'ep_tg', 'name': 'ins_21', 'url': 'https://t.me/unian/209731', 'highlight': 'за день до старта',
                                      'tidy': False, 'post_text': 'Бесплатного проезда в Киеве с завтрашнего дня НЕ будет, — КГГА.', 'channel': 'УНИАН'})))
check('t.me: две попытки чистого скрина (и при tidy = false)', calls['shot'] == 2, calls['shot'])
check('t.me: карточка поста с текстом из материалов', calls['card'] and calls['card'][0] == 'unian' and calls['card'][2].startswith('Бесплатного'), calls['card'])
check('t.me: ответ — карточка, не страница целиком', res.get('tidy') == 'tg_card' and res.get('from_post') is True, res)

# 3. тишина под «Радаром»
words = [[200, 900, 'Добрый'], [950, 1500, 'вечер'], [5000, 5600, 'Сюжет'], [5650, 6100, 'первый'], [9000, 9400, 'дальше'], [12000, 12500, 'Тема']]
ins = [{'kind': 'stinger', 'at_ms': 9900, 'dur_ms': 1700}, {'kind': 'stinger', 'at_ms': 2900, 'dur_ms': 1700, 'gap': True},
       {'kind': 'screenshot', 'at_ms': 5000, 'dur_ms': 6000}]
q = app.quiet_spans(ins, words, intro_s=0.0)
ws = app.word_secs(words)
check('«Радар» на паузе: один отрезок тишины', len(q) == 1, q)
check('отрезок накрывает заставку 9,9–11,6 с', q and q[0][0] <= 9.9 and q[0][1] >= 11.6, q)
check('ни одно слово не заглушено', all(not (a < e and b > s) for a, b in q for s, e in ws))
check('вклейка и обычная вставка не глушатся', all(not (a < 4.6 and b > 2.9) for a, b in q))
words2 = [[3900, 4400, 'Сегодня'], [4450, 5000, 'главное']]
q2 = app.quiet_spans([], words2, intro_s=3.6)
check('начало: тишина под заставкой до первого слова', q2 and q2[0][0] == 0 and 3.3 <= q2[0][1] <= 3.6, q2)
q3 = app.quiet_spans([], [[800, 1200, 'Сразу']], intro_s=3.6)
check('заговорил сразу — глушится только до слова', q3 and q3[0][1] <= 0.68 + 1e-6, q3)

# 4. расшифровка у прошлого номера
media = app.MEDIA
for ep in ('rec_a', 'rec_b', 'rec_c'):
    os.makedirs(os.path.join(media, ep), exist_ok=True)
raw_a = os.path.join(media, 'rec_a', 'raw.mp4')
open(raw_a, 'wb').write(os.urandom(4096))
os.link(raw_a, os.path.join(media, 'rec_b', 'raw.mp4'))
open(os.path.join(media, 'rec_c', 'raw.mp4'), 'wb').write(os.urandom(4096))
asr = {'id': 'abc123', 'status': 'completed', 'language_code': 'ru', 'audio_duration': 1500,
       'words': [{'text': 'Днепр', 'start': 120000, 'end': 124500, 'confidence': 0.9, 'speaker': None}, {'text': 'удар', 'start': 124600, 'end': 125000, 'confidence': 0.8}]}
check('расшифровка сохранена у номера A', app.asr_save('rec_a', asr) and os.path.isfile(os.path.join(media, 'rec_a', app.ASR_FILE)))
got = app.asr_from_prev('rec_b')
check('номер B (та же запись) берёт её', got and got['status'] == 'completed' and got['words'][0]['end'] == 124500 and got['reused_from'] == 'rec_a', got)
check('номер B оставил себе копию', os.path.isfile(os.path.join(media, 'rec_b', app.ASR_FILE)))
check('другая запись — без чужой расшифровки', app.asr_from_prev('rec_c') is None)
check('/audio без asr_reuse — как раньше (функция принимает флаг)', 'asr_reuse' in app.do_audio.__code__.co_varnames)

# 5. Wikimedia с повтором
seq = [{'error': {'code': 'cirrussearch-too-busy-error'}},
       {'query': {'pages': {'1': {'index': 1, 'title': 'File:Kiriyenko.jpg', 'imageinfo': [{
           'url': 'https://upload.wikimedia.org/a/Kiriyenko.jpg?utm_source=x', 'thumburl': 'https://upload.wikimedia.org/thumb/a/Kiriyenko.jpg/1920px-Kiriyenko.jpg',
           'descriptionurl': 'https://commons.wikimedia.org/wiki/File:Kiriyenko.jpg',
           'extmetadata': {'LicenseShortName': {'value': 'CC BY 4.0'}, 'Artist': {'value': '<a>Kremlin.ru</a>'}}}]}}}}]
asked = []


class R:
    def __init__(self, js):
        self.js, self.status_code = js, 200

    def json(self):
        return self.js


def fake_get(url, params=None, headers=None, timeout=None):
    asked.append(params.get('gsrsearch'))
    return R(seq[min(len(asked) - 1, len(seq) - 1)])


app.requests.get, app.time.sleep = fake_get, (lambda s: None)
u, alt, credit = app.commons_search('Sergey Kiriyenko')
check('Wikimedia: занят → повтор → фото', u.endswith('1920px-Kiriyenko.jpg') and alt.endswith('Kiriyenko.jpg') and len(asked) == 2, (u, asked))
check('Wikimedia: второй запрос без filetype (лёгкий)', asked[0].endswith('filetype:bitmap') and 'filetype' not in asked[1], asked)
check('Wikimedia: подпись с автором и лицензией', 'Kremlin.ru' in credit and 'CC BY 4.0' in credit, credit)
asked.clear()
seq[:] = [{'error': {'code': 'cirrussearch-too-busy-error'}}] * 5
try:
    app.commons_search('NASAMS launcher')
    check('Wikimedia: всё время занят — ошибка с причиной', False)
except RuntimeError as e:
    check('Wikimedia: всё время занят — ошибка с причиной', 'too-busy' in str(e) and len(asked) == 4, (str(e), len(asked)))

# 6. нарезка для проверки
sp = app.review_spots([{'at_ms': 5000, 'why': 'склейка'}, {'at_ms': 6500, 'why': 'вставка под вопросом'}, {'at_ms': 15000, 'why': 'мат'},
                       {'at_ms': 99000, 'why': 'за концом'}], 20.0)
check('места рядом — одно, за концом ролика — нет', len(sp) == 2 and 'вставка под вопросом' in sp[0]['why'], sp)
many = [{'at_ms': i * 10000, 'why': 'дубль %d' % i, 'prio': 5} for i in range(30)] + [{'at_ms': 295000, 'why': 'твой вырез', 'prio': 1}]
sp2 = app.review_spots(many, 400.0)
check('мест больше 25 — важные остаются, по времени', len(sp2) == 25 and any(x['why'].startswith('твой вырез') or 'твой вырез' in x['why'] for x in sp2)
      and all(sp2[i]['t'] < sp2[i + 1]['t'] for i in range(24)), len(sp2))
d = tempfile.mkdtemp()
src = os.path.join(d, 'final.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=1920x1080:rate=30:duration=24', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=24',
                '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', src], check=True)
rv = app.make_review_reel(src, d, [{'at_ms': 4000, 'why': 'второй заход «Днепр»'}, {'at_ms': 12000, 'why': 'вставка №7 под вопросом'}, {'at_ms': 21000, 'why': 'мат'}])
p = app.probe(rv['path']) if rv else {}
check('нарезка: 3 места', rv and rv['n'] == 3, rv)
check('нарезка: длина ≈ 6,5 + 6,5 + 6 с', p and 17.5 <= p['duration'] <= 20.5, p.get('duration'))
check('нарезка: 1280×720, со звуком', p and p['width'] == 1280 and p['height'] == 720 and p['audio'], p)
check('нарезка: временные куски убраны', not os.path.exists(os.path.join(d, 'review_parts')))

# 7. тишина энд-карты
f2 = os.path.join(d, 'tail.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=30:duration=30',
                '-f', 'lavfi', '-i', 'sine=frequency=300:duration=12', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo:d=6',
                '-f', 'lavfi', '-i', 'sine=frequency=300:duration=7', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo:d=5',
                '-filter_complex', '[1:a]aresample=48000,aformat=channel_layouts=stereo[a1];[3:a]aresample=48000,aformat=channel_layouts=stereo[a3];'
                '[a1][2:a][a3][4:a]concat=n=4:v=0:a=1[a]', '-map', '0:v', '-map', '[a]', '-c:v', 'libx264', '-preset', 'ultrafast',
                '-pix_fmt', 'yuv420p', '-c:a', 'aac', f2], check=True)
fc_tail = app.file_check(f2, 30, tail_s=5.0)
fc_old = app.file_check(f2, 30)
sil_w = lambda fc: [w for w in fc['warn'] if w.startswith('тишина')]   # noqa: E731
check('энд-карта: тишина в конце не «проверь», в середине — «проверь»', len(sil_w(fc_tail)) == 1 and '0:12' in sil_w(fc_tail)[0] and '0:25' not in sil_w(fc_tail)[0], fc_tail['warn'])
check('без энд-карты — обе тишины, как раньше', len(sil_w(fc_old)) == 1 and '0:25' in sil_w(fc_old)[0], fc_old['warn'])

print('\nИТОГ:', 'всё ок' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)

"""Короткие новости, шаг 5 (19.12, задача 68): КН2 — вставки 9:16 до записи и карта сразу 9:16.
На настоящем сценарии коротких 18.12 (data/kn_short_1812.json) и подставных файлах вставок длинных ждём:
- prepare_inserts: фото и видео — файлы длинных, цитаты и цифры — карточки 9:16, карта (метка [12] «Белополье») — ролик 9:16
  от map_fn с шаблоном «карточка» (весь экран как есть, своя графика — без «Источник»), вставка, которая у длинных не получилась, —
  в fails; карта 9:16 не нарисовалась — остаётся карта длинных, причина в map_fails;
- монтаж (inserts_from_long) берёт готовое из script.v.ready даже без вставок длинных; файла уже нет — делает как раньше;
- gfx.locator_map(canvas=(1080, 1920)): кадр 1080×1920, карточка, врезка и масштаб — в безопасной зоне площадок (y 300–1240);
  без canvas — та же карта 1920×1080, что раньше (сравнение с canvas=None).
Запуск: python3 worker/tests/vertical_kn2_test.py"""
import copy
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
os.chdir(os.path.join(HERE, '..'))   # gfx читает data/ относительно сервера монтажа
import gfx  # noqa: E402
import vertical as v  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra else ''))
    fails += 0 if cond else 1


tmp = os.environ.get('MC_TMP') or tempfile.mkdtemp(prefix='vkn2_')
os.makedirs(tmp, exist_ok=True)
S = json.load(open(os.path.join(HERE, 'data', 'kn_short_1812.json'), encoding='utf-8'))
ff = lambda *a: subprocess.run(['ffmpeg', '-y', '-v', 'error', *a], check=True)  # noqa: E731

long_dir = os.path.join(tmp, 'long_inserts')
os.makedirs(long_dir, exist_ok=True)
rows = []
for ins in S['inserts']:
    mk, kind = ins['marker'], ins['kind']
    if kind == 'source_media':
        if int(mk) % 2:   # нечётные — видео, чётные — фото
            p = os.path.join(long_dir, f'{mk}.mp4')
            ff('-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=30:duration=3', '-pix_fmt', 'yuv420p', p)
        else:
            p = os.path.join(long_dir, f'{mk}.jpg')
            ff('-f', 'lavfi', '-i', 'testsrc=size=1280x720:rate=1', '-frames:v', '1', p)
        st = 'error' if mk == '27' else 'ok'
        rows.append({'marker': mk, 'kind': kind, 'path': '' if st == 'error' else p, 'status': st, 'note': 'скрин не открылся' if st == 'error' else ''})
    elif kind == 'map':
        p = os.path.join(long_dir, f'{mk}_map.mp4')
        ff('-f', 'lavfi', '-i', 'color=c=0xddddcc:size=640x360:rate=30:duration=3', '-pix_fmt', 'yuv420p', p)
        rows.append({'marker': mk, 'kind': kind, 'path': p, 'status': 'ok', 'spec': {'place': 'Белополье', 'lat': 51.15, 'lon': 34.31, 'locator': True}})

maps_asked = []


def map_ok(mk, spec):
    maps_asked.append((mk, spec.get('place'), spec.get('lat')))
    p = os.path.join(tmp, 'kn2', f'map916_{mk}.mp4')
    ff('-f', 'lavfi', '-i', 'color=c=0xf4efe6:size=1080x1920:rate=30:duration=2', '-pix_fmt', 'yuv420p', p)
    return p


def map_bad(mk, spec):
    raise RuntimeError('место не нашлось')


work = os.path.join(tmp, 'kn2')
os.makedirs(work, exist_ok=True)
res = v.prepare_inserts(S, rows, work, None, map_ok)
R = res['ready']
total = len([i for i in S['inserts'] if i.get('marker')])
check(res['total'] == total and res['maps'] == 1, 'всего меток и карт 9:16', (res['total'], res['maps']))
check(maps_asked == [('12', 'Белополье', 51.15)], 'карта 9:16 — по месту и координатам из вставки длинных', maps_asked)
m12 = R.get('12') or {}
check(m12.get('map916') and m12.get('layout') == 'card' and m12.get('own') and m12.get('mute') and m12.get('source') == '' and m12.get('kind') == 'video',
      'карта: ролик 9:16 «карточкой» на весь экран, своя графика (без звука и «Источник»)', m12)
check(R.get('3', {}).get('kind') == 'card' and os.path.exists(R['3']['path']) and R.get('9', {}).get('kind') == 'card',
      'цитата и цифра — карточки 9:16 уже нарисованы', (R.get('3'), R.get('9')))
check(R.get('1', {}).get('kind') == 'video' and R.get('20', {}).get('kind') == 'image' and R['1']['path'].startswith(long_dir),
      'видео и фото — файлы длинных, не копии', (R.get('1', {}).get('kind'), R.get('20', {}).get('kind')))
check('27' not in R and any(f['marker'] == '27' for f in res['fails']), 'вставка, которая у длинных не получилась, — в «не встали»', res['fails'])
check(res['total'] == len(R) + len(res['fails']), 'каждая метка — либо готова, либо в «не встали» с причиной', (len(R), len(res['fails'])))
check(json.loads(json.dumps(R)) == R, 'готовое кладётся в сценарий как JSON (script.v.ready)')

# монтаж берёт готовое из сценария даже без вставок длинных
S2 = copy.deepcopy(S)
S2['v']['ready'] = R
got, f2 = v.inserts_from_long(S2, [], os.path.join(tmp, 'mont'))
check(got.get('12', {}).get('path') == m12['path'] and got['12'].get('layout') == 'card', 'КН3 ставит карту 9:16 из готового КН2', got.get('12'))
check(got.get('1', {}).get('path') == R['1']['path'] and not any(f['marker'] in R for f in f2), 'КН3: готовое не делает второй раз и не теряет', f2)
os.remove(m12['path'])
got3, _f3 = v.inserts_from_long(S2, rows, os.path.join(tmp, 'mont2'))
check(got3.get('12', {}).get('path', '').endswith('12_map.mp4'), 'файла КН2 уже нет — монтаж берёт карту длинных, как раньше', got3.get('12'))

# карта 9:16 не нарисовалась — остаётся карта длинных
res_b = v.prepare_inserts(S, rows, os.path.join(tmp, 'kn2b'), None, map_bad)
check(res_b['maps'] == 0 and res_b['ready'].get('12', {}).get('path', '').endswith('12_map.mp4') and res_b['map_fails'][0]['marker'] == '12',
      'карта 9:16 не вышла — карта длинных, причина в map_fails', res_b['map_fails'])
res_n = v.prepare_inserts(S, rows, os.path.join(tmp, 'kn2c'), None, None)
check(res_n['maps'] == 0 and '12' in res_n['ready'], 'без рисования карт (maps: false) — как монтаж сейчас')

# карта-локатор 9:16: разметка
geo = {'lat': 51.15, 'lon': 34.31, 'name': 'Белополье', 'cc': 'UA'}
hv = gfx.locator_map({'place': 'Белополье'}, geo, {'accent_color': '#E53935'}, 8.0, style='light', canvas=(1080, 1920))
hh = gfx.locator_map({'place': 'Белополье'}, geo, {'accent_color': '#E53935'}, 8.0, style='light')
hh2 = gfx.locator_map({'place': 'Белополье'}, geo, {'accent_color': '#E53935'}, 8.0, style='light', canvas=None)
check('width:1080px;height:1920px' in hv and 'width=1080 height=1920' in hv, 'кадр карты 1080×1920')
top = re.search(r'\.card\{position:absolute;left:60px;right:60px;top:(\d+)px', hv)
check(top and 300 <= int(top.group(1)) <= 1000, 'карточка места — под точкой, в безопасной зоне', top and top.group(1))
check('.ins{top:300px}' in hv and re.search(r'\.sc\{bottom:auto;top:3\d\dpx\}', hv), 'врезка и масштаб — ниже линии 288 (интерфейс площадок)')
tops = [int(x) for x in re.findall(r"class='rc [^']*' style='left:\d+px;top:(-?\d+)px", hv)]
check(all(300 <= t <= 1240 for t in tops), 'подписи городов — только в безопасной зоне', tops[:8])
check(hh == hh2 and 'width:1920px;height:1080px' in hh, 'без canvas — прежняя карта 1920×1080')

# ---------- 24.12 (задача 83): вставку длинных забраковали или заменили уже после КН2 ----------
_d = tempfile.mkdtemp(prefix='vkn2_')
_im = {}
for _n in ('ins_07.jpg', 'ins_12.jpg', 'ins_7_fix.png', 'card_5.png'):
    from PIL import Image as _I
    _im[_n] = os.path.join(_d, _n)
    _I.new('RGB', (1080, 1920) if 'card' in _n else (1280, 720), (90, 90, 90)).save(_im[_n])
_sc = {'segments': [], 'inserts': [{'marker': m, 'kind': k, 'source_name': 'Axios', 'v_layout': 'split'} for m, k in (('7', 'source_media'), ('12', 'source_media'), ('5', 'number'), ('30', 'source_media'))],
       'v': {'ready': {'7': {'path': _im['ins_07.jpg'], 'kind': 'image', 'source': 'Українська правда', 'layout': 'split'},
                       '12': {'path': _im['ins_12.jpg'], 'kind': 'image', 'source': 'Axios', 'layout': 'split'},
                       '5': {'path': _im['card_5.png'], 'kind': 'card', 'layout': 'card'},
                       '30': {'path': _im['ins_07.jpg'], 'kind': 'image', 'source': 'Axios', 'layout': 'split'}}}}
_rows = [{'marker': '7', 'kind': 'screenshot', 'status': 'ok', 'path': _im['ins_7_fix.png'], 'note': 'фото не подошло — скрин статьи'},
         {'marker': '12', 'kind': 'screenshot', 'status': 'bad', 'path': _im['ins_12.jpg'], 'note': 'Проверка до записи: на кадре раненый, а фраза про интервью'},
         {'marker': '5', 'kind': 'number', 'status': 'bad', 'path': '', 'note': 'у длинных цифра не вышла'},
         {'marker': '30', 'kind': 'source_media', 'status': 'ok', 'path': _im['ins_07.jpg'], 'note': ''}]
_out, _fl = v.inserts_from_long(_sc, _rows, os.path.join(_d, 'w'))
check('12' not in _out and [f['marker'] for f in _fl] == ['12'] and 'раненый' in _fl[0]['why'], 'забракованная проверкой картинка в короткий не идёт — на её месте ведущий', _fl)
check(_out['7']['path'] == _im['ins_7_fix.png'] and _out['7']['kind'] == 'screenshot', 'заменённую картинку берём новую')
check(_out['5']['path'] == _im['card_5.png'] and _out['30']['path'] == _im['ins_07.jpg'], 'своя карточка и нетронутая вставка — как приготовил КН2')
_out2, _ = v.inserts_from_long(_sc, [], os.path.join(_d, 'w'))
check(sorted(_out2) == ['12', '30', '5', '7'], 'строк длинных нет — всё как приготовил КН2')
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)

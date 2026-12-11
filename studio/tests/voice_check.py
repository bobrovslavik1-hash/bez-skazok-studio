"""Тембр и подача голоса (11.12, «Аналитик» шаг 10, часть 0): сводка и метки (монотонно/обычно/живо), вклейки вычитаются,
голос по сюжетам, на точках кривой и в местах резкого ухода, признаки v_* в retplus и месячном пакете, ключи автоотчёта,
замер выпуска (сервер монтажа подменён) → meta.voice, missing/ошибка/«не обновился», очередь due.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/voice_check.py"""
import math, os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
with db.pool.connection() as c:
    c.execute(db.MIGRATIONS)
from psycopg.types.json import Jsonb  # noqa: E402
from app import voice as V, retplus, analyst, monthpack  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


random.seed(3)
DUR = 600
# 0–300 с живо (±4 полутона), 300–600 монотонно (±0,5), 200–220 — вклейка с музыкой (высота 300 Гц, громко)
secs = []
for i in range(DUR):
    if 200 <= i < 220:
        secs.append([300.0, -10.0, 0.9])
    elif i % 17 == 0:
        secs.append([0, -60.0, 0.0])   # паузы
    else:
        sd = 4.0 if i < 300 else 0.5
        st = random.gauss(0, sd)
        secs.append([round(120 * 2 ** (st / 12), 1), round(-28.0 if i < 300 else -31.0, 1), 0.8])
voice = {'v': 1, 'step_s': 1, 'seconds': secs, 'pitch_hz': 121}
gaps = [(200, 220)]

s = V.summarize(voice, gaps)
check(110 <= s['pitch_hz'] <= 130, f'высота ≈ 120 Гц ({s["pitch_hz"]})')
check(s['speech_s'] < DUR - 20 - 30, f'вклейка и паузы не голос ({s["speech_s"]} с голоса)')
check(s['end_vs_start_st'] < -1.5, f'к концу монотоннее ({s["end_vs_start_st"]} полутона)')
check(s['end_vs_start_db'] < -2, f'к концу тише ({s["end_vs_start_db"]} дБ)')
mm = {m['m']: m for m in s['minutes']}
check(V.label(mm[1]['st']) == 'живо' and V.label(mm[7]['st']) == 'монотонно', f'минута 1 живо ({mm[1]["st"]}), минута 7 монотонно ({mm[7]["st"]})')
check(0.4 <= s['mono_min_share'] <= 0.6, f'доля монотонных минут ≈ половина ({s["mono_min_share"]})')
s_all = V.summarize(voice, None)
check(s_all['loud_range_db'] >= s['loud_range_db'], 'без вычета вклейки перепады не меньше')
check(V.label(1.0) == 'монотонно' and V.label(2.5) == 'обычно' and V.label(4.0) == 'живо' and V.label(None) is None, 'метки по порогам 1,8 / 3,2')
w = V.window(voice, 0, 3)
check(w == {}, 'окно меньше 5 с голоса — пусто')

# ---------- retplus: голос на кривой ----------
curve = []
r = 1.0
for k in range(100):
    x = k / 100
    sec = x * DUR
    r -= 0.004 + (0.06 if 400 <= sec < 406 else 0)   # резкий уход около 6:40 (монотонная часть)
    curve.append([x, max(0.01, r), 0.5])
edl = {'gaps': [{'at_ms': 200000, 'dur_ms': 20000}], 'words': [[t, t + 0.3, 'слово'] for t in range(5, DUR - 5)]}
meta = {'voice': voice, 'chapters_text': '0:00 Вступление\n1:00 Первый сюжет\n5:00 Второй сюжет'}
out = retplus.analyze(curve, DUR, edl, meta, {}, {})
check(out.get('voice', {}).get('pitch_hz'), 'retplus: сводка голоса есть')
f = out.get('features') or {}
check(f.get('v_label') in V.LABELS and f.get('v_pitch_st') and f.get('v_end_st') is not None, f'признаки v_*: {f.get("v_label")}, {f.get("v_pitch_st")}, к концу {f.get("v_end_st")}')
chs = {c['title']: c for c in out.get('chapters') or []}
check(chs.get('Первый сюжет', {}).get('voice', {}).get('st', 0) > chs.get('Второй сюжет', {}).get('voice', {}).get('st', 9),
      'сюжеты: первый живее второго')
tr = out.get('voice_track') or []
check(len(tr) >= 80 and all(len(t) == 3 for t in tr), f'голос у точек кривой ({len(tr)})')
dv = out.get('drops_voice') or {}
dr = (out.get('hotspots') or {}).get('drops') or []
check(any(h.get('voice') for h in dr), 'у мест резкого ухода есть голос')
check(dv and dv['st'] < dv['all_st'], f'в местах ухода монотоннее, чем в среднем ({dv})')
out0 = retplus.analyze(curve, DUR, edl, {'chapters_text': meta['chapters_text']}, {}, {})
check('voice' not in out0 and 'v_pitch_hz' not in (out0.get('features') or {}), 'без meta.voice — без голоса, остальное цело')

# ---------- замер выпуска (сервер монтажа подменён) ----------
db.x("DELETE FROM k_episodes WHERE id LIKE 'voice-t-%'")
if not db.q1("SELECT 1 FROM studio_directions WHERE id = 'news'"):
    db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Без сказок')")
db.x("UPDATE studio_directions SET fx_retention_plus = 'TRUE' WHERE id = 'news'")
for i in range(3):
    db.x("INSERT INTO k_episodes (id, direction_id, status, meta, edl) VALUES (%s, 'news', 'published', '{}'::jsonb, %s)",
         (f'voice-t-{i}', Jsonb(edl)))
ids = {r['id'] for r in V.due()}
check({'voice-t-0', 'voice-t-1', 'voice-t-2'} <= ids, 'очередь: 3 выпуска без замера')
answers = {'voice-t-0': {**voice, 'duration': DUR}, 'voice-t-1': {'missing': 'final', 'error': 'нет'},
           'voice-t-2': {'error': 'сервер монтажа ещё не умеет /voice (не обновился)', 'retry': True}}
V.fetch = lambda eid: answers[eid]
for i in range(3):
    V.measure(f'voice-t-{i}')
m0 = db.q1("SELECT meta->'voice' AS v FROM k_episodes WHERE id = 'voice-t-0'")['v']
check(len(m0.get('seconds') or []) == DUR and m0.get('at'), 'замер записан в meta.voice')
m1 = db.q1("SELECT meta->'voice' AS v FROM k_episodes WHERE id = 'voice-t-1'")['v']
check(m1.get('missing') == 'final', 'нет готового ролика — пометка, больше не пробуем')
m2 = db.q1("SELECT meta->'voice' AS v FROM k_episodes WHERE id = 'voice-t-2'")['v']
check(m2 is None, 'сервер не обновился — попытку не тратим')
ids = {r['id'] for r in V.due()}
check('voice-t-0' not in ids and 'voice-t-1' not in ids and 'voice-t-2' in ids, 'очередь после замера')
answers['voice-t-2'] = {'error': 'ffmpeg упал'}
for _ in range(3):
    V.measure('voice-t-2')
check('voice-t-2' not in {r['id'] for r in V.due()}, 'три ошибки — больше не пробуем')
fe = V.for_episode('voice-t-0')
check(fe.get('label') and fe.get('speech_s', 0) < DUR - 20, f'сводка выпуска без вклейки ({fe.get("label")}, {fe.get("pitch_st")})')
db.x("UPDATE studio_directions SET fx_retention_plus = 'FALSE' WHERE id = 'news'")
check(V.due() == [], 'переключатель выключен — не замеряем')
db.x("UPDATE studio_directions SET fx_retention_plus = 'TRUE' WHERE id = 'news'")

# ---------- пакет и автоотчёт ----------
check('voice' in analyst.GROUP_RU and 'v_pitch_st' in analyst.EP_LABEL and 'v_mono_min' in analyst.RATIO, 'ключи автоотчёта: голос')
src = open(monthpack.__file__, encoding='utf-8').read()
check("'voice': _group(eps, lambda e: e.get('v_label')" in src and "'v_pitch_st', 'v_label'" in src, 'месячный пакет: группа «подача голоса» и колонки CSV')
db.x("DELETE FROM k_episodes WHERE id LIKE 'voice-t-%'")
print('ИТОГ: всё ок' if not fails else f'ИТОГ: ошибок {fails}')
sys.exit(1 if fails else 0)

"""Короткие новости: уборка записей (19.12, задача 68). Запись коротких 4K (v_raw.mp4) — большая, как raw.mp4 у длинных:
- ночная уборка (/cleanup) убирает v_raw.mp4 через raw_days, лёгкая копия v/proxy.mp4 остаётся (монтажный стол коротких работает с ней),
  план v_work/v_plan.json и готовый ролик — тоже;
- уборка после публикации (/trim delete_raw) убирает v_raw.mp4, v/proxy.mp4 и промежуточные куски сборки v_work (план остаётся);
- «Хранилище» считает v_raw и лёгкую копию записью, куски сборки — кусками, вставки КН2 — вставками.
Запуск: MEDIA_DIR=/tmp/x python3 worker/tests/vertical_tidy_test.py"""
import asyncio
import os
import sys
import tempfile
import time

os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp(prefix='vtidy_media_'))
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp(prefix='vtidy_state_'))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import app  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra else ''))
    fails += 0 if cond else 1


M = app.MEDIA
FILES = ('v_raw.mp4', 'v/proxy.mp4', 'v/takes.mov', 'v/takes.mp3', 'v/prep.json', 'v_work/v_plan.json', 'v_work/seg_000.mp4', 'v_work/host_cut.mkv', 'v_work/audio.m4a',
         'v_work/inserts/card_3.png', 'out/final.mp4', 'out/final_tg.mp4', 'audio.mp3', 'v_inserts/map916_12.mp4')


def make(ep, old=0):
    for f in FILES:
        p = os.path.join(M, ep, f)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as fh:
            fh.write(b'0' * 1024)
        if old:
            os.utime(p, (time.time() - old, time.time() - old))


def has(ep, f):
    return os.path.exists(os.path.join(M, ep, f))


class Req:
    def __init__(self, b):
        self.b = b

    async def json(self):
        return self.b


# ночная уборка: запись старше raw_days — прочь, остальное — до days
E1 = 'short_day-20261217-1900-va'
make(E1, old=3 * 86400)
os.utime(os.path.join(M, E1, 'out', 'final.mp4'))   # папка «живая»: свежий файл есть, целиком не удаляется
app.do_cleanup(7, 2)
check(not has(E1, 'v_raw.mp4') and not has(E1, 'audio.mp3'), 'ночью: запись коротких 4K (v_raw) старше 2 дней убрана')
check(has(E1, 'v/proxy.mp4') and has(E1, 'v_work/v_plan.json') and has(E1, 'out/final.mp4'), 'ночью: лёгкая копия, план и ролик остаются (стол работает)')

# после публикации
E2 = 'short_day-20261219-1900-vb'
make(E2)
r = asyncio.run(app.trim(Req({'episode_id': E2, 'delete_raw': True})))
check(r['ok'] and r['freed_mb'] >= 0, 'после публикации: уборка ответила')
check(not has(E2, 'v_raw.mp4') and not has(E2, 'v/proxy.mp4') and not has(E2, 'v/takes.mov') and not has(E2, 'v/takes.mp3'), 'после публикации: запись 4K, лёгкая копия и собранная по порядку убраны')
check(not has(E2, 'v_work/seg_000.mp4') and not has(E2, 'v_work/host_cut.mkv') and not has(E2, 'v_work/audio.m4a'), 'после публикации: куски сборки убраны')
check(has(E2, 'v_work/v_plan.json') and has(E2, 'v_work/inserts/card_3.png') and has(E2, 'out/final.mp4') and has(E2, 'out/final_tg.mp4'),
      'после публикации: план, карточки, ролик и версия для Telegram остаются')
r = asyncio.run(app.trim(Req({'episode_id': '../etc', 'delete_raw': True})))
check(not os.path.exists(os.path.join(M, '..', 'etc', 'v_work')), 'чужой путь — мимо')

# «Хранилище»
check(app._store_cat('v_raw.mp4') == 'raw' and app._store_cat(os.path.join('v', 'proxy.mp4')) == 'raw', 'хранилище: запись коротких и лёгкая копия — «запись»')
check(app._store_cat(os.path.join('v_work', 'seg_001.mp4')) == 'chunks' and app._store_cat(os.path.join('v_work', 'v_plan.json')) == 'other',
      'хранилище: куски сборки — «куски», план — прочее')
check(app._store_cat(os.path.join('v_inserts', 'map916_12.mp4')) == 'inserts', 'хранилище: вставки КН2 — «вставки»')
check(app._store_cat('raw.mp4') == 'raw' and app._store_cat(os.path.join('out', 'final.mp4')) == 'final', 'длинные — как раньше')

print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)

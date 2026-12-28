"""Проверка уборки после публикации (studio/app/tidy.py, 05.12) на настоящей Postgres, без сервера монтажа.
Опубликованный выпуск → у него убираются запись и куски пересборки; заменённые/упавшие/отменённые попытки той же записи
(тот же файл на Диске) — папкой целиком; чужие выпуски, неопубликованные и выключенное направление — не трогаются;
второй проход ничего не делает (meta.tidy_at); сервер монтажа не ответил — повтор в следующий проход.
12.12 (run_after): Facebook вышел → копия для Facebook (final_fb.mp4) убрана, готовое видео и шортсы остались; старый сервер
монтажа (нет 'trim_fb') — ждём, не отмечаем; папка вставок сценария — когда все его записи опубликованы/заменены (идёт другая
запись — не трогаем); заменённый сценарий — через сутки, свежий — нет; meta.tidy2_at — второй раз не делается.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/tidy_check.py"""
import importlib.util, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('live_check', os.path.join(HERE, 'live_check.py'))
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)   # заглушки пакетов и база через psql — как в live_check
from studio.app import config, tidy  # noqa: E402

psql, check = lc.psql, lc.check
MEDIA = tempfile.mkdtemp()
config.MEDIA_DIR, config.WORKER_KEY = MEDIA, 'x'
CALLS = []


def fake_trim(body):
    CALLS.append(body)
    if fail.get('on'):
        raise RuntimeError('сервер монтажа: 502')
    p = os.path.join(MEDIA, body['episode_id'])
    if body.get('delete_all'):
        shutil.rmtree(p, ignore_errors=True)
    if body.get('delete_fb'):
        fp = os.path.join(p, 'out', 'final_fb.mp4')
        if os.path.exists(fp):
            os.remove(fp)
    if body.get('delete_chunks'):
        shutil.rmtree(os.path.join(p, 'out', 'chunks'), ignore_errors=True)
    if body.get('delete_raw'):
        for f in ('orig.mp4', 'raw.mp4', 'audio.mp3'):
            if os.path.exists(os.path.join(p, f)):
                os.remove(os.path.join(p, f))
    return 100


fail = {}
tidy._trim = fake_trim
FEATS = {'set': {'trim_chunks'}}
tidy._features = lambda: FEATS['set']


def folder(eid, raw=True):
    d = os.path.join(MEDIA, eid)
    os.makedirs(os.path.join(d, 'out', 'chunks'), exist_ok=True)
    for f in (['orig.mp4', 'raw.mp4'] if raw else []) + ['out/final.mp4', 'out/chunks/part_00.mp4', 'out/short_1.mp4', 'out/fb.mp4', 'out/final_fb.mp4']:
        open(os.path.join(d, f), 'w').write('x')


def has(eid, rel=''):
    return os.path.exists(os.path.join(MEDIA, eid, rel))


def scripts(eid):
    os.makedirs(os.path.join(MEDIA, eid, 'inserts'), exist_ok=True)
    open(os.path.join(MEDIA, eid, 'inserts', 'ins_1.mp4'), 'w').write('x')


def after_checks():
    """12.12: второй этап — копия для Facebook, папка вставок сценария, заменённые сценарии."""
    psql("""UPDATE k_episodes SET meta = meta || '{"script_id": "news-t-s1", "social": {"facebook": {"ok": true}}}'::jsonb WHERE id = 'news-t-pub';
    INSERT INTO k_episodes (id, direction_id, mode, status, meta, updated_at) VALUES
      ('news-t-s1', 'news', 'sources', 'used', '{}', now() - interval '5 hours'),
      ('news-t-s2', 'news', 'sources', 'used', '{}', now() - interval '5 hours'),
      ('news-t-pub2', 'news', 'rec', 'published', '{"script_id": "news-t-s2", "tidy_at": "x"}', now() - interval '10 min'),
      ('news-t-rec2', 'news', 'rec', 'preview_ready', '{"script_id": "news-t-s2"}', now() - interval '5 min'),
      ('news-t-sold', 'news', 'sources', 'superseded', '{}', now() - interval '30 hours'),
      ('news-t-snew', 'news', 'sources', 'superseded', '{}', now() - interval '2 hours'),
      ('auto-t-s', 'auto', 'sources', 'superseded', '{}', now() - interval '30 hours')""")
    for e in ('news-t-s1', 'news-t-s2', 'news-t-sold', 'news-t-snew', 'auto-t-s'):
        scripts(e)
    folder('news-t-pub2', raw=False)
    CALLS.clear()
    tidy.run_after()
    check(has('news-t-pub', 'out/final_fb.mp4') and not lc.q1("SELECT meta->>'tidy2_at' AS a FROM k_episodes WHERE id = 'news-t-pub'")['a'],
          'старый сервер монтажа (нет trim_fb) — копия для Facebook на месте, выпуск не отмечен (повтор потом)')
    check(not has('news-t-sold') and has('news-t-snew') and has('auto-t-s'),
          'заменённый сценарий старше суток убран; свежий и с выключенной уборкой — нет')
    FEATS['set'] = {'trim_chunks', 'trim_fb'}
    done = tidy.run_after()
    check(not has('news-t-pub', 'out/final_fb.mp4') and has('news-t-pub', 'out/final.mp4') and has('news-t-pub', 'out/short_1.mp4'),
          'Facebook вышел → final_fb.mp4 убран; готовое видео и шортсы остались')
    check(not has('news-t-s1'), 'все записи сценария опубликованы → папка вставок сценария убрана')
    check(has('news-t-s2') and has('news-t-pub2', 'out/final_fb.mp4'),
          'по сценарию идёт другая запись (превью) → вставки остались; Facebook у выпуска не вышел → копия осталась')
    m = lc.q1("SELECT meta->'tidy2' AS t, meta->>'tidy2_at' AS a FROM k_episodes WHERE id = 'news-t-pub'")
    check(m['a'] and 'final_fb' in m['t']['removed'], 'итог в meta.tidy2 (папку сценария убрал ещё первый проход): %s' % m['t'])
    check(not lc.q1("SELECT meta->>'tidy2_at' AS a FROM k_episodes WHERE id = 'news-t-pub2'")['a'], 'выпуск со «занятым» сценарием не отмечен')
    check(any(d['id'] == 'news-t-pub' for d in done), 'run_after вернул убранное')
    psql("UPDATE k_episodes SET status = 'superseded' WHERE id = 'news-t-rec2'")
    tidy.run_after()
    check(not has('news-t-s2') and lc.q1("SELECT meta->>'tidy2_at' AS a FROM k_episodes WHERE id = 'news-t-pub2'")['a'],
          'другая запись заменена → папка сценария убрана, выпуск отмечен')
    CALLS.clear()
    tidy.run_after()
    check(not [c for c in CALLS if c['episode_id'] in ('news-t-pub', 'news-t-pub2')], 'второй проход опубликованные не трогает')
    # (19.12) короткие новости того же дня берут файлы вставок длинных — папка сценария длинных ждёт, пока короткие не опубликованы
    psql("""INSERT INTO k_episodes (id, direction_id, mode, status, meta, updated_at) VALUES
      ('news-t-s3', 'news', 'sources', 'used', '{}', now() - interval '5 hours'),
      ('news-t-pub3', 'news', 'rec', 'published', '{"script_id": "news-t-s3", "tidy_at": "x", "social": {"facebook": {"ok": true}}}', now() - interval '10 min');
    INSERT INTO k_episodes (id, direction_id, mode, status, script, meta) VALUES
      ('sd-t-scr', 'short_day', 'sources', 'used', '{"v": {"from": "news-t-s3"}}', '{}'),
      ('sd-t-rec', 'short_day', 'vrec', 'preview_ready', NULL, '{"script_id": "sd-t-scr"}')""")
    scripts('news-t-s3')
    tidy.run_after()
    check(has('news-t-s3') and not lc.q1("SELECT meta->>'tidy2_at' AS a FROM k_episodes WHERE id = 'news-t-pub3'")['a'],
          'короткие по этому сценарию ещё не опубликованы → вставки длинных остались (монтаж и стол коротких берут их файлы)')
    psql("UPDATE k_episodes SET status = 'published' WHERE id = 'sd-t-rec'")
    tidy.run_after()
    check(not has('news-t-s3') and lc.q1("SELECT meta->>'tidy2_at' AS a FROM k_episodes WHERE id = 'news-t-pub3'")['a'],
          'короткие опубликованы → папка сценария длинных убрана, выпуск отмечен')


def trial_checks():
    """28.12: папки репетиций — через два часа после «убрать», забытые — через сутки; отменённая запись — через двое."""
    psql("""INSERT INTO k_episodes (id, direction_id, mode, status, meta, updated_at) VALUES
      ('sd-t-1-reh', 'auto', 'sources', 'cancelled', '{}', now() - interval '3 hours'),
      ('sd-t-m1', 'auto', 'vrec', 'cancelled', '{"script_id": "sd-t-1-reh"}', now() - interval '3 hours'),
      ('sd-t-2-reh', 'auto', 'sources', 'cancelled', '{}', now() - interval '1 hours'),
      ('sd-t-m2', 'auto', 'vrec', 'cancelled', '{"script_id": "sd-t-2-reh"}', now() - interval '1 hours'),
      ('sd-t-3-reh', 'auto', 'sources', 'used', '{}', now() - interval '30 hours'),
      ('sd-t-m3', 'auto', 'vrec', 'preview_ready', '{"script_id": "sd-t-3-reh"}', now() - interval '30 hours'),
      ('sd-t-m4', 'auto', 'vrec', 'rendering', '{"script_id": "sd-t-3-reh"}', now() - interval '30 hours'),
      ('news-t-cold', 'news', 'rec', 'cancelled', '{}', now() - interval '50 hours'),
      ('news-t-cnew', 'news', 'rec', 'cancelled', '{}', now() - interval '20 hours'),
      ('auto-t-cold', 'auto', 'rec', 'cancelled', '{}', now() - interval '50 hours'),
      ('news-t-live', 'news', 'rec', 'preview_ready', '{}', now() - interval '50 hours')""")
    A = ('sd-t-1-reh', 'sd-t-m1', 'sd-t-2-reh', 'sd-t-m2', 'sd-t-3-reh', 'sd-t-m3', 'sd-t-m4', 'news-t-cold', 'news-t-cnew', 'auto-t-cold', 'news-t-live')
    for e in A:
        folder(e)
    fail['on'] = True
    check(tidy.run_trials() == [] and all(has(e) for e in A), 'сервер монтажа не ответил — в следующий проход')
    fail['on'] = False
    tidy.run_trials()
    left = [e for e in A if has(e)]
    check(not has('sd-t-1-reh') and not has('sd-t-m1') and has('sd-t-2-reh') and has('sd-t-m2'), 'репетиция убрана 3 часа назад — папок нет; час назад — ещё лежит: %s' % left)
    check(not has('sd-t-3-reh') and not has('sd-t-m3') and has('sd-t-m4'), 'забытая репетиция — через сутки; идущий монтаж не трогаем: %s' % left)
    check(not has('news-t-cold') and has('news-t-cnew') and has('auto-t-cold') and has('news-t-live'), 'отменённая запись — через двое суток; свежая, с выключенной уборкой и готовое превью — на месте: %s' % left)
    check(lc.q1("SELECT count(*)::int AS n FROM k_episodes WHERE id = 'sd-t-m1'")['n'] == 1, 'строка репетиции в базе осталась')


def main():
    psql("""DELETE FROM k_episodes WHERE id LIKE '%-t-%';
    INSERT INTO studio_directions (workspace_id, id, name, fx_tidy) VALUES ('main', 'news', 'Новости', 'TRUE'), ('main', 'auto', 'Автоматизация', 'FALSE')
      ON CONFLICT (workspace_id, id) DO UPDATE SET fx_tidy = EXCLUDED.fx_tidy;
    INSERT INTO k_episodes (id, direction_id, mode, status, drive_file_id, meta, updated_at) VALUES
      ('news-t-first', 'news', 'rec', 'superseded', 'F1', '{}', now() - interval '3 hours'),
      ('news-t-redo1', 'news', 'rec', 'superseded', 'F1', '{}', now() - interval '2 hours'),
      ('news-t-fail', 'news', 'rec', 'error', 'F1', '{}', now() - interval '4 hours'),
      ('news-t-pub', 'news', 'rec', 'published', 'F1', '{}', now() - interval '20 min'),
      ('news-t-other', 'news', 'rec', 'superseded', 'F2', '{}', now() - interval '1 hours'),
      ('news-t-prev', 'news', 'rec', 'preview_ready', 'F2', '{}', now() - interval '1 hours'),
      ('auto-t-pub', 'auto', 'rec', 'published', 'F3', '{}', now() - interval '1 hours'),
      ('auto-t-old', 'auto', 'rec', 'superseded', 'F3', '{}', now() - interval '2 hours')""")
    for e in ('news-t-first', 'news-t-redo1', 'news-t-fail', 'news-t-other', 'news-t-prev', 'auto-t-old'):
        folder(e)
    folder('news-t-pub', raw=False)   # К6 уже убрал запись у опубликованного
    folder('auto-t-pub')

    fail['on'] = True
    check(tidy.run_once() == [] and not lc.q1("SELECT meta->>'tidy_at' AS ts FROM k_episodes WHERE id = 'news-t-pub'")['ts'],
          'сервер монтажа не ответил — ничего не отмечено, повтор в следующий проход')
    fail['on'] = False
    CALLS.clear()
    done = tidy.run_once()
    check(len(done) == 1 and done[0]['id'] == 'news-t-pub' and sorted(done[0]['folders']) == ['news-t-fail', 'news-t-first', 'news-t-redo1'],
          'опубликован news-t-pub → заменённые и упавшая попытка той же записи убраны: %s' % done)
    check(not has('news-t-first') and not has('news-t-redo1') and not has('news-t-fail'), 'папки заменённых пересборок удалены целиком')
    check(has('news-t-pub', 'out/final.mp4') and has('news-t-pub', 'out/fb.mp4') and has('news-t-pub', 'out/short_1.mp4') and not has('news-t-pub', 'out/chunks'),
          'у опубликованного: видео, Facebook, шортсы на месте; куски пересборки убраны')
    check(has('news-t-other', 'orig.mp4') and has('news-t-prev', 'orig.mp4'), 'другая запись (ещё не опубликована) — не тронута')
    check(has('auto-t-pub', 'orig.mp4') and has('auto-t-old'), 'направление с выключенной уборкой — не тронуто')
    m = lc.q1("SELECT meta->'tidy' AS td, meta->>'tidy_at' AS a FROM k_episodes WHERE id = 'news-t-pub'")
    check(m['a'] and sorted(m['td']['folders']) == ['news-t-fail', 'news-t-first', 'news-t-redo1'], 'итог записан в meta.tidy')
    check(lc.q1("SELECT count(*)::int AS n FROM k_episodes WHERE id IN ('news-t-first', 'news-t-redo1', 'news-t-fail')")['n'] == 3,
          'строки выпусков в базе остались (история, статистика, расходы)')
    CALLS.clear()
    check(tidy.run_once() == [] and not CALLS, 'второй проход ничего не делает')
    after_checks()
    trial_checks()
    psql("DELETE FROM k_episodes WHERE id LIKE '%-t-%'")
    psql("DELETE FROM k_episodes WHERE id LIKE 'sd-t-%'")
    shutil.rmtree(MEDIA, ignore_errors=True)
    print('всё в порядке')


if __name__ == '__main__':
    main()

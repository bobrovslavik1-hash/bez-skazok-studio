"""Проверка уборки после публикации (studio/app/tidy.py, 05.12) на настоящей Postgres, без сервера монтажа.
Опубликованный выпуск → у него убираются запись и куски пересборки; заменённые/упавшие/отменённые попытки той же записи
(тот же файл на Диске) — папкой целиком; чужие выпуски, неопубликованные и выключенное направление — не трогаются;
второй проход ничего не делает (meta.tidy_at); сервер монтажа не ответил — повтор в следующий проход.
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
    if body.get('delete_chunks'):
        shutil.rmtree(os.path.join(p, 'out', 'chunks'), ignore_errors=True)
    if body.get('delete_raw'):
        for f in ('orig.mp4', 'raw.mp4', 'audio.mp3'):
            if os.path.exists(os.path.join(p, f)):
                os.remove(os.path.join(p, f))
    return 100


fail = {}
tidy._trim = fake_trim


def folder(eid, raw=True):
    d = os.path.join(MEDIA, eid)
    os.makedirs(os.path.join(d, 'out', 'chunks'), exist_ok=True)
    for f in (['orig.mp4', 'raw.mp4'] if raw else []) + ['out/final.mp4', 'out/chunks/part_00.mp4', 'out/short_1.mp4', 'out/fb.mp4']:
        open(os.path.join(d, f), 'w').write('x')


def has(eid, rel=''):
    return os.path.exists(os.path.join(MEDIA, eid, rel))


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
    psql("DELETE FROM k_episodes WHERE id LIKE '%-t-%'")
    shutil.rmtree(MEDIA, ignore_errors=True)
    print('всё в порядке')


if __name__ == '__main__':
    main()
